"""Compare reviewed limit policies on one account snapshot without changing accounts."""

from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
from numbers import Integral
from typing import Annotated, Literal

import pandas as pd
from pydantic import Field, field_validator, model_validator

from marvis.collection.contracts import Contract, CurrencyUnit, Minor
from marvis.decision_twin._canonical import iso_z, parse_datetime, utc_datetime
from marvis.packs.strategy.dsl import canonicalize_expression
from marvis.packs.strategy.errors import StrategyError
from marvis.packs.strategy.evaluator import evaluate_expression
from marvis.packs.strategy.input_validation import expression_fields
from marvis.risk_context.feature_factory_inputs import exact_amount, timestamp_us, typed_identity


Name = Annotated[str, Field(min_length=1, max_length=128, pattern=r"\S")]
Basis = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]
Probability = Annotated[float, Field(ge=0, le=1)]


def _instant(value):
    # The underlying source and declaration must both specify an offset.
    # Validate precision before normalizing: datetime.fromisoformat truncates.
    timestamp_us(value, "UTC")
    if isinstance(value, datetime):
        return utc_datetime(value, "source time")
    return parse_datetime(value, "source time")


class LimitRule(Contract):
    rule_id: Name
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    condition: dict
    target_limit_minor: Minor | None = None
    target_limit_col: Name | None = None

    @field_validator("condition")
    @classmethod
    def typed_condition(cls, value):
        return canonicalize_expression(value)

    @model_validator(mode="after")
    def one_target(self):
        if (self.target_limit_minor is None) == (self.target_limit_col is None):
            raise ValueError("each rule needs exactly one limit target")
        return self


class RateColumn(Contract):
    column: Name


class LimitRiskScenario(Contract):
    basis: Basis
    pd_horizon_months: int = Field(gt=0, le=600)
    pd: Probability | RateColumn
    lgd: Probability | RateColumn
    utilization: Probability | RateColumn


class LimitAdjustmentRequest(Contract):
    schema_version: Literal["post-loan-limit-request.v1"] = "post-loan-limit-request.v1"
    account_col: Name
    observation_at_col: Name
    known_at_col: Name
    observation_at: str
    availability_basis: Basis
    currency_col: Name
    current_limit_col: Name
    used_balance_col: Name
    amount_unit: Literal["minor", "major"]
    currency_units: list[CurrencyUnit] = Field(min_length=1, max_length=128)
    rules: list[LimitRule] = Field(min_length=1, max_length=128)
    balance_floor_policy: Literal["exclude", "floor_at_balance"]
    risk_scenario: LimitRiskScenario | None = None

    @field_validator("observation_at")
    @classmethod
    def normalize_as_of(cls, value):
        return iso_z(_instant(value))

    @model_validator(mode="after")
    def distinct_bindings(self):
        currencies = {unit.currency for unit in self.currency_units}
        if len(currencies) != len(self.currency_units):
            raise ValueError("one unit declaration per currency is required")
        if len({rule.rule_id for rule in self.rules}) != len(self.rules):
            raise ValueError("rule IDs must be unique")
        if any(rule.currency not in currencies for rule in self.rules):
            raise ValueError("rule target currency has no declared unit")
        if self.current_limit_col == self.used_balance_col:
            raise ValueError("current limit and used balance require distinct columns")
        return self

    @property
    def required_columns(self) -> set[str]:
        fields = {self.account_col, self.observation_at_col, self.known_at_col,
                  self.current_limit_col, self.used_balance_col, self.currency_col}
        for rule in self.rules:
            fields.update(expression_fields(rule.condition))
            if rule.target_limit_col is not None:
                fields.add(rule.target_limit_col)
        if scenario := self.risk_scenario:
            for rate in (scenario.pd, scenario.lgd, scenario.utilization):
                if isinstance(rate, RateColumn):
                    fields.add(rate.column)
        return fields


def _minor(value, exponent):
    """Return exact integral minor units, rejecting binary floating-point money."""
    if isinstance(value, str):
        if len(value) > 100:
            raise ValueError("amount too long")
        value = Decimal(value)
    elif isinstance(value, Integral) and not isinstance(value, bool):
        value = int(value)
    amount = exact_amount(value, exponent)
    if amount is None or amount < 0 or amount > Decimal(10**15).scaleb(-exponent):
        raise ValueError("invalid amount")
    return int(amount.scaleb(exponent))


def _rate(declared, row):
    value = row[declared.column] if isinstance(declared, RateColumn) else declared
    if isinstance(value, bool) or len(str(value)) > 100:
        raise ValueError("invalid rate")
    rate = Decimal(str(value))
    if not rate.is_finite() or not 0 <= rate <= 1 or rate.as_tuple().exponent < -18:
        raise ValueError("invalid rate")
    return rate


def _risk_values(scenario, row, current, candidate, used):
    pd_value, lgd, utilization = (_rate(value, row) for value in (
        scenario.pd, scenario.lgd, scenario.utilization))
    # limit_metrics' limit x utilization, but an existing account has already
    # drawn ``used``: exposure at default cannot fall below that balance, or a
    # cut to a limit the borrower has already used would show a false EL drop.
    # Decimals keep a one-minor-unit move through aggregation.
    current_ead = max(Decimal(used), current * utilization)
    candidate_ead = max(Decimal(used), candidate * utilization)
    current_loss, candidate_loss = current_ead * pd_value * lgd, candidate_ead * pd_value * lgd
    return {"current_ead_minor": current_ead, "candidate_ead_minor": candidate_ead,
            "delta_ead_minor": candidate_ead - current_ead,
            "current_el_minor": current_loss, "candidate_el_minor": candidate_loss,
            "delta_el_minor": candidate_loss - current_loss}


def _assess(row, request, exponents, by_currency, as_of):
    try:
        known_at = _instant(row[request.known_at_col])
    except (TypeError, ValueError, OverflowError):
        return {"status": "excluded", "reason": "known_time_invalid"}
    if known_at > as_of:
        return {"status": "excluded", "reason": "not_known_at_observation"}
    currency = row[request.currency_col]
    if not isinstance(currency, str) or currency not in exponents:
        return {"status": "excluded", "reason": "currency_undeclared"}
    result = {"currency": currency, "status": "excluded"}
    exponent = exponents[currency] if request.amount_unit == "major" else 0
    for name, col in (("current_limit_minor", request.current_limit_col),
                      ("used_balance_minor", request.used_balance_col)):
        try:
            result[name] = _minor(row[col], exponent)
        except (TypeError, ValueError, InvalidOperation):
            return {**result, "reason": f"{name}_invalid"}
    current = result["current_limit_minor"]
    used = result["used_balance_minor"]
    if used > current:
        return {**result, "reason": "current_limit_below_balance"}
    result["current_available_minor"] = current - used
    target = current
    reason = "no_matching_rule"
    for rule in by_currency.get(currency, []):
        try:
            matched = evaluate_expression(row, rule.condition)
        except StrategyError:
            return {**result, "rule_id": rule.rule_id, "reason": "condition_value_invalid"}
        if matched:
            result["rule_id"] = rule.rule_id
            try:
                target = (_minor(row[rule.target_limit_col], exponent)
                          if rule.target_limit_col is not None else rule.target_limit_minor)
            except (TypeError, ValueError, InvalidOperation):
                return {**result, "reason": "target_limit_invalid"}
            result["requested_target_minor"] = target
            reason = "matched_rule"
            break
    if target < used:
        if request.balance_floor_policy == "exclude":
            return {**result, "reason": "target_below_balance"}
        target = used
        reason = "floored_at_balance"
    delta = target - current
    result.update(status="increase" if delta > 0 else "decrease" if delta < 0 else "unchanged",
                  reason=reason, candidate_limit_minor=target, candidate_available_minor=target - used,
                  delta_limit_minor=delta)
    if request.risk_scenario is not None:
        try:
            result["risk"] = _risk_values(request.risk_scenario, row, current, target, used)
        except (ValueError, InvalidOperation):
            result["risk_unavailable_reason"] = "invalid_or_missing_rate"
    return result


_MONEY_TOTALS = ("current_limit_minor", "used_balance_minor", "current_available_minor",
                 "candidate_limit_minor", "candidate_available_minor", "delta_limit_minor")


def _group_summary(rows, unit, scenario):
    comparable = [row for row in rows if row["status"] != "excluded"]
    counts = Counter(row["status"] for row in rows)
    totals = {key: sum(row[key] for row in comparable) for key in _MONEY_TOTALS} if comparable else None
    if totals is not None:
        totals["increase_amount_minor"] = sum(max(row["delta_limit_minor"], 0) for row in comparable)
        totals["decrease_amount_minor"] = sum(max(-row["delta_limit_minor"], 0) for row in comparable)
    summary = {"unit": unit.model_dump(), "counts": dict(counts), "comparable_accounts": len(comparable),
               "adjusted_accounts": counts["increase"] + counts["decrease"], "paired_totals": totals}
    if scenario is not None:
        covered = [row["risk"] for row in comparable if "risk" in row]
        summary["risk"] = {"covered_accounts": len(covered), "unavailable_accounts": len(comparable) - len(covered),
                           "totals": {k: format(sum(item[k] for item in covered), "f")
                                      for k in covered[0]} if covered else None}
    return summary


def assess_limit_adjustments(frame: pd.DataFrame, declaration: LimitAdjustmentRequest | dict) -> dict:
    """Evaluate one reviewed snapshot; callers bind source version, task and review."""
    if isinstance(declaration, LimitAdjustmentRequest):
        declaration = declaration.model_dump()
    request = LimitAdjustmentRequest.model_validate(declaration)
    fields = sorted(request.required_columns)
    if not frame.columns.is_unique or not set(fields).issubset(frame.columns):
        raise StrategyError("limit assessment requires unique, present source columns")
    as_of = _instant(request.observation_at)
    exponents = {unit.currency: unit.minor_unit_exponent for unit in request.currency_units}
    by_currency = {}
    for rule in request.rules:
        by_currency.setdefault(rule.currency, []).append(rule)
    seen = set()
    rows = []
    grouped = {unit.currency: [] for unit in request.currency_units}
    with localcontext() as ctx:
        # Money <= 10^15, three rates of up to 18 decimal places each.
        ctx.prec = 96
        for ordinal, values in enumerate(frame[fields].itertuples(index=False, name=None)):
            row = dict(zip(fields, values, strict=True))
            if _instant(row[request.observation_at_col]) != as_of:
                continue
            account = row[request.account_col]
            if isinstance(account, Integral) and not isinstance(account, bool):
                account = int(account)
            _, identity = typed_identity(account)
            if identity in seen:
                raise StrategyError("duplicate account in reviewed limit snapshot")
            seen.add(identity)
            decision = _assess(row, request, exponents, by_currency, as_of)
            record = {"source_position": ordinal, "account_id": account, **decision}
            rows.append(record)
            if "currency" in record:
                grouped[record["currency"]].append(record)
        summaries = [_group_summary(grouped[unit.currency], unit, request.risk_scenario)
                     for unit in request.currency_units]
        for row in rows:
            if "risk" in row:
                row["risk"] = {k: format(v, "f") for k, v in row["risk"].items()}
    if not rows:
        raise StrategyError("no accounts at the reviewed observation time")
    return {
        "schema_version": "post-loan-limit-impact.v1", "observation_at": request.observation_at,
        "declaration_sha256": request.content_hash, "availability_basis": request.availability_basis,
        "availability_assurance": "source_declared", "rules_policy": "first_match_within_currency",
        "balance_floor_policy": request.balance_floor_policy,
        "scenario": request.risk_scenario.model_dump() if request.risk_scenario else None,
        "risk_convention": {
            "ead": "max(used_balance, assigned_limit_times_utilization)",
            "el": "expected_ead_times_pd_times_lgd",
            "unit": "unrounded_minor_units",
            "population": "same_comparable_accounts_with_complete_assumptions",
        } if request.risk_scenario else None,
        "counts": {"source_rows": len(frame), "other_observation_rows": len(frame) - len(rows),
                   "snapshot_accounts": len(rows), "excluded_accounts": sum(r["status"] == "excluded" for r in rows)},
        "rows": rows, "by_currency": summaries,
    }
