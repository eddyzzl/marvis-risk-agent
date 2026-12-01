"""Point-in-time, empirical offer response by quoted segment, amount and price."""

from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
import math
from typing import Annotated, Literal

import numpy as np
import pandas as pd
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from scipy.stats import binomtest

from marvis.decision_twin._canonical import content_hash, iso_z, parse_datetime


class _Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, allow_inf_nan=False
    )


Name = Annotated[str, Field(min_length=1, max_length=160)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Ratio = Annotated[float, Field(ge=0, le=1)]
Timestamp = Annotated[
    str, AfterValidator(lambda x: iso_z(parse_datetime(x, "offer timestamp")))
]


class OfferColumns(_Contract):
    offer_id: Name
    entity_id: Name
    offered_at: Name
    features_available_at: Name
    segment: Name
    annual_rate: Name
    offered_limit: Name
    window_complete: Name
    outcome_available_at: Name
    drawn_amount: Name

    @model_validator(mode="after")
    def distinct(self):
        values = self.model_dump().values()
        if len(set(values)) != len(values):
            raise ValueError("offer response columns must be distinct")
        return self


class OfferPartition(_Contract):
    observation_start: Timestamp
    observation_end_exclusive: Timestamp
    knowledge_cutoff: Timestamp

    @model_validator(mode="after")
    def chronological(self):
        start, end, cutoff = [
            parse_datetime(getattr(self, k), k) for k in type(self).model_fields
        ]
        if not start < end <= cutoff:
            raise ValueError("invalid offer observation interval or knowledge cutoff")
        return self


class PriceResponseTrainingRequest(_Contract):
    columns: OfferColumns
    observation_days: int = Field(ge=1, le=3650)
    train: OfferPartition
    validation: OfferPartition
    oot: OfferPartition
    min_offers: int = Field(ge=2)
    min_draws: int = Field(ge=1)
    account_overlap: Literal["disjoint_accounts", "allow_repeat_accounts"]

    @model_validator(mode="after")
    def embargo(self):
        for previous, following in (
            (self.train, self.validation),
            (self.validation, self.oot),
        ):
            if parse_datetime(previous.knowledge_cutoff, "cutoff") > parse_datetime(
                following.observation_start, "start"
            ):
                raise ValueError("subsequent offers precede the prior label cutoff")
        return self


class PriceKnot(_Contract):
    segment: Name
    offered_limit: float = Field(gt=0)
    annual_rate: Ratio
    offers: int = Field(ge=2)
    draws: int = Field(ge=1)
    mean_utilization_if_drawn: float = Field(gt=0, le=1)


class PriceResponseModel(_Contract):
    schema_version: Literal["strategy.offer-response-model.v1"]
    features: OfferColumns
    train: OfferPartition
    training_data_hash: Digest
    observation_days: int = Field(ge=1)
    min_offers: int = Field(ge=2)
    min_draws: int = Field(ge=1)
    knots: list[PriceKnot] = Field(min_length=2)

    @model_validator(mode="after")
    def support(self):
        identities = [(k.segment, k.offered_limit, k.annual_rate) for k in self.knots]
        if identities != sorted(set(identities)):
            raise ValueError("price response support must be ordered and unique")
        if any(
            k.offers < self.min_offers or not self.min_draws <= k.draws <= k.offers
            for k in self.knots
        ):
            raise ValueError("invalid price response support counts")
        if any(n < 2 for n in Counter(pair[:2] for pair in identities).values()):
            raise ValueError("each price response curve requires two supported rates")
        return self


class PriceResponseBinding(_Contract):
    model: PriceResponseModel
    model_hash: Digest
    segment_col: Name
    observed_at_col: Name
    features_available_at_col: Name

    @model_validator(mode="after")
    def frozen(self):
        if content_hash(self.model.model_dump()) != self.model_hash:
            raise ValueError("price response model hash mismatch")
        if self.segment_col != self.model.features.segment:
            raise ValueError("price response segment must match the frozen feature")
        return self


def _curves(model):
    curves = defaultdict(list)
    for knot in model.knots:
        curves[(knot.segment, knot.offered_limit)].append(knot)
    return curves


def _response(curves, segment, limit, rate):
    knots = curves.get((segment, limit), ())
    if not knots or rate < knots[0].annual_rate or rate > knots[-1].annual_rate:
        return None
    i = bisect_left(knots, rate, key=lambda k: k.annual_rate)
    right = knots[i]
    left = knots[max(0, i - 1)] if rate != right.annual_rate else right
    w = (
        0.0
        if left is right
        else (rate - left.annual_rate) / (right.annual_rate - left.annual_rate)
    )
    return {
        "draw_probability": (1 - w) * left.draws / left.offers
        + w * right.draws / right.offers,
        "utilization_if_drawn": (1 - w) * left.mean_utilization_if_drawn
        + w * right.mean_utilization_if_drawn,
        "rate_support": [left.annual_rate, right.annual_rate],
        "support_offers": [left.offers, right.offers],
    }


def score_price_response(
    model, *, expected_model_hash, segment, offered_limit, annual_rate
):
    model = PriceResponseModel.model_validate(
        model.model_dump() if isinstance(model, PriceResponseModel) else model
    )
    if content_hash(model.model_dump()) != expected_model_hash:
        raise ValueError("price response model hash mismatch")
    if not isinstance(segment, str) or not segment.strip():
        raise ValueError("invalid price response segment")
    limit = _number(offered_limit, "offered_limit", strictly_positive=True)
    rate = _number(annual_rate, "annual_rate", upper=1)
    prediction = _response(_curves(model), segment, limit, rate)
    if prediction is None:
        raise ValueError("offer outside frozen price or amount support")
    return {"model_hash": expected_model_hash, **prediction}


def prepare_grid_responses(frame, binding):
    cols = [
        binding.segment_col,
        binding.observed_at_col,
        binding.features_available_at_col,
    ]
    if (
        len(set(cols)) != 3
        or not frame.columns.is_unique
        or not set(cols) <= set(frame.columns)
    ):
        raise ValueError("price response scoring columns missing or duplicated")
    fit = _time(binding.model.train.knowledge_cutoff, "fit cutoff")
    now = datetime.now(UTC)
    segments = []
    for segment, observed, available in frame[cols].itertuples(index=False, name=None):
        eligible = False
        if (
            isinstance(segment, str)
            and segment.strip()
            and not pd.isna(observed)
            and not pd.isna(available)
        ):
            at = _time(observed, "scoring observed_at")
            eligible = (
                fit <= at <= now
                and _time(available, "scoring features_available_at") <= at
            )
        segments.append(segment if eligible else None)
    curves = _curves(binding.model)
    cache = {}

    def responses(mask, limit, rate):
        _number(limit, "offered_limit", strictly_positive=True)
        _number(rate, "annual_rate", upper=1)
        result = []
        for pos in np.flatnonzero(mask):
            key = (segments[pos], limit, rate)
            if key not in cache:
                cache[key] = _response(curves, *key)
            result.append(cache[key])
        return result

    return responses


def _number(value, name, *, strictly_positive=False, upper=None):
    if (
        isinstance(value, (bool, np.bool_))
        or not isinstance(value, (float, np.floating, int, np.integer))
        or not math.isfinite(value)
        or value < 0
        or (strictly_positive and value <= 0)
        or (upper is not None and value > upper)
    ):
        raise ValueError(f"invalid offer {name}")
    return float(value)


def _time(value, name):
    if isinstance(value, (pd.Timestamp, datetime)) and not pd.isna(value):
        value = value.isoformat()
    return parse_datetime(value, name)


def _prepare(frame, request):
    mapping = request.columns.model_dump()
    if not frame.columns.is_unique or not set(mapping.values()) <= set(frame.columns):
        raise ValueError("offer response source columns missing or duplicated")
    splits = {
        key: {"rows": [], "accounts": set(), "exclusions": Counter(), "offered": 0}
        for key in ("train", "validation", "oot")
    }
    windows = {
        name: tuple(
            _time(getattr(getattr(request, name), k), k)
            for k in OfferPartition.model_fields
        )
        for name in splits
    }
    if windows["oot"][2] > datetime.now(UTC):
        raise ValueError("future offer response knowledge cutoff")
    selected = frame[list(mapping.values())].set_axis(mapping.keys(), axis=1)
    seen = set()
    outside = 0
    for row in selected.itertuples(index=False):
        at = _time(row.offered_at, "offered_at")
        name = next(
            (key for key, (start, end, _) in windows.items() if start <= at < end), None
        )
        if name is None:
            outside += 1
            continue
        if any(
            not isinstance(x, str) or not x.strip()
            for x in (row.offer_id, row.entity_id)
        ):
            raise ValueError("offer and entity identities must be non-empty strings")
        if row.offer_id in seen:
            raise ValueError("duplicate offer identity")
        seen.add(row.offer_id)
        sample = splits[name]
        sample["offered"] += 1
        sample["accounts"].add(row.entity_id)
        cutoff = windows[name][2]
        end = at + timedelta(days=request.observation_days)
        if (
            pd.isna(row.features_available_at)
            or _time(row.features_available_at, "features_available_at") > at
        ):
            reason = "late_or_missing_features"
        elif end > cutoff:
            reason = "immature_window"
        elif pd.isna(row.window_complete) or pd.isna(row.outcome_available_at):
            reason = "incomplete_outcome"
        elif not isinstance(row.window_complete, (bool, np.bool_)):
            raise ValueError("window_complete must be boolean")
        elif (
            not row.window_complete
            or _time(row.outcome_available_at, "outcome_available_at") > cutoff
        ):
            reason = "incomplete_outcome"
        elif _time(row.outcome_available_at, "outcome_available_at") < end:
            raise ValueError(
                "complete outcome cannot predate the end of its observation window"
            )
        else:
            reason = None
        if reason:
            sample["exclusions"][reason] += 1
            continue
        limit = _number(row.offered_limit, "offered_limit", strictly_positive=True)
        rate = _number(row.annual_rate, "annual_rate", upper=1)
        drawn = _number(row.drawn_amount, "drawn_amount", upper=limit)
        if (
            not isinstance(row.segment, str)
            or not row.segment.strip()
            or len(row.segment) > 160
        ):
            raise ValueError("invalid frozen offer segment")
        sample["rows"].append(
            (
                row.offer_id,
                row.entity_id,
                iso_z(at),
                iso_z(_time(row.features_available_at, "features_available_at")),
                iso_z(_time(row.outcome_available_at, "outcome_available_at")),
                row.segment,
                limit,
                rate,
                drawn,
            )
        )
    return splits, outside


def _fit(request, sample):
    groups = defaultdict(list)
    for *_, segment, limit, rate, drawn in sample["rows"]:
        groups[(segment, limit, rate)].append(drawn / limit)
    candidates = defaultdict(list)
    for (segment, limit, rate), usage in sorted(groups.items()):
        draws = [v for v in usage if v > 0]
        if len(usage) >= request.min_offers and len(draws) >= request.min_draws:
            candidates[(segment, limit)].append(
                PriceKnot(
                    segment=segment,
                    offered_limit=limit,
                    annual_rate=rate,
                    offers=len(usage),
                    draws=len(draws),
                    mean_utilization_if_drawn=math.fsum(draws) / len(draws),
                )
            )
    knots = [k for group in candidates.values() if len(group) >= 2 for k in group]
    if not knots:
        raise ValueError(
            "no offer segment and amount have two supported training prices"
        )
    return PriceResponseModel(
        schema_version="strategy.offer-response-model.v1",
        features=request.columns,
        train=request.train,
        observation_days=request.observation_days,
        training_data_hash=content_hash(sorted(sample["rows"])),
        min_offers=request.min_offers,
        min_draws=request.min_draws,
        knots=knots,
    )


def _evaluate(model, sample):
    cells = defaultdict(list)
    entities = defaultdict(set)
    unsupported = 0
    curves = _curves(model)
    for _, entity, *_, segment, limit, rate, drawn in sample["rows"]:
        pred = _response(curves, segment, limit, rate)
        if pred is None:
            unsupported += 1
            continue
        key = (segment, limit, rate)
        entities[key].add(entity)
        cells[key].append(
            (
                pred["draw_probability"],
                float(drawn > 0),
                pred["utilization_if_drawn"],
                drawn / limit,
            )
        )
    per_price = []
    for (segment, limit, rate), members in sorted(cells.items()):
        p, y, u, v = np.asarray(members).T
        drew = y > 0
        independent_units = len(entities[(segment, limit, rate)]) == len(members)
        interval = None
        if independent_units:
            ci = binomtest(int(drew.sum()), len(members)).proportion_ci(confidence_level=0.95, method="wilson")
            interval = [float(ci.low), float(ci.high)]
        per_price.append(
            {
                "segment": segment,
                "offered_limit": limit,
                "annual_rate": rate,
                "count": len(members),
                "draws": int(drew.sum()),
                "mean_predicted_draw_probability": float(p.mean()),
                "observed_draw_rate": float(y.mean()),
                "observed_draw_rate_wilson_95": interval,
                "interval_basis": "one_offer_per_entity_within_cell" if independent_units else "repeated_entities",
                "brier_score": float(np.mean((p - y) ** 2)),
                "mean_predicted_utilization_if_drawn": float(u[drew].mean())
                if drew.any()
                else None,
                "observed_utilization_if_drawn": float(v[drew].mean())
                if drew.any()
                else None,
                "utilization_mae_if_drawn": float(np.mean(abs(u[drew] - v[drew])))
                if drew.any()
                else None,
            }
        )
    supported = sum(x["count"] for x in per_price)
    draws = sum(x["draws"] for x in per_price)
    return {
        "offered": sample["offered"],
        "mature": len(sample["rows"]),
        "exclusions": dict(sample["exclusions"]),
        "supported": supported,
        "outside_support": unsupported,
        "price_cells": per_price,
        "evaluation_status": "evaluated" if supported else "no_supported_mature_offers",
        "brier_score": sum(x["count"] * x["brier_score"] for x in per_price) / supported
        if supported
        else None,
        "utilization_mae_if_drawn": sum(
            x["draws"] * x["utilization_mae_if_drawn"] for x in per_price if x["draws"]
        )
        / draws
        if draws
        else None,
    }


def _price_elasticities(model):
    estimates = []
    for (segment, limit), knots in _curves(model).items():
        for lower, upper in zip(knots, knots[1:]):
            low_p, high_p = lower.draws / lower.offers, upper.draws / upper.offers
            price_change = (upper.annual_rate - lower.annual_rate) / (
                (upper.annual_rate + lower.annual_rate) / 2
            )
            draw_change = (high_p - low_p) / ((high_p + low_p) / 2)
            estimates.append(
                {
                    "segment": segment,
                    "offered_limit": limit,
                    "rates": [lower.annual_rate, upper.annual_rate],
                    "support_offers": [lower.offers, upper.offers],
                    "observed_draw_arc_elasticity": draw_change / price_change,
                }
            )
    return estimates


def train_price_response(frame, request, *, dataset_content_hash):
    request = PriceResponseTrainingRequest.model_validate(
        request.model_dump()
        if isinstance(request, PriceResponseTrainingRequest)
        else request
    )
    if (
        not isinstance(dataset_content_hash, str)
        or len(dataset_content_hash) != 64
        or any(c not in "0123456789abcdef" for c in dataset_content_hash)
    ):
        raise ValueError("offer response requires a bound source hash")
    splits, outside = _prepare(frame, request)
    overlap = {
        f"{a}_{b}": len(splits[a]["accounts"] & splits[b]["accounts"])
        for a, b in (("train", "validation"), ("train", "oot"), ("validation", "oot"))
    }
    if request.account_overlap == "disjoint_accounts" and any(overlap.values()):
        raise ValueError("offer response partitions contain overlapping accounts")
    model = _fit(request, splits["train"])
    return {
        "model": model.model_dump(),
        "model_hash": content_hash(model.model_dump()),
        "report": {
            "schema_version": "strategy.offer-response-evaluation.v1",
            "dataset_content_hash": dataset_content_hash,
            "request": request.model_dump(),
            "account_overlap_counts": overlap,
            "outside_observation_intervals": outside,
            "interpretation": "observational_offer_response",
            "causal_price_effect_verified": False,
            "training_price_elasticities": _price_elasticities(model),
            "partitions": {k: _evaluate(model, v) for k, v in splits.items()},
        },
    }
