"""Strict, independent two-pass routing for Agent-mode top-level intent.

The LLM only chooses a bounded route.  Existing deterministic compilers,
validators and typed controls continue to own every executable request.
"""

from __future__ import annotations

from dataclasses import dataclass, field as dataclass_field
import json
from typing import Mapping, Sequence

from marvis.agent.risk_analysis_choice import (
    PROFITABILITY, STANDARD_VINTAGE, VTG_TERMINAL, explicit_risk_switch_evidence,
)
from marvis.llm_json import extract_sole_json_object
from marvis.agent.semantic_diagnostics import (
    decision_fields,
    diagnostic,
    json_error_shape,
    response_shape,
    sanitize_diagnostics,
)
from marvis.llm_prompts import (
    RISK_INTAKE_INTENT_REVIEW_SYS,
    RISK_INTAKE_INTENT_ROUTER_SYS,
    TOP_LEVEL_INTENT_REPAIR_SYS,
    TOP_LEVEL_INTENT_REVIEW_SYS,
    TOP_LEVEL_INTENT_ROUTER_SYS,
)


INTENT_NONE = "none"
INTENT_CURRENT_WORKFLOW = "current_workflow"
INTENT_RISK_PROFITABILITY = "risk_profitability"
INTENT_RISK_VTG_TERMINAL = "risk_vtg_terminal"
INTENT_RISK_STANDARD_VINTAGE = "risk_standard_vintage"
INTENT_ADHOC_QUERY = "adhoc_query"
INTENT_DATASET_TRANSFORM = "dataset_transform"
INTENT_DATASET_EXPORT = "dataset_export"
INTENT_DATASET_ANALYSIS = "dataset_analysis"
INTENT_DATASET_JOIN = "dataset_join"
INTENT_STRATEGY_SAMPLE_BINDING = "strategy_sample_binding"
INTENT_STRATEGY_WORKFLOW = "strategy_workflow"
INTENT_ADHOC_CONFIRM = "adhoc_confirm"
INTENT_ADHOC_REJECT = "adhoc_reject"
INTENT_ADHOC_REVISE = "adhoc_revise"
INTENT_SQL_QUERY = "sql_query"
INTENT_MONITORING_SCHEDULE = "monitoring_schedule"
INTENT_MODEL_DIAGNOSTIC = "model_diagnostic"
INTENT_FEATURE_FACTORY = "feature_factory"
INTENT_FEATURE_PREPROCESSING = "feature_preprocessing"
INTENT_POST_LOAN = "post_loan"
INTENT_FEATURE_DIAGNOSTIC = "feature_diagnostic"
INTENT_REJECT_INFERENCE = "reject_inference"
INTENT_CALIBRATION = "model_calibration"
INTENT_BAD_DEFINITION = "bad_definition_suggestion"

ALL_SEMANTIC_INTENTS = frozenset(
    {
        INTENT_NONE,
        INTENT_CURRENT_WORKFLOW,
        INTENT_RISK_PROFITABILITY,
        INTENT_RISK_VTG_TERMINAL,
        INTENT_RISK_STANDARD_VINTAGE,
        INTENT_ADHOC_QUERY,
        INTENT_DATASET_TRANSFORM,
        INTENT_DATASET_EXPORT,
        INTENT_DATASET_ANALYSIS,
        INTENT_DATASET_JOIN,
        INTENT_STRATEGY_SAMPLE_BINDING,
        INTENT_STRATEGY_WORKFLOW,
        INTENT_ADHOC_CONFIRM,
        INTENT_ADHOC_REJECT,
        INTENT_ADHOC_REVISE,
        INTENT_SQL_QUERY,
        INTENT_MONITORING_SCHEDULE,
        INTENT_MODEL_DIAGNOSTIC,
        INTENT_FEATURE_FACTORY,
        INTENT_FEATURE_PREPROCESSING,
        INTENT_FEATURE_DIAGNOSTIC,
        INTENT_POST_LOAN,
        INTENT_REJECT_INFERENCE,
        INTENT_CALIBRATION,
        INTENT_BAD_DEFINITION,
    }
)

_INTENT_DEFINITIONS = {
    INTENT_BAD_DEFINITION: (
        "用户明确要求从任务内已完成的滚动率步骤生成坏定义建议，并提供准确输出版本、账龄列、候选账龄、"
        "回滚阈值、最小转移样本量及状态语义声明。先审阅，确认后生成候选，不创建或采用标签规则。"
        "账龄与状态含义不能由模型推断；缺项须澄清，讨论、否定和提问不发起。"
    ),
    INTENT_CALIBRATION: (
        "用户明确要求在建模任务中校准已有模型，提供观察标签、拟合与评估分区、方法及更新声明。"
        "先生成审阅计划，确认后更新现有模型校准参数；PMML 不变。"
        "校准样本分离不证明原模型训练独立性；缺项须澄清，讨论、否定、提问不发起。"
    ),
    INTENT_REJECT_INFERENCE: (
        "用户明确请求按声明的通过/拒绝编码、观察标签、训练分区和坏率/权重假设做拒绝推断。"
        "先生成独立审阅计划，确认后创建带推断来源与权重的新数据；不能把推断标签当观察标签或独立评估。"
        "缺项须澄清，不能默认拒绝坏率、猜决策编码或自动采用结果。讨论、否定、提问不发起。"
    ),
    INTENT_POST_LOAN: "用户在策略任务明确发起贷后预警、额度调整情景测算或按已登记口径材料训练催收评分卡，提交存量账户来源、时点、评分与行为规则或提降额口径，先审阅再执行。",
    INTENT_FEATURE_DIAGNOSTIC: (
        "用户明确发起独立特征诊断并审阅结果。单变量分箱指定拟合和评估样本、标签、方法与单调要求。"
        "两总体 PSI 指定基准与比较人群、特征和分箱口径。相关性诊断指定特征、方法、阈值与样本范围。"
        "缺项先澄清。对当前数据概况的一般询问沿用数据概况入口。"
    ),
    INTENT_FEATURE_PREPROCESSING: (
        "用户明确请求可回放的特征预处理：数值/类别 WOE、One-hot、标准化、缺失填补、截尾或日期衍生。"
        "拟合型操作需要明确任务内数据、特征、训练/评估分区和方法参数，先生成审阅计划；缺项先澄清。"
        "日期衍生是逐行变换，需要显式日期格式、无效值处理、输出名、时间用途及必要的参考日期，不默认今天。"
        "全量拟合必须单独声明仅作探索，WOE 必须明确观察标签口径；讨论、否定、提问不发起。"
        "普通一次性列加工仍属于 dataset_transform；这里请求的是保存拟合参数供后续回放的预处理。"
    ),
    INTENT_FEATURE_FACTORY: (
        "用户明确要求把当前任务内的流水或征信明细，按实体和逐行观察时点生成多窗口特征宽表；"
        "先核对两张来源表、时间、金额单位和覆盖声明并提交审阅，缺口径先澄清。"
        "不是临时问数、普通列派生或训练模型；讨论、否定和提问不发起计算。"
    ),
    INTENT_NONE: "语义不清、相互冲突、超出允许范围，或没有明确请求。",
    INTENT_CURRENT_WORKFLOW: (
        "回答或继续当前任务已经展示的设置、材料、字段、角色、参数或步骤；"
        "不是另起一个数据、策略、问数或风险分析请求。"
    ),
    INTENT_RISK_PROFITABILITY: "选择风险收益测算，关注收入、成本、利润或经济性拆解。",
    INTENT_RISK_VTG_TERMINAL: "选择 VTG 终值与年化不良风险分析。",
    INTENT_RISK_STANDARD_VINTAGE: "选择标准 Vintage 账龄、迁徙或不良表现分析。",
    INTENT_ADHOC_QUERY: (
        "针对当前数据提出临时分组、筛选、计数、均值、比例、坏率等问数请求。"
    ),
    INTENT_DATASET_TRANSFORM: (
        "要求改变当前数据，如删列、改名、填补、类型转换、筛行、派生或去重。"
        "也包括明确字段的首尾空白/大小写清理，以及仅删完全重复行并报告、保留同键冲突。"
    ),
    INTENT_DATASET_EXPORT: "要求下载或导出当前原始数据集；不是导出报告或分析结果。",
    INTENT_DATASET_ANALYSIS: (
        "要求生成当前数据的概况、目标分布、缺失、字段分布或相关性诊断。"
    ),
    INTENT_DATASET_JOIN: (
        "仅在 data_join 任务且当前至少有两张可用数据表时，开始或继续当前数据拼接探索："
        "读取可用表的结构、提出申请主表/特征表角色与目标列建议，并停在人工确认门；"
        "它不授权执行最终拼接，也不属于其他任务的数据处理请求。"
    ),
    INTENT_STRATEGY_SAMPLE_BINDING: (
        "仅在 strategy 任务且上下文给出唯一可绑定样本与唯一二元目标候选时，"
        "用户明确要求把该现有材料绑定为当前策略样本，并确认该目标/坏样本字段；"
        "只更新受认证的 DataWorkspace 绑定，不创建策略计划，不推断坏样本取值、"
        "缺失标签政策、人群、分区、时间窗或成熟度。"
    ),
    INTENT_STRATEGY_WORKFLOW: (
        "在策略任务中发起策略设计、挖掘、回测、比较、监控、证据、独立业务上下文绑定或交付工作流。"
    ),
    INTENT_ADHOC_CONFIRM: "明确接受当前待确认的问数口径并授权执行。",
    INTENT_ADHOC_REJECT: "明确取消、拒绝或停止当前待确认的问数口径。",
    INTENT_ADHOC_REVISE: "明确修改当前待确认的问数分组、指标、筛选、月份或排序口径。",
    INTENT_SQL_QUERY: (
        "要求从已配置的 SQL 数据源取一份新数据到当前任务；只起草待确认查询，"
        "不是对当前已加载数据的问数，也不授权执行。"
    ),
    INTENT_MONITORING_SCHEDULE: (
        "要求定期自动监控已有模型或策略（多久一次、从何时开始、通知谁）；"
        "只填写待确认的监控表单，不是立即运行一次监控。"
    ),
    INTENT_MODEL_DIAGNOSTIC: (
        "仅在 modeling 任务中，用户直接要求对已有实验做特征 CSI 月度趋势或同一个模型的分群表现诊断；"
        "先编译来源和口径并提交审阅，不授权训练、校准、采纳或生产验收。讨论、否定和问题不发起诊断。"
    ),
}

_FIELDS = (
    "intent",
    "evidence_quote",
    "reason",
    "confidence",
    "is_question",
    "is_conditional",
    "requests_change",
    "withholds_action",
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


@dataclass(frozen=True)
class SemanticIntentDecision:
    accepted: bool
    intent: str
    reason: str
    confidence: str
    route_evidence_quote: str
    review_evidence_quote: str
    is_question: bool
    is_conditional: bool
    requests_change: bool
    withholds_action: bool
    failure_code: str | None = None
    diagnostics: dict | None = dataclass_field(default=None, compare=False)

    def as_metadata(self) -> dict[str, object]:
        return {
            "intent": self.intent,
            "reason": self.reason,
            "confidence": self.confidence,
            "route_evidence_quote": self.route_evidence_quote,
            "review_evidence_quote": self.review_evidence_quote,
            **(
                {"semantic_diagnostics": safe}
                if (safe := sanitize_diagnostics(self.diagnostics))
                else {}
            ),
            **(
                {"failure_code": self.failure_code}
                if self.failure_code is not None
                else {}
            ),
        }


@dataclass(frozen=True)
class _PassResult:
    intent: str
    evidence_quote: str
    reason: str
    confidence: str
    is_question: bool
    is_conditional: bool
    requests_change: bool
    withholds_action: bool


@dataclass(frozen=True)
class _ParseOutcome:
    result: _PassResult | None
    failure_code: str | None
    parsed_object: dict[str, object] | None
    diagnostics: dict | None = dataclass_field(default=None, compare=False)


@dataclass(frozen=True)
class _PassAttempt:
    result: _PassResult | None
    failure_code: str | None
    diagnostics: dict | None = dataclass_field(default=None, compare=False)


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
    first_attempt = _invoke_and_parse(
        client,
        system_prompt=RISK_INTAKE_INTENT_ROUTER_SYS if risk_intake else TOP_LEVEL_INTENT_ROUTER_SYS,
        user_prompt=prompt,
        schema=schema,
        caller="semantic_intent_router",
        instruction=instruction,
        allowed=allowed,
    )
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
    second_attempt = _invoke_and_parse(
        client,
        system_prompt=RISK_INTAKE_INTENT_REVIEW_SYS if risk_intake else TOP_LEVEL_INTENT_REVIEW_SYS,
        user_prompt=prompt,
        schema=schema,
        caller="semantic_intent_reviewer",
        instruction=instruction,
        allowed=allowed,
    )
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
    if first.intent != second.intent:
        return _failed_decision(
            "两遍语义意图判断不一致，已保持当前状态。",
            failure_code="semantic_intent_pass_disagreement",
            diagnostics=diagnostic(
                "intent",
                failure_code="semantic_intent_pass_disagreement",
                passes=[first_attempt.diagnostics, second_attempt.diagnostics],
            ),
        )
    passes_safe = _pass_is_safe(first) and _pass_is_safe(second)
    next_kind = _RISK_ANALYSIS_KINDS.get(first.intent)
    switching = risk_intake and next_kind is not None and next_kind != context["analysis_kind"]
    switch_evidence = None
    if risk_intake and next_kind:
        switch_evidence = explicit_risk_switch_evidence(
            instruction, context["analysis_kind"], next_kind, first.evidence_quote, second.evidence_quote,
        )
        if switch_evidence == "replaced_current":
            passes_safe = all(p.confidence == "high" and not (p.is_question or p.is_conditional)
                              for p in (first, second))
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


def _schema(allowed: Sequence[str]) -> dict:
    return {
        "name": "top_level_semantic_intent",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "intent": {"type": "string", "enum": list(allowed)},
                "evidence_quote": {"type": "string"},
                "reason": {"type": "string"},
                "confidence": {
                    "type": "string",
                    "enum": ["high", "medium", "low"],
                },
                "is_question": {"type": "boolean"},
                "is_conditional": {"type": "boolean"},
                "requests_change": {"type": "boolean"},
                "withholds_action": {"type": "boolean"},
            },
            "required": list(_FIELDS),
            "additionalProperties": False,
        },
    }


def _invoke_and_parse(
    client,
    *,
    system_prompt,
    user_prompt: str,
    schema: dict,
    caller: str,
    instruction: str,
    allowed: Sequence[str],
) -> _PassAttempt:
    attempts = []
    repair_status = "not_attempted"

    def finish(result=None, failure_code=None):
        return _PassAttempt(
            result=result,
            failure_code=failure_code,
            diagnostics={
                "stage": caller,
                "failure_code": failure_code,
                "repair_status": repair_status,
                "attempts": attempts,
            },
        )

    try:
        raw = client.complete(
            system_prompt=system_prompt.text,
            user_prompt=user_prompt,
            temperature=0.0,
            response_format={"type": "json_object"},
            json_schema=schema,
            max_tokens=_MAX_COMPLETION_TOKENS,
            stream=False,
            caller=caller,
            prompt_name=system_prompt.name,
            prompt_version=system_prompt.version,
        )
    except Exception:
        return finish(result=None, failure_code="request_failed")

    outcome = _parse(raw, instruction=instruction, allowed=allowed)
    attempts.append({"stage": caller, **(outcome.diagnostics or {})})
    if outcome.result is not None:
        return finish(result=outcome.result, failure_code=None)
    if outcome.parsed_object is None or not _repairable_object(
        outcome.parsed_object,
        allowed=allowed,
    ):
        return finish(result=None, failure_code=outcome.failure_code)

    repair_status = "failed"
    try:
        repair_prompt = _repair_prompt(
            user_prompt=user_prompt,
            first_pass=outcome.parsed_object,
            failure_code=outcome.failure_code or "invalid_object",
            instruction=instruction,
        )
    except (TypeError, ValueError):
        return finish(result=None, failure_code="repair_context_invalid")
    try:
        repaired_raw = client.complete(
            system_prompt=TOP_LEVEL_INTENT_REPAIR_SYS.text,
            user_prompt=repair_prompt,
            temperature=0.0,
            response_format={"type": "json_object"},
            json_schema=schema,
            max_tokens=_MAX_COMPLETION_TOKENS,
            stream=False,
            caller=f"{caller}_repair",
            prompt_name=TOP_LEVEL_INTENT_REPAIR_SYS.name,
            prompt_version=TOP_LEVEL_INTENT_REPAIR_SYS.version,
        )
    except Exception:
        return finish(result=None, failure_code="repair_request_failed")
    repaired = _parse(
        repaired_raw,
        instruction=instruction,
        allowed=allowed,
    )
    attempts.append({"stage": f"{caller}_repair", **(repaired.diagnostics or {})})
    if repaired.result is None:
        return finish(
            result=None,
            failure_code=f"repair_{repaired.failure_code or 'invalid'}",
        )
    if not _repair_preserves_bounded_semantics(
        outcome.parsed_object,
        repaired.result,
        instruction=instruction,
    ):
        return finish(result=None, failure_code="repair_semantic_drift")
    repair_status = "succeeded"
    return finish(result=repaired.result, failure_code=None)


class _DuplicateKeyError(ValueError):
    pass


def _reject_nonstandard_json_constant(value: str):
    raise ValueError(f"non-standard JSON constant: {value}")


def _parse(raw, *, instruction: str, allowed: Sequence[str]) -> _ParseOutcome:
    def failure(code, *, parsed_object=None, error=None):
        return _parse_failure(
            code,
            parsed_object=parsed_object,
            diagnostics={
                **response_shape(raw),
                **json_error_shape(error),
                "failure_code": code,
                "parse_valid": False,
                "decision": decision_fields(parsed_object, instruction),
            },
        )

    if not isinstance(raw, str):
        return failure("non_text")
    if not raw.strip():
        return failure("empty_response")

    def unique_object(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise _DuplicateKeyError
            value[key] = item
        return value

    def load(text):
        return json.loads(
            text,
            object_pairs_hook=unique_object,
            parse_constant=_reject_nonstandard_json_constant,
        )

    # Only the wrapper is forgiven (code fence, <think> block, a line of prose
    # around exactly one object). Every field check below still applies, so a
    # weak local model that fences its JSON stops stalling the turn without
    # gaining any way to route on looser evidence.
    wrapper_stripped = False
    try:
        try:
            data = load(raw.strip())
        except _DuplicateKeyError:
            raise
        except (TypeError, ValueError) as exc:
            sole_object = extract_sole_json_object(raw)
            if sole_object is None or sole_object == raw.strip():
                return failure("non_json", error=exc)
            data = load(sole_object)
            wrapper_stripped = True
    except _DuplicateKeyError:
        return failure("duplicate_key")
    except (TypeError, ValueError) as exc:
        return failure("non_json", error=exc)
    if not isinstance(data, dict):
        return failure("non_object")
    missing = set(_FIELDS) - set(data)
    if missing:
        return failure("missing_fields", parsed_object=data)
    extra = set(data) - set(_FIELDS)
    if extra:
        return failure("extra_fields", parsed_object=data)
    flags = (
        data["is_question"],
        data["is_conditional"],
        data["requests_change"],
        data["withholds_action"],
    )
    if not isinstance(data["intent"], str):
        return failure("invalid_intent_type", parsed_object=data)
    if data["intent"] not in allowed:
        return failure("invalid_intent", parsed_object=data)
    if not isinstance(data["evidence_quote"], str):
        return failure("invalid_evidence_quote_type", parsed_object=data)
    if not data["evidence_quote"].strip():
        return failure("empty_evidence_quote", parsed_object=data)
    if data["evidence_quote"] not in instruction:
        return failure(
            "evidence_quote_not_in_instruction",
            parsed_object=data,
        )
    if not isinstance(data["reason"], str):
        return failure("invalid_reason_type", parsed_object=data)
    if not isinstance(data["confidence"], str):
        return failure("invalid_confidence_type", parsed_object=data)
    if data["confidence"] not in {"high", "medium", "low"}:
        return failure("invalid_confidence", parsed_object=data)
    if any(type(flag) is not bool for flag in flags):
        return failure("invalid_flag_type", parsed_object=data)
    return _ParseOutcome(
        result=_PassResult(
            intent=data["intent"],
            evidence_quote=data["evidence_quote"],
            reason=data["reason"],
            confidence=data["confidence"],
            is_question=flags[0],
            is_conditional=flags[1],
            requests_change=flags[2],
            withholds_action=flags[3],
        ),
        failure_code=None,
        parsed_object=data,
        diagnostics={
            **response_shape(raw),
            "failure_code": None,
            "parse_valid": True,
            "wrapper_stripped": wrapper_stripped,
            "decision": decision_fields(data, instruction),
        },
    )


def _parse_failure(
    failure_code: str,
    *,
    parsed_object: dict[str, object] | None = None,
    diagnostics: dict | None = None,
) -> _ParseOutcome:
    return _ParseOutcome(
        result=None,
        failure_code=failure_code,
        parsed_object=parsed_object,
        diagnostics=diagnostics,
    )


def _repairable_object(
    first_pass: Mapping[str, object],
    *,
    allowed: Sequence[str],
) -> bool:
    """Never ask a repair call to invent the operative intent."""

    intent = first_pass.get("intent")
    if not isinstance(intent, str) or intent not in allowed:
        return False
    if _normalizable_confidence(first_pass.get("confidence")) is None:
        return False
    return all(
        _normalizable_bool(first_pass.get(field)) is not None
        for field in (
            "is_question",
            "is_conditional",
            "requests_change",
            "withholds_action",
        )
    )


def _repair_prompt(
    *,
    user_prompt: str,
    first_pass: Mapping[str, object],
    failure_code: str,
    instruction: str,
) -> str:
    """Build a data-only normalization request without forwarding extra fields."""

    original_request = json.loads(
        user_prompt,
        parse_constant=_reject_nonstandard_json_constant,
    )
    if not isinstance(original_request, dict):
        raise ValueError("semantic intent request must be an object")
    intent = first_pass.get("intent")
    confidence = _normalizable_confidence(first_pass.get("confidence"))
    normalized_flags = {
        field: _normalizable_bool(first_pass.get(field))
        for field in (
            "is_question",
            "is_conditional",
            "requests_change",
            "withholds_action",
        )
    }
    if not isinstance(intent, str) or confidence is None or any(
        value is None for value in normalized_flags.values()
    ):
        raise ValueError("semantic intent response is not safely normalizable")
    first_pass_fields: dict[str, object] = {
        "intent": intent,
        "confidence": confidence,
        **normalized_flags,
    }
    quote = first_pass.get("evidence_quote")
    if isinstance(quote, str) and quote.strip() and quote in instruction:
        first_pass_fields["evidence_quote"] = quote
    from marvis.llm_outbound_intent import semantic_intent_repair_prompt

    return semantic_intent_repair_prompt(
        user_prompt, fields=first_pass_fields, failure_code=failure_code,
        had_unexpected_fields=bool(set(first_pass) - set(_FIELDS)),
    )


def _repair_preserves_bounded_semantics(
    first_pass: Mapping[str, object],
    repaired: _PassResult,
    *,
    instruction: str,
) -> bool:
    if repaired.intent != first_pass.get("intent"):
        return False
    original_quote = first_pass.get("evidence_quote")
    if (
        isinstance(original_quote, str)
        and original_quote.strip()
        and original_quote in instruction
        and repaired.evidence_quote != original_quote
    ):
        return False
    original_confidence = _normalizable_confidence(
        first_pass.get("confidence")
    )
    if original_confidence is None or repaired.confidence != original_confidence:
        return False
    for field in (
        "is_question",
        "is_conditional",
        "requests_change",
        "withholds_action",
    ):
        original = _normalizable_bool(first_pass.get(field))
        if original is None or getattr(repaired, field) is not original:
            return False
    return True


def _normalizable_confidence(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized if normalized in {"high", "medium", "low"} else None


def _normalizable_bool(value: object) -> bool | None:
    if type(value) is bool:
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == "true":
            return True
        if normalized == "false":
            return False
    return None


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
