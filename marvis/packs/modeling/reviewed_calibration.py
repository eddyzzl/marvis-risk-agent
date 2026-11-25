"""Calibrate authenticated model snapshots, then atomically publish after recheck."""

from dataclasses import asdict, replace
from datetime import UTC, datetime
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import uuid

import joblib
import numpy as np

from marvis.artifacts import ArtifactUnitOfWork
from marvis.packs.modeling._runtime import _artifact_model_base_dir, _runtime
from marvis.packs.modeling.artifact import persist_model_meta
from marvis.packs.modeling.calibration_review import calibration_members, validate_calibration_review
from marvis.packs.modeling.diagnostic_binding import _digest, _model, _source
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.producer_receipts import canonical, metadata_hash, register_on_connection
from marvis.packs.modeling.scoring import (
    _ModelArtifactScorer, _apply_calibrator, _calibration_curve_rows, _calibration_metrics, _fit_calibrator,
)


def _scores(scorer, sample):
    values = np.asarray(scorer.score(sample, use_calibration=False), dtype=float)
    if values.shape != (len(sample),) or not np.isfinite(values).all() or np.any((values < 0) | (values > 1)):
        raise ModelingError("模型输出不是完整的有限坏概率；不会静默丢弃样本或截断分数来校准。")
    return values


def _metrics(labels, raw, calibrated, n_bins):
    before = _calibration_metrics(labels, raw, n_bins=n_bins)
    after = _calibration_metrics(labels, calibrated, n_bins=n_bins)
    return {"sample_count": len(labels), "brier_raw": before["brier"], "brier_calibrated": after["brier"],
            "ece_raw": before["ece"], "ece_calibrated": after["ece"]}


def tool_reviewed_calibration(inputs, ctx):
    runtime = _runtime(ctx)
    request, review = validate_calibration_review(runtime.settings, str(ctx.task_id), inputs)
    _, experiment, artifact, record, snapshots = _model(runtime.settings, str(ctx.task_id), request.experiment_id)
    if (_digest(asdict(artifact)) != review["artifact_sha256"]
            or _digest(asdict(experiment)) != review["experiment_sha256"]
            or record["id"] != review["producer_receipt_id"]):
        raise ModelingError("模型在校准加载前变化，请重新审阅。")
    binding, identity = _source(runtime.registry, str(ctx.task_id), request.dataset_id)
    if canonical(identity) != canonical(review["dataset"]):
        raise ModelingError("校准数据在读取前变化，请重新审阅。")
    frame = runtime.registry.read_authenticated_binding_snapshot(binding)
    masks, counts = calibration_members(frame, request)
    if canonical(counts) != canonical(review["members"]):
        raise ModelingError("校准拟合或评估成员变化，请重新审阅。")
    fit = frame.loc[masks["fit"]]
    evaluation = frame.loc[masks["evaluation"]]
    fit_labels = fit[request.target_col].to_numpy(dtype=int)
    eval_labels = evaluation[request.target_col].to_numpy(dtype=int)
    with TemporaryDirectory(prefix="marvis-reviewed-calibration-") as directory:
        root = Path(directory)
        for name, data in snapshots.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        scorer = _ModelArtifactScorer(artifact, base_dir=root, load_calibration=False,
                                     replay_preprocessing=request.input_space == "raw_replay")
        fit_scores = _scores(scorer, fit)
        eval_scores = _scores(scorer, evaluation)
        calibrator = _fit_calibrator(request.method, fit_scores, fit_labels)
        fit_calibrated = _apply_calibrator(request.method, calibrator, fit_scores)
        eval_calibrated = _apply_calibrator(request.method, calibrator, eval_scores)
    fit_metrics = _metrics(fit_labels, fit_scores, fit_calibrated, request.n_bins)
    evaluation_metrics = _metrics(eval_labels, eval_scores, eval_calibrated, request.n_bins)
    curves = _calibration_curve_rows(eval_labels, eval_scores, eval_calibrated, n_bins=request.n_bins)
    per_split = {}
    if request.evaluation_mode == "separate":
        for value in request.evaluation_values:
            mask = evaluation[request.split_col].astype(str).eq(value).to_numpy()
            # Combined evaluation has already met the declared floor. Do not
            # invent metrics for a partition with no observed labels.
            if mask.any():
                per_split[value] = _metrics(eval_labels[mask], eval_scores[mask], eval_calibrated[mask], request.n_bins)
    base_dir = _artifact_model_base_dir(runtime, artifact)
    name = f"{artifact.id}.calibration.{request.method}.{uuid.uuid4().hex}.joblib"
    calibration = {
        "method": request.method, "path": name, "dataset_id": request.dataset_id, "target_col": request.target_col,
        "split_col": request.split_col, "split": "explicit_fit_partitions", "split_value": request.fit_values,
        "fit_split": "explicit_fit_partitions", "fit_partition_values": request.fit_values,
        "eval_split": "explicit_evaluation_partitions" if request.evaluation_mode == "separate" else "explicit_fit_partitions",
        "evaluation_partition_values": request.evaluation_values if request.evaluation_mode == "separate" else request.fit_values,
        "evaluated_on": review["evaluation_scope"], "fit_sample_count": len(fit_labels),
        "positive_count": int(eval_labels.sum()), "negative_count": int(len(eval_labels) - eval_labels.sum()),
        "fit_positive_count": int(fit_labels.sum()), "fit_negative_count": int(len(fit_labels) - fit_labels.sum()),
        **evaluation_metrics, "fit_metrics": fit_metrics, "per_split_metrics": per_split, "n_bins": request.n_bins,
        "pmml_includes_calibration": False, "reliability_curve": curves, "calibration_context": review,
    }
    params = {**artifact.params, "calibration": calibration}
    updated = replace(artifact, params=params)
    uow = ArtifactUnitOfWork()
    try:
        staged = uow.stage_file(base_dir, name)
        joblib.dump({"method": request.method, "calibrator": calibrator, "created_at": datetime.now(UTC).isoformat()}, staged.path)
        produced = staged.path.read_bytes()
        persist_model_meta(base_dir, updated, config=experiment.config, uow=uow)
        # Obtain the DB write lease and recheck before replacing model metadata.
        # A rejected stale review cannot overwrite a newer model_meta.json.
        with runtime.modeling_repo.transaction() as conn:
            conn.execute("BEGIN IMMEDIATE")
            validate_calibration_review(runtime.settings, str(ctx.task_id), inputs)
            uow.promote_all()
            runtime.modeling_repo.set_model_artifact_params_with_audit_on_connection(conn, artifact.id, params, audit={
                "kind": "modeling.artifact.calibrate", "target_ref": artifact.id, "outcome": "succeeded",
                "detail": {"method": request.method, "dataset_id": request.dataset_id,
                           "sample_count": len(eval_labels), "calibration_path": name, "review": review},
            })
            previous_path = (artifact.params.get("calibration") or {}).get("path")
            files = [item for item in record["provenance"]["files"] if item["path"] != previous_path]
            files.append({"path": name, "sha256": hashlib.sha256(produced).hexdigest(), "size": len(produced)})
            register_on_connection(conn, runtime.settings.db_path, updated, {
                "directory": str(base_dir), "files": files, "members": record["provenance"]["members"],
                "metadata_hash": metadata_hash(updated), "anchor": name,
            })
            # Other readers still see the pre-transaction model. Recheck the
            # confirmed inputs after all writers, before committing this update.
            validate_calibration_review(runtime.settings, str(ctx.task_id), inputs)
        uow.commit()
    except Exception:
        uow.rollback()
        raise
    return {"artifact_id": artifact.id, "calibration_path": str(base_dir / name),
            **{key: calibration[key] for key in (
                "method", "split", "split_value", "fit_split", "eval_split", "evaluated_on", "sample_count",
                "fit_sample_count", "brier_raw", "brier_calibrated", "ece_raw", "ece_calibrated", "per_split_metrics",
                "pmml_includes_calibration", "reliability_curve", "fit_metrics", "calibration_context",
            )}}
