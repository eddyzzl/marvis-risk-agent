"""Obtain executable native bytes only through the authenticated producer receipt."""

from dataclasses import dataclass
import hashlib
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from marvis.data.file_identity import stable_file_stat
from marvis.decision_twin._canonical import content_hash
from marvis.institution.policy import authorize
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.producer_receipts import load_receipt
from marvis.packs.modeling.scoring import _ModelArtifactScorer
from marvis.repositories.modeling import ModelingRepository
from marvis.validation.pmml_manifest import (
    choose_pmml_output_field,
    parse_pmml_input_manifest,
)
from marvis.validation.pmml_scoring import TASK_PMML_SCORERS
from marvis.validation.reproducibility import scores_match_at_precision

from .contracts import ModelVersion, ScoringError

MAX_PMML_BYTES = 128 * 1024**2


def sha(data):
    return hashlib.sha256(data).hexdigest()


@dataclass
class RegisteredModel:
    artifact: object
    version: ModelVersion
    files: dict[str, bytes]
    pmml: bytes


def registered_model(settings, task_id, artifact_id):
    repo = ModelingRepository(settings.db_path)
    artifact = repo.get_model_artifact(artifact_id)
    experiment = repo.get_experiment(artifact.experiment_id) if artifact else None
    if (
        not artifact
        or not experiment
        or experiment.task_id != task_id
        or experiment.artifact_id != artifact.id
        or experiment.status != "trained"
    ):
        raise ScoringError("scoring_registered_model_required", 404)
    if experiment.config.target_type != "binary":
        raise ScoringError("scoring_binary_probability_required")
    root = settings.tasks_dir / task_id / "modeling_artifacts"
    if root.absolute() != root.resolve() or not artifact.pmml_path:
        raise ScoringError("scoring_registered_pmml_required")
    path = root / artifact.pmml_path
    if (
        path.resolve() != path.absolute()
        or not path.resolve().is_relative_to(root)
        or not path.is_file()
    ):
        raise ScoringError("scoring_registered_pmml_unavailable")
    identity = stable_file_stat(path.stat())
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    with os.fdopen(os.open(path, flags), "rb") as source:
        if stable_file_stat(os.fstat(source.fileno())) != identity:
            raise ScoringError("scoring_registered_pmml_changed", 409)
        data = source.read(MAX_PMML_BYTES + 1)
        if (
            stable_file_stat(os.fstat(source.fileno())) != identity
            or stable_file_stat(path.stat()) != identity
        ):
            raise ScoringError("scoring_registered_pmml_changed", 409)
    if not data or len(data) > MAX_PMML_BYTES:
        raise ScoringError("scoring_pmml_size_limit")
    try:
        receipt, files = load_receipt(settings.db_path, experiment, artifact, root)
    except (ModelingError, KeyError, OSError) as exc:
        raise ScoringError("scoring_native_producer_evidence_unavailable", 409) from exc
    authorize(settings.db_path, "artifact", receipt["id"])
    version = ModelVersion(
        artifact_id=artifact.id,
        experiment_id=experiment.id,
        native_receipt_id=receipt["id"],
        native_receipt_sha256=content_hash(receipt["provenance"]),
        pmml_sha256=sha(data),
    )
    return RegisteredModel(artifact, version, files, data)


def describe(model):
    with TemporaryDirectory(prefix="marvis-model-schema-") as temp:
        path = Path(temp) / "model.pmml"
        path.write_bytes(model.pmml)
        manifest = parse_pmml_input_manifest(path)
    return {
        "model": model.version.model_dump(),
        "inputs": list(manifest.raw_required_fields),
        "output_fields": list(manifest.output_candidates),
        "algorithm": model.artifact.algorithm,
    }


def probability(value):
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) and 0 <= value <= 1 else None


def _jvm_scores(path, pmml_hash, output, frame):
    scorer = TASK_PMML_SCORERS.get(
        task_id="local-scoring-" + pmml_hash,
        pmml_path=path,
        pmml_sha256=pmml_hash,
        output_field=output,
    )
    return [probability(v) for v in scorer.score(frame)]


def single_pmml(data, pmml_hash, output, frame):
    if sha(data) != pmml_hash:
        raise ScoringError("scoring_frozen_pmml_invalid", 409)
    with TemporaryDirectory(prefix="marvis-scoring-pmml-") as temp:
        path = Path(temp) / "model.pmml"
        path.write_bytes(data)
        return _jvm_scores(path, pmml_hash, output, frame)[0]


def score_pmml(data, pmml_hash, output, frame):
    if sha(data) != pmml_hash:
        raise ScoringError("scoring_frozen_pmml_invalid", 409)
    with TemporaryDirectory(prefix="marvis-scoring-pmml-") as temp:
        path = Path(temp) / "model.pmml"
        path.write_bytes(data)
        manifest = parse_pmml_input_manifest(path)
        chosen = choose_pmml_output_field(
            manifest, user_confirmation=output, notebook_hint=None
        ).selected
        fields = list(manifest.raw_required_fields)
        if not fields or set(fields) - set(frame.columns):
            raise ScoringError("scoring_required_features_missing")
        values = _jvm_scores(path, pmml_hash, chosen, frame[fields])
        positive = choose_pmml_output_field(
            manifest, user_confirmation=None, notebook_hint="probability_1"
        )
    return (
        fields,
        chosen,
        positive.source == "notebook" and chosen == positive.selected,
        values,
    )


# Real-time scores are released only for inputs the batch comparison covered.
# Below this precision two different probabilities can round to the same value.
REALTIME_MIN_DECIMALS = 6
_CATEGORY_LIMIT = 1000


def input_domain(frame: pd.DataFrame, fields):
    """Per-field kind, missingness, numeric range and categories of the compared rows."""
    domain = {}
    for name in fields:
        column = frame[name]
        present = column.dropna()
        numeric = pd.api.types.is_numeric_dtype(column.dtype) and not pd.api.types.is_bool_dtype(column.dtype)
        entry = {"kind": "numeric" if numeric else "text", "missing_seen": bool(column.isna().any())}
        if numeric:
            values = pd.to_numeric(present, errors="coerce").astype(float)
            finite = values[values.map(math.isfinite)]
            entry.update(min=float(finite.min()) if len(finite) else None,
                         max=float(finite.max()) if len(finite) else None)
        else:
            categories = sorted({str(value) for value in present})
            entry["categories"] = categories if len(categories) <= _CATEGORY_LIMIT else None
        domain[name] = entry
    return domain


def check_realtime_input(domain, features):
    """Reject values the batch comparison never covered; report numeric extrapolation."""
    outside = []
    for name, entry in domain.items():
        value = features[name]
        if value is None:
            if not entry["missing_seen"]:
                raise ScoringError("scoring_input_missing_not_validated")
            continue
        if entry["kind"] == "numeric":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ScoringError("scoring_input_type_invalid")
            low, high = entry.get("min"), entry.get("max")
            if low is None or float(value) < low or float(value) > high:
                outside.append(name)
        else:
            if not isinstance(value, str):
                raise ScoringError("scoring_input_type_invalid")
            if entry.get("categories") is not None and value not in entry["categories"]:
                raise ScoringError("scoring_input_category_not_validated")
    return outside


def score_batch(model, batch, frame: pd.DataFrame, dictionary, source):
    with TemporaryDirectory(prefix="marvis-scoring-native-") as temp:
        directory = Path(temp)
        for filename, data in model.files.items():
            path = directory / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        scorer = _ModelArtifactScorer(
            model.artifact, base_dir=directory, replay_preprocessing=True
        )
        scores = scorer.score_with_reasons(
            frame, top_n=batch.reason_top_n, dictionary=dictionary, provenance=source
        )
    fields, output, positive_class, pmml = score_pmml(
        model.pmml, model.version.pmml_sha256, batch.output_field, frame
    )
    explanations = scores["reason_codes"]
    all_reasons = explanations.pop("rows")
    rows = []
    for position, (model_value, pmml_value, explanation) in enumerate(
        zip(scores["scores"], pmml, all_reasons, strict=True)
    ):
        native = probability(model_value)
        matches = (
            native is not None
            and pmml_value is not None
            and scores_match_at_precision(native, pmml_value, batch.decimals)
        )
        rows.append(
            {
                "position": position,
                "native_score": native,
                "pmml_score": pmml_value,
                "matched": matches,
                "explanation": explanation,
            }
        )
    matches = sum(row["matched"] for row in rows)
    diffs = [
        abs(row["native_score"] - row["pmml_score"])
        for row in rows
        if None not in (row["native_score"], row["pmml_score"])
    ]
    compared = {
        "row_count": len(rows),
        "matched": matches,
        "mismatched": len(rows) - matches,
        "invalid_pairs": len(rows) - len(diffs),
        "max_abs_difference": max(diffs, default=None),
        "decimals": batch.decimals,
    }
    standalone = not (
        model.artifact.params.get("preprocessing_steps")
        or model.artifact.params.get("calibration")
    )
    return {
        "comparison": compared,
        "inputs": fields,
        "output_field": output,
        "reasons": explanations,
        "input_domain": input_domain(frame, fields),
        "realtime_eligible": bool(
            rows
            and matches == len(rows)
            and standalone
            and positive_class
            and batch.decimals >= REALTIME_MIN_DECIMALS
        ),
    }, rows
