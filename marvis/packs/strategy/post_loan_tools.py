"""Publish reviewed servicing measurements through their running native step."""

from dataclasses import asdict
import hmac
from pathlib import Path

from marvis.artifacts import ArtifactUnitOfWork
from marvis.data.authenticated_snapshot import authenticated_file_snapshot
from marvis.data.preprocessing_evidence import _digest
from marvis.data.workspace import data_workspace_snapshot_to_dict
from marvis.db_schema import connect
from marvis.decision_twin._canonical import canonical_json, content_hash
from marvis.files import sha256_file
from marvis.governance.native_producers import _run_binding
from marvis.institution.policy import authorize_on_connection
from marvis.orchestrator.evidence import payload_hash
from marvis.packs.strategy.post_loan_limits import assess_limit_adjustments
from marvis.packs.strategy.post_loan_warning import assess_early_warnings
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.risk_context.post_loan_review import TEMPLATES, _registry, authenticated_assessment
from marvis.settings import build_settings


def _require_step(conn, ctx, operation, inputs):
    if not getattr(ctx, "invocation_id", None):
        raise ValueError("post_loan_native_dispatch_required")
    row, binding = _run_binding(conn, ctx.invocation_id)
    plan = conn.execute("SELECT template_id FROM plans WHERE id=?", (binding["plan_id"],)).fetchone()
    if (binding["tool_ref"].split("@", 1)[0] != "strategy." + TEMPLATES[operation]
            or plan["template_id"] != TEMPLATES[operation] or binding["task_id"] != ctx.task_id
            or binding["input_hash"] != payload_hash(inputs)
            or any(row[key] != "running" for key in ("status", "plan_status", "step_status"))):
        raise ValueError("post_loan_native_binding_invalid")


def _publish(settings, ctx, inputs, operation, request, binding, measured):
    from urllib.parse import quote

    review = inputs["post_loan_review"]
    repo = TaskArtifactRepository(settings.db_path)
    registry = _registry(settings)
    root = Path(settings.tasks_dir).absolute()
    directory = root / ctx.task_id / "post_loan"
    if (directory.parent.parent != root or any(p.is_symlink() for p in
            (root, directory.parent, directory, directory / ".staging"))):
        raise ValueError("post_loan_artifact_directory_invalid")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    artifact_kind = TEMPLATES[operation] + "_accounts"
    origin = "strategy." + TEMPLATES[operation]
    provenance = {"review_sha256": content_hash(review), "dataset_id": binding.id,
                  "dataset_content_hash": binding.content_hash, "workspace_revision": request.workspace_revision}
    summary = ({"evaluation": measured["evaluation"]} if operation == "early_warning"
               else {"by_currency": measured["by_currency"]})
    summary.update({"input_availability": "source_declared", "model_source": "source_declared" if
                    operation == "early_warning" else "not_applicable", "evaluation_independence": "not_established"})
    rows = measured["rows"]
    document = {"schema_version": "post-loan-account-output.v1", "operation": operation,
                "provenance": provenance, "declaration": request.declaration,
                "time_evidence": review["time_evidence"], "summary": summary, "counts": measured["counts"], "rows": rows}
    uow = ArtifactUnitOfWork()
    try:
        staged = uow.stage_file(directory, f"{operation}-{provenance['review_sha256']}.json")
        staged.path.chmod(0o600)
        staged.path.write_text(canonical_json(document), encoding="utf-8")
        digest = sha256_file(staged.path)
        with connect(settings.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            _require_step(conn, ctx, operation, inputs)
            authorize_on_connection(conn, "task", ctx.task_id, "write")
            authorize_on_connection(conn, "dataset", binding.id, "read")
            source = registry._repo.get_dataset_on_connection(conn, binding.id)
            workspace = DataWorkspaceRepository(settings.db_path).get_or_default(ctx.task_id)
            if (source is None or _digest(asdict(source)) != review["dataset_sha256"] or
                    content_hash(data_workspace_snapshot_to_dict(workspace)) != review["workspace_sha256"]):
                raise ValueError("post_loan_review_stale")
            with authenticated_file_snapshot(settings.datasets_dir / source.source_path, root=settings.datasets_dir,
                                             expected_sha256=source.content_hash):
                pass
            registered = repo.register_on_connection(
                conn, task_id=ctx.task_id, kind=artifact_kind, path=str(staged.final_path),
                content_hash=digest, origin_tool=origin, provenance=provenance,
            )
            if staged.final_path.exists() or staged.final_path.is_symlink():
                if staged.final_path.is_symlink() or not hmac.compare_digest(sha256_file(staged.final_path), digest):
                    raise ValueError("post_loan_existing_artifact_changed")
                uow.rollback()
            else:
                uow.promote_all()
        uow.commit()
    except BaseException:
        uow.rollback()
        raise
    artifact_id = registered["id"]
    url = f"/api/tasks/{quote(ctx.task_id, safe='')}/task-artifacts/{quote(artifact_id, safe='')}/download"
    return {"operation": operation, "row_count": len(rows), "artifact_id": artifact_id, "artifact_sha256": digest,
            "download_url": f"{url}?expected_content_hash={digest}", "summary": summary, "counts": measured["counts"]}


def _run(inputs, ctx, operation, measure):
    if set(inputs) != {"post_loan_review"}:
        raise ValueError("post_loan_review_required")
    settings = build_settings(ctx.workspace)
    with connect(settings.db_path) as conn:
        _require_step(conn, ctx, operation, inputs)
    request, frame, binding = authenticated_assessment(settings, ctx.task_id, inputs["post_loan_review"])
    if request.operation != operation:
        raise ValueError("post_loan_operation_mismatch")
    result = measure(frame, request.declaration)
    # Recheck upstream preprocessing and timing evidence after measurement.
    authenticated_assessment(settings, ctx.task_id, inputs["post_loan_review"])
    return _publish(settings, ctx, inputs, operation, request, binding, result)


def tool_post_loan_early_warning(inputs, ctx):
    return _run(inputs, ctx, "early_warning", assess_early_warnings)


def tool_post_loan_limit_adjustment(inputs, ctx):
    return _run(inputs, ctx, "limit_adjustment", assess_limit_adjustments)
