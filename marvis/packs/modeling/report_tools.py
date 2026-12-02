from __future__ import annotations

import hashlib
import json
import numpy as np
import pandas as pd
import re
import uuid
from marvis.artifacts import ArtifactUnitOfWork, TransactionalArtifactStore
from marvis.data.inferred_labels import (
    INFERENCE_EVALUATION_NOTE, INFERENCE_PROVENANCE_COLUMNS,
    inferred_label_mask, observed_label_rows,
)
from marvis.feature.binning import equal_frequency_edges
from marvis.feature.metrics import DEFAULT_IV_BINS, feature_metrics, feature_psi, missing_rate_comparison
from marvis.feature.weights import SAMPLING_WOE_VERSION, WOE_WEIGHTING_VERSION, woe_weighting_metadata
from marvis.llm_client import LLMClientError, OpenAICompatibleLLMClient
from marvis.llm_prompts import REPORT_NARRATIVE_SYS as _REPORT_NARRATIVE_SYS_SPEC
from marvis.llm_settings import LLMSettingsError, resolve_llm_model
from marvis.output.model_report import ModelReportPayload, render_model_report
from marvis.packs.modeling.contracts import ModelArtifact, TrainConfig
from marvis.packs.modeling.errors import ModelingError, ReportScoreMissingError
from marvis.packs.modeling.report_compute import BusinessColumns, build_feature_dictionary, compute_amount_bin_table, compute_sample_analysis, compute_vintage_report, resolve_report_sections, stress_low_pricing
from marvis.validation.config import ValidationConfig
from marvis.validation.stress_test import run_stress_test
from pathlib import Path

from marvis.packs.modeling._common import MODEL_REPORT_SCORE_COL, SCORECARD_POINTS_COL, _NUMBER_TOKEN_RE, _allowed_number_tokens, _business_columns, _jsonable, _number_token_allowed, _optional_str, _ratio, _section_available, _unique_columns
from marvis.packs.modeling._runtime import (
    _Runtime,
    _artifact_model_base_dir,
    _cached_dataset_runtime,
    _runtime,
    _task_artifact,
    _task_dataset,
    _task_experiment,
)
from marvis.packs.modeling.scoring import _ModelArtifactScorer, _artifact_calibration_rows
from marvis.packs.modeling.reason_delivery import (
    attach_reason_columns, reason_provenance, reason_summary,
    reason_top_n, reject_score_attachment, require_reason_evidence, stage_reason_outputs,
    unavailable_reason_summary,
    register_reason_outputs,
)


def tool_generate_model_report(inputs: dict, ctx) -> dict:
    runtime = _runtime(ctx)
    experiment = _task_experiment(runtime, ctx, inputs["experiment_id"])
    report_path = Path(runtime.settings.tasks_dir) / ctx.task_id / "outputs" / "model_report.xlsx"
    return _generate_model_report_for(runtime, ctx, experiment, inputs, report_path)


def tool_generate_model_reports(inputs: dict, ctx) -> dict:
    """MODELING §5 multi-version fan-out: render one report per requested experiment
    using version-specific output paths. Each report reuses the single-report pipeline.
    When model selection supplied a Champion, keep it first so the compatible
    primary ``report_path`` and detail fields follow the governed selection while
    ``reports`` still contains every trained version."""
    runtime = _runtime(ctx)
    experiment_ids = [str(item) for item in inputs.get("experiment_ids") or []]
    if not experiment_ids:
        raise ModelingError("experiment_ids must not be empty")
    selected_experiment_id = str(inputs.get("selected_experiment_id") or "").strip()
    if selected_experiment_id:
        if selected_experiment_id not in experiment_ids:
            raise ModelingError(
                "selected_experiment_id must be one of experiment_ids"
            )
        experiment_ids = [
            selected_experiment_id,
            *[
                experiment_id
                for experiment_id in experiment_ids
                if experiment_id != selected_experiment_id
            ],
        ]
    outputs_dir = Path(runtime.settings.tasks_dir) / ctx.task_id / "outputs"
    reports: list[dict] = []
    primary_output: dict | None = None
    for experiment_id in experiment_ids:
        experiment = _task_experiment(runtime, ctx, experiment_id)
        recipe = str(experiment.recipe_id)
        report_path = outputs_dir / _report_filename(recipe, experiment_id)
        generated = _generate_model_report_for(runtime, ctx, experiment, inputs, report_path)
        if primary_output is None:
            primary_output = generated
        reports.append({
            "experiment_id": experiment_id,
            "recipe": recipe,
            "report_path": generated["report_path"],
            **({"reason_codes": generated["reason_codes"], "reason_outputs": generated["reason_outputs"]}
               if "reason_codes" in generated else {}),
        })
    primary_output = primary_output or {}
    return {
        "reports": reports,
        "report_path": reports[0]["report_path"] if reports else "",
        # Backward-compatible primary-report detail for existing renderers and
        # business-material consumers. ``reports`` remains the authoritative
        # multi-version delivery list.
        "section_status": primary_output.get("section_status") or [],
        "scorecard_table": primary_output.get("scorecard_table") or [],
        "score_bands": primary_output.get("score_bands") or [],
        **({"reason_codes": primary_output["reason_codes"], "reason_outputs": primary_output["reason_outputs"]}
           if "reason_codes" in primary_output else {}),
        **({"development_refit_scope": primary_output["development_refit_scope"],
            "dataset_split": primary_output["dataset_split"]}
           if primary_output.get("development_refit_scope") else {}),
    }


_REPORT_FILENAME_UNSAFE_RE = re.compile(r"[^0-9A-Za-z_-]+")


def _report_filename(recipe: str, experiment_id: str) -> str:
    safe_recipe = _REPORT_FILENAME_UNSAFE_RE.sub("_", recipe).strip("_") or "model"
    # Experiment ids all share the ``experiment_`` prefix.  Truncating from the
    # left therefore made every report for the same recipe resolve to the same
    # path and the last version silently overwrote the earlier ones.  A stable
    # digest keeps paths compact while preserving version identity.
    digest = hashlib.sha256(str(experiment_id).encode("utf-8")).hexdigest()[:12]
    return f"model_report_{safe_recipe}_{digest}.xlsx"


def _generate_model_report_for(runtime: _Runtime, ctx, experiment, inputs: dict, report_path: Path) -> dict:
    reason_uow = ArtifactUnitOfWork() if reason_top_n(inputs) is not None else None
    try:
        return _generate_model_report_for_impl(runtime, ctx, experiment, inputs, report_path, reason_uow)
    except Exception:
        if reason_uow is not None:
            reason_uow.rollback()
        raise


def _generate_model_report_for_impl(runtime, ctx, experiment, inputs, report_path, reason_uow):
    """Render a report using artifacts owned by the active task only."""
    dataset = _task_dataset(runtime, ctx, inputs["dataset_id"])
    top_n = reason_top_n(inputs)
    if top_n is None and (inputs.get("export_formats") or inputs.get("require_reason_codes")):
        raise ModelingError("reason_top_n is required for reason exports")
    dictionary_id = str(inputs.get("feature_dictionary_id") or "").strip()
    if dictionary_id:
        _task_dataset(runtime, ctx, dictionary_id)
    artifact = (
        _task_artifact(runtime, ctx, experiment.artifact_id)
        if experiment.artifact_id
        else None
    )
    from marvis.packs.modeling.development_refit_reporting import load_report_scope

    refit_scope = load_report_scope(runtime, experiment, artifact, dataset.id)
    # The full report is binary-credit-specific (bad-rate / Vintage / OOT bins / stress).
    # For a non-binary target (regression / multiclass) write a compact metrics report so
    # the flow finishes with a downloadable artifact instead of crashing on binary-only math.
    if getattr(experiment.config, "target_type", "binary") != "binary":
        from marvis.output.model_report_minimal import render_minimal_model_report

        statuses = [
            {"section": "汇总", "status": "ok"},
            {"section": "模型指标", "status": "ok"},
        ]
        if top_n is not None and inputs.get("require_reason_codes"):
            raise ModelingError("reason_codes_unavailable: non_binary_model")
        unavailable = unavailable_reason_summary(dataset, top_n, "non_binary_model") if top_n is not None else None
        if unavailable:
            statuses.append({"section": "原因码", "status": "unavailable", "reason": "non_binary_model"})
        uow = reason_uow or ArtifactUnitOfWork()
        staged_report = uow.stage_file(report_path.parent, report_path.name)
        try:
            render_minimal_model_report(
                experiment,
                staged_report.path,
                artifact=artifact,
                reason_codes=unavailable,
            )
            _finalize_model_report_write(
                runtime,
                uow,
                experiment=experiment,
                report_path=staged_report.final_path,
                section_status=statuses,
            )
        except Exception:
            uow.rollback()
            raise
        return {
            "report_path": str(report_path),
            "section_status": statuses,
            "scorecard_table": [],
            "score_bands": [],
            **({"reason_codes": unavailable, "reason_outputs": []} if unavailable else {}),
        }
    dataset_path = runtime.registry.resolve_path(dataset.id)
    source_positions = None
    if top_n is not None:
        authenticated = runtime.registry.read_authenticated_parquet_snapshot(dataset.id)
        source_positions = np.arange(len(authenticated), dtype=int)
        runtime = _cached_dataset_runtime(runtime, dataset_path, frame=authenticated)
    inference_meta = {}
    if set(INFERENCE_PROVENANCE_COLUMNS) & set(runtime.backend.column_names(dataset_path)):
        report_source = runtime.backend.read_frame(dataset_path)
        inferred_rows = int(inferred_label_mask(report_source).sum())
        if inferred_rows:
            if source_positions is not None:
                source_positions = source_positions[~inferred_label_mask(report_source).to_numpy()]
            runtime = _cached_dataset_runtime(
                runtime, dataset_path, frame=observed_label_rows(report_source),
            )
            inference_meta = {"评估口径": INFERENCE_EVALUATION_NOTE,
                              "训练推断样本数": inferred_rows}
    business = _business_columns(inputs.get("business_columns") or {})
    statuses = resolve_report_sections(
        business,
        _optional_str(inputs.get("feature_dictionary_id")),
    )
    sample = None
    if _section_available(statuses, "sample_analysis") and business.loan_month_col:
        sample = compute_sample_analysis(
            runtime.backend,
            dataset_path,
            loan_month_col=business.loan_month_col,
            target_col=experiment.config.target_col,
            business=business,
            mob_cols=business.mob_observe_cols,
        )
    vintage = None
    if _section_available(statuses, "vintage") and business.loan_month_col:
        vintage = compute_vintage_report(
            runtime.backend,
            dataset_path,
            loan_month_col=business.loan_month_col,
            mob_observe_cols=business.mob_observe_cols,
            amount_col=business.loan_amount_col,
        )

    reasons = []
    staged_scores = []
    report_dataset_path, score_col, report_frame = _report_scored_dataset(
        runtime,
        dataset_path,
        artifact,
        experiment.config,
        business=business,
        task_id=ctx.task_id,
        experiment_id=experiment.id,
        dataset_id=dataset.id,
        force_artifact_score=refit_scope is not None,
        reason_inputs=inputs if top_n is not None else None,
        reason_sink=reasons,
        reason_source_positions=source_positions,
        reason_uow=reason_uow,
        staged_score_sink=staged_scores,
    )
    reason_payload = reasons[0] if reasons else None
    report_runtime = _cached_dataset_runtime(runtime, report_dataset_path, frame=report_frame)
    low_pricing = None
    if _section_available(statuses, "low_pricing") and business.interest_rate_col:
        low_pricing = stress_low_pricing(
            report_runtime.backend,
            report_dataset_path,
            score_col=score_col,
            target_col=experiment.config.target_col,
            interest_rate_col=business.interest_rate_col,
            low_pricing_threshold=None,
        )
    oot_bin = _report_bin_table(
        report_runtime,
        report_dataset_path,
        score_col=score_col,
        target_col=experiment.config.target_col,
        config=experiment.config,
        business=business,
    )
    feature_dictionary_id = _optional_str(inputs.get("feature_dictionary_id"))
    feature_dictionary = (
        build_feature_dictionary(runtime.backend, feature_dictionary_id, runtime.registry)
        if feature_dictionary_id
        else {}
    )
    feature_importance = _feature_importance_rows(artifact, feature_dictionary=feature_dictionary)
    scorecard_table = _scorecard_table_rows(artifact)
    score_band_col = (
        SCORECARD_POINTS_COL
        if artifact is not None and artifact.algorithm == "scorecard"
        else score_col
    )
    score_bands = _score_band_rows(
        report_runtime,
        report_dataset_path,
        score_col=score_band_col,
        target_col=experiment.config.target_col,
        config=experiment.config,
    )
    stress_product_removal = _stress_product_removal(
        report_runtime,
        report_dataset_path,
        artifact,
        experiment.config,
        feature_dictionary,
    )
    split_profile = _dataset_split_profile(
        report_runtime,
        report_dataset_path,
        experiment.config,
        window_col=business.loan_month_col,
    )
    calibration = _artifact_calibration_rows(artifact)
    project_meta = dict(inputs.get("project_meta") or {})
    project_meta.update(_scorecard_weighting_report_meta(artifact))
    project_meta.update(inference_meta)
    dataset_split = _dataset_split_rows(experiment.metrics, split_profile=split_profile)
    if refit_scope is not None:
        from marvis.packs.modeling.development_refit_reporting import dataset_split_rows, diagnostic_rows
        from marvis.packs.modeling.report_compute import ReportSectionStatus

        project_meta.update(refit_scope["metadata"])
        dataset_split = dataset_split_rows(refit_scope, experiment.metrics)
        score_bands = diagnostic_rows(score_bands, refit_scope)
        oot_bin = diagnostic_rows(oot_bin, refit_scope)
        statuses.append(ReportSectionStatus(section="development_refit_scope", available=True,
            reason="交付模型用 train+test 重新拟合；选择依据仍是所选实验的留出集，原 test 已参与最终拟合。"))
    structured_summary = _report_structured_summary(
        project_meta=project_meta,
        dataset_split=dataset_split,
        stability=_stability_rows(experiment.metrics),
        sample_analysis=sample,
        vintage=vintage,
        feature_importance=feature_importance,
        scorecard_table=scorecard_table,
        score_bands=score_bands,
        calibration=calibration,
        univariate=_univariate_rows(report_runtime, report_dataset_path, artifact, experiment.config),
        oot_bin_table=oot_bin,
        stress_product_removal=stress_product_removal,
        stress_low_pricing=low_pricing,
        section_status=statuses,
    )
    display_labels: dict = {}
    if refit_scope is not None:
        from marvis.packs.modeling.development_refit_reporting import model_narrative, report_display_labels

        # The ordinary report DTO labels train/test partitions. It does not
        # authenticate this producer's changed final-fit scope; retain exact
        # native narrative until a dedicated generative contract exists.
        narratives = _fallback_report_narratives()
        narratives["model"] = model_narrative(refit_scope)
        # The workbook shows the refit split/purpose codes in business Chinese;
        # the structured output keeps the codes.
        display_labels = report_display_labels()
    else:
        narratives = _guard_no_invented_numbers(
            _draft_report_narratives(
                structured_summary,
                llm_factory=_report_llm_factory(runtime.settings.workspace, _optional_str(inputs.get("model_id"))),
            ),
            structured_summary,
        )
    scored_dataset_path = (
        staged_scores[0].final_path if staged_scores
        else report_dataset_path if report_dataset_path != dataset_path else None
    )
    uow = reason_uow or ArtifactUnitOfWork()
    staged_report = uow.stage_file(report_path.parent, report_path.name)
    reason_outputs = []
    try:
        if reason_payload is not None:
            reason_outputs = stage_reason_outputs(
                uow, report_path.parent, report_path.stem + "_" + uuid.uuid4().hex,
                payload=reason_payload, parquet_path=report_dataset_path,
                formats=inputs.get("export_formats", ["csv"]),
            )
        render_model_report(
            ModelReportPayload(
                project_meta=structured_summary["project_meta"],
                dataset_split=structured_summary["dataset_split"],
                stability=structured_summary["stability"],
                sample_analysis=sample,
                vintage=vintage,
                feature_importance=structured_summary["feature_importance"],
                scorecard_table=structured_summary["scorecard_table"],
                score_bands=structured_summary["score_bands"],
                calibration=structured_summary["calibration"],
                univariate=structured_summary["univariate"],
                oot_bin_table=oot_bin,
                stress_product_removal=stress_product_removal,
                stress_low_pricing=low_pricing,
                narratives=narratives,
                section_status=statuses,
                display_labels=display_labels,
                reason_codes=reason_payload,
            ),
            staged_report.path,
        )
        _finalize_model_report_write(
            runtime,
            uow,
            experiment=experiment,
            report_path=staged_report.final_path,
            section_status=statuses,
            scored_dataset_path=scored_dataset_path,
            reason_outputs=reason_outputs,
        )
    except Exception:
        uow.rollback()
        # The scored dataset (when freshly written by _report_scored_dataset above)
        # already promoted/committed under its OWN transactional store before this
        # try block started -- deleting it here is a deliberate policy choice (a
        # scored parquet with no matching report is not useful on its own), not a
        # transaction-boundary bug, so it stays a best-effort unlink rather than
        # joining the report's UoW.
        if reason_uow is None and scored_dataset_path is not None and scored_dataset_path.name == "model_report_scored.parquet":
            scored_dataset_path.unlink(missing_ok=True)
        raise
    return {
        "report_path": str(report_path),
        "section_status": [_jsonable(status) for status in statuses],
        "scorecard_table": structured_summary["scorecard_table"],
        "score_bands": structured_summary["score_bands"],
        "calibration": structured_summary["calibration"],
        **({"reason_codes": reason_summary(reason_payload), "reason_outputs": reason_outputs}
           if reason_payload is not None else {}),
        **({"development_refit_scope": refit_scope["metadata"],
            "dataset_split": dataset_split} if refit_scope is not None else {}),
    }


def _model_report_audit_kwargs(
    *,
    experiment,
    report_path: Path,
    section_status: list[dict],
    scored_dataset_path: Path | None = None,
    reason_outputs: list | None = None,
) -> dict:
    artifact_id = experiment.artifact_id or ""
    return {
        "kind": "modeling.report.generated",
        "target_ref": experiment.id,
        "outcome": "succeeded",
        "detail": {
            "artifact_id": artifact_id,
            "report_path": str(report_path),
            "scored_dataset_path": str(scored_dataset_path) if scored_dataset_path else "",
            "section_status": [_jsonable(status) for status in section_status],
            **({"reason_outputs": reason_outputs} if reason_outputs else {}),
        },
    }


def _finalize_model_report_write(
    runtime: _Runtime,
    uow: ArtifactUnitOfWork,
    *,
    experiment,
    report_path: Path,
    section_status: list[dict],
    scored_dataset_path: Path | None = None,
    reason_outputs: list | None = None,
) -> None:
    """LT-5: promote the staged report file and write its audit row as one unit --
    a process kill between "report bytes written" and "audit row committed" must
    not leave a torn/partial report at the real path with no record of it. Prefers
    a connection-scoped audit write sharing the promote/commit boundary when the
    repo exposes one; falls back to the older single-call ``write_audit`` (still a
    strict improvement over the previous non-staged direct write)."""
    audit_kwargs = _model_report_audit_kwargs(
        experiment=experiment,
        report_path=report_path,
        section_status=section_status,
        scored_dataset_path=scored_dataset_path,
        reason_outputs=reason_outputs,
    )
    write_audit_on_connection = getattr(runtime.repo, "write_audit_on_connection", None)
    transaction = getattr(runtime.repo, "transaction", None)
    if callable(write_audit_on_connection) and callable(transaction):
        def publish(conn):
            if reason_outputs:
                register_reason_outputs(
                    conn, runtime.settings.db_path, task_id=experiment.task_id,
                    outputs=reason_outputs, origin_tool="modeling.generate_model_report",
                    provenance={"experiment_id": experiment.id},
                )
            return write_audit_on_connection(conn, **audit_kwargs)
        uow.finalize_with_connection(
            transaction,
            publish,
        )
    else:
        if reason_outputs:
            raise ModelingError("reason_outputs_require_atomic_registry")
        uow.finalize(lambda: runtime.repo.write_audit(**audit_kwargs))


def _dataset_split_rows(metrics, *, split_profile: dict[str, dict] | None = None) -> list[dict]:
    if metrics is None:
        return []
    split_profile = split_profile or {}
    if metrics.train_rmse is not None:
        return [
            {
                "split": "train",
                **split_profile.get("train", {}),
                "rmse": metrics.train_rmse,
                "mae": metrics.train_mae,
                "r2": metrics.train_r2,
            },
            {
                "split": "test",
                **split_profile.get("test", {}),
                "rmse": metrics.test_rmse,
                "mae": metrics.test_mae,
                "r2": metrics.test_r2,
            },
            {
                "split": "oot",
                **split_profile.get("oot", {}),
                "rmse": metrics.oot_rmse,
                "mae": metrics.oot_mae,
                "r2": metrics.oot_r2,
            },
        ]
    return [
        {"split": "train", **split_profile.get("train", {}), "ks": metrics.train_ks, "auc": metrics.train_auc},
        {"split": "test", **split_profile.get("test", {}), "ks": metrics.test_ks, "auc": metrics.test_auc},
        {"split": "oot", **split_profile.get("oot", {}), "ks": metrics.oot_ks, "auc": metrics.oot_auc},
    ]


def _dataset_split_profile(
    runtime: _Runtime,
    dataset_path: Path,
    config: TrainConfig,
    *,
    window_col: str | None = None,
) -> dict[str, dict]:
    frame = runtime.backend.read_frame(dataset_path, columns=_unique_columns([config.split_col, config.target_col, window_col]))
    target = pd.to_numeric(frame[config.target_col], errors="coerce")
    binary_target = target.dropna().isin([0, 1]).all()
    profile = {}
    for split in ("train", "test", "oot"):
        split_value = config.split_values.get(split, split)
        split_mask = frame[config.split_col] == split_value
        group_target = target[split_mask]
        row = {"sample_count": int(len(group_target))}
        if binary_target:
            row["bad_rate"] = _ratio(float((group_target == 1).sum()), float(len(group_target)))
        if window_col and window_col in frame.columns:
            window_values = sorted(str(value) for value in frame.loc[split_mask, window_col].dropna().unique())
            if window_values:
                row["window_start"] = window_values[0]
                row["window_end"] = window_values[-1]
        profile[split] = row
    return profile


def _stability_rows(metrics) -> list[dict]:
    if metrics is None:
        return []
    if metrics.train_rmse is not None:
        return [
            {"metric": "rmse_test_minus_train", "value": metrics.overfit_train_test_gap},
            {"metric": "rmse_oot_minus_train", "value": metrics.overfit_train_oot_gap},
            {"metric": "overfit_flag", "value": metrics.overfit_flag},
        ]
    return [
        {"metric": "psi_test_vs_train", "value": metrics.psi_test_vs_train},
        {"metric": "psi_oot_vs_train", "value": metrics.psi_oot_vs_train},
        {"metric": "overfit_flag", "value": metrics.overfit_flag},
    ]


def _feature_importance_rows(artifact: ModelArtifact | None, *, feature_dictionary: dict | None = None) -> list[dict]:
    if artifact is None:
        return []
    dictionary = feature_dictionary or {}
    metadata_keys = ("含义", "产品名称", "厂商名称")
    importance_pairs = artifact.feature_importance or tuple((feature, 0.0) for feature in artifact.feature_list)
    total_importance = sum(float(importance) for _, importance in importance_pairs)
    cumulative_importance = 0.0
    rows = []
    for feature, importance in importance_pairs:
        importance_value = float(importance)
        cumulative_importance += importance_value
        row = {
            "feature": feature,
            "importance": importance_value,
            "importance_pct": _ratio(importance_value, total_importance),
            "cumulative_importance_pct": _ratio(cumulative_importance, total_importance),
        }
        if dictionary:
            metadata = dictionary.get(str(feature))
            row.update({
                key: metadata.get(key) if isinstance(metadata, dict) and metadata.get(key) not in ("",) else None
                for key in metadata_keys
            })
        rows.append(row)
    return rows


def _scorecard_weighting_report_meta(artifact: ModelArtifact | None) -> dict:
    # Trust the trained artifact's versioned convention, never merely the task's
    # requested weight column: older scorecards weighted LR but not their WOE.
    if artifact is None or artifact.algorithm != "scorecard":
        return {}
    weighting = artifact.params.get("woe_weighting")
    if not isinstance(weighting, dict):
        return {}
    if weighting.get("version") == WOE_WEIGHTING_VERSION:
        mode, count_label = "frequency", "样本权重之和"
    elif weighting.get("version") == SAMPLING_WOE_VERSION:
        mode, count_label = "sampling", "归一化抽样权重之和"
    else:
        return {}
    expected = woe_weighting_metadata(mode=mode)
    if weighting.get("count_unit", expected["count_unit"]) != expected["count_unit"]:
        return {}
    return {
        "评分卡分箱口径": expected["note"],
        "评分卡口径版本": weighting["version"],
        "样本权重列": weighting.get("sample_weight_col", ""),
        "评分卡箱计数单位": count_label,
    }


def _scorecard_table_rows(artifact: ModelArtifact | None) -> list[dict]:
    if artifact is None or artifact.algorithm != "scorecard":
        return []
    if not artifact.scorecard_table:
        return [{
            "feature": "__missing__",
            "bin_label": "旧 artifact 未包含评分卡表,需重训或回填后查看 points 明细",
            "points": None,
        }]
    return [dict(row) for row in artifact.scorecard_table]


def _score_band_direction(score_col: str) -> str:
    """DOM-5: cumulation direction for the score-band sheet. Scorecard points are
    higher-is-better (higher points = lower risk); the native model score is a PD
    (higher = higher risk). No `score_direction` parameter exists platform-wide yet
    (DOM-2, separate item) so direction is inferred from which column is being
    banded -- the only two score columns this function is ever called with."""
    return "higher_is_better" if score_col == SCORECARD_POINTS_COL else "higher_is_riskier"


def _score_band_rows(
    runtime: _Runtime,
    dataset_path: Path,
    *,
    score_col: str,
    target_col: str,
    config: TrainConfig,
    bin_count: int = 10,
) -> list[dict]:
    """DOM-5: score bands on a single set of bin edges shared by every split.

    Edges are computed once on the ``train`` split (equal-frequency) so that bin N
    means the same score range in train/test/oot -- required to read cutoff impact
    (e.g. "if cutoff = edge of bin 6, OOT approval/bad rate is X") off the table and
    to compare distribution migration across splits. test/oot reuse train's edges
    verbatim; when train is missing or has no finite scores, edges fall back to the
    first available split (so the sheet degrades instead of going empty) and the
    fallback source is recorded in every row via ``bin_edges_source``.

    Cumulation direction (cum_count_pct / cum_bad_rate / cum_bad_capture) follows
    ``_score_band_direction``: for a higher-is-riskier PD score, cumulation runs from
    the highest bin down; for higher-is-better scorecard points, it runs from the
    lowest bin up. Both walks therefore start at the riskiest band, so
    ``cum_count_pct`` is the rejected share within scored rows. Operational
    ``cum_reject_rate``/``cum_pass_rate`` use the full split population as their
    denominator; unscored rows are reported separately through coverage fields.
    """
    from marvis.validation.binning import assign_bins, equal_frequency_bin_edges

    columns = _unique_columns([score_col, target_col, config.split_col])
    frame = runtime.backend.read_frame(dataset_path, columns=columns)
    direction = _score_band_direction(score_col)

    train_value = config.split_values.get("train")
    edges: np.ndarray | None = None
    edges_source = "train"
    if train_value is not None:
        train_scores = pd.to_numeric(
            frame.loc[frame[config.split_col] == train_value, score_col], errors="coerce"
        ).to_numpy(dtype=float)
        finite_train = train_scores[np.isfinite(train_scores)]
        if finite_train.size > 0:
            edges = equal_frequency_bin_edges(finite_train, int(bin_count))
    if edges is None:
        # No usable train split (missing/empty/all-NaN score) -- fall back to the first
        # split with finite scores so the sheet still renders, and say so per row.
        for split_name, split_value in config.split_values.items():
            candidate = pd.to_numeric(
                frame.loc[frame[config.split_col] == split_value, score_col], errors="coerce"
            ).to_numpy(dtype=float)
            finite_candidate = candidate[np.isfinite(candidate)]
            if finite_candidate.size > 0:
                edges = equal_frequency_bin_edges(finite_candidate, int(bin_count))
                edges_source = split_name
                break
    if edges is None:
        return []

    overall_bad_rate_by_split: dict[str, float | None] = {}
    rows: list[dict] = []
    for split_name, split_value in config.split_values.items():
        split_frame = frame[frame[config.split_col] == split_value]
        if split_frame.empty:
            continue
        scores = pd.to_numeric(split_frame[score_col], errors="coerce").to_numpy(dtype=float)
        assigned = assign_bins(scores, edges)
        labels = pd.to_numeric(split_frame[target_col], errors="coerce").to_numpy(dtype=float)
        labeled_mask = np.isfinite(labels)
        split_sample_count = int(len(split_frame))
        total_count = int(np.sum(assigned > 0))
        unscored_count = split_sample_count - total_count
        score_coverage = (
            total_count / split_sample_count if split_sample_count else None
        )
        total_labeled = int(np.sum(labeled_mask & (assigned > 0)))
        total_bad = int(np.sum(labels[labeled_mask & (assigned > 0)] == 1)) if total_labeled else 0
        overall_bad_rate = (total_bad / total_labeled) if total_labeled else None
        overall_bad_rate_by_split[split_name] = overall_bad_rate

        # Cumulation walks bin indices in rejection order: highest PD first for a
        # higher-is-riskier score, or lowest points first for higher-is-better.
        bin_indices = list(range(1, len(edges)))
        cum_order = list(reversed(bin_indices)) if direction == "higher_is_riskier" else bin_indices
        band_rows: dict[int, dict] = {}
        cum_count = 0
        cum_labeled = 0
        cum_bad = 0
        for bin_index in cum_order:
            mask = assigned == bin_index
            count = int(np.sum(mask))
            label_mask = mask & labeled_mask
            labeled_count = int(np.sum(label_mask))
            bad_count = int(np.sum(labels[label_mask] == 1)) if labeled_count else 0
            bad_rate = (bad_count / labeled_count) if labeled_count else None
            cum_count += count
            cum_labeled += labeled_count
            cum_bad += bad_count
            cum_count_pct = (cum_count / total_count) if total_count else None
            cum_reject_rate = (
                cum_count / split_sample_count if split_sample_count else None
            )
            cum_pass_rate = (
                (total_count - cum_count) / split_sample_count
                if split_sample_count
                else None
            )
            cum_bad_rate = (cum_bad / cum_labeled) if cum_labeled else None
            cum_bad_capture = (cum_bad / total_bad) if total_bad else None
            lift = (bad_rate / overall_bad_rate) if bad_rate is not None and overall_bad_rate else None
            band_rows[bin_index] = {
                "split": split_name,
                "bin": int(bin_index),
                "score_lower": float(edges[bin_index - 1]) if np.isfinite(edges[bin_index - 1]) else None,
                "score_upper": float(edges[bin_index]) if np.isfinite(edges[bin_index]) else None,
                "sample_count": count,
                "split_sample_count": split_sample_count,
                "scored_count": total_count,
                "unscored_count": unscored_count,
                "score_coverage": score_coverage,
                "labeled_count": labeled_count if count else None,
                "bad_count": bad_count if count and labeled_count else None,
                "bad_rate": bad_rate if count else None,
                "avg_score": float(np.mean(scores[mask])) if count else None,
                "cum_count_pct": cum_count_pct if count else None,
                "cum_bad_rate": cum_bad_rate if count else None,
                "cum_bad_capture": cum_bad_capture if count else None,
                "cum_reject_rate": cum_reject_rate if count else None,
                "cum_pass_rate": cum_pass_rate if count else None,
                "lift": lift if count else None,
                "bin_edges_source": edges_source,
                "cum_direction": direction,
            }
        for bin_index in bin_indices:
            row = band_rows.get(bin_index)
            if row is None or row["sample_count"] == 0:
                continue
            rows.append(row)

    if rows:
        # FS-KS-band-contribution: per-band KS contribution = |cum_bad_pct - cum_good_pct|
        # at that band, computed within each split from the already-cumulated counts above.
        _annotate_score_band_ks(rows, overall_bad_rate_by_split)
    return rows


def _annotate_score_band_ks(rows: list[dict], overall_bad_rate_by_split: dict[str, float | None]) -> None:
    """Adds a per-row ``ks_contribution`` = |cum_bad_pct - cum_good_pct| within each
    split, walking the same risk-first order used by the cumulative reject fields.
    Rows are returned in ascending bin order for display, so the calculation must
    explicitly reverse higher-is-riskier bins. Purely derived from fields already
    on each row -- no extra data pass, deterministic (INV-1)."""
    by_split: dict[str, list[dict]] = {}
    for row in rows:
        by_split.setdefault(row["split"], []).append(row)
    for split_name, split_rows in by_split.items():
        direction = split_rows[0].get("cum_direction") or "higher_is_riskier"
        calculation_rows = sorted(
            split_rows,
            key=lambda row: int(row.get("bin") or 0),
            reverse=direction == "higher_is_riskier",
        )
        overall_bad_rate = overall_bad_rate_by_split.get(split_name)
        total_labeled = sum(row["labeled_count"] or 0 for row in split_rows)
        total_bad = sum(row["bad_count"] or 0 for row in split_rows)
        total_good = total_labeled - total_bad
        if total_bad <= 0 or total_good <= 0 or overall_bad_rate is None:
            for row in split_rows:
                row["ks_contribution"] = None
            continue
        cum_bad = 0
        cum_good = 0
        for row in calculation_rows:
            bad_count = row["bad_count"] or 0
            labeled_count = row["labeled_count"] or 0
            good_count = labeled_count - bad_count
            cum_bad += bad_count
            cum_good += good_count
            cum_bad_pct = cum_bad / total_bad
            cum_good_pct = cum_good / total_good
            row["ks_contribution"] = float(abs(cum_bad_pct - cum_good_pct))


def _univariate_rows(runtime: _Runtime, dataset_path: Path, artifact, config: TrainConfig) -> list[dict]:
    """DOM-7a: per-feature/per-split univariate metrics, plus a train-vs-split PSI
    column. PSI needs no labels (feature_psi compares two value distributions), so it
    is computed for every non-train split against train regardless of whether that
    split carries labels — train itself reports psi=None (nothing to compare against).
    """
    if artifact is None:
        return []
    frame = runtime.backend.read_frame(dataset_path, columns=[*artifact.feature_list, config.target_col, config.split_col])
    train_value = config.split_values.get("train")
    split_values = frame[config.split_col].to_numpy(copy=False)
    target_values = pd.to_numeric(frame[config.target_col], errors="coerce").to_numpy(dtype=float)
    split_masks = {
        split_name: split_values == split_value
        for split_name, split_value in config.split_values.items()
    }
    train_mask = (
        split_masks.get("train")
        if train_value is not None
        else np.zeros(len(frame), dtype=bool)
    )
    rows = []
    for feature in artifact.feature_list:
        feature_values = pd.to_numeric(frame[feature], errors="coerce").to_numpy(dtype=float)
        train_values = (
            feature_values[train_mask]
            if train_mask is not None and np.any(train_mask)
            else np.array([])
        )
        psi_edges = equal_frequency_edges(train_values, DEFAULT_IV_BINS) if train_values.size else None
        for split_name in config.split_values:
            split_mask = split_masks[split_name]
            split_count = int(np.sum(split_mask))
            if split_count == 0:
                continue
            split_values_arr = feature_values[split_mask]
            psi = None
            if psi_edges is not None and split_name != "train":
                try:
                    psi = feature_psi(train_values, split_values_arr, psi_edges)
                except Exception:
                    psi = None
            split_target = target_values[split_mask]
            if int(np.sum(np.isfinite(split_target))) == 0:
                # Scoring-only split (no labels): skip label-dependent metrics, but PSI
                # (no labels required) still gets reported for this split.
                rows.append({
                    "feature": feature,
                    "split": split_name,
                    "iv": None,
                    "ks": None,
                    "auc": None,
                    "sample_count": split_count,
                    "coverage": None,
                    "missing_rate": None,
                    "unique_count": None,
                    "psi_vs_train": psi,
                    **(missing_rate_comparison(train_values, split_values_arr) if psi is not None else {}),
                })
                continue
            metrics = feature_metrics(
                split_values_arr,
                split_target,
                feature=feature,
            )
            rows.append({
                "feature": feature,
                "split": split_name,
                "iv": metrics.iv,
                "ks": metrics.ks,
                "auc": metrics.auc,
                "sample_count": split_count,
                "coverage": 1.0 - metrics.missing_rate,
                "missing_rate": metrics.missing_rate,
                "unique_count": metrics.unique_count,
                "psi_vs_train": psi,
                **(missing_rate_comparison(train_values, split_values_arr) if psi is not None else {}),
            })
    return rows


def _stress_product_removal(
    runtime: _Runtime,
    dataset_path: Path,
    artifact: ModelArtifact | None,
    config: TrainConfig,
    feature_dictionary: dict,
) -> dict:
    if artifact is None or not feature_dictionary:
        return {}
    categories = _stress_feature_categories(feature_dictionary, artifact.feature_list)
    if not categories:
        return {}
    columns = _unique_columns([*artifact.feature_list, config.target_col, config.split_col])
    frame = runtime.backend.read_frame(dataset_path, columns=columns)
    oot_value = config.split_values.get("oot", "oot")
    oot_sample = frame[frame[config.split_col] == oot_value]
    if oot_sample.empty:
        return {"baseline": {"status": "skipped", "reason": "OOT sample is required for stress test"}}
    result = run_stress_test(
        oot_sample=oot_sample,
        config=ValidationConfig(
            target_col=config.target_col,
            score_col=MODEL_REPORT_SCORE_COL,
            split_col=config.split_col,
            time_col=str(config.params.get("time_col") or "apply_month"),
            feature_columns=list(artifact.feature_list),
            bin_count=10,
            random_seed=config.seed,
            split_values={key: str(value) for key, value in config.split_values.items()},
        ),
        feature_categories=categories,
        input_scorer=_ModelArtifactScorer(artifact, base_dir=_artifact_model_base_dir(runtime, artifact)),
    )
    return _stress_product_rows(result)


def _report_scored_dataset(
    runtime: _Runtime,
    dataset_path: Path,
    artifact: ModelArtifact | None,
    config: TrainConfig,
    *,
    business: BusinessColumns,
    task_id: str,
    experiment_id: str,
    dataset_id: str,
    force_artifact_score: bool = False,
    reason_inputs: dict | None = None,
    reason_sink: list | None = None,
    reason_source_positions=None,
    reason_uow: ArtifactUnitOfWork | None = None,
    staged_score_sink: list | None = None,
) -> tuple[Path, str, pd.DataFrame | None]:
    columns = runtime.backend.column_names(dataset_path)
    has_input_score = "score" in columns and not force_artifact_score
    needs_scorecard_points = (
        artifact is not None
        and artifact.algorithm == "scorecard"
    )
    if has_input_score and not needs_scorecard_points and reason_inputs is None:
        return dataset_path, "score", None
    if artifact is None:
        # No trained artifact and no explicit `score` column: there is no real model
        # score to report on. Previously this silently substituted the first feature
        # column as a fake "score", producing a plausible-looking but semantically wrong
        # formal report (DOM-10) — fail loudly instead.
        raise ReportScoreMissingError(experiment_id=experiment_id, dataset_id=dataset_id)

    scoring_columns = _report_scoring_columns(
        artifact,
        config,
        business,
        include_input_score=has_input_score,
    )
    compact_reader = getattr(runtime.backend, "read_compact_numeric_frame", None)
    if callable(compact_reader):
        feature_columns = list(artifact.feature_list)
        feature_set = set(feature_columns)
        frame = compact_reader(
            dataset_path,
            numeric_columns=feature_columns,
            other_columns=[
                column
                for column in scoring_columns
                if column not in feature_set
            ],
            batch_size=16,
        )
    else:
        frame = runtime.backend.read_frame(
            dataset_path,
            columns=scoring_columns,
        )
    scorer = _ModelArtifactScorer(
        artifact, base_dir=_artifact_model_base_dir(runtime, artifact),
        capture_model_hash=reason_inputs is not None,
    )
    scored_with_reasons = None
    if reason_inputs is not None:
        dataset = runtime.registry.get(dataset_id)
        # Dictionary ownership is checked by the report entry before this call.
        dictionary_id = reason_inputs.get("feature_dictionary_id")
        if dictionary_id:
            from marvis.data.reason_dictionary import parse_reason_dictionary
            dictionary_dataset = runtime.registry.get(dictionary_id)
            if dictionary_dataset.task_id != task_id:
                raise ModelingError("dictionary does not belong to the active task")
            dictionary = parse_reason_dictionary(runtime.registry.read_authenticated_parquet_snapshot(dictionary_id))
            dictionary_hash = dictionary_dataset.content_hash
        else:
            dictionary, dictionary_hash = {}, ""
        scored_with_reasons = scorer.score_with_reasons(
            frame, top_n=reason_top_n(reason_inputs), dictionary=dictionary,
            provenance=reason_provenance(dataset, artifact, scorer.model_content_hash, dictionary_hash),
        )
        reason_payload = scored_with_reasons["reason_codes"]
        if has_input_score and not np.allclose(
            pd.to_numeric(frame["score"], errors="raise").to_numpy(dtype=float),
            scored_with_reasons["scores"], rtol=1e-7, atol=1e-9, equal_nan=False,
        ):
            reject_score_attachment(reason_payload)
        require_reason_evidence(reason_payload, reason_inputs)
        if reason_source_positions is not None:
            if len(reason_source_positions) != len(reason_payload["rows"]):
                raise ModelingError("reason_source_row_count_mismatch")
            for row, position in zip(reason_payload["rows"], reason_source_positions, strict=True):
                row["source_row_position"] = int(position)
        attach_reason_columns(frame, reason_payload)
        if reason_sink is not None:
            reason_sink.append(reason_payload)
    score_col = "score" if has_input_score else MODEL_REPORT_SCORE_COL
    if not has_input_score:
        frame[MODEL_REPORT_SCORE_COL] = scored_with_reasons["scores"] if scored_with_reasons is not None else scorer.score(frame)
    if needs_scorecard_points or not has_input_score:
        scorecard_points = scored_with_reasons["points"] if scored_with_reasons is not None else scorer.scorecard_points(frame)
        if scorecard_points is not None:
            frame[SCORECARD_POINTS_COL] = scorecard_points
    out_path = Path(runtime.settings.tasks_dir) / task_id / "outputs" / "model_report_scored.parquet"
    if reason_uow is not None:
        staged = reason_uow.stage_file(out_path.parent, out_path.name)
        frame.to_parquet(staged.path, index=False)
        if staged_score_sink is not None:
            staged_score_sink.append(staged)
        return staged.path, score_col, frame
    staged_artifact = TransactionalArtifactStore(out_path.parent).stage(out_path.name)
    try:
        frame.to_parquet(staged_artifact.path, index=False)
        final_path = staged_artifact.promote()
        staged_artifact.commit()
        return final_path, score_col, frame
    except Exception:
        staged_artifact.rollback()
        raise


def _report_scoring_columns(
    artifact: ModelArtifact,
    config: TrainConfig,
    business: BusinessColumns,
    *,
    include_input_score: bool,
) -> list[str]:
    return _unique_columns([
        *artifact.feature_list,
        config.target_col,
        config.split_col,
        "score" if include_input_score else None,
        business.loan_month_col,
        business.interest_rate_col,
        business.loan_amount_col,
        business.term_col,
        business.drawdown_amount_col,
        business.credit_limit_col,
        *business.mob_observe_cols,
    ])


def _stress_feature_categories(feature_dictionary: dict, feature_list: tuple[str, ...]) -> dict[str, list[str]]:
    allowed = set(feature_list)
    categories: dict[str, list[str]] = {}
    for feature, metadata in feature_dictionary.items():
        if feature not in allowed or not isinstance(metadata, dict):
            continue
        product = _optional_str(metadata.get("产品名称"))
        if not product:
            continue
        categories.setdefault(product, []).append(str(feature))
    return categories


def _stress_product_rows(result) -> dict:
    rows = {
        "baseline": {
            "status": result.status,
            "sample_count": result.baseline.sample_count,
            "ks": result.baseline.ks,
            "dropped_features": "",
            "dropped_feature_count": "",
            "ks_after": "",
            "ks_delta": "",
            "psi_vs_baseline": "",
            "error": "",
        }
    }
    for row in result.per_category:
        rows[row.category] = {
            "status": row.status,
            "sample_count": result.baseline.sample_count,
            "ks": result.baseline.ks,
            "dropped_features": ", ".join(row.dropped_features),
            "dropped_feature_count": len(row.dropped_features),
            "ks_after": row.ks_after,
            "ks_delta": row.ks_delta,
            "psi_vs_baseline": row.psi_vs_baseline,
            "error": row.error or "",
        }
    return rows


def _report_bin_table(
    runtime: _Runtime,
    dataset_path: Path,
    *,
    score_col: str,
    target_col: str,
    config: TrainConfig,
    business: BusinessColumns,
) -> list[dict]:
    columns = _unique_columns([score_col, target_col, config.split_col])
    frame = runtime.backend.read_frame(dataset_path, columns=columns)
    oot_value = config.split_values.get("oot", "oot")
    oot_frame = frame[frame[config.split_col] == oot_value]
    if oot_frame.empty:
        return []
    from marvis.validation.binning import equal_frequency_bin_edges

    edges = equal_frequency_bin_edges(oot_frame[score_col].to_numpy(dtype=float), 10)
    return compute_amount_bin_table(
        runtime.backend,
        dataset_path,
        score_col=score_col,
        target_col=target_col,
        edges=edges,
        business=business,
        filters={config.split_col: oot_value},
    )


def _report_structured_summary(**payload) -> dict:
    return _jsonable(payload)


# LLM-10: text/version now live in marvis.llm_prompts; kept as a module-level
# constant so existing imports of REPORT_NARRATIVE_SYS from here keep working
# unchanged.
REPORT_NARRATIVE_SYS = _REPORT_NARRATIVE_SYS_SPEC.text


REPORT_NARRATIVE_KEYS = ("sample", "vintage", "model", "stress")


REPORT_NUMERIC_EVIDENCE_KEYS = (
    "dataset_split",
    "stability",
    "sample_analysis",
    "vintage",
    "feature_importance",
    "scorecard_table",
    "score_bands",
    "calibration",
    "univariate",
    "oot_bin_table",
    "stress_product_removal",
    "stress_low_pricing",
)


def _draft_report_narratives(structured_summary: dict, *, llm_factory=None) -> dict:
    fallback = _fallback_report_narratives()
    if llm_factory is None:
        return fallback
    try:
        raw = llm_factory().complete(
            system_prompt=REPORT_NARRATIVE_SYS,
            user_prompt=_report_narrative_prompt(structured_summary),
            response_format={"type": "json_object"},
            stream=False,
            caller="modeling_report",
            prompt_name=_REPORT_NARRATIVE_SYS_SPEC.name,
            prompt_version=_REPORT_NARRATIVE_SYS_SPEC.version,
        )
        payload = json.loads(str(raw))
    except (LLMClientError, LLMSettingsError, json.JSONDecodeError, TypeError, ValueError):
        return fallback
    if not isinstance(payload, dict):
        return fallback
    return {
        key: str(payload.get(key) or fallback[key])
        for key in REPORT_NARRATIVE_KEYS
    }


def _fallback_report_narratives() -> dict:
    return {
        "sample": "样本分析基于平台聚合结果生成。",
        "vintage": "Vintage 结论基于平台计算曲线生成。",
        "model": "模型结论基于平台指标与特征重要性生成。",
        "stress": "压力测试结论基于平台压测结果生成。",
    }


def _report_narrative_prompt(structured_summary: dict) -> str:
    from marvis.llm_outbound import report_prompt
    return report_prompt(structured_summary)


def _report_llm_factory(workspace: Path, model_id: str | None):
    def factory():
        return OpenAICompatibleLLMClient(resolve_llm_model(workspace, model_id))

    return factory


def _guard_no_invented_numbers(narratives: dict, structured_summary: dict) -> dict:
    allowed = _allowed_number_tokens(_report_numeric_evidence(structured_summary))
    guarded: dict[str, str] = {}
    for key, value in narratives.items():
        text = str(value)
        guarded[str(key)] = _NUMBER_TOKEN_RE.sub(
            lambda match: match.group(0) if _number_token_allowed(match.group(0), allowed) else "[平台未提供该数字]",
            text,
        )
    return guarded


def _report_numeric_evidence(structured_summary: dict) -> dict:
    return {
        key: structured_summary.get(key)
        for key in REPORT_NUMERIC_EVIDENCE_KEYS
        if key in structured_summary
    }
