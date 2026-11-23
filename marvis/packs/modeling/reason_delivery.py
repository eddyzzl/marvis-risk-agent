"""Task-owned reason evidence and score exports; no per-row data enters Agent output."""

from __future__ import annotations

import hashlib
import json

import pandas as pd

from marvis.data.dataset_export import export_dataset
from marvis.files import sha256_file
from marvis.packs.modeling._common import _jsonable
from marvis.packs.modeling._runtime import _task_dataset
from marvis.packs.modeling.errors import ModelingError
from marvis.repositories.task_artifacts import TaskArtifactRepository


def reason_top_n(inputs):
    value = inputs.get("reason_top_n")
    if value is not None and (type(value) is not int or not 1 <= value <= 20):
        raise ModelingError("reason_top_n must be an integer from 1 to 20")
    return value


def load_reason_dictionary(runtime, ctx, dictionary_id):
    from marvis.data.reason_dictionary import parse_reason_dictionary

    if not dictionary_id:
        return {}, ""
    dataset = _task_dataset(runtime, ctx, str(dictionary_id))
    frame = runtime.registry.read_authenticated_parquet_snapshot(dataset.id)
    return parse_reason_dictionary(frame), str(dataset.content_hash)


def reason_provenance(dataset, artifact, model_content_hash, dictionary_hash):
    if not model_content_hash:
        raise ModelingError("reason_model_snapshot_missing")
    chain = _jsonable((artifact.params or {}).get("preprocessing_steps") or [])
    # NaN/inf can be legitimate frozen WOE edge metadata. These bytes are only
    # hashed, never emitted as a nominally strict-JSON explanation document.
    chain_bytes = json.dumps(chain, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return {
        "source_dataset_id": str(dataset.id),
        "source_content_hash": str(dataset.content_hash),
        "artifact_id": str(artifact.id),
        "model_content_hash": model_content_hash,
        "dictionary_content_hash": dictionary_hash,
        "preprocessing_content_hash": hashlib.sha256(chain_bytes).hexdigest(),
        "row_identity": "source_content_hash_and_zero_based_position",
    }


def attach_reason_columns(frame, payload):
    from marvis.packs.modeling.reason_codes import flatten_reason_code_rows

    rows = flatten_reason_code_rows(payload)
    if len(rows) != len(frame):
        raise ModelingError("reason_row_count_mismatch")
    if not rows:
        return []
    for flat, row in zip(rows, payload["rows"], strict=True):
        flat["reason_source_row_position"] = row.get("source_row_position", row["row_position"])
    columns = list(rows[0])
    collisions = set(columns) & set(frame.columns)
    if collisions:
        raise ModelingError("reason_output_columns_exist: " + ", ".join(sorted(collisions)))
    output = pd.DataFrame(rows)
    for column in columns:
        # Assign by position: source indices are not required to be unique.
        frame[column] = output[column].to_numpy()
    return columns


def require_reason_evidence(payload, inputs):
    if not inputs.get("require_reason_codes"):
        return
    if payload["status"] != "available":
        raise ModelingError("reason_codes_unavailable: " + str(payload["unavailable_reason"]))
    if any(reason["status"] == "dictionary_missing" for row in payload["rows"] for reason in row["reasons"]):
        raise ModelingError("reason_dictionary_incomplete")


def reject_score_attachment(payload):
    """Retain scores while refusing explanations for a different report score."""
    payload["status"] = "unavailable"
    payload["unavailable_reason"] = "report_score_does_not_match_model"
    for row in payload["rows"]:
        row.update(status="unavailable", reasons=[], model_output=None, reference_value=None,
                   total_contribution=None, other_contribution_sum=None, residual=None)


def reason_summary(payload):
    """Small deterministic summary safe for tool output and report narration."""
    return {
        "schema_version": payload["schema_version"],
        "status": payload["status"],
        "unavailable_reason": payload["unavailable_reason"],
        "method": payload["method"],
        "output_space": payload["output_space"],
        "top_n": payload["top_n"],
        "row_count": len(payload["rows"]),
        "rows_with_reasons": sum(bool(row["reasons"]) for row in payload["rows"]),
        "dictionary_missing_count": sum(
            reason["status"] == "dictionary_missing"
            for row in payload["rows"] for reason in row["reasons"]
        ),
        "validation": payload["validation"],
        "provenance": payload["provenance"],
        "scoring_uses_calibration": payload.get("scoring_uses_calibration", False),
        "explains_calibrated_score": False,
    }


def unavailable_reason_summary(dataset, top_n, reason):
    """Declare an unsupported scope without inventing per-row predictions."""
    return {
        "schema_version": "modeling.reason_codes.v1",
        "status": "unavailable", "unavailable_reason": reason,
        "method": None, "output_space": None, "top_n": top_n,
        "row_count": int(dataset.row_count), "rows_with_reasons": 0,
        "dictionary_missing_count": 0,
        "validation": {"max_abs_residual": None, "max_pd_residual": None, "atol": None, "rtol": None},
        "provenance": {"source_dataset_id": str(dataset.id), "source_content_hash": str(dataset.content_hash)},
        "scoring_uses_calibration": False, "explains_calibrated_score": False,
    }


def stage_reason_outputs(uow, output_dir, stem, *, payload, parquet_path, formats):
    if not isinstance(formats, (tuple, list)) or any(f not in {"csv", "xlsx"} for f in formats):
        raise ModelingError("score export_formats must contain csv or xlsx")
    if len(formats) != len(set(formats)):
        raise ModelingError("score export_formats must not contain duplicates")
    metadata = uow.stage_file(output_dir, stem + ".reasons.json")
    metadata.path.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    outputs = [{"kind": "reason_evidence", "path": str(metadata.final_path), "content_hash": sha256_file(metadata.path)}]
    export_dir = uow.stage_directory(output_dir, stem + "_exports") if formats else None
    for format_name in formats:
        filename = stem + "." + format_name
        # Retain the directory reservation while the kernel writes an absent
        # child path, so concurrent staging cleanup cannot remove its parent.
        result = export_dataset(
            parquet_path,
            export_dir.path / filename,
            format=format_name,
            temp_directory=output_dir,
        )
        outputs.append({"kind": format_name, "path": str(export_dir.final_path / filename), "content_hash": result["output"]["content_hash"]})
    return outputs


def register_reason_outputs(conn, db_path, *, task_id, outputs, origin_tool, provenance):
    """Publish hash-bound downloads in the same transaction as scored/report evidence."""
    repository = TaskArtifactRepository(db_path)
    for output in outputs:
        repository.register_on_connection(
            conn, task_id=str(task_id), kind="modeling_reason_" + output["kind"],
            path=output["path"], content_hash=output["content_hash"],
            origin_tool=origin_tool, provenance=provenance,
        )
