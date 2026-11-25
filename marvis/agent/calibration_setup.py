"""Explicit calibration intake; no inferred holdout or model mutation consent."""

import re

from marvis.packs.modeling.calibration_contracts import CalibrationRequest


class CalibrationSetupError(ValueError):
    pass


def is_calibration_text(text):
    return "校准" in str(text or "")


def is_calibration_start(text):
    first = re.split(r"[；;\n]", str(text or ""))[0].strip().rstrip("。")
    return bool(re.fullmatch(r"(?:请)?(?:帮我)?(?:发起|执行|运行|做|准备)\s*(?:模型)?校准", first))


FIELDS = {"实验": "experiment_id", "数据": "dataset", "标签列": "target_col", "标签编码": "label_encoding",
          "标签性质": "label_origin", "标签来源": "label_source", "缺失标签": "missing_label_policy",
          "输入空间": "input_space", "数据来源": "source_declaration", "分区列": "split_col",
          "拟合分区": "fit_values", "评估方式": "evaluation_mode", "评估分区": "evaluation_values",
          "方法": "method", "最小样本量": "min_samples", "分箱数": "n_bins", "评分口径": "score_semantics",
          "独立性声明": "independence_acknowledgement", "更新声明": "mutation_acknowledgement"}


def compile_calibration_request(settings, task_id, text):
    from marvis.packs.modeling.monitor_binding import _registry
    from marvis.repositories.data_workspace import DataWorkspaceRepository
    from marvis.repositories.modeling import ModelingRepository

    clauses = [part.strip() for part in re.split(r"[；;\n]", str(text or "")) if part.strip()]
    if not clauses or not is_calibration_start(clauses[0]) or re.search(r"[?？]|假如|例如|比如", str(text)):
        raise CalibrationSetupError("请明确发起模型校准并声明拟合、评估及更新口径；讨论、否定和提问不会创建计划。")
    values = {}
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = FIELDS.get(match[1].strip()) if match else None
        if not key or key in values:
            raise CalibrationSetupError("校准定义含未知或重复字段，请为每项明确一个值。")
        values[key] = match[2].strip()
    if not {"dataset", "experiment_id"} <= values.keys():
        raise CalibrationSetupError("请明确任务内的实验和校准数据。")
    repo = ModelingRepository(settings.db_path)
    experiment = repo.get_experiment(values["experiment_id"])
    if experiment is None or experiment.task_id != task_id:
        raise CalibrationSetupError("实验不属于当前任务，请使用实验标识。")
    registry = _registry(settings)
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    name = values.pop("dataset").strip('“”「」`"')
    matches = [d for d in registry.list_for_task(task_id) if
               (d.id == workspace.active_dataset_id if name == "当前数据" else
                name in {d.id, (registry.source_identity(d.id) or {}).get("original_name")})]
    if len(matches) != 1:
        raise CalibrationSetupError("数据名不唯一或不属于当前任务，请明确已登记的数据。")
    aliases = {
        "label_origin": {"观察": "observed"}, "missing_label_policy": {"拒绝": "reject", "排除": "exclude"},
        "input_space": {"模型特征": "model_features", "原始输入回放": "raw_replay"},
        "evaluation_mode": {"分离样本": "separate", "拟合样本": "fit_sample"},
        "method": {"保序": "isotonic", "逻辑校准": "sigmoid"},
        "score_semantics": {"模型输出为1坏概率": "model_probability_1_bad"},
        "independence_acknowledgement": {"校准不证明模型独立性": "calibration_does_not_establish_model_independence"},
        "mutation_acknowledgement": {"更新现有模型，PMML不变": "update_existing_model_pmml_unchanged"},
    }
    for key, options in aliases.items():
        if key in values:
            values[key] = options.get(values[key], values[key])
    if "label_encoding" in values:
        if not re.fullmatch(r"1\s*(?:为|是|=)?\s*坏\s*[,，、]?\s*0\s*(?:为|是|=)?\s*好", values["label_encoding"]):
            raise CalibrationSetupError("请明确标签编码为 1 坏、0 好。")
        values["label_encoding"] = "1=bad,0=good"
    try:
        for key in ("fit_values", "evaluation_values"):
            if key in values:
                values[key] = [] if values[key] == "无" else [p.strip() for p in re.split(r"[,，、]", values[key]) if p.strip()]
        for key in ("min_samples", "n_bins"):
            if key in values:
                values[key] = int(values[key])
        return CalibrationRequest.model_validate({"dataset_id": matches[0].id, "content_hash": matches[0].content_hash,
            "workspace_revision": workspace.revision, **values})
    except (ValueError, TypeError):
        raise CalibrationSetupError("还需明确观察标签、输入空间、拟合与评估分区、方法、样本量、分箱数、评分口径和两项更新声明。") from None
