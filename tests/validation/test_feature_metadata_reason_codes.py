"""Source-derived metadata reasons survive message truncation and alias search."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from marvis.validation import feature_metadata
from marvis.validation.feature_metadata import (
    FeatureMetadataInspectionError,
    FeatureMetadataInspectionIncomplete,
    inspect_feature_metadata,
)


@pytest.mark.parametrize("suffix", ["csv", "xlsx", "parquet"])
@pytest.mark.parametrize("missing", [("feature",), ("category",), ("importance",),
                                      ("feature", "category", "importance")])
def test_missing_column_reasons_are_assigned_before_diagnostic_truncation(
    tmp_path: Path, direct_manifest, suffix, missing,
):
    columns = {"feature": ["x1", "x2"], "category": ["内部", "征信"], "importance": [.6, .4]}
    frame = pd.DataFrame({**{key: value for key, value in columns.items() if key not in missing},
                          "description": ["合成说明", "合成说明"]})
    path = tmp_path / f"dictionary.{suffix}"
    if suffix == "csv":
        frame.to_csv(path, index=False)
    elif suffix == "xlsx":
        frame.to_excel(path, index=False)
    else:
        frame.to_parquet(path, index=False)

    inspection = inspect_feature_metadata(path, direct_manifest, max_diagnostic_chars=5)

    assert inspection.selections == ()
    assert inspection.inspection_complete is True
    assert all(len(message) <= 5 for message in inspection.blocking_errors)
    assert inspection.reason_codes_version == 1
    assert inspection.reason_codes == tuple(f"missing_{column}_column" for column in missing)


@pytest.mark.parametrize("importance", ["", "invalid", "NaN"])
def test_invalid_values_have_typed_pmml_compatibility_reason(tmp_path, direct_manifest, importance):
    path = tmp_path / "dictionary.csv"
    path.write_text(f"feature,category,importance\nx1,内部,{importance}\nx2,征信,0.4\n")
    inspection = inspect_feature_metadata(path, direct_manifest)
    assert not inspection.selections
    assert inspection.blocking_errors
    assert inspection.reason_codes == ("pmml_mismatch",)
    assert inspection.reason_codes_version == 1


def test_pmml_coverage_failure_has_typed_reason(tmp_path, direct_manifest):
    path = tmp_path / "dictionary.csv"
    path.write_text("feature,category,importance\nother,内部,1\n")
    inspection = inspect_feature_metadata(path, direct_manifest)
    assert not inspection.selections
    assert "PMML" in inspection.blocking_errors[0]
    assert inspection.reason_codes == ("pmml_mismatch",)


def test_valid_alias_selection_discards_rejections_from_unused_aliases(tmp_path, direct_manifest):
    path = tmp_path / "dictionary.csv"
    path.write_text("feature,var,category,importance\nx1,other,内部,0.6\nx2,other2,征信,0.4\n")
    inspection = inspect_feature_metadata(path, direct_manifest)
    assert len(inspection.selections) == 1
    assert inspection.blocking_errors == ()
    assert inspection.reason_codes == ()
    assert inspection.reason_codes_version == 1


def test_mixed_sheet_limit_keeps_valid_selection_but_reports_incomplete(tmp_path, direct_manifest, monkeypatch):
    path = tmp_path / "dictionary.xlsx"
    frame = pd.DataFrame({"feature": ["x1", "x2"], "category": ["内部", "征信"], "importance": [.6, .4]})
    with pd.ExcelWriter(path) as writer:
        frame.to_excel(writer, sheet_name="valid", index=False)
        frame.assign(var=["x1", "x2"]).to_excel(writer, sheet_name="bounded", index=False)
    monkeypatch.setattr(feature_metadata, "MAX_ALIAS_ROW_EVALUATIONS", 3)
    inspection = inspect_feature_metadata(path, direct_manifest)
    assert len(inspection.selections) == 1
    assert inspection.inspection_complete is False
    assert inspection.blocking_errors
    assert inspection.reason_codes == ("not_evaluated",)


def test_empty_table_and_resource_errors_keep_codes_when_bounded(tmp_path, direct_manifest):
    path = tmp_path / "dictionary.csv"
    path.write_text("")
    with pytest.raises(FeatureMetadataInspectionError) as empty:
        inspect_feature_metadata(path, direct_manifest, max_diagnostic_chars=5)
    assert len(str(empty.value)) <= 5
    assert empty.value.reason_codes == ("no_table",)
    assert empty.value.reason_codes_version == 1

    path.write_text("feature,category,importance\nx1,内部,0.6\nx2,征信,0.4\n")
    with pytest.raises(FeatureMetadataInspectionIncomplete) as limited:
        inspect_feature_metadata(path, direct_manifest, max_rows=0, max_diagnostic_chars=5)
    assert len(str(limited.value)) <= 5
    assert limited.value.reason_codes == ("not_evaluated",)
    assert limited.value.reason_codes_version == 1
