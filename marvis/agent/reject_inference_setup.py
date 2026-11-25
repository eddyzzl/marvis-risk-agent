"""Bounded natural intake; no default decision encoding or bad-rate hypothesis."""

import re

from marvis.packs.modeling.reject_inference_contracts import RejectInferenceRequest


_COMMAND = re.compile(r"(?:请)?(?:帮我)?(?:发起|执行|运行|做|准备)\s*拒绝推断")
_FIELDS = {"数据": "dataset", "标签列": "target_col", "标签编码": "label_encoding", "标签性质": "label_origin",
           "标签来源": "label_source", "决策列": "decision_col", "通过取值": "accepted_values", "拒绝取值": "rejected_values",
           "决策来源": "decision_source", "分区列": "split_col", "训练分区": "train_values", "评估分区": "holdout_values",
           "方法": "method", "拒绝坏率": "reject_bad_rate", "拒绝权重": "reject_weight", "评分方式": "score_mode",
           "评分列": "score_col", "评分方向": "score_direction", "无评分口径": "unscored_policy",
           "评估拒绝样本": "holdout_rejected_policy", "推断用途": "acknowledgement"}


class RejectInferenceSetupError(ValueError):
    pass


def is_reject_inference_text(text):
    return "拒绝推断" in re.sub(r"\s+", "", str(text or ""))


def is_reject_inference_start(text):
    first = re.split(r"[；;\n]", str(text or ""))[0].strip().rstrip("。")
    return bool(_COMMAND.fullmatch(first))


def compile_reject_inference_request(settings, task_id, text):
    from marvis.data.backend import DataBackend
    from marvis.data.registry import DatasetRegistry
    from marvis.repositories.data_workspace import DataWorkspaceRepository
    from marvis.repositories.datasets import DatasetRepository

    clauses = [part.strip() for part in re.split(r"[；;\n]", str(text or "")) if part.strip()]
    if not clauses or not is_reject_inference_start(clauses[0]) or re.search(r"[?？]|假如|例如|比如", str(text)):
        raise RejectInferenceSetupError("请明确发起拒绝推断并声明假设；讨论、否定或提问不会创建计划。")
    values = {}
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = _FIELDS.get(match[1].strip()) if match else None
        if not key or key in values:
            raise RejectInferenceSetupError("拒绝推断定义含未知或重复字段，请为每项明确一个值。")
        values[key] = match[2].strip()
    if not all(key in values for key in ("dataset", "split_col", "train_values", "holdout_values")):
        raise RejectInferenceSetupError("请明确数据、分区列和完整训练／评估分区。")
    def names(value):
        return [part.strip() for part in re.split(r"[,，、]", value) if part.strip()]
    fit = {"scope": "training", "split_col": values.pop("split_col"), "train_values": names(values.pop("train_values"))}
    holdout = values.pop("holdout_values")
    fit["holdout_values"] = [] if holdout == "无" else names(holdout)
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    name = values.pop("dataset").strip('“”「」`"')
    matches = [d for d in registry.list_for_task(task_id) if
               (d.id == workspace.active_dataset_id if name == "当前数据" else
                name in {d.id, (registry.source_identity(d.id) or {}).get("original_name")})]
    if len(matches) != 1:
        raise RejectInferenceSetupError("数据名不唯一或不属于当前任务，请明确已登记的数据。")
    dataset = matches[0]
    for key in ("accepted_values", "rejected_values"):
        if key in values:
            values[key] = names(values[key])
    aliases = {
        "method": {"硬标签分配": "parceling", "模糊扩增": "fuzzy_augmentation"},
        "label_origin": {"观察": "observed", "实际观察": "observed"},
        "score_mode": {"使用评分列": "column", "不使用": "none"},
        "score_direction": {"高分高风险": "higher_is_riskier", "高分低风险": "higher_is_better"},
        "unscored_policy": {"按来源顺序分配": "source_order_parceling", "全局统一概率": "uniform_fuzzy"},
        "holdout_rejected_policy": {"排除未观察样本": "exclude_unobserved"},
        "acknowledgement": {"仅训练，不作为观察标签": "inferred_training_only_not_observed"},
    }
    for key, options in aliases.items():
        if key in values:
            values[key] = options.get(values[key], values[key])
    if "label_encoding" in values:
        if not re.fullmatch(r"1\s*(?:为|是|=)?\s*坏\s*[,，、]?\s*0\s*(?:为|是|=)?\s*好", values["label_encoding"]):
            raise RejectInferenceSetupError("请明确标签编码为 1 坏、0 好；不会自动反转标签。")
        values["label_encoding"] = "1=bad,0=good"
    try:
        for key in ("reject_bad_rate", "reject_weight"):
            if key in values:
                values[key] = float(values[key])
        return RejectInferenceRequest.model_validate({"dataset_id": dataset.id, "content_hash": dataset.content_hash,
            "workspace_revision": workspace.revision, "fit": fit, **values})
    except (ValueError, TypeError):
        raise RejectInferenceSetupError("还需明确观察标签、决策编码、方法、拒绝坏率和权重、评分口径、评估排除及仅训练用途。") from None
