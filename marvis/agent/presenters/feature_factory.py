"""Deterministic factory result tables and request-bound downloads."""

from urllib.parse import quote, urlencode


def render_detail_features(output):
    counts = output["status_counts"]
    text = (f"明细特征宽表已生成，保留 {output['row_count']} 个观察样本，读取 {output['detail_rows']} 条明细。"
            + ("本次复用了同一已确认请求的结果。" if output["replayed"] else "")
            + "来源可知时间与覆盖范围是未核实声明；结果尚未设为活动数据，未自动训练模型。")
    states = [("ok", "可用"), ("no_events", "无事件"), ("missing_amount", "金额缺失"),
              ("missing_distinct", "去重值缺失"), ("insufficient_coverage", "覆盖不足"), ("zero_denominator", "零分母")]
    return text, [
        {"title": "特征可用性", "columns": ["特征", *[label for _, label in states]], "rows": [
            [name, *[values.get(key, 0) for key, _ in states]] for name, values in counts.items()
        ]},
        {"title": "结果版本", "columns": ["项目", "值"], "rows": [
            ["数据", output["dataset_id"]], ["内容哈希", output["content_hash"]],
            ["新增特征数", len(counts)], ["状态列数", len(counts)],
            ["历史可用性", "来源声明，未核实"], ["活动数据", "保持原选择"],
        ]},
    ]


def factory_downloads(output):
    path = (f"/api/tasks/{quote(output['task_id'], safe='')}/feature-factory/requests/"
            f"{quote(output['request_id'], safe='')}/download/")
    query = urlencode({"proposal_hash": output["proposal_hash"]})
    return [{"label": label, "download_url": f"{path}{kind}?{query}"}
            for kind, label in (("table", "下载特征宽表"), ("evidence", "下载计算口径"))]
