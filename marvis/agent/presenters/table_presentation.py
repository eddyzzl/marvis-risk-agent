"""Add display-only cell contracts to evidence tables without changing evidence.

The original columns/rows remain the source for audit, copying and exports.
Only this presenter chooses display types and compact summaries; clients do not
infer business results from strings. Historical messages use the same projection.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
import math
from pathlib import Path, PureWindowsPath
import re
from typing import Any
from urllib.parse import quote

from marvis.agent.presenters.display_labels import metric_label, recipe_label


_LABELS = {
    "rule_id": "规则编号", "entry_id": "条目编号", "candidate_id": "候选编号",
    "experiment_id": "实验编号", "artifact_id": "产物编号", "Artifact ID": "产物编号",
    "task_id": "任务编号", "dataset_id": "数据集编号", "plan_id": "计划编号",
    "step_id": "步骤编号", "content_hash": "内容指纹", "Content Hash": "内容指纹",
    "input_hash": "输入指纹", "model_hash": "模型指纹", "split_hash": "切分指纹",
    "priority": "优先级", "condition": "条件", "action": "动作", "status": "状态",
    "tool": "工具", "tool_name": "工具", "tool_ref": "工具", "renderer_hint": "工具",
    "path": "文件", "filename": "文件名", "file_path": "文件", "download_url": "下载地址",
    "Kind": "类型", "kind": "类型", "value": "值", "metric": "指标",
    "params": "参数", "parameters": "参数", "metrics": "指标", "reason": "原因",
    "max_iter": "最大迭代次数", "solver": "求解器", "learning_rate": "学习率",
    "n_estimators": "估计器数量", "max_depth": "最大深度", "num_leaves": "叶节点数",
    "min_child_samples": "叶节点最少样本数", "subsample": "样本采样比例",
    "colsample_bytree": "特征采样比例", "reg_alpha": "L1 正则强度",
    "reg_lambda": "L2 正则强度", "random_state": "随机种子", "n_jobs": "并行数",
    "class_weight": "类别权重", "penalty": "正则方式", "C": "正则强度倒数",
}
_TOOLS = {
    "make_split": "切分样本", "screen_features": "筛选特征", "select_features": "精选特征",
    "configure_tuning": "配置调参", "tune_hyperparameters": "调优超参数",
    "train_model": "训练模型", "train_models": "训练候选模型",
    "compare_experiments": "比较候选实验", "select_experiment": "选择最终模型",
    "post_training_action": "交付模型", "export_pmml": "导出 PMML",
    "handoff_to_validation": "移交验证", "create_challenger_backtest": "创建挑战者回测",
    "generate_model_report": "生成模型报告", "generate_model_reports": "生成模型报告",
    "export_dataset": "导出数据集", "score_dataset": "数据集打分",
}
_STATUS = {
    "succeeded": ("已完成", "good"), "completed": ("已完成", "good"),
    "success": ("已完成", "good"), "pass": ("通过", "good"),
    "passed": ("通过", "good"), "accepted": ("已通过", "good"),
    "available": ("可用", "good"), "green": ("正常", "good"),
    "failed": ("失败", "bad"), "fail": ("未通过", "bad"),
    "blocked": ("未通过", "bad"), "red": ("异常", "bad"),
    "warning": ("需复核", "warn"), "warn": ("需复核", "warn"),
    "partial": ("部分完成", "warn"), "missing": ("缺失", "warn"),
    "amber": ("需关注", "warn"), "awaiting_confirm": ("待确认", "warn"),
    "running": ("进行中", "info"), "pending": ("待执行", "muted"),
    "skipped": ("已跳过", "muted"), "unsupported": ("不支持", "muted"),
    "cancelled": ("已取消", "muted"), "not_requested": ("未启用", "muted"),
    "overridden": ("已人工放行", "warn"),
    "candidate": ("候选", "info"), "recommended": ("推荐", "good"),
    "recommend": ("推荐", "good"), "not_recommended": ("不推荐", "muted"),
    "caution": ("慎用", "warn"), "watch": ("关注", "warn"),
    "not_evaluated": ("未评估", "muted"), "leakage": ("泄漏", "bad"),
    "suspected": ("疑似", "warn"), "deteriorating": ("恶化", "bad"),
    "improving": ("改善", "good"), "stable": ("稳定", "good"),
    "monotonic": ("单调", "good"), "high": ("高", "muted"),
    "medium": ("中", "muted"), "low": ("低", "muted"),
}
for _label, _tone in tuple(_STATUS.values()) + (
    ("可用", "good"), ("不可用", "bad"), ("需检查", "warn"),
    ("是", "good"), ("否", "muted"), ("正常", "good"), ("异常", "bad"),
):
    _STATUS[_label] = (_label, _tone)

_STATUS_ROLES = {
    "状态", "status", "判级", "总体判级", "等级", "可用性", "风险等级", "风险级别",
    "结果", "结论", "建议", "Agent建议", "趋势", "排序性", "result", "verdict", "suggestion",
}
_TOOL_ROLES = {"工具", "tool", "tool_name", "tool_ref", "renderer_hint", "动作", "action"}
_NAME_ROLES = {
    "特征", "特征A", "特征B", "特征名", "特征名称", "变量", "字段", "字段名", "验证字段",
    "列", "分数列", "样本权重列", "特征表", "模型名", "名称", "类别", "未分类特征",
    "feature", "feature name", "field", "field name", "column", "column name", "variable",
    "validation field", "validation fields", "category", "name",
    "target_col", "split_col", "time_col", "sample_weight_col", "score_col", "points_col",
    "feature_col", "category_col", "importance_col", "pmml_output_field",
    "目标字段", "样本划分字段", "时间字段", "PMML 分数字段", "特征列", "类别列", "重要性列",
}
_INTERVAL_ROLES = {
    "区间", "band 区间", "分箱区间", "分数区间", "范围", "interval", "bin interval", "score range", "range",
}
_KEY_ROLES = {"指标", "metric", "项目", "项", "参数", "字段", "能力", "检查项"}
_FILE_ROLES = {"文件", "文件名", "路径", "path", "file_path", "filename", "下载地址", "download_url"}
_MIXED_ARTIFACT_ROLES = {"产物", "产物/任务"}
_FILE_SUFFIXES = {
    ".joblib", ".pkl", ".pickle", ".onnx", ".pmml", ".xlsx", ".xls", ".csv", ".parquet",
    ".json", ".md", ".docx", ".pdf", ".html", ".png", ".svg", ".webp", ".zip",
    ".yaml", ".yml", ".txt", ".npy", ".npz",
}
_ID_ROLES = {
    "编号", "规则编号", "条目编号", "候选编号", "实验编号", "产物编号", "任务编号",
    "数据集编号", "内容指纹", "输入指纹", "模型指纹", "切分指纹", "Artifact ID",
    "Content Hash", "数据集 SHA-256", "文件 SHA-256", "实验", "产物", "数据集",
}
_COUNT_ROLES = {"#", "行数", "样本数", "数量", "特征数", "调参轮数", "候选特征数", "优先级", "priority"}
_NUMBER = re.compile(r"^[+-]?(?:\d+(?:,\d{3})*(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?%?$")
_HASH = re.compile(r"^(?:sha256:)?[a-fA-F0-9]{32,}$")
_CODE = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:[_.][A-Za-z0-9]+)+$")
_SPLITS = {"train": "训练", "test": "测试", "oot": "OOT", "训练集": "训练", "测试集": "测试"}
_METRIC_TABLES = {"模型指标", "最优 trial 指标", "最优实验指标", "最终模型指标", "所选实验评估指标"}
_SUMMARY_METRICS = (
    "test_ks", "test_auc", "oot_ks", "oot_auc", "train_ks", "train_auc",
    "test_rmse", "oot_rmse", "test_mae", "oot_mae",
)


def _label(value: Any) -> str:
    text = str(value)
    return _LABELS.get(text, metric_label(text))


def _number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (float, int)):
        try:
            return math.isfinite(value)
        except OverflowError:
            return False
    if not isinstance(value, str) or not _NUMBER.fullmatch(value.strip()):
        return False
    try:
        return math.isfinite(float(value.strip().replace(",", "").removesuffix("%")))
    except (OverflowError, ValueError):
        return False


def _structured_value(value: Any) -> Mapping | list | tuple | None:
    if isinstance(value, (Mapping, list, tuple)):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not (2 <= len(text) <= 16_384 and text[0] in "{[" and text[-1] in "}]"):
        return None
    # Historical Python reprs are data, never executable expressions. Bound both
    # source length and AST work before literal_eval; reject calls/comprehensions.
    try:
        tree = ast.parse(text, mode="eval")
        pending = [(tree, 0)]
        visited = 0
        while pending:
            node, depth = pending.pop()
            visited += 1
            if visited > 1024 or depth > 12:
                return None
            if not isinstance(node, (ast.Expression, ast.Dict, ast.List, ast.Tuple,
                                     ast.Constant, ast.UnaryOp, ast.UAdd, ast.USub, ast.Load)):
                return None
            pending.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
        parsed = ast.literal_eval(tree)
        return parsed if isinstance(parsed, (dict, list, tuple)) else None
    except (SyntaxError, ValueError, TypeError, MemoryError, RecursionError):
        return None


def _file_spec(value: str, *, workspace: Path | str | None, task_id: str | None) -> dict:
    """Name files everywhere, link only an existing file inside this task root.

    The URL is not an authorization grant: the artifact endpoint still checks
    the requesting principal, registry ownership and immutable content snapshot.
    """
    spec = {"type": "file", "label": PureWindowsPath(value).name or Path(value).name or "文件"}
    if not workspace or not task_id or task_id in {".", ".."} or "/" in task_id or "\\" in task_id:
        return spec
    # URLs and Windows paths cannot become local artifact paths on this host.
    if "://" in value or "\\" in value or value.startswith("/api/"):
        return spec
    try:
        root = Path(workspace).absolute()
        task_root = root / "tasks" / task_id
        path = Path(value)
        candidate = path if path.is_absolute() else root / path
        relative = candidate.relative_to(task_root)
        if not relative.parts or ".." in relative.parts:
            return spec
        cursor = root
        for part in ("tasks", task_id, *relative.parts):
            cursor /= part
            if cursor.is_symlink():
                return spec
        if not candidate.is_file():
            return spec
        candidate.resolve(strict=True).relative_to(task_root.resolve(strict=True))
        spec["download_url"] = "/api/artifacts/" + quote(candidate.relative_to(root).as_posix(), safe="/")
    except (OSError, RuntimeError, ValueError):
        pass
    return spec


def _cell(value: Any, *, role: str, workspace: Path | str | None,
          task_id: str | None, depth: int = 0) -> dict:
    # A name can itself look like a Python literal, number, path or digest.
    # Preserve it before attempting any presentation inference.
    if (role in _NAME_ROLES or role.lower() in _NAME_ROLES
            or role in _INTERVAL_ROLES or role.lower() in _INTERVAL_ROLES):
        return {"type": "text"}
    structured = _structured_value(value)
    if structured is not None:
        if depth >= 3:
            return {"type": "text", "detail": True}
        pairs = structured.items() if isinstance(structured, Mapping) else enumerate(structured, start=1)
        entries = []
        for index, (key, item) in enumerate(pairs):
            if index >= 40:
                break
            entry = {
                "label": _label(key), "value": item,
                "spec": _cell(item, role=str(key), workspace=workspace, task_id=task_id, depth=depth + 1),
            }
            if _label(key) == str(key) and str(key) not in _LABELS:
                entry["raw_label"] = True
            entries.append(entry)
        return {"type": "key_values", "entries": entries, "truncated": len(structured) > len(entries)}
    text = str(value) if value is not None else ""
    if role in _STATUS_ROLES:
        label, tone = _STATUS.get(text, (text, "muted"))
        spec = {"type": "status", "label": label, "tone": tone}
        if text not in _STATUS:
            spec["raw_label"] = True
        return spec
    if role in _TOOL_ROLES:
        if text in _TOOLS:
            return {"type": "text", "label": _TOOLS[text]}
        if _CODE.fullmatch(text):
            return {"type": "text", "detail": True}
    if text and (text.startswith(("/", "~/")) or re.match(r"^[A-Za-z]:[\\/]", text)
                 or role in _FILE_ROLES
                 or (role in _MIXED_ARTIFACT_ROLES and Path(text).suffix.lower() in _FILE_SUFFIXES)):
        return _file_spec(text, workspace=workspace, task_id=task_id)
    if (role in _ID_ROLES or role.endswith(("_id", "_hash"))
            or (isinstance(value, str) and _HASH.fullmatch(text))) and text:
        return {"type": "identifier"}
    if _number(value):
        count = role in _COUNT_ROLES or role.endswith(("_count", "_rows", "_n_boot"))
        return {"type": "number", "decimals": 0 if count else 4}
    if role in {"算法", "recipe"} and recipe_label(text) != text:
        return {"type": "text", "label": recipe_label(text)}
    if role in {"划分", "split"} and text in _SPLITS:
        return {"type": "text", "label": _SPLITS[text]}
    if text.lstrip().startswith(("{", "[")):
        return {"type": "text", "detail": True}
    return {"type": "text"}


def _summary(title: str, columns: list, rows: list) -> list[dict]:
    """Select existing scalars from explicit table families, never derive metrics."""
    if title in {"切分计数（train/test/oot）", "切分样本", "样本切分"} and columns[:2] == ["划分", "行数"]:
        return [
            {"label": _SPLITS[str(row[0])], "value": row[1]}
            for row in rows if isinstance(row, (list, tuple)) and len(row) >= 2
            and str(row[0]) in _SPLITS and _number(row[1])
        ][:3]
    if title in _METRIC_TABLES and columns[:2] == ["指标", "值"]:
        values = {str(row[0]): row[1] for row in rows if isinstance(row, (list, tuple)) and len(row) >= 2}
        selected = []
        for key in _SUMMARY_METRICS:
            label = metric_label(key)
            value = values.get(label, values.get(key))
            if _number(value):
                # Summary strings use the same display precision as numeric cells.
                numeric = float(str(value).replace(",", "").removesuffix("%"))
                suffix = "%" if str(value).endswith("%") else ""
                selected.append({"label": label, "value": f"{numeric:.4f}{suffix}"})
            if len(selected) == 3:
                break
        return selected
    return []


def _column_hints(table: dict, columns: list) -> tuple[set[int], set[int], set[int]]:
    """Respect producer provenance; never identify user columns by their names.

    Historical tables predate the hints. Known dynamic-table families use a
    conservative compatibility rule based on their producer's fixed table title;
    aggregate columns without provenance are all raw, so a customer group called
    status can never become a platform verdict.
    """
    hints = table.get("presentation_hints")
    if not isinstance(hints, dict):
        title = str(table.get("title") or "")
        dynamic = list(range(1, len(columns)))
        if title == "聚合结果":
            hints = {"raw_headers": list(range(len(columns))), "raw_columns": list(range(len(columns)))}
        elif title in {"相关矩阵", "平均迁徙率矩阵"}:
            hints = {"raw_headers": dynamic, "raw_columns": [0], "number_columns": dynamic}
        elif title == "相邻观测状态转移率":
            hints = {"raw_headers": list(range(2, len(columns))), "raw_columns": [0], "number_columns": dynamic}
        elif title == "同样本模型评分指标":
            hints = {"raw_headers": list(range(3, len(columns) - 1)), "number_columns": list(range(3, len(columns)))}
        elif title.startswith("按「") and title.endswith("分布（逐划分）"):
            hints = {"raw_headers": dynamic, "number_columns": dynamic}
        else:
            hints = {}

    def indices(key: str) -> set[int]:
        values = hints.get(key)
        if not isinstance(values, list):
            return set()
        return {index for index in values if type(index) is int and 0 <= index < len(columns)}

    return indices("raw_headers"), indices("raw_columns"), indices("number_columns")


def present_table(table: dict, *, workspace: Path | str | None = None,
                  task_id: str | None = None) -> dict:
    """Return a fresh table envelope; never alter original rows or columns."""
    columns, rows = table.get("columns"), table.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list):
        return table
    title = str(table.get("title") or "")
    raw_headers, raw_columns, number_columns = _column_hints(table, columns)
    hints = table.get("presentation_hints") or {}
    platform_columns = hints.get("platform_columns", []) if isinstance(hints, dict) else []
    platform_columns = {index for index in platform_columns if type(index) is int} if isinstance(platform_columns, list) else set()
    # A mixed key/value table can label selected system-owned values without
    # translating adjacent user names or declarations.
    def cell_positions(key):
        positions = hints.get(key, []) if isinstance(hints, dict) else []
        return {
            tuple(position) for position in positions
            if isinstance(position, (list, tuple)) and len(position) == 2
            and all(type(index) is int for index in position)
            and 0 <= position[0] < len(rows) and 0 <= position[1] < len(columns)
        } if isinstance(positions, list) else set()

    platform_cells = cell_positions("platform_cells")
    raw_cells = cell_positions("raw_cells")
    cells = []
    for row_index, row in enumerate(rows):
        if not isinstance(row, (list, tuple)):
            cells.append([])
            continue
        specs = []
        for index, value in enumerate(row):
            if index in raw_columns or (row_index, index) in raw_cells:
                specs.append({"type": "text"})
                continue
            if index in number_columns:
                specs.append({"type": "number", "decimals": 4} if _number(value) else {"type": "text"})
                continue
            if (index in platform_columns or (row_index, index) in platform_cells) and isinstance(value, str):
                # The producer explicitly marks system copy. Source rows stay
                # unchanged; user names remain raw unless separately declared.
                specs.append({"type": "text", "label": value})
                continue
            role = str(columns[index]) if index < len(columns) else ""
            if index == 0 and title in {"模型交付", "训练后交付状态"}:
                role = "工具"
            # In key/value tables the row key describes the value; it is not a
            # customer field name merely because the first header says 字段.
            if (index == 1 and len(columns) == 2 and columns[0] in _KEY_ROLES
                    and columns[1] in {"值", "value", "Value", "候选值", "状态/值", "工具证据"}):
                role = str(row[0])
            spec = _cell(value, role=role, workspace=workspace, task_id=task_id)
            if index == 0 and role in _KEY_ROLES and role not in _NAME_ROLES:
                label = _label(value)
                if label != str(value):
                    spec = {"type": "text", "label": label}
            specs.append(spec)
        cells.append(specs)
    return {
        **table,
        "presentation": {
            "version": 1,
            "columns": [str(column) if index in raw_headers else _label(column)
                        for index, column in enumerate(columns)],
            "raw_headers": sorted(raw_headers),
            "cells": cells,
            "summary": _summary(title, columns, rows),
        },
    }


def present_tables(tables: list, *, workspace: Path | str | None = None,
                   task_id: str | None = None) -> list:
    return [present_table(table, workspace=workspace, task_id=task_id)
            if isinstance(table, dict) else table for table in tables]


def enrich_message_tables(messages: list[dict], *, workspace: Path | str | None,
                          task_id: str) -> None:
    """Project returned assistant tables only; repository records stay unchanged."""
    for message in messages:
        if message.get("role") != "assistant":
            continue
        metadata = message.get("metadata")
        if not isinstance(metadata, dict) or not isinstance(metadata.get("tables"), list):
            continue
        message["metadata"] = {
            **metadata,
            "tables": present_tables(metadata["tables"], workspace=workspace, task_id=task_id),
        }


__all__ = ["enrich_message_tables", "present_table", "present_tables"]
