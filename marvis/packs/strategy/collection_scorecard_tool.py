"""Run and atomically publish a local, reviewed collection scorecard."""

from urllib.parse import quote

from marvis.artifacts import ArtifactUnitOfWork
from marvis.collection.ledger import CollectionEvidenceError
from marvis.collection.scorecard_review import (
    ORIGIN,
    OUTPUT_KINDS,
    CollectionService,
    verify_scorecard_on_connection,
)
from marvis.collection.scorecard_samples import ArtifactRef
from marvis.collection.scorecard_training import (
    CollectionModel,
    train_collection_scorecard,
)
from marvis.db_schema import connect
from marvis.decision_twin._canonical import canonical_json, content_hash
from marvis.files import sha256_file
from marvis.packs.strategy.post_loan_tools import _require_step
from marvis.repositories.task_artifacts import (
    TaskArtifactRepository,
    stable_task_artifact_id,
)
from marvis.settings import build_settings


def _path(settings, task_id, review_hash, name):
    path = (
        settings.tasks_dir
        / task_id
        / "collection"
        / "scorecards"
        / f"{review_hash}-{name}.json"
    )
    if (
        path.parent.resolve() != path.parent.absolute()
        or path.is_symlink()
        or not path.absolute().is_relative_to(settings.tasks_dir.absolute())
        or "/" in task_id
        or task_id in {".", ".."}
    ):
        raise CollectionEvidenceError("collection_scorecard_output_directory_invalid")
    return str(path.relative_to(settings.workspace))


def _reference(settings, task_id, review_hash, name, value):
    path = _path(settings, task_id, review_hash, name)
    identifier = stable_task_artifact_id(
        task_id=task_id, kind=OUTPUT_KINDS[name], path=path
    )
    return ArtifactRef(artifact_id=identifier, artifact_hash=content_hash(value))


def _link(task_id, ref):
    url = f"/api/tasks/{quote(task_id, safe='')}/task-artifacts/{quote(ref.artifact_id, safe='')}/download"
    return {
        "artifact_id": ref.artifact_id,
        "artifact_sha256": ref.artifact_hash,
        "download_url": f"{url}?expected_content_hash={ref.artifact_hash}",
    }


def _publish(service, ctx, inputs, outputs):
    settings = service.settings
    review = inputs["post_loan_review"]
    actor = review["actor_id"]
    review_hash = content_hash(review)
    repo = TaskArtifactRepository(settings.db_path)
    links = {}
    uow = ArtifactUnitOfWork()
    try:
        with connect(settings.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                _require_step(conn, ctx, "collection_scorecard", inputs)
                verify_scorecard_on_connection(
                    service, conn, ctx.task_id, review, actor
                )
                for name, value in outputs.items():
                    relative = _path(settings, ctx.task_id, review_hash, name)
                    path = settings.workspace / relative
                    ref = _reference(settings, ctx.task_id, review_hash, name, value)
                    old = conn.execute(
                        "SELECT 1 FROM task_artifacts WHERE task_id=? AND id=?",
                        (ctx.task_id, ref.artifact_id),
                    ).fetchone()
                    if old:
                        service.ledger._source(
                            conn, ctx.task_id, ref.artifact_id, ref.artifact_hash
                        )
                        if (
                            service._owner(
                                conn, ctx.task_id, "scorecard", ref.artifact_id
                            )["actor_id"]
                            != actor
                        ):
                            raise CollectionEvidenceError(
                                "collection_scorecard_artifact_owner_changed"
                            )
                    else:
                        if path.exists() or (path.parent / ".staging").is_symlink():
                            raise CollectionEvidenceError(
                                "collection_scorecard_artifact_conflict"
                            )
                        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                        staged = uow.stage_file(path.parent, path.name)
                        staged.path.chmod(0o600)
                        staged.path.write_text(canonical_json(value), encoding="utf-8")
                        if sha256_file(staged.path) != ref.artifact_hash:
                            raise CollectionEvidenceError(
                                "collection_scorecard_output_integrity_failed"
                            )
                        service._record_owner(
                            conn, ctx.task_id, "scorecard", ref.artifact_id, actor
                        )
                    repo.register_on_connection(
                        conn,
                        task_id=ctx.task_id,
                        kind=OUTPUT_KINDS[name],
                        path=relative,
                        content_hash=ref.artifact_hash,
                        origin_tool=ORIGIN,
                        provenance={
                            "review_sha256": review_hash,
                            "actor_id": actor,
                            "model_sha256": content_hash(outputs["model"]),
                            "source_truth_verified": False,
                        },
                    )
                    links[name] = _link(ctx.task_id, ref)
                uow.promote_all()
                conn.commit()
            except BaseException:
                uow.rollback()
                raise
        uow.commit()
    finally:
        uow.rollback()
    return links


def tool_post_loan_collection_scorecard(inputs, ctx):
    from marvis.collection.scorecard_training import score_collection_model

    if set(inputs) != {"post_loan_review"}:
        raise CollectionEvidenceError("collection_scorecard_review_required")
    settings = build_settings(ctx.workspace)
    service = CollectionService(settings)
    review = inputs["post_loan_review"]
    with connect(settings.db_path) as conn:
        conn.execute("BEGIN")
        _require_step(conn, ctx, "collection_scorecard", inputs)
        request = verify_scorecard_on_connection(
            service, conn, ctx.task_id, review, review.get("actor_id")
        )
    trained = train_collection_scorecard(
        service.ledger, ctx.task_id, request.declaration.training
    )
    model_ref = _reference(
        settings, ctx.task_id, content_hash(review), "model", trained["model"]
    )
    scoring = request.declaration.scoring
    scores = score_collection_model(
        service.ledger,
        ctx.task_id,
        model=CollectionModel.model_validate(trained["model"]),
        model_ref=model_ref,
        queue_ref=scoring.queue,
        feature_ref=scoring.features,
        reason_dictionary_ref=scoring.reason_dictionary,
    )
    report = trained["report"]
    links = _publish(
        service,
        ctx,
        inputs,
        {"model": trained["model"], "report": report, "accounts": scores},
    )
    scored = sum(row["prediction"] is not None for row in scores["scores"])
    count = len(scores["scores"])
    summary = {
        "target": report["target"],
        "prediction": report["prediction"],
        "source_truth_verified": False,
        "partitions": {
            name: {k: v for k, v in data.items() if k != "prediction_bands"}
            for name, data in report["partitions"].items()
        },
    }
    return {
        "operation": "collection_scorecard",
        "row_count": count,
        **links["accounts"],
        "artifacts": links,
        "summary": summary,
        "counts": {"source_rows": count, "scored": scored, "excluded": count - scored},
    }
