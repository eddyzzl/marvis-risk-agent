"""Persist task-bound price response models and pricing scenarios from registered data."""

from dataclasses import asdict
from datetime import datetime
import json

import pandas as pd
from pathlib import Path
from urllib.parse import quote

from marvis.artifacts import ArtifactUnitOfWork
from marvis.data.authenticated_snapshot import authenticated_file_snapshot
from marvis.data.fitted_input_time import _row_times
from marvis.decision_twin._canonical import canonical_json, content_hash, parse_datetime, utc_datetime
from marvis.files import sha256_file
from marvis.institution.policy import authorize, authorize_on_connection
from marvis.repositories.task_artifacts import TaskArtifactRepository


MODEL_KIND = "strategy_price_response_model"
GRID_KIND = "strategy_price_response_grid"


def _source_frame(registry, task_id, source):
    binding = registry.authenticate_dataset_binding(
        source.dataset_id, expected_task_id=task_id, expected_content_hash=source.content_hash,
    )
    # Preserve integer identifiers next to nulls in the source.
    frame = registry.read_authenticated_parquet_snapshot(binding.dataset_id, preserve_integer_values=True)
    return binding, frame


def _visibility(registry, binding, frame, anchors, columns):
    fields, _, artifacts = _row_times(registry, binding.dataset_id, ())
    missing = (set(columns) | {anchors}) - set(frame.columns)
    if missing:
        raise ValueError("declared price response columns missing")
    checked = 0
    for col in sorted(set(columns)):
        bound = fields[col]
        if not bound.known:
            continue
        for available, value in zip(bound.times, frame[anchors], strict=True):
            if available is None or pd.isna(value):
                continue
            at = utc_datetime(value, anchors) if isinstance(value, datetime) else parse_datetime(value, anchors)
            if available > at:
                raise ValueError("recorded price response input is later than observation")
            checked += 1
    return {"recorded_cells_checked": checked, "lineage_artifact_ids": sorted(artifacts),
            "historical_availability": "not_established"}


def _publish(settings, registry, task_id, binding, kind, request, document, verify_dependencies):
    repo = TaskArtifactRepository(settings.db_path)
    root = settings.tasks_dir.absolute()
    directory = root / task_id / "pricing"
    if directory.parent.parent != root or any(p.is_symlink() for p in (
        root, directory.parent, directory, directory / ".staging",
    )):
        raise ValueError("invalid price response artifact directory")
    request_hash = content_hash(request)
    document = {"task_id": task_id, "request": request, **document}
    provenance = {"request_hash": request_hash, "dataset_id": binding.dataset_id,
                  "dataset_content_hash": binding.content_hash, "model_hash": document["model_hash"]}
    uow = ArtifactUnitOfWork()
    try:
        staged = uow.stage_file(directory, f"{kind}-{request_hash}.json")
        staged.path.chmod(0o600)
        staged.path.write_text(canonical_json(document), encoding="utf-8")
        digest = sha256_file(staged.path)
        verify_dependencies()
        with repo.transaction() as conn:
            conn.execute("BEGIN IMMEDIATE")
            authorize_on_connection(conn, "task", task_id, "write")
            authorize_on_connection(conn, "dataset", binding.dataset_id)
            registry.verify_dataset_binding_on_connection(conn, binding)
            row = repo.register_on_connection(
                conn, task_id=task_id, kind=kind, path=str(staged.final_path), content_hash=digest,
                origin_tool=kind.replace("strategy_", "strategy.", 1), provenance=provenance,
            )
            if staged.final_path.exists() or staged.final_path.is_symlink():
                with authenticated_file_snapshot(staged.final_path, root=directory, expected_sha256=digest):
                    pass
                uow.rollback()
            else:
                uow.promote_all()
        uow.commit()
    except BaseException:
        uow.rollback()
        raise
    url = f"/api/tasks/{quote(task_id, safe='')}/task-artifacts/{quote(row['id'], safe='')}/download"
    return {"artifact_id": row["id"], "artifact_content_hash": digest, "model_hash": document["model_hash"],
            "download_url": f"{url}?expected_content_hash={digest}"}


def _model_document(settings, task_id, reference):
    row = TaskArtifactRepository(settings.db_path).get_for_task(task_id, reference.artifact_id)
    if not row or row["kind"] != MODEL_KIND or row["origin_tool"] != "strategy.price_response_model":
        raise KeyError("price response model not registered for this task")
    if row["content_hash"] != reference.artifact_content_hash or row["provenance"]["model_hash"] != reference.model_hash:
        raise ValueError("price response model version changed")
    with authenticated_file_snapshot(Path(row["path"]), root=settings.tasks_dir / task_id / "pricing",
                                     expected_sha256=row["content_hash"]) as snapshot:
        doc = json.load(snapshot)
    if doc["task_id"] != task_id or doc["model_hash"] != reference.model_hash:
        raise ValueError("price response model document does not match registration")
    return doc


def train_registered_price_response(settings, registry, task_id, request):
    from marvis.packs.strategy.price_response import train_price_response

    authorize(settings.db_path, "task", task_id, "write")
    binding, frame = _source_frame(registry, task_id, request.source)
    cols = request.training.columns
    predictors = [cols.entity_id, cols.segment, cols.annual_rate, cols.offered_limit]

    def visibility():
        return {
            "features": _visibility(registry, binding, frame, cols.features_available_at, predictors),
            "outcomes": _visibility(registry, binding, frame, cols.outcome_available_at,
                                    [cols.window_complete, cols.drawn_amount]),
        }

    timing = visibility()
    trained = train_price_response(frame, request.training, dataset_content_hash=binding.content_hash)
    document = {"schema_version": "strategy.price-response-training.v1", **trained, "time_evidence": timing}

    def verify():
        if visibility() != timing:
            raise ValueError("price response input lineage changed")
    handle = _publish(settings, registry, task_id, binding, MODEL_KIND, request.model_dump(mode="json"),
                      document, verify)
    return {**handle, "evaluation": document["report"], "time_evidence": timing}


def price_registered_grid(settings, registry, task_id, request):
    from marvis.packs.strategy.price_response import PriceResponseBinding
    from marvis.packs.strategy.pricing import PricingParams, limit_pricing_matrix

    authorize(settings.db_path, "task", task_id, "write")
    model = _model_document(settings, task_id, request.model)
    binding, frame = _source_frame(registry, task_id, request.source)
    cols = request.columns
    predictors = [cols.score_col, cols.pd_col, cols.segment_col]
    def visibility():
        return _visibility(registry, binding, frame, cols.features_available_at_col, predictors)
    timing = visibility()
    response = PriceResponseBinding(model=model["model"], model_hash=request.model.model_hash,
        segment_col=cols.segment_col, observed_at_col=cols.observed_at_col,
        features_available_at_col=cols.features_available_at_col)
    result = limit_pricing_matrix(
        frame, score_col=cols.score_col, pd_col=cols.pd_col, band_edges=request.band_edges,
        limit_grid=request.limit_grid, rate_grid=request.rate_grid,
        params=PricingParams(**request.assumptions.model_dump(), cashflow_utilization_rate=1.0),
        price_response=response,
    )
    measured = asdict(result)
    allocated = sum(cell.count for cell in result.matrix) // (len(request.limit_grid) * len(request.rate_grid))
    if allocated != len(frame):
        raise ValueError("pricing bands must cover every input score")
    document = {"schema_version": "strategy.price-response-grid.v1", "model_hash": request.model.model_hash,
                "time_evidence": timing, "result": measured}
    def verify():
        _model_document(settings, task_id, request.model)
        if visibility() != timing:
            raise ValueError("price response input lineage changed")
    handle = _publish(settings, registry, task_id, binding, GRID_KIND, request.model_dump(mode="json"),
                      document, verify)
    return {**handle, "result": measured, "time_evidence": timing}
