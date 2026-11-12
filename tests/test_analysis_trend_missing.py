"""Versioned trend consumers must preserve missingness and historical artifacts."""
import math

import numpy as np
import pandas as pd
import pytest
from openpyxl import Workbook

from marvis.agent.renderers import _render_stability_trend
from marvis.orchestrator.eval.runtime_portfolio_trend_reference import (
    csi_trend_reference,
    score_trend_reference,
)
from marvis.output.portfolio_report import _write_trend
from marvis.packs.analysis.tools import _trend_output
from marvis.packs.analysis.trend import feature_csi_trend, score_stability_trend

VERSION = "psi.v2_with_missing"


def _baseline():
    return {
        "schema_version": 2,
        "psi_version": VERSION,
        "score_edges": [-math.inf, math.inf],
        "score_distribution": {"train": {"bin_proportions": [0.98, 0.02], "missing_rate": 0.02}},
        "feature_distributions": {"x": {
            "quantile_edges": [-math.inf, 0.5, math.inf],
            "bin_proportions": [0.882, 0.098, 0.02], "missing_rate": 0.02,
        }},
    }


def _missing_only_psi():
    return (0.7 - 0.98) * math.log(0.7 / 0.98) + (0.3 - 0.02) * math.log(0.3 / 0.02)


def test_score_trend_detects_missing_only_drift_and_exposes_rates():
    values = [0.4] * 70 + [np.nan] * 30
    output = _trend_output(score_stability_trend(_baseline(), [("2026-01", pd.DataFrame({"s": values}))], score_col="s"))
    point = output["trend"][0]
    assert point["metric"] == pytest.approx(_missing_only_psi())
    assert point["level"] == "red"
    assert output["psi_version"] == point["psi_version"] == VERSION
    assert point["missing_rate_expected"] == 0.02
    assert point["missing_rate_actual"] == 0.30
    assert point["missing_rate_delta"] == pytest.approx(0.28)
    assert point["sample_count"] == 70
    reference = score_trend_reference([-math.inf, math.inf], [0.98, 0.02], [("2026-01", values)],
                                      psi_version=VERSION, missing_rate_expected=0.02)
    assert output == reference


def test_feature_trend_uses_stored_bins_and_missing_bin():
    values = [0.1] * 630 + [0.9] * 70 + [np.nan] * 300
    baseline = _baseline()
    output = _trend_output(feature_csi_trend(baseline, [("2026-01", pd.DataFrame({"x": values}))]))
    point = output["per_feature_trend"][0]
    assert point["csi"] == pytest.approx(_missing_only_psi())
    assert point["psi_version"] == VERSION
    assert point["missing_rate_delta"] == pytest.approx(0.28)
    assert output["trend"][0]["missing_rate_delta"] == pytest.approx(0.28)
    reference = csi_trend_reference(baseline["feature_distributions"], [("2026-01", {"x": values})], psi_version=VERSION)
    assert output == reference


def test_feature_trend_repeated_values_do_not_fake_drift_against_uniform():
    values = [0.1] * 882 + [0.9] * 98 + [np.nan] * 20
    result = feature_csi_trend(_baseline(), [("2026-01", pd.DataFrame({"x": values}))])
    assert result.trend[0].metric == pytest.approx(0.0, abs=1e-15)


def test_v2_all_missing_is_a_measured_distribution_but_empty_month_is_not():
    baseline = _baseline()
    baseline["score_distribution"]["train"] = {"bin_proportions": [0.0, 1.0], "missing_rate": 1.0}
    values = [np.nan, np.inf, -np.inf]
    result = score_stability_trend(baseline, [("2026-01", pd.DataFrame({"s": values})),
                                            ("2026-02", pd.DataFrame({"s": []}))], score_col="s")
    assert result.trend[0].metric == 0.0
    assert result.trend[0].missing_rate_actual == 1.0
    assert result.trend[1].metric is None
    assert result.trend[1].missing_rate_actual is None


@pytest.mark.parametrize("entry", [
    {"bin_proportions": [1.0], "missing_rate": 0.02},
    {"bin_proportions": [0.98, 0.02], "missing_rate": 0.3},
])
def test_v2_trend_rejects_incomplete_or_inconsistent_baseline(entry):
    baseline = _baseline()
    baseline["score_distribution"]["train"] = entry
    with pytest.raises(ValueError, match="missing bin"):
        score_stability_trend(baseline, [("2026-01", pd.DataFrame({"s": [0.3]}))], score_col="s")


def test_legacy_trend_payload_and_uniform_csi_remain_unchanged():
    baseline = {"feature_distributions": {"x": {
        "quantile_edges": [-math.inf, 0.5, math.inf], "bin_proportions": [0.9, 0.1],
    }}}
    values = [0.1] * 9 + [0.9] + [np.nan] * 5
    output = _trend_output(feature_csi_trend(baseline, [("2026-01", pd.DataFrame({"x": values}))]))
    assert output == csi_trend_reference(baseline["feature_distributions"], [("2026-01", {"x": values})])
    assert "psi_version" not in output
    assert output["trend"][0]["metric"] > 0.0
    assert set(output["trend"][0]) == {"month", "metric", "level", "sample_count"}


def test_v2_trend_workbook_displays_version_and_missing_rates():
    output = _trend_output(score_stability_trend(_baseline(), [("2026-01", pd.DataFrame({"s": [0.4] * 7 + [np.nan] * 3}))], score_col="s"))
    book = Workbook()
    _write_trend(book, output)
    rows = list(book["稳定性趋势"].values)
    assert rows[0] == ("月份", "稳定性指标", "风险等级", "非缺失样本数", "计算口径", "基准缺失率", "本期缺失率", "缺失率变化")
    assert rows[1][4] == "v2（含缺失箱）"
    assert rows[1][5:] == pytest.approx((0.02, 0.3, 0.28))


def test_trend_result_cards_label_both_versions_and_missing_change():
    output = _trend_output(score_stability_trend(_baseline(), [("2026-01", pd.DataFrame({"s": [0.4] * 7 + [np.nan] * 3}))], score_col="s"))
    text, tables = _render_stability_trend(output)
    assert "含缺失箱" in text and "不可直接比较" in text
    assert tables[0]["columns"][-1] == "缺失率变化（百分点）"
    assert float(tables[0]["rows"][0][-1]) == pytest.approx(28.0)
    legacy_text, _ = _render_stability_trend({"metric_name": "psi", "trend": []})
    assert "旧版（不含缺失箱）" in legacy_text
