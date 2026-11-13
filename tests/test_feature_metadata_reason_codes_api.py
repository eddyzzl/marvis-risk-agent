"""Material API/Agent consumers use typed metadata reasons, with tagged legacy reads."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

import marvis.api_scan_helpers as scan
from marvis.validation.feature_metadata import inspect_feature_metadata
from tests.test_material_candidate_recommendations import (
    _create_task,
    _dictionary_candidates_by_name,
    _write_materials,
)


def test_candidate_and_agent_diagnostics_share_source_reasons_without_text_decoder(tmp_path, monkeypatch):
    source = _write_materials(tmp_path / "source")
    task = _create_task(tmp_path, source=source)

    def localized_inspection(path, manifest):
        result = inspect_feature_metadata(path, manifest)
        return replace(result, blocking_errors=("本地化后的诊断文字",) if result.blocking_errors else ())

    def forbidden_text_decoder(*_args):
        raise AssertionError("v1 reasons must never be reconstructed from prose")

    monkeypatch.setattr(scan, "inspect_feature_metadata", localized_inspection)
    monkeypatch.setattr(scan, "_legacy_metadata_reason_codes", forbidden_text_decoder)
    candidates = _dictionary_candidates_by_name(scan.material_candidates_payload(task))
    dictionary = candidates["特征字典.xlsx"]["metadata_compatibility"]
    assert dictionary == {
        "status": "incompatible", "selection_count": 0,
        "blocking_errors": ["本地化后的诊断文字"],
        "reason_codes": ["missing_importance_column"], "reason_codes_version": 1,
    }
    sample = candidates["sample.csv"]["metadata_compatibility"]
    assert sample["reason_codes"] == ["sample_file"]
    assert sample["reason_codes_version"] == 1
    rows = scan.material_dictionary_diagnostics(task)["data_dictionary"]
    assert len(rows) == 1
    assert rows[0]["reasons"] == ["missing_importance_column"]
    assert rows[0]["reason_codes_version"] == 1


@pytest.mark.parametrize("limit_name", ["MAX_FEATURE_METADATA_CANDIDATES",
                                       "MAX_FEATURE_METADATA_CANDIDATE_FILE_BYTES",
                                       "MAX_FEATURE_METADATA_CANDIDATE_BYTES"])
def test_automatic_evaluation_limits_assign_reason_at_limit_check(tmp_path, monkeypatch, limit_name):
    source = _write_materials(tmp_path / "source")
    task = _create_task(tmp_path, source=source)
    monkeypatch.setattr(scan, limit_name, 0)
    payload = scan.material_candidates_payload(task)
    candidate = _dictionary_candidates_by_name(payload)["特征字典.xlsx"]["metadata_compatibility"]
    assert candidate["status"] == "not_evaluated"
    assert candidate["selection_count"] == 0
    assert candidate["reason_codes"] == ["not_evaluated"]
    assert candidate["reason_codes_version"] == 1
    assert payload["recommendation"] is None


def test_empty_and_mismatched_candidates_keep_typed_exception_or_inspection_reasons(tmp_path):
    source = _write_materials(tmp_path / "source")
    (source / "empty.csv").write_text("")
    (source / "wrong.csv").write_text("feature,category,importance\nunknown,内部,1\n")
    task = _create_task(tmp_path, source=source)
    candidates = _dictionary_candidates_by_name(scan.material_candidates_payload(task))
    for name, code in (("empty.csv", "no_table"), ("wrong.csv", "pmml_mismatch")):
        assessment = candidates[name]["metadata_compatibility"]
        assert assessment["status"] == "incompatible"
        assert assessment["reason_codes"] == [code]
        assert assessment["reason_codes_version"] == 1
        assert assessment["blocking_errors"]


def test_legacy_inspection_is_explicitly_version_zero(tmp_path, monkeypatch):
    source = _write_materials(tmp_path / "source")
    task = _create_task(tmp_path, source=source)
    monkeypatch.setattr(scan, "inspect_feature_metadata", lambda *_args: SimpleNamespace(
        selections=(), blocking_errors=("CSV: missing importance column alias",), inspection_complete=True,
    ))
    candidate = _dictionary_candidates_by_name(scan.material_candidates_payload(task))["特征字典.xlsx"]
    assert candidate["metadata_compatibility"]["reason_codes"] == ["missing_importance_column"]
    assert candidate["metadata_compatibility"]["reason_codes_version"] == 0


def test_cached_legacy_payload_is_tagged_and_new_codes_override_conflicting_prose(monkeypatch):
    monkeypatch.setattr(scan, "material_candidates_payload", lambda _task: {
        "selection": {}, "candidates": {"data_dictionary": [
            {"relative_path": "old.csv", "metadata_compatibility": {
                "status": "incompatible", "blocking_errors": ["missing feature column alias"]}},
            {"relative_path": "new.csv", "metadata_compatibility": {
                "status": "incompatible", "blocking_errors": ["missing feature column alias"],
                "reason_codes": ["missing_importance_column"], "reason_codes_version": 1}},
        ]},
    })
    rows = scan.material_dictionary_diagnostics(SimpleNamespace())["data_dictionary"]
    assert [(row["reasons"], row["reason_codes_version"]) for row in rows] == [
        (["missing_feature_column"], 0), (["missing_importance_column"], 1),
    ]
