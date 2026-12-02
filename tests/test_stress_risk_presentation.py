"""Stress colors are grades of recorded metrics, shared with the batch workbook."""

import pytest

from marvis.metric_tables import metric_table_sections_from_payload


def test_pressure_table_grades_unrounded_recorded_metrics_without_mutating_values():
    stress = {
        "baseline": {"ks": 0.5},
        "per_category": [
            {
                "status": "completed",
                "ks_after": 0.55,
                "ks_delta": 0.05,
                "psi_vs_baseline": 0.12,
            },
            {
                "status": "completed",
                "ks_after": 0.400001,
                "ks_delta": -0.099999,
                "psi_vs_baseline": 0.249999,
            },
            {
                "status": "completed",
                "ks_after": 0.4,
                "ks_delta": -0.1,
                "psi_vs_baseline": 0.25,
            },
            {
                "status": "failed",
                "ks_after": 0.2,
                "ks_delta": -0.3,
                "psi_vs_baseline": 0.8,
            },
        ],
    }
    sections = metric_table_sections_from_payload({"stress_test": stress})
    table = next(s["tables"][0] for s in sections if s["title"] == "压力测试")
    cells = table["presentation"]["cells"]
    assert [[v.get("tone") for v in row[4:]] for row in cells] == [
        ["good", "warn"],
        ["warn", "warn"],
        ["bad", "bad"],
        [None, None],
    ]
    assert table["rows"][1][4:] == table["rows"][2][4:] == ["-0.1000", "0.2500"]


@pytest.mark.parametrize(
    "baseline,after,expected",
    [(0.0, 0.2, None), (0.5, None, None), (0.5, 0.45, "warn")],
)
def test_ks_severity_requires_valid_baseline_and_final_value(baseline, after, expected):
    sections = metric_table_sections_from_payload(
        {
            "stress_test": {
                "baseline": {"ks": baseline},
                "per_category": [
                    {"status": "completed", "ks_after": after, "psi_vs_baseline": 0.26}
                ],
            }
        }
    )
    table = next(s["tables"][0] for s in sections if s["title"] == "压力测试")
    assert table["presentation"]["cells"][0][4].get("tone") == expected
    assert table["presentation"]["cells"][0][5]["tone"] == "bad"


def test_workbook_marks_the_model_grade_independently_of_metric_grade(tmp_path):
    from openpyxl import load_workbook
    from marvis.output.validation_batch_excel import (
        SUMMARY_SHEET_NAME,
        ValidationBatchSummaryRow,
        write_validation_batch_excel,
    )
    from marvis.validation.stress_risk import (
        stress_ks_risk,
        stress_psi_risk,
        worst_stress_risk,
    )

    risk = worst_stress_risk(stress_ks_risk(0.5, 0.55), stress_psi_risk(0.26))
    rows = [
        ValidationBatchSummaryRow(
            ordinal=1,
            item_id="1",
            child_task_id="test",
            model_name="sample",
            model_version="test",
            oot_ks=0.5,
            oot_psi=0.12,
            pmml_status="pass",
            stress_risk=risk,
            report_complete=True,
            outcome="manual_review",
            manual_review_url="",
            error_message="",
        )
    ]
    path = write_validation_batch_excel(
        batch_name="test",
        created_at="2026-01-01",
        rows=rows,
        output_path=tmp_path / "summary.xlsx",
    )
    workbook = load_workbook(path, read_only=True)
    try:
        row = next(
            row
            for row in workbook[SUMMARY_SHEET_NAME].iter_rows(min_row=4)
            if row[9].value == "1"
        )
        assert row[4].value == "! 高风险" and row[4].fill.fgColor.rgb.endswith("FFC7CE")
        assert row[2].fill.fgColor.rgb.endswith("FFEB9C")
        assert row[3].fill.fgColor.rgb.endswith("C6EFCE")
    finally:
        workbook.close()
