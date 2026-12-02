"""Strict, independent two-pass routing for Agent-mode top-level intent.

The LLM only chooses a bounded route.  Existing deterministic compilers,
validators and typed controls continue to own every executable request.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from marvis.agent.risk_analysis_choice import (
    PROFITABILITY, STANDARD_VINTAGE, VTG_TERMINAL, explicit_risk_switch_evidence,
)
from marvis.intent_contracts import (
    INTENT_NONE as INTENT_NONE,
    INTENT_CURRENT_WORKFLOW as INTENT_CURRENT_WORKFLOW,
    INTENT_RISK_PROFITABILITY as INTENT_RISK_PROFITABILITY,
    INTENT_RISK_VTG_TERMINAL as INTENT_RISK_VTG_TERMINAL,
    INTENT_RISK_STANDARD_VINTAGE as INTENT_RISK_STANDARD_VINTAGE,
    INTENT_ADHOC_QUERY as INTENT_ADHOC_QUERY,
    INTENT_DATASET_TRANSFORM as INTENT_DATASET_TRANSFORM,
    INTENT_DATASET_EXPORT as INTENT_DATASET_EXPORT,
    INTENT_DATASET_ANALYSIS as INTENT_DATASET_ANALYSIS,
    INTENT_DATASET_JOIN as INTENT_DATASET_JOIN,
    INTENT_STRATEGY_SAMPLE_BINDING as INTENT_STRATEGY_SAMPLE_BINDING,
    INTENT_STRATEGY_WORKFLOW as INTENT_STRATEGY_WORKFLOW,
    INTENT_ADHOC_CONFIRM as INTENT_ADHOC_CONFIRM,
    INTENT_ADHOC_REJECT as INTENT_ADHOC_REJECT,
    INTENT_ADHOC_REVISE as INTENT_ADHOC_REVISE,
    INTENT_SQL_QUERY as INTENT_SQL_QUERY,
    INTENT_MONITORING_SCHEDULE as INTENT_MONITORING_SCHEDULE,
    INTENT_MODEL_DIAGNOSTIC as INTENT_MODEL_DIAGNOSTIC,
    INTENT_FEATURE_FACTORY as INTENT_FEATURE_FACTORY,
    INTENT_FEATURE_PREPROCESSING as INTENT_FEATURE_PREPROCESSING,
    INTENT_POST_LOAN as INTENT_POST_LOAN,
    INTENT_FEATURE_DIAGNOSTIC as INTENT_FEATURE_DIAGNOSTIC,
    INTENT_REJECT_INFERENCE as INTENT_REJECT_INFERENCE,
    INTENT_CALIBRATION as INTENT_CALIBRATION,
    INTENT_BAD_DEFINITION as INTENT_BAD_DEFINITION,
    ALL_SEMANTIC_INTENTS as ALL_SEMANTIC_INTENTS,
    _INTENT_DEFINITIONS as _INTENT_DEFINITIONS,
    _FIELDS as _FIELDS,
    SemanticIntentDecision as SemanticIntentDecision,
    _PassResult as _PassResult,
    _schema as _schema,
    SemanticRoutingProtocol,
)
from marvis.intent_routing import route_independent_passes

from marvis.agent.semantic_diagnostics import (
    diagnostic,
)
from marvis.llm_prompts import (
    RISK_INTAKE_INTENT_REVIEW_SYS,
    RISK_INTAKE_INTENT_ROUTER_SYS,
    TOP_LEVEL_INTENT_REPAIR_SYS,
    TOP_LEVEL_INTENT_REVIEW_SYS,
    TOP_LEVEL_INTENT_ROUTER_SYS,
)


_QUESTION_SAFE_INTENTS = frozenset(
    {INTENT_ADHOC_QUERY, INTENT_DATASET_ANALYSIS, INTENT_SQL_QUERY, INTENT_MONITORING_SCHEDULE}
)
_RISK_ANALYSIS_KINDS = {
    INTENT_RISK_PROFITABILITY: PROFITABILITY,
    INTENT_RISK_VTG_TERMINAL: VTG_TERMINAL,
    INTENT_RISK_STANDARD_VINTAGE: STANDARD_VINTAGE,
}
# DeepSeek V4 can consume completion budget as hidden reasoning even when the
# saved profile disables visible thinking.  Production evidence includes a
# length-finished empty reviewer response after all 1024 tokens were consumed
# by hidden reasoning, before any JSON was emitted.
_MAX_COMPLETION_TOKENS = 2048


def route_semantic_intent(
    client,
    *,
    task_type: str,
    instruction: str,
    context: Mapping[str, object],
    allowed_intents: Sequence[str],
) -> SemanticIntentDecision:
    """Classify twice independently and accept only a safe, exact agreement."""

    allowed = tuple(dict.fromkeys(str(item) for item in allowed_intents))
    if (
        client is None
        or not isinstance(task_type, str)
        or not isinstance(instruction, str)
        or not instruction.strip()
        or not allowed
        or any(item not in ALL_SEMANTIC_INTENTS for item in allowed)
    ):
        return _failed_decision(
            "语义意图分类不可用，已保持当前状态。",
            diagnostics=diagnostic("intent_input", failure_code="input_invalid"),
        )
    from marvis.llm_outbound import OutboundContextError

    try:
        from marvis.llm_outbound_intent import semantic_intent_prompt

        prompt = semantic_intent_prompt(
            task_type=task_type, instruction=instruction, context=context, allowed_intents=allowed,
        )
    except OutboundContextError as exc:
        return _failed_decision(
            str(exc), failure_code="semantic_intent_context_invalid",
            diagnostics=diagnostic("intent_context", failure_code="context_invalid"),
        )
    except Exception:
        return _failed_decision(
            "语义意图上下文无效，已保持当前状态。",
            diagnostics=diagnostic("intent_context", failure_code="context_invalid"),
        )

    from marvis.llm_outbound import application_schema

    schema = application_schema("semantic_intent", allowed_intents=allowed)
    risk_intake = (
        task_type == "vintage"
        and context.get("risk_setup_phase") in {"request_materials", "await_materials"}
        and context.get("analysis_kind") in _RISK_ANALYSIS_KINDS.values()
    )
    pair = route_independent_passes(
        client,
        protocol=SemanticRoutingProtocol(
            scope="top_level_intent",
            router_prompt=RISK_INTAKE_INTENT_ROUTER_SYS if risk_intake else TOP_LEVEL_INTENT_ROUTER_SYS,
            reviewer_prompt=RISK_INTAKE_INTENT_REVIEW_SYS if risk_intake else TOP_LEVEL_INTENT_REVIEW_SYS,
            repair_prompt=TOP_LEVEL_INTENT_REPAIR_SYS,
            repair_builder=_semantic_intent_repair_request,
            max_completion_tokens=_MAX_COMPLETION_TOKENS,
            router_caller="semantic_intent_router",
            reviewer_caller="semantic_intent_reviewer",
        ),
        user_prompt=prompt,
        schema=schema,
        instruction=instruction,
        allowed=allowed,
        is_safe=_pass_is_safe,
    )
    first_attempt = pair.first
    first = first_attempt.result
    if first is None:
        code = f"semantic_intent_router_{first_attempt.failure_code or 'failed'}"
        return _failed_decision(
            f"第一遍语义意图分类失败（{code}），已保持当前状态。",
            failure_code=code,
            diagnostics=diagnostic(
                "intent", failure_code=code, passes=[first_attempt.diagnostics]
            ),
        )
    second_attempt = pair.second
    assert second_attempt is not None
    second = second_attempt.result
    if second is None:
        code = f"semantic_intent_reviewer_{second_attempt.failure_code or 'failed'}"
        return _failed_decision(
            f"独立语义意图复核失败（{code}），已保持当前状态。",
            failure_code=code,
            diagnostics=diagnostic(
                "intent",
                failure_code=code,
                passes=[first_attempt.diagnostics, second_attempt.diagnostics],
            ),
        )
    if pair.status == "disagreement":
        return _failed_decision(
            "两遍语义意图判断不一致，已保持当前状态。",
            failure_code="semantic_intent_pass_disagreement",
            diagnostics=diagnostic(
                "intent",
                failure_code="semantic_intent_pass_disagreement",
                passes=[first_attempt.diagnostics, second_attempt.diagnostics],
            ),
        )
    # Before the first role proposal, there is no JOIN step for the user to
    # continue. Entering discovery needs the distinct dataset_join decision.
    if (task_type == "data_join" and context.get("join_exploration_phase") == "role_discovery"
            and first.intent == INTENT_CURRENT_WORKFLOW):
        code = "semantic_intent_unavailable_in_context"
        return _failed_decision(
            "当前还没有待确认的合表角色建议。",
            failure_code=code,
            diagnostics=diagnostic(
                "intent", failure_code=code, passes=[first_attempt.diagnostics, second_attempt.diagnostics],
            ),
        )
    passes_safe = pair.status == "accepted"
    next_kind = _RISK_ANALYSIS_KINDS.get(first.intent)
    switching = risk_intake and next_kind is not None and next_kind != context["analysis_kind"]
    switch_evidence = None
    if risk_intake and next_kind:
        switch_evidence = explicit_risk_switch_evidence(
            instruction, context["analysis_kind"], next_kind, first.evidence_quote, second.evidence_quote,
        )
        if switch_evidence in {"replaced_current", "selected_alternative"}:
            # Only an explicit withdrawal of the old analysis can explain a hold.
            passes_safe = all(
                p.confidence == "high" and not (p.is_question or p.is_conditional)
                and (not p.withholds_action or switch_evidence == "replaced_current")
                for p in (first, second)
            )
        elif switch_evidence in {"additional_text", "unsupported_selection"}:
            passes_safe = False
    if not passes_safe:
        code = "semantic_intent_unsafe_decision"
        reason = "当前表达仍有疑问、条件、修改或保留，未执行任何动作。"
        if (switching and (switch_evidence == "additional_text" or first.requests_change or second.requests_change)
                and all(p.confidence == "high" and not (p.withholds_action or p.is_question or p.is_conditional)
                        for p in (first, second))):
            code = "semantic_intent_switch_with_changes"
            reason = "改选分析时还请求了其他修改。"
        return _failed_decision(
            reason,
            failure_code=code,
            diagnostics=diagnostic(
                "intent", failure_code=code, passes=[first_attempt.diagnostics, second_attempt.diagnostics],
            ),
        )
    return SemanticIntentDecision(
        accepted=True,
        intent=first.intent,
        reason=second.reason or first.reason,
        confidence="high",
        route_evidence_quote=first.evidence_quote,
        review_evidence_quote=second.evidence_quote,
        is_question=first.is_question or second.is_question,
        is_conditional=first.is_conditional or second.is_conditional,
        requests_change=first.requests_change or second.requests_change,
        withholds_action=first.withholds_action or second.withholds_action,
        diagnostics=diagnostic(
            "intent",
            accepted=True,
            passes=[first_attempt.diagnostics, second_attempt.diagnostics],
        ),
    )


def _pass_is_safe(result: _PassResult) -> bool:
    if result.confidence != "high" or result.intent == INTENT_NONE:
        return False
    if result.intent == INTENT_ADHOC_REJECT:
        return (
            result.withholds_action
            and not result.is_question
            and not result.is_conditional
            and not result.requests_change
        )
    if result.intent == INTENT_ADHOC_REVISE:
        return (
            result.requests_change
            and not result.is_question
            and not result.is_conditional
            and not result.withholds_action
        )
    return (
        not result.is_conditional
        and not result.requests_change
        and not result.withholds_action
        and (not result.is_question or result.intent in _QUESTION_SAFE_INTENTS)
    )


def _failed_decision(
    reason: str,
    *,
    failure_code: str | None = None,
    diagnostics: dict | None = None,
) -> SemanticIntentDecision:
    return SemanticIntentDecision(
        accepted=False,
        intent=INTENT_NONE,
        reason=reason,
        confidence="low",
        route_evidence_quote="",
        review_evidence_quote="",
        is_question=False,
        is_conditional=False,
        requests_change=False,
        withholds_action=True,
        failure_code=failure_code,
        diagnostics=diagnostics,
    )


__all__ = [
    "ALL_SEMANTIC_INTENTS",
    "INTENT_ADHOC_CONFIRM",
    "INTENT_ADHOC_QUERY",
    "INTENT_ADHOC_REJECT",
    "INTENT_ADHOC_REVISE",
    "INTENT_CURRENT_WORKFLOW",
    "INTENT_DATASET_ANALYSIS",
    "INTENT_DATASET_EXPORT",
    "INTENT_DATASET_JOIN",
    "INTENT_DATASET_TRANSFORM",
    "INTENT_NONE",
    "INTENT_RISK_PROFITABILITY",
    "INTENT_RISK_STANDARD_VINTAGE",
    "INTENT_RISK_VTG_TERMINAL",
    "INTENT_STRATEGY_SAMPLE_BINDING",
    "INTENT_STRATEGY_WORKFLOW",
    "SemanticIntentDecision",
    "route_semantic_intent",
]


def _semantic_intent_repair_request(*args, **kwargs):
    # Import only when repair is actually required, as in the original route.
    from marvis.llm_outbound_intent import semantic_intent_repair_prompt
    return semantic_intent_repair_prompt(*args, **kwargs)
