"""Preregister a fixed-sample, two-arm trial with a single outcome per randomization unit."""

import math
from statistics import NormalDist
from typing import Annotated, Literal

from pydantic import Field, model_validator

from marvis.collection.contracts import Hash, Identity
from marvis.decision_twin.batch_contracts import StrictContract

Name = Annotated[str, Field(min_length=1, max_length=160)]
Source = Annotated[str, Field(min_length=1, max_length=500)]


class TrialPolicy(StrictContract):
    strategy_id: Identity
    version: int = Field(ge=1)
    strategy_hash: Hash


class TrialPopulation(StrictContract):
    dataset_id: Identity
    content_hash: Hash
    randomization_unit: Name
    subject_key_col: Name
    decision_id_col: Name
    eligible_col: Name
    primary_member_col: Name
    eligibility_available_at_col: Name
    eligibility_definition: Source

    @model_validator(mode="after")
    def distinct_columns(self):
        fields = (
            self.subject_key_col,
            self.decision_id_col,
            self.eligible_col,
            self.primary_member_col,
            self.eligibility_available_at_col,
        )
        if len(set(fields)) != len(fields):
            raise ValueError("trial population bindings must be distinct")
        return self


class TrialMetric(StrictContract):
    name: Name
    definition: Source
    unit: Name
    kind: Literal["binary", "continuous"]
    improvement: Literal["higher", "lower"]
    measurement_days: int = Field(ge=1, le=3650)
    minimum_detectable_effect: float = Field(gt=0)
    baseline_probability: float | None = Field(default=None, gt=0, lt=1)
    standard_deviation: float | None = Field(default=None, gt=0)
    assumption_source: Source

    @model_validator(mode="after")
    def design_distribution(self):
        if self.kind == "binary":
            if self.baseline_probability is None or self.standard_deviation is not None:
                raise ValueError("binary trial requires baseline_probability")
            alternative = (
                self.baseline_probability
                + (1 if self.improvement == "higher" else -1)
                * self.minimum_detectable_effect
            )
            if not 0 < alternative < 1:
                raise ValueError(
                    "binary alternative probability must be strictly between zero and one"
                )
        elif self.standard_deviation is None or self.baseline_probability is not None:
            raise ValueError("continuous trial requires standard_deviation")
        return self


class TrialAccountingPolicy(StrictContract):
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    minor_unit_exponent: int = Field(ge=0, le=4)
    expected_sources: list[Identity] = Field(min_length=1, max_length=100)
    measurement_days: int = Field(ge=1, le=3650)

    @model_validator(mode="after")
    def unique_sources(self):
        if len(set(self.expected_sources)) != len(self.expected_sources):
            raise ValueError("cashflow sources must be unique")
        return self


class TrialDesign(StrictContract):
    trial_id: Identity
    champion: TrialPolicy
    challenger: TrialPolicy
    population: TrialPopulation
    primary_metric: TrialMetric
    accounting: TrialAccountingPolicy | None = None
    challenger_share: float = Field(gt=0, lt=1)
    two_sided_alpha: float = Field(ge=0.00001, lt=0.5)
    power: float = Field(gt=0.5, lt=0.99999)
    attrition: float = Field(ge=0, lt=1)
    stopping_rule: Literal["fixed_sample_and_complete_measurement_window"]

    @model_validator(mode="after")
    def different_policies(self):
        if (
            self.champion.strategy_id == self.challenger.strategy_id
            or self.champion.strategy_hash == self.challenger.strategy_hash
        ):
            raise ValueError("trial arms require distinct frozen policies")
        if self.primary_metric.name in {"realized_net_cashflow_minor", "realized_profit_minor"}:
            if (
                self.accounting is None
                or self.primary_metric.kind != "continuous"
                or self.primary_metric.unit != "minor_units"
                or self.primary_metric.measurement_days
                != self.accounting.measurement_days
            ):
                raise ValueError(
                    "the cashflow primary endpoint requires a matching predeclared accounting window and unit"
                )
        return self


class TrialApproval(StrictContract):
    design_hash: Hash
    decision: Literal["approve", "reject"]
    reason: Source


class TrialEnrollment(StrictContract):
    design_hash: Hash
    approval_hash: Hash


def sample_plan(design):
    metric = design.primary_metric
    if metric.kind == "binary":
        baseline = metric.baseline_probability
        alternative = (
            baseline
            + (1 if metric.improvement == "higher" else -1)
            * metric.minimum_detectable_effect
        )
        effect = 2 * abs(
            math.asin(math.sqrt(alternative)) - math.asin(math.sqrt(baseline))
        )
        method = "two_sided_normal_cohen_h"
    else:
        effect = metric.minimum_detectable_effect / metric.standard_deviation
        method = "two_sided_normal_standardized_mean"
    normal = NormalDist()
    z = normal.inv_cdf(1 - design.two_sided_alpha / 2) + normal.inv_cdf(design.power)
    share = design.challenger_share
    # Independent-subject two-arm normal approximation. Compensation for repeated
    # records is exact here: each subject supplies only its preregistered primary row.
    if not math.isfinite(effect) or effect <= 0:
        raise ValueError(
            "trial standardized effect is outside the supported numerical range"
        )
    standardized = z / effect
    if not math.isfinite(standardized) or standardized > math.sqrt(2**53):
        raise ValueError(
            "trial design sample target is outside the supported numerical range"
        )
    effective = standardized**2
    targets = {}
    for arm, opposite_share in (("champion", share), ("challenger", 1 - share)):
        count = effective / opposite_share
        if not math.isfinite(count) or count > 2**53:
            raise ValueError(
                "trial design sample target is outside the supported numerical range"
            )
        analyzable = max(2, math.ceil(count))
        targets[arm] = {
            "analyzable_units": analyzable,
            "enrolled_units": math.ceil(analyzable / (1 - design.attrition)),
        }
    return {
        "method": method,
        "approximation": "large_sample_normal",
        "arms": targets,
        "independent_unit": design.population.randomization_unit,
        "primary_member_rule": "one_declared_eligible_decision_per_unit",
        "interim_winner_allowed": False,
    }
