"""Publish immutable local scoring results only after validating their inputs."""

import json
from urllib.parse import quote

import pandas as pd

from marvis.data.backend import DataBackend
from marvis.data.reason_dictionary import parse_reason_dictionary
from marvis.data.registry import DatasetRegistry
from marvis.db_schema import connect
from marvis.institution.policy import authorize_on_connection
from marvis.modeling_holdout.guards import (
    assert_development_frame,
    assert_hash_public,
    cohort_tx,
)
from marvis.packs.modeling.reason_delivery import reason_provenance
from marvis.repositories.datasets import DatasetRepository

from .contracts import BatchRequest, ScoringError
from .model import check_realtime_input, registered_model, score_batch, sha, single_pmml


def encode(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def _authorize(conn, task, request, action):
    authorize_on_connection(conn, "task", task, action)
    authorize_on_connection(conn, "artifact", request.model.artifact_id, "read")
    authorize_on_connection(conn, "artifact", request.model.native_receipt_id, "read")
    authorize_on_connection(conn, "experiment", request.model.experiment_id, "read")
    for ref in (request.dataset, request.dictionary):
        if ref is not None:
            authorize_on_connection(conn, "dataset", ref.id, "read")
            assert_hash_public(conn, ref.sha256)


# A summary read must leave both potentially large payload columns in SQLite.
_RECEIPT_QUERIES = {
    None: (
        "SELECT owner, request_json, summary_json FROM local_scoring_batches "
        "WHERE task_id=? AND request_id=?"
    ),
    "result": (
        "SELECT owner, request_json, summary_json, result FROM local_scoring_batches "
        "WHERE task_id=? AND request_id=?"
    ),
    "pmml": (
        "SELECT owner, request_json, summary_json, pmml FROM local_scoring_batches "
        "WHERE task_id=? AND request_id=?"
    ),
}


def _lookup(conn, task, request_id, actor, *, column=None):
    if column not in _RECEIPT_QUERIES:
        raise ValueError("invalid scoring receipt projection")
    row = conn.execute(_RECEIPT_QUERIES[column], (task, request_id)).fetchone()
    if row is None:
        return None
    if row["owner"] != actor:
        raise ScoringError("scoring_batch_not_found", 404)
    original = BatchRequest.model_validate_json(row["request_json"])
    _authorize(conn, task, original, "read")
    return row


def _existing(conn, task, batch, actor):
    row = _lookup(conn, task, batch.request_id, actor)
    if row is not None:
        if row["request_json"] != encode(batch.model_dump()):
            raise ScoringError("scoring_request_id_conflict", 409)
        return json.loads(row["summary_json"])
    return None


def _source(registry, task, ref):
    dataset = registry.get(ref.id)
    if dataset.task_id != task:
        raise ScoringError("scoring_source_not_found", 404)
    if dataset.content_hash != ref.sha256:
        raise ScoringError("scoring_dataset_version_changed", 409)
    if dataset.row_count > 100_000:
        raise ScoringError("scoring_batch_row_limit")
    binding = registry.authenticate_dataset_binding(
        ref.id, expected_task_id=task, expected_content_hash=ref.sha256
    )
    return binding, registry.read_authenticated_binding_snapshot(binding)


def run_batch(settings, task, actor, batch):
    with connect(settings.db_path) as conn:
        _authorize(conn, task, batch, "write")
        existing = _existing(conn, task, batch, actor)
        if existing is not None:
            return existing
    model = registered_model(settings, task, batch.model.artifact_id)
    if model.version != batch.model:
        raise ScoringError("scoring_model_version_changed", 409)
    registry = DatasetRegistry(
        DatasetRepository(settings.db_path),
        DataBackend(settings.datasets_dir),
        settings.datasets_dir,
    )
    binding, frame = _source(registry, task, batch.dataset)
    if frame.empty:
        raise ScoringError("scoring_empty_dataset")
    with connect(settings.db_path) as conn:
        assert_development_frame(conn, task, frame)
    bindings = [binding]
    dictionary = {}
    if batch.dictionary:
        dictionary_binding, dictionary_frame = _source(registry, task, batch.dictionary)
        bindings.append(dictionary_binding)
        dictionary = parse_reason_dictionary(dictionary_frame)
    provenance = {
        "model": batch.model.model_dump(),
        "dataset": batch.dataset.model_dump(),
        "dictionary": batch.dictionary.model_dump() if batch.dictionary else None,
        "row_identity": "source_content_hash_and_zero_based_position",
    }
    reason_source = reason_provenance(
        registry.get(binding.dataset_id),
        model.artifact,
        sha(model.files[model.artifact.model_path]),
        batch.dictionary.sha256 if batch.dictionary else "",
    )
    report, rows = score_batch(model, batch, frame, dictionary, reason_source)
    result = encode(
        {
            "schema_version": "local-scoring.v1",
            "source": provenance,
            **report,
            "rows": rows,
        }
    ).encode()
    if len(result) > 128 * 1024**2:
        raise ScoringError("scoring_result_size_limit")
    url = f"/api/tasks/{quote(task, safe='')}/scoring/batches/{quote(batch.request_id, safe='')}/download"
    summary = {
        "request_id": batch.request_id,
        **report,
        "model": batch.model.model_dump(),
        "dataset": batch.dataset.model_dump(),
        "result_sha256": sha(result),
        "download_url": url,
    }
    # Scoring has no side effects. On concurrent retry either caller can win the
    # atomic insert. A crash before that commit leaves the whole request retryable.
    with connect(settings.db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        _authorize(conn, task, batch, "write")
        existing = _existing(conn, task, batch, actor)
        if existing is not None:
            return existing
        assert_development_frame(conn, task, frame)
        for source in bindings:
            registry.verify_dataset_binding_on_connection(conn, source)
        if (
            registered_model(settings, task, batch.model.artifact_id).version
            != batch.model
        ):
            raise ScoringError("scoring_model_version_changed", 409)
        conn.execute(
            "INSERT INTO local_scoring_batches(task_id,request_id,owner,request_json,summary_json,result,pmml) "
            "VALUES(?,?,?,?,?,?,?)",
            (
                task,
                batch.request_id,
                actor,
                encode(batch.model_dump()),
                encode(summary),
                result,
                model.pmml,
            ),
        )
    return summary


def read_run(settings, task, request_id, actor, *, column=None):
    with connect(settings.db_path) as conn:
        row = _lookup(conn, task, request_id, actor, column=column)
        if row is None:
            raise ScoringError("scoring_batch_not_found", 404)
        summary = json.loads(row["summary_json"])
        if column == "result" and sha(row["result"]) != summary["result_sha256"]:
            raise ScoringError("scoring_result_integrity_failed", 409)
        return summary, row[column] if column else None


def predict(settings, task, request_id, actor, features):
    summary, frozen_pmml = read_run(settings, task, request_id, actor, column="pmml")
    # Batches recorded before the input domain existed carry no evidence for
    # which single-row values their comparison covered.
    if not summary["realtime_eligible"] or "input_domain" not in summary:
        raise ScoringError("scoring_comparable_batch_required", 409)
    with connect(settings.db_path) as conn:
        if cohort_tx(conn, task) is not None:
            raise ScoringError("scoring_blind_task_requires_registered_input", 403)
    if set(features) != set(summary["inputs"]):
        raise ScoringError("scoring_input_fields_mismatch")
    outside = check_realtime_input(summary["input_domain"], features)
    score = single_pmml(
        frozen_pmml,
        summary["model"]["pmml_sha256"],
        summary["output_field"],
        pd.DataFrame([features], columns=summary["inputs"]),
    )
    if score is None:
        raise ScoringError("scoring_probability_unavailable")
    # Recheck live resource grants before the response can release a score.
    with connect(settings.db_path) as conn:
        if _lookup(conn, task, request_id, actor) is None:
            raise ScoringError("scoring_batch_not_found", 404)
        if cohort_tx(conn, task) is not None:
            raise ScoringError("scoring_blind_task_requires_registered_input", 403)
    return {
        "request_id": request_id,
        "model": summary["model"],
        "output_field": summary["output_field"],
        "score": score,
        # Numeric values beyond the compared range were never checked against
        # the native model; the caller decides whether to use the score.
        "outside_validated_range": outside,
    }
