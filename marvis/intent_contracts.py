"""Neutral bounded semantic response contracts and existing top-level catalogue.

The wire fields retain their historical names. A parsed candidate is untrusted;
only the owning scope may validate its state and authorize concrete execution.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dataclass_field
from typing import Callable, Sequence

from marvis.intent_diagnostics import sanitize_diagnostics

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
        "用户要求试设不同的准入阈值或规则，比较各个候选策略下的通过率、坏率及取舍，属于策略试算。"
        "联合多个评分分档以寻找准入候选切分，或比较新旧策略换入、换出的人群（swap set），也属于策略分析。"
        "直接要求开展这些分析即可发起工作流，具体评分字段、分档和策略版本在流程内核对；仅咨询概念或方法不发起。"
        "只按已有分数段、规则或实际决策统计样本中的通过量、坏率等事实，选择 adhoc_query；"
        "仅咨询阈值如何选择、提出假设条件或要求暂缓时，不发起策略试算。"
        "其中包括按截止日整理或更新当前策略项目的现状、历史策略和待补材料。用户可以限定范围，"
        "项目现状整理不要求已有数据集或待办步骤。仅询问现状或整理方法、附条件、暂缓，或同时要求"
        "立即出报告、采纳或部署时，不构成单独整理项目现状的授权。截止日缺失时由策略编译器澄清。"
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



@dataclass(frozen=True)
class SemanticRoutingProtocol:
    scope: str
    router_prompt: object
    reviewer_prompt: object
    repair_prompt: object
    repair_builder: Callable[..., str] | None
    max_completion_tokens: int
    router_caller: str
    reviewer_caller: str
    abstain_action: str = "none"
    propagated_errors: tuple[type[Exception], ...] = ()


@dataclass(frozen=True)
class IndependentPassResult:
    scope: str
    status: str
    first: _PassAttempt
    second: _PassAttempt | None = None
