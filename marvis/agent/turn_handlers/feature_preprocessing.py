"""Explicit typed requests enter the ordinary plan review and confirmation path."""

from marvis.agent.plan_driver import DriverError
from marvis.agent.feature_preprocessing_setup import (
    PREPROCESSING_TASK_TYPES, PreprocessingSetupError, compile_feature_preprocessing_request,
)
from marvis.data.errors import DataLayerError
from marvis.feature.errors import FeatureError
from marvis.feature.preprocessing_review import prepare_preprocessing, parse_preprocessing_request
from marvis.orchestrator.evidence import payload_hash
from marvis.orchestrator.templates.feature_preprocessing import TITLES
from . import responses as responses_lane
from . import shared as shared_lane


def _overview(proposal):
    binding = proposal["slots"]["preprocessing_review"]
    request = binding["request"]
    if request["transform"]["operation"] == "derive_date_features":
        from marvis.agent.presenters.date_derivation import date_review_tables
        return date_review_tables(binding)
    return [
        {"title": "预处理定义", "columns": ["项目", "值"], "rows": [
            ["数据", request["dataset_id"]], ["内容哈希", request["content_hash"]],
            ["特征", request["columns"]], ["操作参数", request["transform"]],
            ["特殊值", request.get("sentinel_values", {})],
            ["上游参数证据", binding["parent_preprocessing_assurance"]],
            ["未见类别处理", "全部指示列为 0" if request["transform"]["operation"] == "onehot_encode"
             else "使用保存的 default_woe；缺失使用 na_woe" if request["transform"]["operation"] == "woe_encode_categorical" else "不适用"],
        ]},
        {"title": "拟合范围", "columns": ["项目", "值"], "rows": [
            ["分区定义", request["fit"]], ["拟合行数", binding["fit"]["fit_rows"]],
            ["总行数", binding["fit"]["row_count"]],
            ["成员摘要", binding["fit"]["membership_sha256"]],
        ]},
        {"title": "标签口径", "columns": ["项目", "值"], "rows": [
            ["用户声明", request.get("labels", "无需标签")],
            ["来源核实", "未核实" if request.get("labels") else "不适用"],
            ["历史可知时间", "尚未建立证明"],
            ["标签统计行数", binding["label_statistics_rows"]],
            ["缺失标签处理", "仅从标签统计排除；无监督分箱边界仍使用全部拟合特征值"
             if request.get("labels", {}).get("missing_policy") == "exclude_from_label_statistics" else "发现缺失则拒绝" if request.get("labels") else "不适用"],
        ]},
    ]


def handle_feature_preprocessing_request(runtime, repo, task, *, user_text, feature_preprocessing_request=None):
    if task.task_type not in PREPROCESSING_TASK_TYPES:
        raise DriverError("请在数据处理、特征分析或建模任务中发起预处理。")
    if (shared_lane._active_plan(runtime.plan_repo, task.id) is not None
            or shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起预处理。")
    try:
        request = (parse_preprocessing_request(feature_preprocessing_request)
                   if feature_preprocessing_request is not None else
                   compile_feature_preprocessing_request(runtime.settings, task.id, str(user_text or "")))
        proposal = prepare_preprocessing(runtime.settings, task.id, request)
    except (ValueError, FeatureError, KeyError, DataLayerError, OSError) as exc:
        repo.add_agent_message(task.id, role="user", stage="chat", content=str(user_text or ""),
                               metadata={"intent": "feature_preprocessing"})
        repo.add_agent_message(task.id, role="assistant", stage="chat",
            content=(str(exc) if isinstance(exc, PreprocessingSetupError) else
                     "预处理来源或拟合口径未通过核验。请刷新数据版本，核对字段、全部分区取值和观察标签后重新发起。"),
            metadata={"intent": "feature_preprocessing", "kind": "clarification",
                      "code": "feature_preprocessing_inputs_not_grounded", "preprocessing_setup_required": True})
        return {"task_id": task.id, "status": "clarification_required", "messages": repo.list_agent_messages(task.id)}
    digest = payload_hash(proposal)

    def persist(conn, turn):
        try:
            current = prepare_preprocessing(runtime.settings, task.id, request)
        except (ValueError, FeatureError, KeyError, DataLayerError, OSError) as exc:
            raise DriverError("预处理来源在发布审阅前变化，请重新发起。") from exc
        if payload_hash(current) != digest:
            raise DriverError("预处理来源在发布审阅前变化，请重新发起。")
        repo.add_agent_message_on_connection(conn, task.id, role="user", stage="chat", content=str(user_text or ""),
                                            metadata={"intent": "feature_preprocessing", "request_source": "typed_user_request" if feature_preprocessing_request is not None else "natural_request"})
        for message in turn.messages:
            metadata = {**message.metadata, "preprocessing_proposal": proposal, "preprocessing_proposal_hash": digest}
            content = message.content
            if metadata.get("kind") == "plan_overview":
                metadata["tables"] = _overview(proposal)
                content = ("日期衍生：请审阅日期格式、参考时间与计算方向。结果保存为新数据，活动数据不自动切换。\n"
                           if request.transform.operation == "derive_date_features" else
                           TITLES[request.transform.operation] + "：请审阅拟合范围和参数。结果保存为新数据，供后续按原参数回放。\n") + content
            repo.add_agent_message_on_connection(conn, task.id, role="assistant", stage="chat", content=content, metadata=metadata)

    shared_lane._driver(runtime).start(task_id=task.id, template_id=proposal["template_id"], tier=runtime.tier,
                                      slots=proposal["slots"], _persist_start_turn=persist)
    return responses_lane.join_turn_response(repo, task.id)
