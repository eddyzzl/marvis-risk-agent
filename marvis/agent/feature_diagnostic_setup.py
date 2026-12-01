"""Limited user-owned intake for source-bound single-variable diagnostics."""
import math
import re

from pydantic import ValidationError

from marvis.feature.diagnostic_contracts import FeatureDiagnosticRequest, parse_feature_diagnostic_request

FEATURE_DIAGNOSTIC_TASK_TYPES = frozenset({"data_join", "feature_analysis", "modeling"})
_VERB = r"(?:请)?(?:帮我)?(?:发起|执行|运行|做)\s*"
_COMMAND = re.compile(_VERB + r"(?:单变量分箱|分箱诊断)")
_PSI_COMMAND = re.compile(_VERB + r"两总体\s*PSI(?:\s*诊断)?", re.IGNORECASE)
_CORRELATION_COMMAND = re.compile(_VERB + r"相关性诊断")
_ANY_DIAGNOSTIC = re.compile(r"单变量分箱|分箱诊断|两总体\s*PSI|相关性诊断", re.IGNORECASE)
_FIELDS = {"数据": "dataset", "特征": "feature", "拟合范围": "scope", "分区列": "split_col",
           "训练分区": "train_values", "评估分区": "holdout_values", "全量用途": "acknowledgement",
           "方法": "method", "最多分箱": "max_bins", "手动边界": "breakpoints", "最小分箱占比": "min_bin_pct",
           "单调要求": "monotonic", "随机种子": "seed", "特殊值": "sentinel_values",
           "标签列": "target_col", "标签编码": "encoding", "标签来源": "source_declaration",
           "标签性质": "origin", "缺失标签": "missing_policy"}


class FeatureDiagnosticSetupError(ValueError):
    pass


_PSI_FIELDS = {"数据": "dataset", "特征": "feature", "基准人群字段": "base_column", "基准人群取值": "base_values",
               "比较人群字段": "compare_column", "比较人群取值": "compare_values", "分箱数": "bins",
               "每个人群最少行数": "min_population_rows", "特殊值": "sentinel_values"}
_CORRELATION_FIELDS = {"数据": "dataset", "特征": "features", "相关方法": "method", "相关阈值": "threshold",
                       "最少成对行数": "min_pair_rows", "样本范围": "scope", "人群字段": "population_column",
                       "人群取值": "population_values", "特殊值": "sentinel_values"}


def is_feature_diagnostic_text(text):
    first = re.split(r"[；;\n]", str(text or ""))[0]
    return bool(_ANY_DIAGNOSTIC.search(first))


def _command(text):
    text = str(text or "").strip().rstrip("。")
    for operation, pattern in (("bin_feature", _COMMAND), ("compute_psi", _PSI_COMMAND),
                               ("correlation_analysis", _CORRELATION_COMMAND)):
        if pattern.fullmatch(text):
            return operation
    return None


def is_feature_diagnostic_start(text):
    return _command(re.split(r"[；;\n]", str(text or ""))[0]) is not None


def feature_diagnostic_command(text):
    """The diagnostic operation an exact start command names, or ``None``."""
    return _command(text)


def _clauses(text, fields):
    clauses = [part.strip() for part in re.split(r"[；;\n]", str(text or "")) if part.strip()]
    values = {}
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = fields.get(match[1].strip()) if match else None
        if not key or key in values:
            raise FeatureDiagnosticSetupError("诊断口径含重复或未知字段，请逐项明确填写。")
        values[key] = match[2].strip().rstrip("。")
    return values


def _names(value):
    return [item.strip().strip('“”「」`"') for item in re.split(r"[、,，]", value) if item.strip()]


def _dataset(settings, task_id, name):
    from marvis.data.backend import DataBackend
    from marvis.data.registry import DatasetRegistry
    from marvis.repositories.data_workspace import DataWorkspaceRepository
    from marvis.repositories.datasets import DatasetRepository

    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    name = name.strip('“”「」`"')
    matches = [item for item in registry.list_for_task(task_id) if
               (item.id == workspace.active_dataset_id if name == "当前数据" else
                name in {item.id, (registry.source_identity(item.id) or {}).get("original_name")})]
    if len(matches) != 1:
        raise FeatureDiagnosticSetupError("数据名称不唯一或不属于当前任务，请在诊断面板中明确选择。")
    return matches[0], workspace


def _integer(value):
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError("integer required")
    return int(value)


def _finite_list(value):
    numbers = [float(item) for item in _names(value)]
    if not all(math.isfinite(item) for item in numbers):
        raise ValueError("finite number required")
    return numbers


def _compile_psi(settings, task_id, text):
    values = _clauses(text, _PSI_FIELDS)
    required = {"dataset", "feature", "base_column", "base_values", "compare_column", "compare_values",
                "bins", "min_population_rows"}
    if required - values.keys():
        raise FeatureDiagnosticSetupError("请明确数据、单个特征、基准与比较人群（字段和取值）、分箱数及每个人群最少行数。")
    dataset, workspace = _dataset(settings, task_id, values["dataset"])
    try:
        request = {"operation": "compute_psi", "dataset_id": dataset.id, "content_hash": dataset.content_hash,
                   "workspace_revision": workspace.revision, "feature": values["feature"],
                   "base": {"column": values["base_column"], "values": _names(values["base_values"])},
                   "compare": {"column": values["compare_column"], "values": _names(values["compare_values"])},
                   "bins": _integer(values["bins"]), "min_population_rows": _integer(values["min_population_rows"])}
        if "sentinel_values" in values:
            request["sentinel_values"] = _finite_list(values["sentinel_values"])
        return parse_feature_diagnostic_request(request)
    except (ValueError, ValidationError) as exc:
        raise FeatureDiagnosticSetupError("PSI 的人群、分箱数或样本量口径不完整或相互冲突，请明确补充；不会填默认值。") from exc


def _compile_correlation(settings, task_id, text):
    values = _clauses(text, _CORRELATION_FIELDS)
    required = {"dataset", "features", "method", "threshold", "min_pair_rows", "scope"}
    if required - values.keys():
        raise FeatureDiagnosticSetupError("请明确数据、特征列表、相关方法、相关阈值、最少成对行数和样本范围。")
    dataset, workspace = _dataset(settings, task_id, values["dataset"])
    method = {"皮尔逊": "pearson", "pearson": "pearson", "斯皮尔曼": "spearman", "spearman": "spearman"}.get(
        values["method"].strip().lower(), "invalid")
    try:
        request = {"operation": "correlation_analysis", "dataset_id": dataset.id, "content_hash": dataset.content_hash,
                   "workspace_revision": workspace.revision, "features": _names(values["features"]), "method": method,
                   "threshold": float(values["threshold"]), "min_pair_rows": _integer(values["min_pair_rows"])}
        if values["scope"] == "全部行":
            if {"population_column", "population_values"} & values.keys():
                raise ValueError("all rows cannot also name a population")
            request["all_rows_acknowledgement"] = "all_rows_of_this_dataset"
        elif values["scope"] == "指定人群":
            request["population"] = {"column": values.get("population_column", ""),
                                     "values": _names(values.get("population_values", ""))}
        else:
            raise ValueError("unknown scope")
        if "sentinel_values" in values:
            request["sentinel_values"] = _finite_list(values["sentinel_values"])
        return parse_feature_diagnostic_request(request)
    except (ValueError, ValidationError) as exc:
        raise FeatureDiagnosticSetupError("相关性诊断的特征、方法、阈值或样本范围不完整或相互冲突，请明确补充；不会填默认值。") from exc


def compile_feature_diagnostic_request(settings, task_id, text):
    from marvis.data.backend import DataBackend
    from marvis.data.registry import DatasetRegistry
    from marvis.repositories.data_workspace import DataWorkspaceRepository
    from marvis.repositories.datasets import DatasetRepository

    clauses = [part.strip() for part in re.split(r"[；;\n]", str(text or "")) if part.strip()]
    operation = _command(clauses[0]) if clauses else None
    if operation is None or re.search(r"[?？]|假如|比如|例如|只(?:想|要)?(?:了解|解释|讨论)", text):
        raise FeatureDiagnosticSetupError("请明确发起单变量分箱、两总体 PSI 或相关性诊断；否定、讨论或提问不会创建计划。")
    if operation == "compute_psi":
        return _compile_psi(settings, task_id, text)
    if operation == "correlation_analysis":
        return _compile_correlation(settings, task_id, text)
    values = {}
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = _FIELDS.get(match[1].strip()) if match else None
        if not key or key in values:
            raise FeatureDiagnosticSetupError("分箱口径含重复或未知字段，请逐项明确填写。")
        values[key] = match[2].strip().rstrip("。")
    required = {"dataset", "feature", "scope", "method", "monotonic", "target_col", "encoding", "origin", "source_declaration", "missing_policy"}
    if required - values.keys():
        raise FeatureDiagnosticSetupError("请明确数据、单个特征、拟合与评估范围、分箱方法／参数／单调要求、观察标签及缺失处理。")
    def names(value):
        return [item.strip().strip('“”「」`"') for item in re.split(r"[、,，]", value) if item.strip()]
    fit = {"scope": {"训练": "training", "全量探索": "exploratory_full"}.get(values.pop("scope"), "invalid")}
    for name in ("split_col", "train_values", "holdout_values"):
        if name in values:
            raw = values.pop(name)
            fit[name] = (names(raw) if raw != "无" else []) if name.endswith("values") else raw
    if "acknowledgement" in values:
        value = values.pop("acknowledgement")
        fit["full_fit_acknowledgement"] = "exploratory_only_not_independent_evaluation" if value == "仅探索不作独立评估" else value
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    name = values.pop("dataset").strip('“”「」`"')
    matches = [item for item in registry.list_for_task(task_id) if
               (item.id == workspace.active_dataset_id if name == "当前数据" else
                name in {item.id, (registry.source_identity(item.id) or {}).get("original_name")})]
    if len(matches) != 1:
        raise FeatureDiagnosticSetupError("数据名称不唯一或不属于当前任务，请在分箱面板中明确选择。")
    labels = {key: values.pop(key) for key in ("target_col", "encoding", "origin", "source_declaration", "missing_policy")}
    if not re.fullmatch(r"1\s*(?:为|是|=)?\s*坏\s*[,，、]?\s*0\s*(?:为|是|=)?\s*好", labels["encoding"]):
        raise FeatureDiagnosticSetupError("请明确标签编码为 1 坏、0 好，不会自动反转标签。")
    labels["encoding"] = "1=bad,0=good"
    labels["origin"] = {"观察": "observed", "实际观察": "observed"}.get(labels["origin"], labels["origin"])
    labels["missing_policy"] = {"拒绝": "reject", "仅排除标签统计": "exclude_from_label_statistics"}.get(labels["missing_policy"], labels["missing_policy"])
    request = {"operation": "bin_feature", "dataset_id": matches[0].id, "content_hash": matches[0].content_hash,
               "workspace_revision": workspace.revision, "feature": values.pop("feature"), "fit": fit, "labels": labels}
    values["method"] = {"等频": "equal_frequency", "等宽": "equal_width", "手动": "manual", "卡方合并": "chimerge", "决策树": "tree"}.get(values["method"], values["method"])
    values["monotonic"] = {"不约束": "none", "自动方向": "auto", "递增": "increasing", "递减": "decreasing"}.get(values["monotonic"], values["monotonic"])
    try:
        for key in ("max_bins", "seed"):
            if key in values:
                if not re.fullmatch(r"[0-9]+", values[key]):
                    raise ValueError("integer required")
                values[key] = int(values[key])
        if "min_bin_pct" in values:
            values["min_bin_pct"] = float(values["min_bin_pct"])
        for key in ("breakpoints", "sentinel_values"):
            if key in values:
                values[key] = [float(item) for item in names(values[key])]
                if not all(math.isfinite(item) for item in values[key]):
                    raise ValueError("finite number required")
        if "sentinel_values" in values:
            request["sentinel_values"] = values.pop("sentinel_values")
        request["binning"] = values
        return FeatureDiagnosticRequest.model_validate(request)
    except (ValueError, ValidationError) as exc:
        raise FeatureDiagnosticSetupError("分箱方法、参数、分区或标签口径不完整或相互冲突，请明确补充；不会填默认值。") from exc
