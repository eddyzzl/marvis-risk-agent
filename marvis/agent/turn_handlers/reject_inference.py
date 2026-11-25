"""Review user-owned reject-inference assumptions before ordinary plan confirmation."""

from marvis.agent.plan_driver import DriverError
from marvis.agent.reject_inference_setup import RejectInferenceSetupError, compile_reject_inference_request
from marvis.data.errors import DataLayerError
from marvis.feature.errors import FeatureError
from marvis.orchestrator.evidence import payload_hash
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.reject_inference_contracts import RejectInferenceRequest
from marvis.packs.modeling.reject_inference_review import prepare_reject_inference
from . import responses as responses_lane
from . import shared as shared_lane


def _overview(proposal):
    binding = proposal["slots"]["reject_inference_review"]
    request = binding["request"]
    return [
        {"title": "拒绝推断定义", "columns": ["项目", "值"], "rows": [
            ["数据", request["dataset_id"]], ["内容哈希", request["content_hash"]],
            ["决策字段", request["decision_col"]], ["通过取值", request["accepted_values"]],
            ["拒绝取值", request["rejected_values"]], ["决策来源声明", request["decision_source"]],
            ["观察标签", request["target_col"]], ["标签编码", "1 坏、0 好"],
            ["标签来源声明", request["label_source"]], ["来源状态", "用户声明，尚未核实"],
        ]},
        {"title": "训练与评估边界", "columns": ["项目", "值"], "rows": [
            ["分区定义", request["fit"]], ["成员计数", binding["counts"]],
            ["上游参数证据", binding["parent_preprocessing_assurance"]],
            ["未观察的评估拒绝样本", "按已声明口径排除，不推断标签"],
            ["推断标签用途", "仅训练，不能作为观察标签或独立评估证据"],
        ]},
        {"title": "推断假设", "columns": ["项目", "值"], "rows": [
            ["方法", request["method"]], ["拒绝坏率假设", request["reject_bad_rate"]],
            ["拒绝样本权重", request["reject_weight"]], ["评分列", request.get("score_col", "不使用")],
            ["评分方向", request.get("score_direction", "不适用")], ["无评分口径", request.get("unscored_policy", "不适用")],
            ["结果限制", "坏率假设不保证等于实际加权推断比例；没有证明选择偏差已纠正"],
        ]},
    ]


def handle_reject_inference_request(runtime, repo, task, *, user_text, reject_inference_request=None):
    if task.task_type != "modeling":
        raise DriverError("请在建模任务中发起拒绝推断。")
    if (shared_lane._active_plan(runtime.plan_repo, task.id) is not None
            or shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起拒绝推断。")
    errors = (ValueError, ModelingError, FeatureError, KeyError, DataLayerError, OSError)
    try:
        request = (RejectInferenceRequest.model_validate(reject_inference_request) if reject_inference_request is not None
                   else compile_reject_inference_request(runtime.settings, task.id, str(user_text or "")))
        proposal = prepare_reject_inference(runtime.settings, task.id, request)
    except errors as exc:
        repo.add_agent_message(task.id, role="user", stage="chat", content=str(user_text or ""), metadata={"intent": "reject_inference"})
        repo.add_agent_message(task.id, role="assistant", stage="chat",
            content=(str(exc) if isinstance(exc, RejectInferenceSetupError) else
                     "拒绝推断来源或假设未通过核验。请核对决策编码、观察标签、训练分区、未观察评估样本处理及推断假设后重新发起。"),
            metadata={"intent": "reject_inference", "kind": "clarification", "code": "reject_inference_inputs_not_grounded"})
        return {"task_id": task.id, "status": "clarification_required", "messages": repo.list_agent_messages(task.id)}
    digest = payload_hash(proposal)

    def persist(conn, turn):
        try:
            current = prepare_reject_inference(runtime.settings, task.id, request)
        except errors as exc:
            raise DriverError("拒绝推断来源在发布审阅前变化，请重新发起。") from exc
        if payload_hash(current) != digest:
            raise DriverError("拒绝推断来源在发布审阅前变化，请重新发起。")
        repo.add_agent_message_on_connection(conn, task.id, role="user", stage="chat", content=str(user_text or ""),
                                             metadata={"intent": "reject_inference", "request_source": "typed_user_request" if reject_inference_request is not None else "natural_request"})
        for message in turn.messages:
            metadata = {**message.metadata, "reject_inference_proposal": proposal, "reject_inference_proposal_hash": digest}
            content = message.content
            if metadata.get("kind") == "plan_overview":
                metadata["tables"] = _overview(proposal)
                content = "拒绝推断：请审阅假设和训练范围。将保存独立的推断标签及权重，原始标签保留，不自动切换活动数据。\n" + content
            repo.add_agent_message_on_connection(conn, task.id, role="assistant", stage="chat", content=content, metadata=metadata)

    shared_lane._driver(runtime).start(task_id=task.id, template_id=proposal["template_id"], tier=runtime.tier,
                                      slots=proposal["slots"], _persist_start_turn=persist)
    return responses_lane.join_turn_response(repo, task.id)
