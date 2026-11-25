from __future__ import annotations

from dataclasses import asdict
import numpy as np
import pandas as pd
import uuid
from marvis.artifacts import ArtifactUnitOfWork
from marvis.feature.metrics import (
    LEGACY_PSI_VERSION, PSI_VERSION, compute_psi, feature_auc, feature_ks, psi_distribution,
)
from marvis.packs.modeling.errors import ModelingError
from marvis.validation.binning import bin_distribution

from marvis.packs.modeling._common import _effective_seed, _optional_float, _optional_str, _unique_columns
from marvis.packs.modeling._runtime import (
    _artifact_base_dir,
    _runtime,
    _task_artifact,
    _task_dataset,
    _task_experiment,
)
from marvis.packs.modeling.delivery_tools import _monitoring_check_status
from marvis.packs.modeling.scoring import _ModelArtifactScorer
from marvis.packs.modeling.reason_delivery import (
    attach_reason_columns,
    load_reason_dictionary,
    reason_provenance,
    reason_summary,
    reason_top_n,
    register_reason_outputs,
    require_reason_evidence,
    stage_reason_outputs,
)
from marvis.packs.modeling.monitor_binding import (
    monitoring_binding_hash,
    monitoring_model_directory,
    validate_monitoring_binding,
)


def _validate_bound_inputs(inputs, runtime, ctx):
    binding = inputs.get("monitoring_binding")
    if binding is None:
        return None
    validate_monitoring_binding(
        runtime.settings, str(ctx.task_id), binding,
        scored_dataset_id=inputs.get("scored_dataset_id"),
        score_col=(str(inputs.get("score_col") or "model_score")
                   if inputs.get("scored_dataset_id") else None),
    )
    if inputs.get("experiment_id") != binding["experiment_id"] or (
        inputs.get("dataset_id") is not None
        and inputs["dataset_id"] != binding["dataset"]["id"]
    ):
        raise ModelingError("monitoring_input_binding_mismatch")
    return binding


def _write_monitor_audit(runtime, inputs, ctx, **audit):
    if inputs.get("monitoring_binding") is None:
        runtime.repo.write_audit(**audit)
        return
    with runtime.repo.transaction() as conn:
        _validate_bound_inputs(inputs, runtime, ctx)
        runtime.repo.write_audit_on_connection(conn, **audit)
        _validate_bound_inputs(inputs, runtime, ctx)


def _validate_loaded_model(binding, experiment, artifact):
    if binding is not None and (
        monitoring_binding_hash(asdict(experiment)) != binding["experiment_sha256"]
        or monitoring_binding_hash(asdict(artifact)) != binding["artifact_sha256"]
    ):
        raise ModelingError("monitoring_model_identity_changed")


def _validate_loaded_source(binding, dataset):
    if binding is not None and (
        monitoring_binding_hash(asdict(dataset)) != binding["dataset"]["identity_sha256"]
    ):
        raise ModelingError("monitoring_source_identity_changed")


def tool_score_dataset(inputs: dict, ctx) -> dict:
    """S1b/DOM-3: apply a trained artifact to a new (unscored) dataset, closing the
    "no tool applies a trained model to new data" gap. Reuses load_model +
    _ModelArtifactScorer with replay_preprocessing=True (the PREP-2 escape hatch
    reserved for exactly this: scoring genuinely new raw data, as opposed to the
    already-transformed modeling frame the model trained on) so impute/cap/
    normalize/onehot/woe steps are replayed deterministically before scoring.
    Missing preprocessing input columns / unseen WOE categories fall back to each
    step's own existing tolerance (marvis.feature.preprocessing); a feature that is
    still absent after replay surfaces as a normal KeyError from the scorer, not a
    silent zero-fill.

    Writes a PD column (``model_score``) and, for scorecard artifacts, a points
    column (``scorecard_points``), then registers the scored frame as a derived
    dataset with direction metadata copied verbatim from the artifact (never
    re-inferred) and a ``modeling.dataset.scored`` audit entry.
    """
    runtime = _runtime(ctx)
    top_n = reason_top_n(inputs)
    if top_n is None and (inputs.get("export_formats") or inputs.get("require_reason_codes")):
        raise ModelingError("reason_top_n is required for reason exports")
    binding = _validate_bound_inputs(inputs, runtime, ctx)
    experiment = _task_experiment(runtime, ctx, inputs["experiment_id"])
    if experiment.artifact_id is None:
        raise ModelingError(f"experiment has no artifact: {experiment.id}")
    artifact = _task_artifact(runtime, ctx, experiment.artifact_id)
    _validate_loaded_model(binding, experiment, artifact)
    base_dir = _artifact_base_dir(runtime.settings, experiment.task_id)

    dataset = _task_dataset(runtime, ctx, inputs["dataset_id"])
    _validate_loaded_source(binding, dataset)
    dataset_path = runtime.registry.resolve_path(dataset.id)
    frame = (
        runtime.registry.read_authenticated_parquet_snapshot(dataset.id)
        if binding is not None or top_n is not None else runtime.backend.read_frame(dataset_path)
    )
    row_count = int(len(frame))
    reason_payload = None
    dictionary, dictionary_hash = load_reason_dictionary(
        runtime, ctx, inputs.get("feature_dictionary_id")
    ) if top_n is not None else ({}, "")

    with monitoring_model_directory(runtime.settings, str(ctx.task_id), binding, base_dir) as model_dir:
        target_type = str(
            getattr(experiment.config, "target_type", "binary") or "binary"
        )
        scorer = _ModelArtifactScorer(
            artifact, base_dir=model_dir, replay_preprocessing=True,
            capture_model_hash=top_n is not None,
        )
        scored_with_reasons = None
        if top_n is not None:
            if target_type != "binary":
                raise ModelingError("reason codes require a binary model")
            scored_with_reasons = scorer.score_with_reasons(
                frame,
                top_n=top_n,
                dictionary=dictionary,
                provenance=reason_provenance(dataset, artifact, scorer.model_content_hash, dictionary_hash),
            )
            reason_payload = scored_with_reasons["reason_codes"]
            require_reason_evidence(reason_payload, inputs)
        prediction_col = None
        probability_columns: list[dict] = []
        if target_type == "multiclass":
            classes = list((artifact.params or {}).get("classes") or [])
            probability_names = [
                f"model_probability_{index}" for index in range(len(classes))
            ]
            prediction_col = (
                str(inputs.get("output_col") or "predicted_class").strip()
                or "predicted_class"
            )
            _assert_scoring_output_columns_available(
                frame,
                [*probability_names, prediction_col],
            )
            probabilities = scorer.predict_proba(frame)
            for index, class_value in enumerate(classes):
                column = probability_names[index]
                frame[column] = probabilities[:, index]
                probability_columns.append({
                    "class": class_value,
                    "column": column,
                })
            predicted_index = np.argmax(probabilities, axis=1)
            frame[prediction_col] = [
                classes[int(index)] for index in predicted_index
            ]
            score_col = prediction_col
            score_missing_rate = (
                float(np.mean(~np.isfinite(probabilities))) if row_count else 0.0
            )
        else:
            default_output_col = (
                "model_prediction" if target_type == "continuous" else "model_score"
            )
            score_col = (
                str(inputs.get("output_col") or default_output_col).strip()
                or default_output_col
            )
            _assert_scoring_output_columns_available(frame, [score_col])
            scores = scored_with_reasons["scores"] if scored_with_reasons is not None else scorer.score(frame)
            frame[score_col] = scores
            prediction_col = score_col if target_type == "continuous" else None
            score_missing_rate = (
                float(np.mean(~np.isfinite(np.asarray(scores, dtype=float))))
                if row_count
                else 0.0
            )

        points_col = None
        points_missing_rate = None
        scorecard_points = scored_with_reasons["points"] if scored_with_reasons is not None else scorer.scorecard_points(frame)
        if scorecard_points is not None:
            points_col = str(inputs.get("points_col") or "scorecard_points").strip() or "scorecard_points"
            _assert_scoring_output_columns_available(
                frame,
                [points_col],
                generated_columns=[score_col],
            )
            frame[points_col] = scorecard_points
            points_missing_rate = (
                float(np.mean(~np.isfinite(np.asarray(scorecard_points, dtype=float)))) if row_count else 0.0
            )
        if reason_payload is not None:
            attach_reason_columns(frame, reason_payload)

    out_dir = runtime.datasets_root / str(ctx.task_id) / "modeling"
    uow = ArtifactUnitOfWork()
    stem = f"scored_{uuid.uuid4().hex}"
    staged = uow.stage_file(out_dir, stem + ".parquet")
    reason_outputs = []
    try:
        frame.to_parquet(staged.path, index=False)
        if reason_payload is not None:
            reason_outputs = stage_reason_outputs(
                uow,
                runtime.settings.tasks_dir / str(ctx.task_id) / "outputs",
                stem,
                payload=reason_payload,
                parquet_path=staged.path,
                formats=inputs.get("export_formats", ["csv"]),
            )

        def audit_factory(registered_dataset):
            return {
                "kind": "modeling.dataset.scored",
                "target_ref": registered_dataset.id,
                "outcome": "succeeded",
                "detail": {
                    "source_dataset_id": dataset.id,
                    "experiment_id": experiment.id,
                    "artifact_id": artifact.id,
                    "score_col": score_col,
                    "target_type": target_type,
                    "prediction_col": prediction_col,
                    "probability_columns": probability_columns,
                    "points_col": points_col,
                    "score_direction": artifact.score_direction,
                    "points_direction": artifact.points_direction,
                    "row_count": row_count,
                    "score_missing_rate": score_missing_rate,
                    **({"reason_codes": reason_summary(reason_payload), "reason_outputs": reason_outputs} if reason_payload is not None else {}),
                    **({
                        "source_content_hash": dataset.content_hash,
                        "scored_content_hash": registered_dataset.content_hash,
                        "monitoring_binding_hash": monitoring_binding_hash(binding),
                    } if binding is not None else {}),
                },
            }

        def publish(conn):
            _validate_bound_inputs(inputs, runtime, ctx)
            register_reason_outputs(
                conn, runtime.settings.db_path, task_id=ctx.task_id, outputs=reason_outputs,
                origin_tool="modeling.score_dataset",
                provenance={"source_dataset_id": dataset.id, "experiment_id": experiment.id},
            )
            result = runtime.registry.register_existing_with_audit_on_connection(
                conn,
                staged.final_path,
                audit_factory=audit_factory,
                task_id=str(ctx.task_id),
                role="modeling.scored",
                anchor_target=dataset.id,
                seed=_effective_seed(inputs, ctx),
            )
            _validate_bound_inputs(inputs, runtime, ctx)
            return result

        registered = uow.finalize_with_connection(
            runtime.repo.transaction, publish,
        )
    except Exception:
        uow.rollback()
        raise
    return {
        "result_dataset_id": registered.id,
        "experiment_id": experiment.id,
        "artifact_id": artifact.id,
        "score_col": score_col,
        "target_type": target_type,
        "prediction_col": prediction_col,
        "probability_columns": probability_columns,
        "points_col": points_col,
        "score_direction": artifact.score_direction,
        "points_direction": artifact.points_direction,
        "row_count": row_count,
        "score_missing_rate": score_missing_rate,
        "points_missing_rate": points_missing_rate,
        **({"reason_codes": reason_summary(reason_payload), "reason_outputs": reason_outputs} if reason_payload is not None else {}),
    }


def _assert_scoring_output_columns_available(
    frame: pd.DataFrame,
    requested: list[str],
    *,
    generated_columns: list[str] | None = None,
) -> None:
    """Reject destructive or ambiguous score-column names before mutating data."""

    normalized = [str(column).strip() for column in requested if str(column).strip()]
    duplicates = sorted({
        column for column in normalized if normalized.count(column) > 1
    })
    generated = {
        str(column).strip()
        for column in (generated_columns or [])
        if str(column).strip()
    }
    collisions = sorted(
        set(normalized).intersection(str(column) for column in frame.columns)
        | set(normalized).intersection(generated)
    )
    if duplicates or collisions:
        details = sorted(set(duplicates) | set(collisions))
        raise ModelingError(
            "score output columns must be unique and must not overwrite source "
            f"or generated columns: {', '.join(details)}"
        )


#: S1b/DOM-3: monitor_run's own threshold defaults (distinct from
#: DEFAULT_MONITORING_THRESHOLDS above, which compares train/test/oot splits at
#: *training* time -- these compare a *new* dataset against the training-time
#: baseline snapshot). score_psi/feature_csi follow the industry-standard PSI
#: bands (<0.10 stable, 0.10-0.25 moderate drift/warn, >=0.25 material drift/
#: fail); oot_ks_drop/oot_auc_drop flag when live discrimination has fallen well
#: below the model's own development-period reading.
MONITOR_RUN_THRESHOLDS = {
    "missing_rate_delta_max": {
        "label": "Max absolute missing-rate change vs baseline",
        "metric": "missing_rate_delta_max", "direction": "max", "warn": 0.05, "fail": None,
    },
    "score_psi": {
        "label": "Score PSI vs baseline",
        "metric": "score_psi",
        "direction": "max",
        "warn": 0.10,
        "fail": 0.25,
    },
    "feature_csi_max": {
        "label": "Max feature CSI vs baseline",
        "metric": "feature_csi_max",
        "direction": "max",
        "warn": 0.10,
        "fail": 0.25,
    },
    "ks_drop": {
        "label": "KS drop vs development",
        "metric": "ks_drop",
        "direction": "max",
        "warn": 0.05,
        "fail": 0.10,
    },
    "auc_drop": {
        "label": "AUC drop vs development",
        "metric": "auc_drop",
        "direction": "max",
        "warn": 0.03,
        "fail": 0.05,
    },
}


#: Maps the shared _monitoring_check_status vocabulary (pass/warn/fail/missing/
#: needs_policy) onto monitor_run's green/amber/red judgement (DOM-3 spec
#: wording). "missing" is intentionally amber here (a PSI/CSI check that
#: couldn't be computed is a real data-quality problem on a check that should
#: always have a value) -- the no-label KS/AUC case is handled separately as an
#: explicit "n/a" check, never silently downgraded to missing/amber.
_MONITOR_STATUS_TO_LEVEL = {
    "pass": "green",
    "warn": "amber",
    "missing": "amber",
    "needs_policy": "amber",
    "fail": "red",
}


def tool_monitor_run(inputs: dict, ctx) -> dict:
    """Run the model-monitoring kernel and persist its standalone audit."""
    result = _calculate_monitor_run(inputs, ctx)
    runtime = _runtime(ctx)
    binding = _validate_bound_inputs(inputs, runtime, ctx)
    if binding is not None:
        result.update(
            label_mode="declared_label_column" if inputs.get("target_col") else "unlabeled_drift_only",
            label_maturity_assurance="unknown",
            business_acceptance="not_established",
        )
    checks = [check for check in result["checks"] if isinstance(check, dict)]
    _write_monitor_audit(runtime, inputs, ctx,
        kind="modeling.monitor.run",
        target_ref=str(result["experiment_id"]),
        outcome="succeeded",
        detail={
            "artifact_id": result["artifact_id"],
            "dataset_id": result["dataset_id"],
            "row_count": result["row_count"],
            "overall_level": result["overall_level"],
            **({
                "monitoring_binding_hash": monitoring_binding_hash(binding),
                "baseline_sha256": binding["baseline_sha256"],
                "source_dataset_id": binding["dataset"]["id"],
                "source_content_hash": binding["dataset"]["content_hash"],
            } if binding is not None else {}),
            "score_psi": next(
                (
                    check.get("value")
                    for check in checks
                    if check.get("id") == "score_psi"
                ),
                None,
            ),
            "feature_csi_max": next(
                (
                    check.get("value")
                    for check in checks
                    if check.get("id") == "feature_csi_max"
                ),
                None,
            ),
        },
    )
    return result


def _calculate_monitor_run(inputs: dict, ctx) -> dict:
    """Calculate monitoring evidence without writing an audit record.

    S1b/DOM-3: execute one monitoring run against the training-time baseline
    snapshot -- score PSI, per-feature CSI (top drifted features), and (only when
    the sample carries valid binary labels) KS/AUC compared against the model's
    own development-period reading. Judged against monitor_run's own threshold
    policy (MONITOR_RUN_THRESHOLDS, overridable via ``monitoring_policy``) into a
    green/amber/red verdict per check plus an overall verdict. The public tool
    wrapper owns the standalone ``modeling.monitor.run`` audit; composite
    strategy transactions reuse this pure boundary and persist their own receipt.

    Accepts either ``dataset_id`` (raw new data -- scored internally via
    _ModelArtifactScorer with replay_preprocessing=True, exactly like
    score_dataset) or ``scored_dataset_id`` (already scored, e.g. by a prior
    score_dataset call; ``score_col`` names the column, default "model_score").

    Old artifacts trained before S1b carry no baseline_distributions snapshot;
    this raises ModelingError explicitly rather than fabricating a reference
    distribution -- the caller must retrain or supply an explicit baseline.
    """
    runtime = _runtime(ctx)
    binding = _validate_bound_inputs(inputs, runtime, ctx)
    experiment = _task_experiment(runtime, ctx, inputs["experiment_id"])
    if experiment.artifact_id is None:
        raise ModelingError(f"experiment has no artifact: {experiment.id}")
    artifact = _task_artifact(runtime, ctx, experiment.artifact_id)
    _validate_loaded_model(binding, experiment, artifact)
    baseline = artifact.baseline_distributions
    if not baseline:
        raise ModelingError(
            f"artifact {artifact.id!r} has no training-time baseline distribution snapshot "
            "(trained before S1b, or a non-binary target that baseline snapshots don't cover); "
            "monitor_run has no reference to compare against -- retrain this experiment to "
            "capture a baseline, or run monitoring against a different experiment that has one."
        )
    base_dir = _artifact_base_dir(runtime.settings, experiment.task_id)

    scored_dataset_id = _optional_str(inputs.get("scored_dataset_id"))
    dataset_id = _optional_str(inputs.get("dataset_id"))
    if not scored_dataset_id and not dataset_id:
        raise ModelingError("monitor_run requires either scored_dataset_id or dataset_id")
    score_col = str(inputs.get("score_col") or "model_score").strip() or "model_score"
    target_col = _optional_str(inputs.get("target_col"))

    if scored_dataset_id:
        if artifact.params.get("calibration"):
            raise ModelingError(
                "已校准模型的训练基准使用原模型分数；预评分列无法证明使用相同口径。"
                "请提供原始数据 dataset_id，由监控按基准口径重新评分。"
            )
        dataset = _task_dataset(runtime, ctx, scored_dataset_id)
        dataset_path = runtime.registry.resolve_path(dataset.id)
        # LT-6: monitor_run only ever reads score_col/feature_list/target_col off this
        # frame (never writes it back), so project instead of pulling the full modeling
        # frame -- filtered against the dataset's actual columns first (not requested
        # blind) so a feature_list entry or target_col absent from THIS dataset degrades
        # the same way it always has (_monitor_run_feature_csi_checks' `feature not in
        # frame.columns` skip / _monitor_run_label_checks' n/a rows) instead of read_frame
        # raising on an unknown column.
        available = set(runtime.backend.column_names(dataset_path))
        columns = _unique_columns([score_col, target_col, *artifact.feature_list])
        columns = [column for column in columns if column in available]
        frame = (
            runtime.registry.read_authenticated_parquet_snapshot(dataset.id, columns=columns)
            if binding is not None else runtime.backend.read_frame(dataset_path, columns=columns)
        )
        if score_col not in frame.columns:
            raise ModelingError(
                f"scored dataset {dataset.id!r} has no column {score_col!r}; "
                "pass score_col to name the column score_dataset actually wrote."
            )
        scores = pd.to_numeric(frame[score_col], errors="coerce").to_numpy(dtype=float)
    else:
        dataset = _task_dataset(runtime, ctx, dataset_id)
        _validate_loaded_source(binding, dataset)
        dataset_path = runtime.registry.resolve_path(dataset.id)
        # LT-6: NOT column-projected, unlike the scored_dataset_id branch above --
        # replay_preprocessing=True means the preprocessing chain may reference raw
        # input columns (e.g. a pre-onehot/pre-woe source column) that are not
        # themselves in artifact.feature_list, and apply_preprocessing_steps silently
        # SKIPS a step whose input column is absent from the frame rather than raising
        # (see marvis.feature.preprocessing.apply_preprocessing_steps). Projecting here
        # could silently drop a preprocessing step instead of erroring, corrupting the
        # replayed scores/CSI -- exactly the drift the task's hard constraint forbids.
        frame = (
            runtime.registry.read_authenticated_parquet_snapshot(dataset.id)
            if binding is not None else runtime.backend.read_frame(dataset_path)
        )
        with monitoring_model_directory(runtime.settings, str(ctx.task_id), binding, base_dir) as model_dir:
            # Training baselines and development metrics use the base model.
            # A later probability calibration must not become artificial drift.
            scorer = _ModelArtifactScorer(artifact, base_dir=model_dir, replay_preprocessing=True,
                                         load_calibration=False)
            scores = np.asarray(scorer.score(frame, use_calibration=False), dtype=float)

    monitoring_policy_source = inputs.get("monitoring_policy") if isinstance(inputs.get("monitoring_policy"), dict) else {}
    thresholds = _monitor_run_thresholds(monitoring_policy_source.get("thresholds"))

    score_check = _monitor_run_score_psi_check(scores, baseline, thresholds["score_psi"])
    feature_checks, drifted_features = _monitor_run_feature_csi_checks(
        frame, artifact.feature_list, baseline, thresholds["feature_csi_max"]
    )
    label_checks = _monitor_run_label_checks(
        frame, scores, target_col, experiment.metrics, thresholds
    )

    missing_check = _monitor_run_missing_rate_check(
        frame, scores, artifact.feature_list, baseline, thresholds["missing_rate_delta_max"]
    )
    checks = [score_check, *feature_checks, missing_check, *label_checks]
    overall_level = _monitor_run_overall_level(check["level"] for check in checks)
    recommendation = _monitor_run_recommendation(overall_level)

    row_count = int(len(frame))
    _validate_bound_inputs(inputs, runtime, ctx)
    return {
        "experiment_id": experiment.id,
        "artifact_id": artifact.id,
        "dataset_id": dataset.id,
        "row_count": row_count,
        "score_direction": artifact.score_direction,
        "psi_version": _baseline_psi_version(baseline),
        "psi_comparison_policy": "same_version_only",
        "score_basis": "unverified_pre_scored" if scored_dataset_id else "base_model_uncalibrated",
        "calibration_applied": None if scored_dataset_id else False,
        "overall_level": overall_level,
        "recommendation": recommendation,
        "checks": checks,
        "top_drifted_features": drifted_features,
    }


def _monitor_run_thresholds(source) -> dict:
    thresholds = {key: dict(value) for key, value in MONITOR_RUN_THRESHOLDS.items()}
    if not isinstance(source, dict):
        return thresholds
    for key, override in source.items():
        if not isinstance(override, dict) or key not in thresholds:
            continue
        merged = dict(thresholds[key])
        for field in ("label", "metric", "direction", "warn", "fail"):
            if field in override:
                merged[field] = override[field]
        thresholds[key] = merged
    return thresholds


def _monitor_run_level(value, spec: dict) -> tuple[str, str, str]:
    """Returns (level, status, message) -- level is the green/amber/red verdict,
    status is the underlying pass/warn/fail/missing/needs_policy reason code."""
    status, message = _monitoring_check_status(
        value, direction=str(spec.get("direction") or "max"), warn=_optional_float(spec.get("warn")), fail=_optional_float(spec.get("fail"))
    )
    return _MONITOR_STATUS_TO_LEVEL.get(status, "amber"), status, message


def _monitor_run_score_psi_check(scores: np.ndarray, baseline: dict, spec: dict) -> dict:
    version = _baseline_psi_version(baseline)
    with_missing = version == PSI_VERSION
    edges = np.asarray(baseline.get("score_edges") or [], dtype=float)
    train = (baseline.get("score_distribution") or {}).get("train") or {}
    train_dist = train.get("bin_proportions")
    finite_scores = scores[np.isfinite(scores)]
    extra = {"psi_version": version, **_missing_rates(train, scores)}
    if edges.size < 2 or not train_dist or scores.size == 0 or (not with_missing and finite_scores.size == 0):
        level, status, message = _monitor_run_level(None, spec)
        return {
            "id": "score_psi", "label": spec.get("label"), "metric": "score_psi",
            "value": None, "level": level, "status": status, "message": message,
            **extra,
        }
    actual_dist = psi_distribution(scores, edges) if with_missing else bin_distribution(finite_scores, edges)
    expected = _versioned_distribution(train, edges.size - 1) if with_missing else np.asarray(train_dist, dtype=float)
    psi = compute_psi(expected, actual_dist, missing_bin=with_missing)
    level, status, message = _monitor_run_level(psi, spec)
    return {
        "id": "score_psi", "label": spec.get("label"), "metric": "score_psi",
        "value": float(psi), "level": level, "status": status, "message": message,
        "sample_count": int(finite_scores.size),
        **extra,
    }


def _baseline_psi_version(baseline: dict) -> str:
    version = baseline.get("psi_version") or LEGACY_PSI_VERSION
    if version not in {PSI_VERSION, LEGACY_PSI_VERSION}:
        raise ModelingError(f"unsupported baseline PSI version: {version}")
    return version


def _versioned_distribution(stored: dict, bin_count: int) -> np.ndarray:
    values = np.asarray(stored.get("bin_proportions") or [], dtype=float)
    rate = stored.get("missing_rate")
    if (values.shape != (bin_count + 1,) or not np.isfinite(values).all()
            or np.any(values < 0) or not np.isclose(values.sum(), 1.0)
            or not isinstance(rate, (int, float)) or not np.isclose(rate, values[-1])):
        raise ModelingError("v2 baseline requires complete distribution including the missing bin")
    return values


def _missing_rates(stored: dict, values: np.ndarray) -> dict:
    expected = stored.get("missing_rate")
    expected = float(expected) if isinstance(expected, (int, float)) and 0 <= expected <= 1 else None
    actual = float(np.mean(~np.isfinite(values))) if values.size else None
    return {"missing_rate_expected": expected, "missing_rate_actual": actual,
            "missing_rate_delta": actual - expected if actual is not None and expected is not None else None}


def _monitor_run_missing_rate_check(frame, scores, features, baseline, spec):
    rows = [{"top_feature": "model_score", **_missing_rates(
        (baseline.get("score_distribution") or {}).get("train") or {}, np.asarray(scores, dtype=float))}]
    for feature in features:
        stored = (baseline.get("feature_distributions") or {}).get(feature)
        if isinstance(stored, dict) and feature in frame:
            values = pd.to_numeric(frame[feature], errors="coerce").to_numpy(dtype=float)
            rows.append({"top_feature": str(feature), **_missing_rates(stored, values)})
    rows = [row for row in rows if row["missing_rate_delta"] is not None]
    worst = max(rows, key=lambda row: abs(row["missing_rate_delta"])) if rows else {}
    value = abs(worst["missing_rate_delta"]) if worst else None
    level, status, message = _monitor_run_level(value, spec)
    return {"id": "missing_rate_delta_max", "metric": "missing_rate_delta_max", "label": spec.get("label"),
            "value": value, "level": level, "status": status, "message": message, **worst}


def _feature_csi_expected(feature_baseline: dict, bin_count: int) -> np.ndarray:
    """FIN-3 #2: the CSI expected (train-time) distribution for one feature.

    Prefer the actual per-bin train proportions stored at training time
    (``bin_proportions``); equal-frequency edges are only uniform when values are
    distinct, so a feature with many repeated values collapses np.unique edges and
    its surviving bins are NOT equal-sized -- uniform(1/bin) would then be wrong.
    Falls back to uniform for older baselines that predate the stored key or whose
    stored length no longer matches the (possibly re-derived) edge count, so old
    experiments read back byte-for-byte unchanged.
    """
    uniform = np.full(bin_count, 1.0 / bin_count, dtype=float)
    stored = feature_baseline.get("bin_proportions")
    if not isinstance(stored, (list, tuple)) or len(stored) != bin_count:
        return uniform
    expected = np.asarray(stored, dtype=float)
    total = float(expected.sum())
    if not np.isfinite(total) or total <= 0:
        return uniform
    return expected / total


def _monitor_run_feature_csi_checks(
    frame: pd.DataFrame, feature_list: tuple[str, ...], baseline: dict, spec: dict
) -> tuple[list[dict], list[dict]]:
    version = _baseline_psi_version(baseline)
    with_missing = version == PSI_VERSION
    feature_baselines = baseline.get("feature_distributions") or {}
    rows: list[dict] = []
    for feature in feature_list:
        feature_baseline = feature_baselines.get(feature)
        if not isinstance(feature_baseline, dict) or feature not in frame.columns:
            continue
        edges = np.asarray(feature_baseline.get("quantile_edges") or [], dtype=float)
        if edges.size < 2:
            continue
        values = pd.to_numeric(frame[feature], errors="coerce").to_numpy(dtype=float)
        finite_values = values[np.isfinite(values)]
        if values.size == 0 or (not with_missing and finite_values.size == 0):
            continue
        actual_dist = psi_distribution(values, edges) if with_missing else bin_distribution(finite_values, edges)
        bin_count = edges.size - 1
        expected_dist = (_versioned_distribution(feature_baseline, bin_count) if with_missing
                         else _feature_csi_expected(feature_baseline, bin_count))
        csi = compute_psi(expected_dist, actual_dist, missing_bin=with_missing)
        rows.append({"feature": str(feature), "csi": float(csi), "sample_count": int(finite_values.size),
                     "psi_version": version, **_missing_rates(feature_baseline, values)})
    rows.sort(key=lambda item: (-item["csi"], item["feature"]))
    worst_value = rows[0]["csi"] if rows else None
    level, status, message = _monitor_run_level(worst_value, spec)
    summary_check = {
        "id": "feature_csi_max", "label": spec.get("label"), "metric": "feature_csi_max",
        "value": worst_value, "level": level, "status": status, "message": message,
        "top_feature": rows[0]["feature"] if rows else None,
        "psi_version": version,
    }
    return [summary_check], rows[:10]


def _monitor_run_label_checks(
    frame: pd.DataFrame,
    scores: np.ndarray,
    target_col: str | None,
    dev_metrics,
    thresholds: dict,
) -> list[dict]:
    """When the sample has no target_col or no valid binary labels, both
    ks_drop/auc_drop checks are explicit n/a rows (level "n/a", not fabricated as
    missing/amber) -- an unlabeled monitoring run is a completely normal scenario
    (labels mature months after scoring), not a data quality problem."""
    labels = None
    if target_col and target_col in frame.columns:
        raw_labels = pd.to_numeric(frame[target_col], errors="coerce").to_numpy(dtype=float)
        finite_mask = np.isfinite(scores) & np.isfinite(raw_labels) & np.isin(raw_labels, [0.0, 1.0])
        if int(finite_mask.sum()) > 0:
            labels = raw_labels[finite_mask].astype(int)
            live_scores = scores[finite_mask]

    if labels is None or np.unique(labels).size < 2:
        return [
            {
                "id": check_id, "label": thresholds[check_id].get("label"), "metric": check_id,
                "value": None, "level": "n/a", "status": "n/a",
                "message": "本次样本无有效标签(或标签单一类别),无法计算 KS/AUC 与开发期对比;这是正常的评分期监控场景,不代表数据质量问题。",
            }
            for check_id in ("ks_drop", "auc_drop")
        ]

    live_ks = feature_ks(live_scores, labels)
    live_auc = feature_auc(live_scores, labels, direction_agnostic=True)
    dev_ks = getattr(dev_metrics, "train_ks", None) if dev_metrics is not None else None
    dev_auc = getattr(dev_metrics, "train_auc", None) if dev_metrics is not None else None

    checks: list[dict] = []
    for check_id, live_value, dev_value in (("ks_drop", live_ks, dev_ks), ("auc_drop", live_auc, dev_auc)):
        spec = thresholds[check_id]
        drop = (float(dev_value) - float(live_value)) if isinstance(dev_value, (int, float)) else None
        level, status, message = _monitor_run_level(drop, spec)
        checks.append({
            "id": check_id, "label": spec.get("label"), "metric": check_id,
            "value": drop, "level": level, "status": status, "message": message,
            "live_value": float(live_value), "dev_value": (float(dev_value) if isinstance(dev_value, (int, float)) else None),
            "sample_count": int(labels.size),
        })
    return checks


def _monitor_run_overall_level(levels) -> str:
    values = {str(level) for level in levels}
    if "red" in values:
        return "red"
    if "amber" in values:
        return "amber"
    return "green"


def _monitor_run_recommendation(level: str) -> str:
    if level == "green":
        return "分布稳定,可继续按监控计划执行。"
    if level == "red":
        return "存在显著漂移或性能下降,建议触发模型风险复核或重训评估。"
    return "存在轻中度漂移或指标缺口,建议加强观察频率并复核相关特征。"
