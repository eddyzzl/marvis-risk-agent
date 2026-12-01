"""Review declarations and deterministic partition metrics for a servicing scorecard."""
from marvis.agent.presenters.table_presentation import present_tables


TARGETS = {"roll_deterioration": "滚动恶化概率", "reached_repayment_target": "达到回款目标的概率",
           "net_principal_repayment_rate": "本金净回款率"}
SPLITS = {"train": "训练", "validation": "验证", "oot": "期外评估", "scoring": "应用评分"}


def collection_review_tables(review):
    declaration = review["request"]["declaration"]
    training = declaration["training"]
    policy = training["outcome_policy"]
    settings = [["目标", TARGETS[training["target"]]], ["观察期限（天）", policy["horizon_days"]],
                ["逾期状态", "、".join(policy["delinquent_states"])], ["分段数", training["bands"]],
                ["账户重叠", "允许跨期重复账户" if training["account_overlap"] == "allow_repeat_accounts" else "账户互斥"]]
    if policy.get("state_order"):
        settings.append(["由好到坏的状态", " → ".join(policy["state_order"])])
    if policy.get("repayment_target_bps") is not None:
        settings.append(["回款目标（基点）", policy["repayment_target_bps"]])
    if policy.get("receivable_basis"):
        settings.append(["冻结分母", "应收本金" if policy["receivable_basis"] == "principal_due" else "应收总额"])
    if training.get("max_woe_bins") is not None:
        settings.append(["最多 WOE 箱数", training["max_woe_bins"]])
    definitions = {"title": "催收评分口径", "columns": ["项目", "值"], "rows": settings,
                   "presentation_hints": {"platform_columns": [0], "raw_cells": [[2, 1]] +
                        [[i, 1] for i, (key, _) in enumerate(settings) if key == "由好到坏的状态"],
                        "platform_cells": [[i, 1] for i, (key, _) in enumerate(settings)
                                           if key in {"目标", "账户重叠", "冻结分母"}]}}
    windows = []
    references = []
    for name, label in SPLITS.items():
        partition = declaration["scoring"] if name == "scoring" else training[name]
        windows.append([label, review["sources"]["queue_counts"][name], partition.get("observation_start"),
                        partition.get("observation_end_exclusive"), partition.get("knowledge_cutoff")])
        for field, kind in (("queue", "队列"), ("features", "特征"), ("reason_dictionary", "原因字典")):
            ref = partition.get(field)
            if ref is not None:
                references.append([label, kind, ref["artifact_id"], ref["artifact_hash"]])
    return present_tables([definitions, {"title": "观察与标签时点", "columns": ["用途", "队列行数", "观察起点",
        "观察终点（不含）", "标签可知截止"], "rows": windows, "presentation_hints": {"platform_columns": [0]}},
        {"title": "催收材料版本", "columns": ["用途", "材料类型", "产物编号", "内容指纹"], "rows": references,
         "presentation_hints": {"platform_columns": [0, 1], "raw_columns": [2, 3]}}])


def render_collection_scorecard(output):
    summary = output["summary"]
    target = summary["target"]
    metrics = ("mae", "rmse") if target == "net_principal_repayment_rate" else ("auc", "ks")
    partitions = summary["partitions"]
    table = {"title": "催收评分卡评估", "columns": ["用途", "队列行数", "有效评估数", *[key.upper() for key in metrics]],
             "rows": [[SPLITS[name], partitions[name]["queue_count"], partitions[name]["evaluated_count"],
                *[partitions[name]["metrics"].get(key) for key in metrics]] for name in ("train", "validation", "oot")],
             "presentation_hints": {"platform_columns": [0]}}
    counts = output["counts"]
    return "催收评分卡已完成训练与评分。输入材料的历史真实性仍待核实。", [
        table, {"title": "催收评分结果", "columns": ["目标", "输入行数", "已评分", "已排除"],
                "rows": [[TARGETS[target], counts["source_rows"], counts["scored"], counts["excluded"]]],
                "presentation_hints": {"platform_columns": [0]}}]
