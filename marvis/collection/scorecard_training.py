"""Train and replay collection models with embargoed queue and label versions."""

from collections import defaultdict
import hashlib
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import Field, model_validator
from scipy.special import expit
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import roc_auc_score, roc_curve
from sklearn.preprocessing import StandardScaler

from marvis.collection.contracts import Contract, Hash
from marvis.collection.ledger import CollectionEvidenceError
from marvis.collection.scorecard_outcomes import ScorecardOutcomePolicy, _time
from marvis.collection.scorecard_samples import (
    ArtifactRef,
    CollectionPartition,
    CollectionTrainingRequest,
    QueueFeature,
    Target,
    partition_sample,
    read_declared_input,
    scoring_sample,
)
from marvis.decision_twin._canonical import content_hash
from marvis.db_schema import connect
from marvis.data.reason_dictionary import parse_reason_dictionary
from marvis.feature.contracts import WOEResult
from marvis.feature.encode import woe_encode
from marvis.packs.modeling.contracts import TrainConfig
from marvis.packs.modeling.recipes import get_recipe
from marvis.packs.modeling.recipes.scorecard import (
    _encode_with_woe,
    _fit_woe_maps,
    _lr_params,
)


class FrozenWoe(Contract):
    cuts: list[float]
    weights: list[float]
    missing: float

    @model_validator(mode="after")
    def bins(self):
        if (
            self.cuts != sorted(set(self.cuts))
            or len(self.weights) != len(self.cuts) + 1
        ):
            raise ValueError("invalid frozen WOE bins")
        return self


class FrozenScale(Contract):
    median: float
    mean: float
    scale: float = Field(gt=0)


class CollectionModel(Contract):
    schema_version: Literal["collection.scorecard-model.v1"]
    target: Target
    policy: ScorecardOutcomePolicy
    training_partition: CollectionPartition
    features: list[QueueFeature] = Field(min_length=1, max_length=200)
    feature_definition_hash: Hash
    coefficients: list[float]
    intercept: float
    woe: list[FrozenWoe] | None = None
    scaling: list[FrozenScale] | None = None
    max_woe_bins: int | None = None
    score_band_cuts: list[float]
    # Favorable:adverse odds of 50:1 correspond to 600 points; +50 doubles the odds.
    base_points: float | None = None
    points_to_double_odds: float | None = Field(default=None, gt=0)
    base_favorable_odds: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def coherent(self):
        n = len(self.features)
        if (
            len({f.name for f in self.features}) != n
            or content_hash([f.model_dump() for f in self.features])
            != self.feature_definition_hash
            or len(self.coefficients) != n
            or self.score_band_cuts != sorted(set(self.score_band_cuts))
        ):
            raise ValueError("invalid model feature or band contract")
        if self.policy.evaluation_cutoff != self.training_partition.knowledge_cutoff:
            raise ValueError("model and training cutoff mismatch")
        if self.target == "reached_repayment_target":
            if (
                self.policy.target != "net_principal_repayment_rate"
                or self.policy.repayment_target_bps is None
            ):
                raise ValueError(
                    "repayment probability requires a frozen repayment threshold"
                )
        elif self.target != self.policy.target:
            raise ValueError("model and outcome targets disagree")
        points = (
            self.base_points,
            self.points_to_double_odds,
            self.base_favorable_odds,
        )
        if self.target == "net_principal_repayment_rate":
            if (
                len(self.scaling or []) != n
                or self.woe is not None
                or self.max_woe_bins is not None
                or any(v is not None for v in points)
            ):
                raise ValueError("invalid continuous rate model")
        elif (
            len(self.woe or []) != n
            or self.scaling is not None
            or self.max_woe_bins is None
            or not 2 <= self.max_woe_bins <= 20
            or any(v is None for v in points)
        ):
            raise ValueError("invalid binary collection scorecard")
        return self


def _fit(request, sample):
    frame = sample["frame"]
    y = np.asarray([r[request.target] for r in sample["rows"]], dtype=float)
    if len(frame) < 2 or not np.all(np.isfinite(y)) or frame.isna().all().any():
        raise CollectionEvidenceError(
            "collection_training_insufficient_features_or_labels"
        )
    if request.target == "net_principal_repayment_rate":
        imputer, scaler = SimpleImputer(strategy="median"), StandardScaler()
        x = scaler.fit_transform(imputer.fit_transform(frame))
        model = Ridge(**get_recipe("lr_regressor").default_params).fit(x, y)
        scaling = [
            FrozenScale(median=m, mean=mu, scale=s)
            for m, mu, s in zip(
                imputer.statistics_, scaler.mean_, scaler.scale_, strict=True
            )
        ]
        parameters = {"scaling": scaling}
        reference = model.predict(x)
    else:
        if set(y) != {0.0, 1.0}:
            raise CollectionEvidenceError(
                "collection_training_requires_two_observed_classes"
            )
        # Internally select a target name that never collides with a user feature.
        target_col = "_collection_target"
        while target_col in frame.columns:
            target_col += "_"
        train = frame.assign(**{target_col: y})
        config = TrainConfig(
            dataset_id=request.train.queue.artifact_id,
            features=tuple(frame.columns),
            target_col=target_col,
            split_col="",
            split_values={},
            params={},
            seed=0,
            early_stopping_rounds=None,
        )
        maps, _, _ = _fit_woe_maps(
            train,
            config,
            max_bins=request.max_woe_bins,
            enforce_monotonic=True,
            direction="auto",
        )
        x = _encode_with_woe(frame, config, maps)
        model = LogisticRegression(**_lr_params(config), random_state=config.seed).fit(
            x, y
        )
        weights = [
            FrozenWoe(
                cuts=list(maps[name].edges[1:-1]),
                weights=list(maps[name].woe_by_bin),
                missing=maps[name].na_woe or 0.0,
            )
            for name in config.features
        ]
        parameters = {
            "woe": weights,
            "max_woe_bins": request.max_woe_bins,
            "base_points": 600.0,
            "points_to_double_odds": 50.0,
            "base_favorable_odds": 50.0,
        }
        reference = model.predict_proba(x)[:, 1]
    frozen = CollectionModel(
        schema_version="collection.scorecard-model.v1",
        target=request.target,
        policy=request.outcome_policy,
        training_partition=request.train,
        features=sample["features"],
        feature_definition_hash=sample["feature_hash"],
        coefficients=np.ravel(model.coef_).tolist(),
        intercept=float(np.ravel(model.intercept_)[0]),
        score_band_cuts=[],
        **parameters,
    )
    replay, _, _, _ = _predict(frozen, frame)
    if not np.allclose(replay, reference, rtol=1e-11, atol=1e-12):
        raise CollectionEvidenceError("collection_training_frozen_replay_mismatch")
    # Choose the nearest achievable cumulative counts. A large tied group
    # cannot be divided to meet an exact requested quantile.
    distinct, counts = np.unique(replay, return_counts=True)
    cumulative = np.cumsum(counts)[:-1]
    cuts = {
        float(
            distinct[1 + np.argmin(abs(cumulative - len(replay) * i / request.bands))]
        )
        for i in range(1, request.bands)
        if len(cumulative)
    }
    return frozen.model_copy(update={"score_band_cuts": sorted(cuts)})


def _predict(model, frame):
    columns = [feature.name for feature in model.features]
    if list(frame.columns) != columns:
        raise CollectionEvidenceError("collection_scoring_feature_schema_changed")
    if model.scaling is not None:
        data = frame.to_numpy(dtype=float)
        median, mean, scale = (
            np.array([getattr(s, key) for s in model.scaling])
            for key in ("median", "mean", "scale")
        )
        x = (np.where(np.isnan(data), median, data) - mean) / scale
    else:
        encoded = []
        for name, bins in zip(columns, model.woe, strict=True):
            mapping = WOEResult(
                name, (-np.inf, *bins.cuts, np.inf), tuple(bins.weights), bins.missing
            )
            encoded.append(woe_encode(frame, name, mapping).to_numpy())
        x = np.column_stack(encoded)
    contributions = x * np.array(model.coefficients)
    linear = contributions.sum(axis=1) + model.intercept
    if not np.isfinite(linear).all():
        raise CollectionEvidenceError("collection_score_nonfinite")
    if model.scaling is not None:
        return linear, None, contributions, model.intercept
    factor = model.points_to_double_odds / np.log(2)
    sign = -1 if model.target == "roll_deterioration" else 1
    neutral = model.base_points + factor * (
        sign * model.intercept - np.log(model.base_favorable_odds)
    )
    deltas = sign * factor * contributions
    points = neutral + deltas.sum(axis=1)
    return expit(linear), points, deltas, neutral


def _bands(model, predictions, rows):
    edges = model.score_band_cuts
    band = np.searchsorted(edges, predictions, side="right")
    result = []
    for i in range(len(edges) + 1):
        indices = np.flatnonzero(band == i)
        group = [rows[k] for k in indices]
        data = {
            "band": i + 1,
            "lower_inclusive": edges[i - 1] if i else None,
            "upper_exclusive": edges[i] if i < len(edges) else None,
            "count": len(group),
            "mean_prediction": float(predictions[indices].mean()) if group else None,
            "observed_target_mean": float(np.mean([r[model.target] for r in group]))
            if group
            else None,
        }
        if model.target != "roll_deterioration":
            currencies = defaultdict(lambda: [0, 0])
            for row in group:
                unit = row["unit"]
                agg = currencies[(unit["currency"], unit["minor_unit_exponent"])]
                agg[0] += row["net_principal_minor"]
                agg[1] += row["frozen_receivable_minor"]
            data["mean_observed_repayment_rate"] = (
                float(np.mean([r["net_principal_repayment_rate"] for r in group]))
                if group
                else None
            )
            data["balance_weighted_repayment"] = [
                {
                    "currency": cur,
                    "minor_unit_exponent": exp,
                    "net_principal_minor": n,
                    "frozen_receivable_minor": den,
                    "rate": n / den,
                }
                for (cur, exp), (n, den) in sorted(currencies.items())
            ]
        result.append(data)
    return result


def _evaluate(model, sample):
    y = np.array([r[model.target] for r in sample["rows"]], dtype=float)
    predictions, _, _, _ = _predict(model, sample["frame"])
    if model.scaling is not None:
        err = predictions - y
        metrics = {
            "mae": float(np.mean(np.abs(err))) if len(y) else None,
            "rmse": float(np.sqrt(np.mean(err**2))) if len(y) else None,
        }
    elif len(np.unique(y)) == 2:
        fpr, tpr, _ = roc_curve(y, predictions)
        metrics = {
            "auc": float(roc_auc_score(y, predictions)),
            "ks": float(max(abs(tpr - fpr))),
        }
    else:
        metrics = {"auc": None, "ks": None, "reason": "requires_two_observed_classes"}
    return {
        "queue_count": sample["total"],
        "evaluated_count": len(y),
        "exclusions": sample["exclusions"],
        "metrics": metrics,
        "prediction_bands": _bands(model, predictions, sample["rows"]),
    }


def train_collection_scorecard(
    ledger, task_id: str, request: CollectionTrainingRequest
) -> dict:
    """Return a portable JSON model and aggregate evidence. Producer decides atomic publication."""
    request = CollectionTrainingRequest.model_validate(request.model_dump())
    train = partition_sample(ledger, task_id, request, request.train)
    model = _fit(request, train)
    partitions = {
        "train": train,
        "validation": partition_sample(ledger, task_id, request, request.validation),
        "oot": partition_sample(ledger, task_id, request, request.oot),
    }
    if any(s["feature_hash"] != train["feature_hash"] for s in partitions.values()):
        raise CollectionEvidenceError("collection_scoring_feature_schema_changed")
    case_accounts = {}
    for sample in partitions.values():
        for case, account in sample["case_accounts"].items():
            if case_accounts.setdefault(case, account) != account:
                raise CollectionEvidenceError(
                    "collection_scorecard_queue_case_binding_invalid"
                )
    overlaps = {
        f"{a}_{b}": len(partitions[a]["accounts"] & partitions[b]["accounts"])
        for a, b in [("train", "validation"), ("train", "oot"), ("validation", "oot")]
    }
    if request.account_overlap == "disjoint_accounts" and any(overlaps.values()):
        raise CollectionEvidenceError("collection_training_accounts_overlap")
    return {
        "model": model.model_dump(),
        "model_hash": model.content_hash,
        "report": {
            "schema_version": "collection.scorecard-evaluation.v1",
            "target": model.target,
            "prediction": "continuous_rate"
            if model.scaling is not None
            else "event_probability",
            "request": request.model_dump(),
            "account_overlap_counts": overlaps,
            "partitions": {
                name: _evaluate(model, sample) for name, sample in partitions.items()
            },
        },
    }


class CollectionReasonDictionary(Contract):
    schema_version: Literal["collection.reason-dictionary.v1"]
    rows: list[dict[str, str | float | int | None]] = Field(
        min_length=1, max_length=10000
    )


def _adverse_reasons(model, deltas, missing, dictionary):
    reasons = []
    for k in np.argsort(deltas, kind="stable")[:3]:
        if deltas[k] >= 0:
            break
        feature = model.features[k].name
        entry = dictionary.get(feature, {})
        field = "reason_text_missing" if missing[k] else "reason_text_adverse"
        code = (
            entry.get("reason_code")
            or "model_feature_" + hashlib.sha256(feature.encode()).hexdigest()[:16]
        )
        reasons.append(
            {
                "feature": feature,
                "reason_code": code,
                "reason_text": entry.get(field) or None,
                "text_status": "available"
                if entry.get(field)
                else "dictionary_missing",
                "contribution": float(deltas[k]),
            }
        )
    return reasons


def score_collection_scorecard(
    ledger,
    task_id: str,
    *,
    model_ref: ArtifactRef,
    queue_ref: ArtifactRef,
    feature_ref: ArtifactRef,
    reason_dictionary_ref: ArtifactRef | None = None,
) -> dict:
    """Score a registered queue in source order; callers control access to row-level predictions."""
    with connect(ledger.settings.db_path) as conn:
        conn.execute("BEGIN")
        origin = conn.execute(
            "SELECT kind,origin_tool FROM task_artifacts WHERE task_id=? AND id=?",
            (task_id, model_ref.artifact_id),
        ).fetchone()
        if (
            origin is None
            or origin["kind"] != "collection_scorecard_model"
            or origin["origin_tool"] != "collection.train_scorecard"
        ):
            raise CollectionEvidenceError("collection_scorecard_native_model_required")
        raw = ledger._source(
            conn, task_id, model_ref.artifact_id, model_ref.artifact_hash
        )
        model = CollectionModel.model_validate_json(raw)
    return score_collection_model(
        ledger,
        task_id,
        model=model,
        model_ref=model_ref,
        queue_ref=queue_ref,
        feature_ref=feature_ref,
        reason_dictionary_ref=reason_dictionary_ref,
    )


def score_collection_model(
    ledger,
    task_id: str,
    *,
    model: CollectionModel,
    model_ref: ArtifactRef,
    queue_ref: ArtifactRef,
    feature_ref: ArtifactRef,
    reason_dictionary_ref: ArtifactRef | None = None,
) -> dict:
    """Apply a producer-issued model before atomic publication of the entire result."""
    if model.content_hash != model_ref.artifact_hash:
        raise CollectionEvidenceError("collection_scorecard_model_hash_mismatch")
    rows, evidence, frame, timely = scoring_sample(
        ledger, task_id, queue_ref, feature_ref
    )
    if evidence.definition_hash != model.feature_definition_hash:
        raise CollectionEvidenceError("collection_scoring_feature_schema_changed")
    indices, scores = [], []
    for i, (row, ready) in enumerate(zip(rows, timely, strict=True)):
        if _time(row["observed_at"]) < _time(model.training_partition.knowledge_cutoff):
            reason = "observation_precedes_fit_cutoff"
        elif row["state"] not in model.policy.delinquent_states:
            reason = "outside_declared_delinquent_states"
        elif model.policy.receivable_basis is not None and (
            row["receivable_basis"] != model.policy.receivable_basis
            or not row["frozen_receivable_minor"]
        ):
            reason = "positive_frozen_receivable_on_model_basis_required"
        elif not ready or _time(row["available_at"]) > _time(row["observed_at"]):
            reason = "queue_features_unavailable_at_observation"
        else:
            reason = None
            indices.append(i)
        scores.append(
            {
                "source_row": i,
                "account_id": row["account_id"],
                "case_id": row["case_id"],
                "observed_at": row["observed_at"],
                "reason": reason,
                "prediction": None,
            }
        )
    dictionary = {}
    if reason_dictionary_ref is not None:
        source = read_declared_input(
            ledger, task_id, reason_dictionary_ref, CollectionReasonDictionary
        )
        dictionary = parse_reason_dictionary(pd.DataFrame(source.rows))
    selected = frame.iloc[indices]
    values, points, contributions, neutral = _predict(model, selected)
    missing = selected.isna().to_numpy()
    for pos, i in enumerate(indices):
        scores[i]["prediction"] = float(values[pos])
        scores[i]["prediction_band"] = (
            int(np.searchsorted(model.score_band_cuts, values[pos], side="right")) + 1
        )
        reasons = _adverse_reasons(model, contributions[pos], missing[pos], dictionary)
        scores[i]["adverse_reasons"] = reasons
        scores[i]["other_contribution"] = float(contributions[pos].sum()) - sum(
            r["contribution"] for r in reasons
        )
        if points is not None:
            scores[i]["favorable_points"] = float(points[pos])
    return {
        "schema_version": "collection.scorecard-scores.v1",
        "target": model.target,
        "model_hash": model.content_hash,
        "reason_dictionary": reason_dictionary_ref.model_dump()
        if reason_dictionary_ref
        else None,
        "attribution_unit": "predicted_repayment_rate"
        if points is None
        else "favorable_points",
        "reference_value": float(neutral),
        "prediction": "continuous_rate" if points is None else "event_probability",
        "model": model_ref.model_dump(),
        "queue": queue_ref.model_dump(),
        "features": feature_ref.model_dump(),
        "scores": scores,
    }
