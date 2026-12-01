"""Present aggregate servicing evidence and task-scoped, immutable download handles."""
from urllib.parse import quote, urlencode


WARNING_METRICS = {
    "alert": "触发预警", "clear": "未触发预警", "unknown": "无法判断",
    "selected": "评估分区行数", "mature_labeled": "已成熟且有标签", "unknown_prediction": "成熟样本中无法判断",
    "true_positive": "命中坏样本", "false_positive": "误报好样本", "true_negative": "正确排除好样本",
    "false_negative": "漏报坏样本", "precision": "预警准确率", "recall_among_decided": "可判断样本召回率",
    "decision_coverage": "成熟样本可判断比例",
}


def render_warning(output):
    def table(title, values):
        return {"title": title, "columns": ["项目", "值"],
                "rows": [[WARNING_METRICS[key], value] for key, value in values.items()],
                "presentation_hints": {"platform_columns": [0]}}
    tables = [table("贷后预警结果", output["counts"])]
    evaluation = output["summary"]["evaluation"]
    if evaluation is not None:
        tables.append(table("预警效果", evaluation))
    return "行为分数、特征可用时间及标签来源由提交人声明。独立性尚待验证。", tables


def render_limits(output):
    by_currency = output["summary"]["by_currency"]
    counts = output["counts"]
    overview = {"title": "额度调整测算", "columns": ["来源行数", "观察日账户数", "排除账户数"],
                "rows": [[counts["source_rows"], counts["snapshot_accounts"], counts["excluded_accounts"]]]}
    totals = {"title": "额度影响（最小货币单位）", "columns": [
        "币种", "金额小数位", "可比账户数", "调额户数", "当前额度", "候选额度", "当前可用额度", "候选可用额度", "额度变化"],
        "rows": [], "presentation_hints": {"raw_columns": [0]}}
    risk = {"title": "同账户风险情景（最小货币单位）", "columns": [
        "币种", "有风险估计的账户数", "缺少风险估计的账户数", "当前预期损失", "候选预期损失", "预期损失变化"],
        "rows": [], "presentation_hints": {"raw_columns": [0]}}
    for item in by_currency:
        currency = item["unit"]["currency"]
        money = item["paired_totals"] or {}
        totals["rows"].append([currency, item["unit"]["minor_unit_exponent"], item["comparable_accounts"],
            item["adjusted_accounts"], *[money.get(key) for key in ("current_limit_minor", "candidate_limit_minor",
            "current_available_minor", "candidate_available_minor", "delta_limit_minor")]])
        scenario = item.get("risk")
        if scenario is not None:
            losses = scenario["totals"] or {}
            risk["rows"].append([currency, scenario["covered_accounts"], scenario["unavailable_accounts"],
                *[losses.get(key) for key in ("current_el_minor", "candidate_el_minor", "delta_el_minor")]])
    tables = [overview, totals]
    if risk["rows"]:
        tables.append(risk)
    return "情景测算按币种汇总。当前与候选额度比较使用相同账户。", tables


def account_downloads(output, *, task_id, tool, load_task_artifact):
    if not callable(load_task_artifact):
        return []
    if tool == "post_loan_collection_scorecard":
        from marvis.collection.scorecard_review import ORIGIN, OUTPUT_KINDS
        artifacts = output["artifacts"]
        requested = [
            (artifacts[name], OUTPUT_KINDS[name], ORIGIN, label) for name, label in
            (("accounts", "下载逐户明细"), ("report", "下载分期评估"), ("model", "下载冻结模型"))
        ]
    else:
        requested = [(output, tool + "_accounts", "strategy." + tool, "下载逐户明细")]
    links = []
    for handle, kind, origin, label in requested:
        artifact_id = handle.get("artifact_id")
        digest = handle.get("artifact_sha256")
        if not isinstance(artifact_id, str) or not isinstance(digest, str):
            return []
        record = load_task_artifact(task_id, artifact_id)
        if not record or any(record.get(key) != value for key, value in {
            "task_id": task_id, "kind": kind, "content_hash": digest, "origin_tool": origin,
        }.items()):
            return []
        query = urlencode({"expected_content_hash": digest})
        links.append({"label": label, "download_url": f"/api/tasks/{quote(task_id, safe='')}/task-artifacts/"
                      f"{quote(artifact_id, safe='')}/download?{query}"})
    return links
