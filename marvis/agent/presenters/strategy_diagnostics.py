"""Aggregate diagnostic results rendered through the existing conversation tables."""

from __future__ import annotations

import json
from marvis.agent.strategy_workflows._diagnostics import DIAGNOSTIC_LABELS


_BOUNDARY = (
    "只读诊断证据；缺失与小样本组均保留。声明尚未核实，标签历史成熟度未知。"
    "不据此作无泄漏、已纠偏、公平或合规结论。"
)


def _context_tables(output):
    declarations = output.get("diagnostic_context", {}).get("declarations", {})
    return ([{"title": "诊断口径声明（未核实）", "columns": ["口径", "声明"],
              "rows": [[DIAGNOSTIC_LABELS.get(key, key), value] for key, value in declarations.items()]}]
            if declarations else [])


def render_time_diagnostic(output):
    rows = []
    for feature in output.get("features", []):
        rows.append([
            feature["feature"], feature["time_col"], feature["observed_rows"], feature["missing_rows"],
            feature["before_window_count"], feature["in_window_count"], feature["after_window_count"],
            feature["overlap_rate"] if feature["observed_rows"] else None,
        ])
    tables = [{"title": "特征观测时间诊断", "columns": ["特征", "观测时间字段", "可观测行数",
               "缺时间证据行数", "窗口前", "窗口内", "窗口后", "窗口内占比"], "rows": rows}]
    return _BOUNDARY, tables + _context_tables(output)


def render_selection_diagnostic(output):
    rows, distributions = [], []
    for key, label in (("approval", "审批总体"), ("risk", "风险总体")):
        population = output[key]
        rows.append([label, population["count"], population["labeled_count"],
                     population["count"] - population["labeled_count"], population["bad_count"],
                     population["bad_rate"] if population["labeled_count"] else None,
                     population["label_coverage"]])
        for column in population["columns"]:
            distributions.append([label, column["column"], column["count"], column["missing_count"],
                                  column["mean"], column["median"], column["min"], column["max"]])
    tables = [
        {"title": "两总体选择差异诊断", "columns": ["总体", "样本数", "有标签数", "缺失标签数",
         "坏样本数", "观察坏率", "标签覆盖率"], "rows": rows},
        {"title": "总体字段分布", "columns": ["总体", "字段", "非空数", "缺失数", "均值", "中位数", "最小值", "最大值"],
         "rows": distributions},
    ]
    return _BOUNDARY, tables + _context_tables(output)


def render_segment_diagnostic(output):
    rows = []
    for group in [output["overall"], *output["segments"]]:
        rows.append([
            group["segment"], group["count"], group["labelled_count"],
            group["count"] - group["labelled_count"], group["approved_count"],
            group["approval_rate"], group["bad_count"], group["bad_rate"],
            json.dumps(group["reason_code_distribution"], ensure_ascii=False, sort_keys=True)
            if group["reason_code_distribution"] is not None else None,
        ])
    tables = [{"title": "分群差异证据", "columns": ["分群", "样本数", "有标签数", "缺失标签数",
               "通过数", "通过率", "坏样本数", "观察坏率", "拒绝原因分布"], "rows": rows}]
    return _BOUNDARY, tables + _context_tables(output)


DIAGNOSTIC_PRESENTERS = {
    "diagnose_time_leakage": render_time_diagnostic,
    "diagnose_selection_bias": render_selection_diagnostic,
    "segment_disparity_evidence": render_segment_diagnostic,
}
INTEGRITY_FAILURES = {}
