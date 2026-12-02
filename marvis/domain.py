from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from pathlib import Path

from marvis.compat import StrEnum
from marvis.business_acceptance import BusinessObjective


class TaskStatus(StrEnum):
    CREATED = "created"
    SCANNED = "scanned"
    RUNNING = "running"
    EXECUTED = "executed"
    COMPUTING_METRICS = "computing_metrics"
    WRITING_ARTIFACTS = "writing_artifacts"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REVIEW_REQUIRED = "review_required"


TASK_STATUS_REASON_USER_CANCELLED = "user_cancelled"
TASK_STATUS_REASON_SERVER_RESTART = "server_restart_while_running"
TASK_TYPE_VALIDATION = "validation"
TASK_TYPE_VALIDATION_BATCH = "validation_batch"
TASK_TYPE_FEATURE_ANALYSIS = "feature_analysis"
TASK_TYPE_DATA_JOIN = "data_join"
TASK_TYPE_MODELING = "modeling"
TASK_TYPE_STRATEGY = "strategy"
TASK_TYPE_VINTAGE = "vintage"
TASK_TYPE_PORTFOLIO = "portfolio"
# Known task types. New capabilities (modeling/strategy/...) must register here
# so _normalize_task_type can keep arbitrary strings out of the database.
VALID_TASK_TYPES = frozenset({
    TASK_TYPE_VALIDATION,
    TASK_TYPE_VALIDATION_BATCH,
    TASK_TYPE_FEATURE_ANALYSIS,
    TASK_TYPE_DATA_JOIN,
    TASK_TYPE_MODELING,
    TASK_TYPE_STRATEGY,
    TASK_TYPE_VINTAGE,
    TASK_TYPE_PORTFOLIO,
})

STRATEGY_ENTRY_MODES = frozenset({"strategy_development", "strategy_analysis"})
STRATEGY_TYPES = frozenset(
    {"approval", "reject", "limit", "pricing", "segmentation"}
)
STRATEGY_OBJECTIVES = frozenset({"", "max_profit", "max_approval"})


class FileRole(StrEnum):
    NOTEBOOK = "notebook"
    SAMPLE = "sample"
    MODEL_PMML = "model_pmml"
    DATA_DICTIONARY = "data_dictionary"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class StrategyProfitInput:
    """Governed business assumptions required by a profit strategy objective.

    The contract is intentionally separate from the strategy Tool's runtime
    ``ProfitParams``: this object belongs to the persisted task boundary and also
    names the EAD/PD columns that make the expected-loss chain reproducible.
    """

    ead_col: str
    pd_col: str
    annual_rate: float
    funding_rate: float
    lgd: float
    operating_cost_per_loan: float
    term_months: int
    currency: str | None = None
    exposure_unit: str = "currency_units"
    assumption_sources: dict[str, str] = field(default_factory=dict)
    exposure_basis: str = "drawn_ead"
    conversion_rate: float | None = None
    utilization_rate: float | None = None
    behavior_response_ref: str | None = None
    default_timing_fraction: float = 0.5
    pd_horizon_months: int | None = None
    monthly_prepayment_rate: float | None = None
    cashflow_utilization_rate: float | None = None

    def to_dict(self):
        payload = asdict(self)
        if self.monthly_prepayment_rate is None:
            payload.pop("monthly_prepayment_rate")
            payload.pop("cashflow_utilization_rate")
        return payload

    def __post_init__(self) -> None:
        object.__setattr__(self, "ead_col", _required_contract_string("ead_col", self.ead_col))
        object.__setattr__(self, "pd_col", _required_contract_string("pd_col", self.pd_col))
        for field_name in ("annual_rate", "funding_rate", "lgd", "default_timing_fraction"):
            object.__setattr__(
                self,
                field_name,
                _bounded_contract_number(field_name, getattr(self, field_name), minimum=0.0, maximum=1.0),
            )
        object.__setattr__(
            self,
            "operating_cost_per_loan",
            _bounded_contract_number(
                "operating_cost_per_loan",
                self.operating_cost_per_loan,
                minimum=0.0,
            ),
        )
        if (
            isinstance(self.term_months, bool)
            or not isinstance(self.term_months, int)
            or self.term_months < 1
        ):
            raise ValueError("term_months must be an integer greater than or equal to 1")
        if self.pd_horizon_months is not None and (
            isinstance(self.pd_horizon_months, bool)
            or not isinstance(self.pd_horizon_months, int)
            or not 1 <= self.pd_horizon_months <= 1200
        ):
            raise ValueError("pd_horizon_months must be an integer between 1 and 1200")
        if self.currency is not None:
            object.__setattr__(self, "currency", _required_contract_string("currency", self.currency))
        if self.exposure_unit not in {"currency_units", "currency_thousands", "currency_millions"}:
            raise ValueError("unsupported exposure unit")
        if self.exposure_basis not in {"drawn_ead", "offered_limit"}:
            raise ValueError("unsupported exposure basis")
        for name in ("conversion_rate", "utilization_rate"):
            if getattr(self, name) is not None:
                object.__setattr__(self, name, _bounded_contract_number(name, getattr(self, name), minimum=0.0, maximum=1.0))
        if self.monthly_prepayment_rate is not None or self.cashflow_utilization_rate is not None:
            from marvis.packs.strategy.profit import validate_profit_timing

            validate_profit_timing(self.default_timing_fraction, self.pd_horizon_months,
                                   self.monthly_prepayment_rate, self.cashflow_utilization_rate)
            if self.term_months > 1200:
                raise ValueError("cashflow term_months must be between 1 and 1200")
            if self.exposure_basis == "drawn_ead" and self.cashflow_utilization_rate != 1:
                raise ValueError("drawn_ead requires cashflow_utilization_rate of 1")
            if self.exposure_basis == "offered_limit" and self.cashflow_utilization_rate != self.utilization_rate:
                raise ValueError("cashflow_utilization_rate must match the declared offered-limit utilization_rate")
        if not isinstance(self.assumption_sources, dict) or any(not isinstance(key, str) or not isinstance(value, str) or not value.strip() for key, value in self.assumption_sources.items()):
            raise ValueError("assumption_sources must map names to explicit source references")
        if self.behavior_response_ref is not None:
            object.__setattr__(self, "behavior_response_ref", _required_contract_string("behavior_response_ref", self.behavior_response_ref))


@dataclass(frozen=True)
class StrategyTaskInput:
    """Persisted business contract for a strategy task.

    Empty objective/constraints are representable so the conversational setup can
    pause for clarification. They are never replaced here with technical defaults.
    ``strategy_input is None`` on ``TaskRecord`` remains distinct: it denotes a
    legacy task created before this governed contract existed.
    """

    entry_mode: str = "strategy_development"
    strategy_type: str = "approval"
    objective: str = ""
    max_bad_rate: float | None = None
    min_approval_rate: float | None = None
    baseline_strategy_id: str | None = None
    profit: StrategyProfitInput | None = None
    business_objective: BusinessObjective | None = None

    def __post_init__(self) -> None:
        if self.entry_mode not in STRATEGY_ENTRY_MODES:
            allowed = ", ".join(sorted(STRATEGY_ENTRY_MODES))
            raise ValueError(f"entry_mode must be one of: {allowed}")
        if self.strategy_type not in STRATEGY_TYPES:
            allowed = ", ".join(sorted(STRATEGY_TYPES))
            raise ValueError(f"strategy_type must be one of: {allowed}")
        if self.objective not in STRATEGY_OBJECTIVES:
            allowed = ", ".join(repr(item) for item in sorted(STRATEGY_OBJECTIVES))
            raise ValueError(f"objective must be one of: {allowed}")
        if self.max_bad_rate is not None:
            object.__setattr__(
                self,
                "max_bad_rate",
                _bounded_contract_number(
                    "max_bad_rate", self.max_bad_rate, minimum=0.0, maximum=1.0
                ),
            )
        if self.min_approval_rate is not None:
            object.__setattr__(
                self,
                "min_approval_rate",
                _bounded_contract_number(
                    "min_approval_rate",
                    self.min_approval_rate,
                    minimum=0.0,
                    maximum=1.0,
                ),
            )
        if self.baseline_strategy_id is not None:
            object.__setattr__(
                self,
                "baseline_strategy_id",
                _required_contract_string("baseline_strategy_id", self.baseline_strategy_id),
            )
        if self.profit is not None and not isinstance(self.profit, StrategyProfitInput):
            raise ValueError("profit must be a StrategyProfitInput or None")
        if self.business_objective is not None and not isinstance(self.business_objective, BusinessObjective):
            raise ValueError("business_objective must be a BusinessObjective or None")


def _required_contract_string(name: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _bounded_contract_number(
    name: str,
    value: object,
    *,
    minimum: float,
    maximum: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    if number < minimum or (maximum is not None and number > maximum):
        if maximum is None:
            raise ValueError(f"{name} must be greater than or equal to {minimum:g}")
        raise ValueError(f"{name} must be between {minimum:g} and {maximum:g}")
    return number


@dataclass(frozen=True)
class TaskCreate:
    model_name: str
    model_version: str
    validator: str
    source_dir: str
    task_type: str = TASK_TYPE_VALIDATION
    algorithm: str = ""
    run_mode: str = "manual"
    # column mappings provided at task-creation time
    target_col: str = "y"
    score_col: str = "pred"
    split_col: str = "split"
    time_col: str = "apply_month"
    feature_columns: list[str] = field(default_factory=list)
    # Modeling recipes the user picked (manual mode multi-select); empty → the agent
    # recommends / modeling_setup defaults. Multi-element → multi-algorithm compare.
    target_type: str = ""
    recipes: list[str] = field(default_factory=list)
    sample_weight_col: str = ""
    # AGT-4 (optional, modeling tasks only): a user/AUTO-supplied minimum OOT KS the
    # final model must clear. None/absent → no success criterion is injected into the
    # plan (the pre-fix behavior); the platform never hard-codes a default threshold.
    oot_ks_min: float | None = None
    # Strategy-only governed business input. None is preserved for legacy tasks;
    # an explicit StrategyTaskInput may itself contain unanswered fields so setup
    # can pause for clarification without inventing business defaults.
    strategy_input: StrategyTaskInput | None = None
    business_objective: BusinessObjective | None = None
    # None denotes an omitted/legacy metric contract; [] is an explicit choice
    # to calculate no optional metrics (FEATURE §2: 选了才算).
    metrics: list[str] | None = None
    # Per-task capability tier (conservative/balanced/aggressive) — controls only the
    # autonomy budget (max_replan_iterations), never effect/determinism/gates/safety.
    # Empty → the driver falls back to the global settings default.
    capability_tier: str = ""
    notebook_path: str | None = None
    sample_path: str | None = None
    pmml_path: str | None = None
    dictionary_path: str | None = None
    report_values: dict[str, str] = field(default_factory=dict)
    woe_weight_mode: str = "frequency"


@dataclass(frozen=True)
class TaskRecord:
    id: str
    model_name: str
    model_version: str
    validator: str
    source_dir: str
    algorithm: str
    run_mode: str
    target_col: str
    score_col: str
    split_col: str
    time_col: str
    feature_columns: list[str]
    notebook_path: str | None
    sample_path: str | None
    pmml_path: str | None
    dictionary_path: str | None
    report_values_revision: int
    status: TaskStatus
    status_message: str
    created_at: str
    updated_at: str
    status_reason_code: str = ""
    task_type: str = TASK_TYPE_VALIDATION
    target_type: str = ""
    recipes: list[str] = field(default_factory=list)
    sample_weight_col: str = ""
    oot_ks_min: float | None = None
    strategy_input: StrategyTaskInput | None = None
    business_objective: BusinessObjective | None = None
    metrics: list[str] | None = None
    capability_tier: str = ""
    validation_workflow_version: int = 0
    woe_weight_mode: str = "frequency"


@dataclass(frozen=True)
class FileArtifact:
    role: FileRole
    path: Path
    size_bytes: int
    sha256: str | None
    risk_notes: list[str] = field(default_factory=list)
