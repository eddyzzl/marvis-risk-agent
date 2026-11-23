"""Aggregate explanation status and task-bound downloads, never customer rows."""

from pathlib import Path
from urllib.parse import quote, urlencode

from marvis.repositories.task_artifacts import stable_task_artifact_id


def reason_status_table(output):
    reason = output.get("reason_codes")
    if not isinstance(reason, dict):
        return None
    status = "可用" if reason.get("status") == "available" else "不可用"
    explanations = {
        "non_binary_model": "当前目标不是二分类风险模型",
        "unsupported_model": "该模型类型暂不支持逐户原因码",
        "score_direction_unavailable": "模型风险方向尚未确认",
        "report_score_does_not_match_model": "报告原分数与模型打分不一致，已保留原分数并撤除归因",
        "shap_unavailable": "SHAP 组件不可用",
        "positive_class_unavailable": "坏样本类别尚未确认",
        "positive_class_or_link_unavailable": "坏样本类别或概率映射尚未确认",
    }
    methods = {"scorecard_woe_zero": "相对中性 WOE 的评分卡贡献", "tree_shap": "树模型 SHAP"}
    rows = [["状态", status], ["评分行数", reason.get("row_count", 0)],
            ["有原因的行数", reason.get("rows_with_reasons", 0)],
            ["每行最多原因数", reason.get("top_n")],
            ["未匹配字典的原因项", reason.get("dictionary_missing_count", 0)]]
    if reason.get("method"):
        rows.append(["方法", methods.get(reason["method"], reason["method"])])
    if reason.get("unavailable_reason"):
        rows.append(["说明", explanations.get(reason["unavailable_reason"], "模型解释条件不足")])
    if reason.get("scoring_uses_calibration"):
        rows.append(["校准边界", "分数已校准；原因贡献解释未校准模型"])
    rows.append(["解释边界", "模型相对参考值的贡献，不代表审批结论"])
    return {"title": "逐户原因码", "columns": ["项", "值"], "rows": rows,
            "presentation_hints": {"platform_columns": [0, 1]}}


def reason_download_metadata(output, *, task_id, tasks_root, load_task_artifact):
    """Only expose handles matching immutable rows in this task's artifact ledger."""
    if not callable(load_task_artifact) or tasks_root is None:
        return []
    task_outputs = (Path(tasks_root) / str(task_id) / "outputs").resolve()
    reports = output.get("reports")
    sources = reports if isinstance(reports, list) else [output]
    labels = {"reason_evidence": "原因码证据 JSON", "csv": "评分与原因码 CSV", "xlsx": "评分与原因码 Excel"}
    downloads, seen = [], set()
    for index, source in enumerate(sources, 1):
        if not isinstance(source, dict):
            continue
        for item in source.get("reason_outputs") or []:
            if not isinstance(item, dict) or item.get("kind") not in labels:
                continue
            path, digest = item.get("path"), item.get("content_hash")
            if not isinstance(path, str) or not isinstance(digest, str):
                continue
            try:
                Path(path).resolve().relative_to(task_outputs)
            except (OSError, RuntimeError, ValueError):
                continue
            kind = "modeling_reason_" + item["kind"]
            artifact_id = stable_task_artifact_id(task_id=str(task_id), kind=kind, path=path)
            record = load_task_artifact(str(task_id), artifact_id)
            if not record or any(record.get(key) != value for key, value in {
                "task_id": str(task_id), "kind": kind, "path": path, "content_hash": digest,
            }.items()):
                continue
            if artifact_id in seen:
                continue
            seen.add(artifact_id)
            label = labels[item["kind"]]
            if len(sources) > 1:
                label = f"实验 {index} · {label}"
            downloads.append({
                "label": "下载" + label, "detail_label": label, "label_is_system": True,
                "content_hash": digest,
                "download_url": f"/api/tasks/{quote(str(task_id), safe='')}/task-artifacts/"
                                f"{quote(artifact_id, safe='')}/download?{urlencode({'expected_content_hash': digest})}",
            })
    return downloads
