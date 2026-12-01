"""Compile explicit user preprocessing definitions without choosing fit data."""

import json
import math
import re

from pydantic import ValidationError

from marvis.feature.preprocessing_contracts import PreprocessingRequest


PREPROCESSING_TASK_TYPES = frozenset({"data_join", "feature_analysis", "modeling"})
OPERATIONS = {"数值WOE": "woe_encode", "数值WOE编码": "woe_encode",
              "类别WOE": "woe_encode_categorical", "类别WOE编码": "woe_encode_categorical",
              "One-hot编码": "onehot_encode", "独热编码": "onehot_encode",
              "标准化": "normalize", "缺失填补": "impute_missing", "异常值截尾": "cap_outliers", "截尾": "cap_outliers",
              "日期衍生": "derive_date_features"}
_SUBJECT = "|".join(re.escape(name) for name in (*OPERATIONS, "特征预处理"))
_COMMAND = re.compile(r"(?:请)?(?:帮我)?(?:发起|执行|运行|做)\s*(" + _SUBJECT + r")", re.I)
_FIELDS = {"操作": "operation", "数据": "dataset", "数据表": "dataset", "特征": "columns", "特征列": "columns",
           "拟合范围": "scope", "分区列": "split_col", "训练分区": "train_values", "评估分区": "holdout_values",
           "全量用途": "acknowledgement", "方法": "method", "最多分箱": "max_bins", "手动边界": "breakpoints",
           "最小分箱占比": "min_bin_pct", "最小类别频数": "min_count", "平滑系数": "smoothing",
           "最多类别": "max_categories", "输出范围": "feature_range", "填补策略": "strategy",
           "填充值": "fill_value", "缺失指示列": "add_indicators", "下分位点": "lower_q", "上分位点": "upper_q",
           "标签列": "target_col", "标签编码": "encoding", "标签来源": "source_declaration", "标签性质": "origin",
           "缺失标签": "missing_policy", "特殊值": "sentinel_values"}


class PreprocessingSetupError(ValueError):
    pass


def is_feature_preprocessing_text(text):
    compact = re.sub(r"\s+", "", str(text or "")).casefold()
    return "特征预处理" in compact or any(name.casefold() in compact for name in OPERATIONS)


def is_feature_preprocessing_start(text):
    first = re.split(r"[；;\n]", str(text or ""))[0].strip().rstrip("。")
    return bool(_COMMAND.fullmatch(first))


def _operation(value):
    matches = {operation for name, operation in OPERATIONS.items() if name.casefold() == value.casefold()}
    if value in set(OPERATIONS.values()):
        return value
    if len(matches) == 1:
        return next(iter(matches))
    raise PreprocessingSetupError("请明确选择六类预处理中的一种操作。")


def compile_feature_preprocessing_request(settings, task_id, text):
    first = re.split(r"[；;\n]", str(text or ""))[0].strip().rstrip("。")
    if "日期衍生" in first:
        from marvis.agent.date_derivation_setup import compile_date_derivation_request
        return compile_date_derivation_request(settings, task_id, text)
    from marvis.data.backend import DataBackend
    from marvis.data.registry import DatasetRegistry
    from marvis.repositories.data_workspace import DataWorkspaceRepository
    from marvis.repositories.datasets import DatasetRepository

    clauses = [part.strip() for part in re.split(r"[；;\n]", str(text or "")) if part.strip()]
    command = _COMMAND.fullmatch(clauses[0].rstrip("。")) if clauses else None
    if not command or re.search(r"[?？]|假如|比如|例如|只(?:想|要)?(?:了解|解释|讨论)", str(text)):
        raise PreprocessingSetupError("请明确发起一种特征预处理；讨论、否定和提问不会创建计划。可在特征预处理面板中填写口径。")
    values = {}
    if command[1] != "特征预处理":
        values["operation"] = _operation(command[1])
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = _FIELDS.get(match[1].strip()) if match else None
        if not key or key in values:
            raise PreprocessingSetupError("预处理口径含未识别或重复字段，请为每项明确一个值。")
        values[key] = match[2].strip()
    if not all(key in values for key in ("operation", "dataset", "columns", "scope")):
        raise PreprocessingSetupError("还需明确操作、数据、特征及拟合范围。请在特征预处理面板中补齐。")
    operation = _operation(values.pop("operation"))
    def names(value):
        return [part.strip() for part in re.split(r"[,，、]", value) if part.strip()]
    fit = {"scope": {"训练": "training", "训练分区": "training", "全量探索": "exploratory_full"}.get(values.pop("scope"))}
    for key in ("split_col", "train_values", "holdout_values"):
        if key in values:
            value = values.pop(key)
            fit[key] = ([] if value == "无" else names(value)) if key != "split_col" else value
    if "acknowledgement" in values:
        acknowledgement = values.pop("acknowledgement")
        if acknowledgement != "仅作探索，不用于独立评估":
            raise PreprocessingSetupError("全量拟合须明确声明：仅作探索，不用于独立评估。")
        fit["full_fit_acknowledgement"] = "exploratory_only_not_independent_evaluation"
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    name = values.pop("dataset").strip('“”「」`"')
    datasets = registry.list_for_task(task_id)
    matches = [item for item in datasets if (item.id == workspace.active_dataset_id if name == "当前数据" else
               name in {item.id, (registry.source_identity(item.id) or {}).get("original_name")})]
    if len(matches) != 1:
        raise PreprocessingSetupError("数据名称不唯一或不属于当前任务，请在面板中明确选择已登记的数据。")
    dataset = matches[0]
    request = {"dataset_id": dataset.id, "content_hash": dataset.content_hash, "workspace_revision": workspace.revision,
               "columns": names(values.pop("columns")), "fit": fit}
    labels = {key: values.pop(key) for key in ("target_col", "encoding", "source_declaration", "missing_policy", "origin") if key in values}
    if labels:
        if "origin" in labels:
            labels["origin"] = {"观察": "observed", "实际观察": "observed"}.get(labels["origin"], labels["origin"])
        if "encoding" in labels:
            if not re.fullmatch(r"1\s*(?:为|是|=)?\s*坏\s*[,，、]?\s*0\s*(?:为|是|=)?\s*好", labels["encoding"]):
                raise PreprocessingSetupError("请明确标签编码为 1 坏、0 好；不会自动反转标签。")
            labels["encoding"] = "1=bad,0=good"
        if "missing_policy" in labels:
            labels["missing_policy"] = {"拒绝": "reject", "仅排除标签统计": "exclude_from_label_statistics"}.get(labels["missing_policy"], labels["missing_policy"])
        request["labels"] = labels
    try:
        for key in ("max_bins", "min_count", "max_categories"):
            if key in values:
                if not re.fullmatch(r"[0-9]+", values[key]):
                    raise ValueError("integer required")
                values[key] = int(values[key])
        for key in ("min_bin_pct", "smoothing", "lower_q", "upper_q"):
            if key in values:
                values[key] = float(values[key])
                if not math.isfinite(values[key]):
                    raise ValueError("finite number required")
        for key in ("feature_range", "breakpoints"):
            if key in values:
                values[key] = [float(part) for part in names(values[key])]
        if "fill_value" in values:
            # JSON preserves an explicitly quoted string versus a number.
            values["fill_value"] = json.loads(values["fill_value"])
        if "sentinel_values" in values:
            request["sentinel_values"] = json.loads(values.pop("sentinel_values"))
        if "add_indicators" in values:
            if values["add_indicators"] not in {"是", "否"}:
                raise ValueError("explicit indicator choice required")
            values["add_indicators"] = values["add_indicators"] == "是"
        request["transform"] = {"operation": operation, **values}
        return PreprocessingRequest.model_validate(request)
    except (ValueError, TypeError, ValidationError):
        raise PreprocessingSetupError("预处理参数尚不完整或不适用于该操作。请在特征预处理面板中核对分区、方法、数值及标签口径。") from None
