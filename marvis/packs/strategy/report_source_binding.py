"""Bind report controls to one immutable, authenticated strategy evidence chain."""

from __future__ import annotations

from datetime import UTC
from datetime import datetime
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.strategy.errors import StrategyError
from marvis.packs.strategy.pool_validation_tools import (
    load_strategy_pool_validation_artifacts,
)
from marvis.packs.strategy.pool_validation_tools import (
    select_latest_strategy_pool_validation_refs,
)
from marvis.packs.strategy.project_context_tools import (
    load_current_strategy_project_context_artifact,
)
from marvis.packs.strategy.report_bundle_adapters import (
    build_strategy_report_bundle_source_inputs,
)
from marvis.repositories.strategy_project_context import StrategyProjectContextDataError
from marvis.repositories.strategy_reports import StrategyReportRepository
from . import report_source_selection as strategy_evidence_lane
from . import report_source_contracts as strategy_contracts_lane


def bind_strategy_report_sources(
    runtime, task, inputs, *, requested_pool_type=None
) -> dict[str, object]:
    """Bind one report plan to immutable, fully authenticated source refs."""

    read_runtime = strategy_evidence_lane._strategy_report_read_runtime(runtime)

    try:
        project_context = load_current_strategy_project_context_artifact(
            read_runtime,
            task_id=task.id,
        )
    except (
        StrategyError,
        StrategyProjectContextDataError,
        *strategy_contracts_lane._STRATEGY_V2_ARTIFACT_ERRORS,
    ) as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_report_bundle_v2_project_context_invalid",
            "当前 Strategy ProjectContext 未通过 head、artifact、来源或文件完整性复核；"
            "请先重新整理项目上下文。",
        ) from exc
    if project_context is None:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_report_bundle_v2_project_context_required",
            "生成策略报告前必须先固化当前 Strategy ProjectContext。",
        )

    sample = strategy_evidence_lane._strategy_report_latest_sample_binding(
        read_runtime,
        task_id=task.id,
    )
    sample_ref = strategy_evidence_lane._strategy_report_sample_ref(sample)
    pool = strategy_evidence_lane._strategy_report_current_pool_binding(
        read_runtime,
        task_id=task.id,
        requested_type=requested_pool_type,
    )
    candidate_pool_ref = {
        "strategy_type": pool.strategy_type,
        "expected_pool_revision": pool.pool["revision"],
        "expected_pool_snapshot_hash": pool.pool["snapshot_hash"],
        "expected_artifact_id": pool.artifact_id,
        "expected_artifact_content_hash": pool.artifact_content_hash,
    }
    candidate_stability = (
        strategy_evidence_lane._strategy_report_latest_candidate_stability_binding(
            read_runtime,
            task_id=task.id,
            sample=sample,
            pool=pool,
        )
    )
    candidate_stability_ref = (
        None
        if candidate_stability is None
        else {
            "artifact_id": candidate_stability.artifact_id,
            "expected_artifact_content_hash": (
                candidate_stability.artifact_content_hash
            ),
            "expected_stability_id": candidate_stability.stability["stability_id"],
            "expected_stability_content_hash": (
                candidate_stability.stability["content_hash"]
            ),
        }
    )
    voting_candidate_search = (
        strategy_evidence_lane._strategy_report_latest_voting_search_binding(
            read_runtime,
            task_id=task.id,
            sample=sample,
            sample_ref=sample_ref,
            pool=pool,
        )
    )
    voting_candidate_search_ref = (
        None
        if voting_candidate_search is None
        else {
            "artifact_id": voting_candidate_search.artifact_id,
            "expected_artifact_content_hash": (
                voting_candidate_search.artifact_content_hash
            ),
            "expected_search_id": voting_candidate_search.result["search_id"],
            "expected_search_content_hash": (
                voting_candidate_search.result["content_hash"]
            ),
        }
    )
    cross_candidate_search = (
        strategy_evidence_lane._strategy_report_latest_cross_search_binding(
            read_runtime,
            task_id=task.id,
            sample=sample,
        )
    )
    cross_candidate_search_ref = (
        None
        if cross_candidate_search is None
        else {
            "artifact_id": cross_candidate_search.artifact_id,
            "expected_artifact_content_hash": (
                cross_candidate_search.artifact_content_hash
            ),
            "expected_search_id": cross_candidate_search.result["search_id"],
            "expected_search_content_hash": (
                cross_candidate_search.result["content_hash"]
            ),
        }
    )
    cross_rule_search = (
        strategy_evidence_lane._strategy_report_latest_cross_rule_search_binding(
            read_runtime,
            task_id=task.id,
            sample=sample,
        )
    )
    cross_rule_search_ref = (
        None
        if cross_rule_search is None
        else {
            "artifact_id": cross_rule_search.artifact_id,
            "expected_artifact_content_hash": (cross_rule_search.artifact_content_hash),
            "expected_search_id": cross_rule_search.result["search_id"],
            "expected_search_content_hash": (cross_rule_search.result["content_hash"]),
        }
    )
    impact_cube = strategy_evidence_lane._strategy_report_latest_impact_cube_binding(
        read_runtime,
        task_id=task.id,
        pool=pool,
        sample_ref=sample_ref,
    )
    impact_cube_ref = (
        None
        if impact_cube is None
        else {
            "artifact_id": impact_cube.artifact_id,
            "expected_artifact_content_hash": (impact_cube.artifact_content_hash),
            "expected_cube_id": impact_cube.cube["cube_id"],
            "expected_cube_content_hash": impact_cube.cube["content_hash"],
        }
    )
    pool_stability = (
        None
        if impact_cube_ref is None
        else strategy_evidence_lane._strategy_report_latest_pool_stability_binding(
            read_runtime,
            task_id=task.id,
            impact_cube_ref=impact_cube_ref,
        )
    )
    pool_stability_ref = (
        None
        if pool_stability is None
        else {
            "artifact_id": pool_stability.artifact_id,
            "expected_artifact_content_hash": (pool_stability.artifact_content_hash),
            "expected_stability_id": pool_stability.stability["stability_id"],
            "expected_stability_content_hash": (
                pool_stability.stability["content_hash"]
            ),
        }
    )
    impact = None
    pool_impact_ref = None
    if impact_cube is None:
        if pool.strategy_type not in {"approval", "reject"}:
            raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                "strategy_report_bundle_v2_impact_cube_required",
                f"当前 {pool.strategy_type} Strategy Pool 没有同 revision、"
                "snapshot 和 SampleDesign 的 ImpactCube；该策略类型不允许"
                "回退到旧 PoolImpact，请先单独完成 ImpactCube 测算。",
            )
        impact = strategy_evidence_lane._strategy_report_latest_pool_impact_binding(
            read_runtime,
            task_id=task.id,
            pool=pool,
        )
        pool_impact_ref = {
            "artifact_id": impact.artifact_id,
            "expected_artifact_content_hash": impact.artifact_content_hash,
            "expected_assessment_id": impact.assessment["assessment_id"],
            "expected_assessment_content_hash": impact.assessment["content_hash"],
        }

    try:
        pool_validation_refs = select_latest_strategy_pool_validation_refs(
            read_runtime,
            task_id=task.id,
            candidate_pool=pool,
            sample_design=sample,
        )
        pool_validations = load_strategy_pool_validation_artifacts(
            read_runtime,
            task_id=task.id,
            refs=pool_validation_refs,
            candidate_pool=pool,
            sample_design=sample,
        )
    except (
        StrategyError,
        *strategy_contracts_lane._STRATEGY_V2_ARTIFACT_ERRORS,
    ) as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_report_bundle_v2_pool_validation_invalid",
            "当前 Strategy Pool 的独立样本回放证据未通过 exact ref、"
            "来源或文件完整性复核；本次未创建计划。",
        ) from exc

    model_evidence, model_evidence_ref = (
        strategy_evidence_lane._strategy_report_optional_model_evidence(
            read_runtime,
            task_id=task.id,
            sample_ref=sample_ref,
        )
    )
    training_evidence, training_evidence_ref = (
        strategy_evidence_lane._strategy_report_optional_training_evidence(
            read_runtime,
            task_id=task.id,
            sample_ref=sample_ref,
        )
    )
    score_evidence, score_evidence_ref = (
        strategy_evidence_lane._strategy_report_optional_score_evidence(
            read_runtime,
            task_id=task.id,
            sample_ref=sample_ref,
            training_ref=training_evidence_ref,
        )
    )

    strategy_identity = strategy_evidence_lane._strategy_report_identity(
        runtime,
        task_id=task.id,
        candidate_pool=pool,
    )
    strategy_id = (
        None if strategy_identity is None else strategy_identity["strategy_id"]
    )
    try:
        head = StrategyReportRepository(runtime.settings.db_path).get_head(
            task_id=task.id,
            strategy_id=strategy_id,
        )
    except Exception as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_report_bundle_v2_head_invalid",
            "当前策略报告 head/CAS 无法通过完整性复核；本次未创建计划。",
        ) from exc

    # Reuse the report adapter as the final cross-source preflight.  It proves
    # that the selected PoolImpact belongs to this exact Pool and V2
    # risk/development sample, and that every optional model chain matches the
    # same SampleDesign.
    try:
        build_strategy_report_bundle_source_inputs(
            project_context=project_context,
            sample_design=sample,
            candidate_pool=pool,
            pool_validations=pool_validations,
            candidate_stability=candidate_stability,
            pool_stability=pool_stability,
            voting_candidate_search=voting_candidate_search,
            cross_candidate_search=cross_candidate_search,
            cross_rule_search=cross_rule_search,
            pool_impact=impact,
            impact_cube=impact_cube,
            model_evidence=model_evidence,
            training_evidence=training_evidence,
            score_evidence=score_evidence,
        )
    except (
        ModelingError,
        StrategyError,
        *strategy_contracts_lane._STRATEGY_V2_ARTIFACT_ERRORS,
    ) as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_report_bundle_v2_source_incompatible",
            "当前 ProjectContext、SampleDesign V2、Strategy Pool、"
            "ImpactCube/兼容 PoolImpact 或可选模型证据不属于同一条"
            "可认证证据链；本次未创建计划。",
        ) from exc

    return {
        "title": inputs["title"],
        "status": inputs["status"],
        "project_context_ref": {
            "artifact_id": project_context.artifact_id,
            "expected_artifact_content_hash": (project_context.artifact_content_hash),
            "expected_revision": project_context.revision["revision"],
            "expected_revision_id": project_context.revision["revision_id"],
            "expected_state_hash": project_context.revision["state_hash"],
        },
        "sample_design_ref": sample_ref,
        "candidate_pool_ref": candidate_pool_ref,
        "pool_validation_refs": list(pool_validation_refs),
        "candidate_stability_ref": candidate_stability_ref,
        "pool_stability_ref": pool_stability_ref,
        "voting_candidate_search_ref": voting_candidate_search_ref,
        "cross_candidate_search_ref": cross_candidate_search_ref,
        "cross_rule_search_ref": cross_rule_search_ref,
        "pool_impact_ref": pool_impact_ref,
        "impact_cube_ref": impact_cube_ref,
        "report_revision": int(head["current_revision"]) + 1,
        "previous_report_id": head["current_report_id"],
        "previous_report_content_hash": head["current_content_hash"],
        "generated_at": datetime.now(UTC).isoformat(),
        "strategy_identity": strategy_identity,
        "model_evidence_ref": model_evidence_ref,
        "training_evidence_ref": training_evidence_ref,
        "score_evidence_ref": score_evidence_ref,
    }
