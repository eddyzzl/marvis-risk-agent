"""Point-in-time behavioral alerts and observed holdout counts for servicing."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import math
from numbers import Integral, Real
from typing import Annotated, Any, Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from marvis.data.direction import ScoreDirection
from marvis.decision_twin._canonical import iso_z, parse_datetime, utc_datetime
from marvis.packs.strategy.dsl import canonicalize_expression
from marvis.packs.strategy.evaluator import evaluate_expression_frame
from marvis.packs.strategy.input_validation import expression_fields

Name = Annotated[str, StringConstraints(min_length=1, max_length=256, pattern=r"\S")]
Basis = Annotated[str, StringConstraints(min_length=1, max_length=512, pattern=r"\S")]


class _Declaration(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class BehaviorRule(_Declaration):
    rule_id: Name
    condition: dict[str, Any]

    @field_validator("condition")
    @classmethod
    def valid_expression(cls, value):
        return canonicalize_expression(value)


class WarningEvaluation(_Declaration):
    split_col: Name
    evaluation_value: Name
    label_col: Name
    bad_value: Literal[0, 1]
    label_source: Basis
    mature_at_col: Name
    label_known_at_col: Name
    as_of: str

    @field_validator("bad_value", mode="before")
    @classmethod
    def integer_label(cls, value):
        if type(value) is not int:
            raise ValueError("bad_value must be integer 0 or 1")
        return value


class EarlyWarningRequest(_Declaration):
    account_col: Name
    observation_at_col: Name
    known_at_col: Name
    availability_basis: Basis
    score_col: Name
    score_source: Basis
    score_direction: ScoreDirection
    threshold: float
    rules: list[BehaviorRule] = Field(min_length=1, max_length=100)
    evaluation: WarningEvaluation | None = None

    @property
    def predictor_columns(self) -> set[str]:
        return {self.score_col}.union(*(expression_fields(rule.condition) for rule in self.rules))

    @property
    def required_columns(self) -> set[str]:
        fields = self.predictor_columns | {self.account_col, self.observation_at_col, self.known_at_col}
        if e := self.evaluation:
            fields.update([e.split_col, e.label_col, e.mature_at_col, e.label_known_at_col])
        return fields

    @model_validator(mode="after")
    def validate_roles(self):
        ids = [r.rule_id for r in self.rules]
        if len(set(ids)) != len(ids) or "score_threshold" in ids:
            raise ValueError("each warning reason must have a distinct identifier")
        reserved = [self.account_col, self.observation_at_col, self.known_at_col]
        if self.evaluation:
            e = self.evaluation
            reserved.extend([e.split_col, e.label_col, e.mature_at_col, e.label_known_at_col])
        if len(set(reserved)) != len(reserved):
            raise ValueError("identity, time, outcome and split columns must be distinct")
        if self.predictor_columns.intersection(reserved):
            raise ValueError("warning predictors must be separate from identity, time and evaluation columns")
        return self


def _instant(value, field):
    if pd.isna(value):
        return None
    if isinstance(value, datetime):
        return utc_datetime(value, field)
    return parse_datetime(value, field)


def _rule_decisions(frame, node):
    """Preserve unknown comparisons through AND/OR/quorum and negation."""
    op = node["op"]
    if op == "not":
        return ~_rule_decisions(frame, node["arg"])
    if op in {"and", "or", "n_of_k"}:
        parts = pd.concat([_rule_decisions(frame, arg) for arg in node["args"]], axis=1)
        required = {"and": len(node["args"]), "or": 1}.get(op, node.get("n"))
        hits = parts.fillna(False).sum(axis=1)
        possible = hits + parts.isna().sum(axis=1)
        return (hits >= required).astype("boolean").mask((hits < required) & (possible >= required))
    values = evaluate_expression_frame(frame, node).astype("boolean")
    if node.get("missing") == "no_match":
        values = values.mask(frame[node["field"]].isna())
    return values


def _outcome_counts(frame, observed, rows, contract):
    cutoff = parse_datetime(contract.as_of, "as_of")
    counts = dict.fromkeys(("selected", "mature_labeled", "unknown_prediction", "true_positive",
                            "false_positive", "true_negative", "false_negative"), 0)
    for pos in frame.index[frame[contract.split_col].eq(contract.evaluation_value).fillna(False)]:
        counts["selected"] += 1
        end = _instant(frame.at[pos, contract.mature_at_col], "mature_at")
        seen = _instant(frame.at[pos, contract.label_known_at_col], "label_known_at")
        if end is not None and (end <= observed[pos] or (seen is not None and seen < end)):
            raise ValueError("outcomes must mature after observation and be available at or after maturity")
        if end is None or seen is None or seen > cutoff:
            continue
        label = frame.at[pos, contract.label_col]
        if pd.isna(label):
            continue
        if isinstance(label, bool) or not isinstance(label, Real) or label not in (0, 1):
            raise ValueError("observed labels must be binary 0/1")
        counts["mature_labeled"] += 1
        status = rows[pos]["status"]
        if status == "unknown":
            counts["unknown_prediction"] += 1
        elif status == "alert":
            counts["true_positive" if label == contract.bad_value else "false_positive"] += 1
        else:
            counts["false_negative" if label == contract.bad_value else "true_negative"] += 1
    tp, fp, fn = (counts[key] for key in ("true_positive", "false_positive", "false_negative"))
    mature = counts["mature_labeled"]
    return {**counts, "precision": tp / (tp + fp) if tp + fp else None,
            "recall_among_decided": tp / (tp + fn) if tp + fn else None,
            "decision_coverage": (mature - counts["unknown_prediction"]) / mature if mature else None}


def assess_early_warnings(frame: pd.DataFrame, declaration: dict) -> dict:
    contract = EarlyWarningRequest.model_validate(declaration)
    if not frame.columns.is_unique or contract.required_columns.difference(frame.columns) or frame.empty:
        raise ValueError("a nonempty snapshot with unique columns and all declared fields is required")
    frame = frame.reset_index(drop=True)
    observed = [_instant(value, "observation_at") for value in frame[contract.observation_at_col]]
    if None in observed:
        raise ValueError("each snapshot requires its observation time")
    accounts = frame[contract.account_col].tolist()
    for account in accounts:
        if isinstance(account, bool) or not (isinstance(account, Integral) or isinstance(account, str) and account.strip()):
            raise ValueError("account identity must be a nonempty string or integer")
    if len(set(zip(accounts, observed))) != len(frame):
        raise ValueError("duplicate account and observation time")
    known = [_instant(value, "known_at") for value in frame[contract.known_at_col]]
    visible = [stamp is not None and stamp <= obs for stamp, obs in zip(known, observed)]
    data = frame.loc[visible]
    scores = data[contract.score_col].dropna()
    if any(not isinstance(v, Real) or isinstance(v, bool) or not math.isfinite(v) for v in scores):
        raise ValueError("observed behavior scores must be finite numbers")
    signals = pd.DataFrame(index=frame.index)
    score_hits = scores >= contract.threshold if contract.score_direction == "higher_is_riskier" else scores <= contract.threshold
    signals["score_threshold"] = score_hits.astype("boolean")
    for rule in contract.rules:
        signals[rule.rule_id] = _rule_decisions(data, rule.condition)
    rows = []
    for pos, values in enumerate(signals.itertuples(index=False, name=None)):
        hits = [name for name, value in zip(signals, values) if pd.notna(value) and value]
        unknown = [name for name, value in zip(signals, values) if pd.isna(value)]
        rows.append({"source_row_position": pos, "account": accounts[pos], "observation_at": iso_z(observed[pos]),
                     "status": "alert" if hits else "unknown" if unknown else "clear",
                     "snapshot_available": visible[pos], "reasons": hits, "unknown_signals": unknown})
    counts = Counter(row["status"] for row in rows)
    return {"rows": rows, "counts": {k: counts[k] for k in ("alert", "clear", "unknown")},
            "evaluation": (_outcome_counts(frame, observed, rows, contract.evaluation)
                           if contract.evaluation else None)}
