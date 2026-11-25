"""Shared natural and typed review, followed by the native factory workflow."""

from marvis.agent.feature_factory_setup import (
    FEATURE_FACTORY_TASK_TYPES, FeatureFactorySetupError,
    compile_feature_factory_request, feature_factory_overview,
)
from marvis.agent.plan_driver import DriverError
from marvis.risk_context.feature_factory_service import FeatureFactoryError, FeatureFactoryInput, FeatureFactoryRequest, FeatureFactoryService
from . import responses as responses_lane
from . import shared as shared_lane


def handle_feature_factory_request(runtime, repo, task, *, user_text, feature_factory_request=None):
    if task.task_type not in FEATURE_FACTORY_TASK_TYPES:
        raise DriverError("请在数据处理、特征分析、建模或策略分析任务中发起明细特征工厂。")
    if (shared_lane._active_plan(runtime.plan_repo, task.id) is not None
            or shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起明细特征工厂。")
    actor = getattr(runtime.local_principal, "id", None)
    if not actor:
        raise DriverError("当前会话已失效，请刷新后重新发起。")
    service = FeatureFactoryService(runtime.settings)
    try:
        request = (FeatureFactoryRequest.model_validate(feature_factory_request)
                   if feature_factory_request is not None else
                   compile_feature_factory_request(runtime.settings, task.id, user_text, service.registry))
        proposal = service.prepare(task.id, request, actor)
    except (ValueError, OSError) as exc:
        text = (str(exc) if isinstance(exc, FeatureFactorySetupError) else
                "来源或计算口径未通过核验，请刷新数据并检查字段、时间、单位和覆盖声明后重新发起。")
        repo.add_agent_message(task.id, role="user", stage="chat", content=str(user_text or ""), metadata={"intent": "feature_factory"})
        repo.add_agent_message(task.id, role="assistant", stage="chat", content=text, metadata={
            "intent": "feature_factory", "kind": "clarification", "code": "feature_factory_inputs_not_grounded",
            "feature_factory_setup_required": True,
        })
        return {"task_id": task.id, "status": "clarification_required", "messages": repo.list_agent_messages(task.id)}
    inputs = FeatureFactoryInput(request_id=proposal["request_id"], proposal_hash=proposal["proposal_hash"])

    def persist(conn, turn):
        try:
            service.review_on_connection(conn, task.id, inputs, actor)
        except (FeatureFactoryError, OSError, ValueError) as exc:
            raise DriverError("来源或工作区在发布审阅前已变化，请刷新后重新发起。") from exc
        repo.add_agent_message_on_connection(conn, task.id, role="user", stage="chat", content=str(user_text or ""), metadata={
            "intent": "feature_factory", "request_source": "typed_user_request" if feature_factory_request is not None else "natural_request",
        })
        for message in turn.messages:
            metadata = {**message.metadata, "feature_factory_proposal": proposal}
            content = message.content
            if metadata.get("kind") == "plan_overview":
                metadata["tables"] = feature_factory_overview(proposal)
                content = "请审阅明细特征的两张来源表和计算口径。来源可知时间与覆盖范围仍是未核实声明。\n" + content
            repo.add_agent_message_on_connection(conn, task.id, role="assistant", stage="chat", content=content, metadata=metadata)

    shared_lane._driver(runtime).start(
        task_id=task.id, template_id="detail_feature_factory", tier=runtime.tier,
        slots={"feature_request_id": inputs.request_id, "feature_proposal_hash": inputs.proposal_hash},
        _persist_start_turn=persist,
    )
    return responses_lane.join_turn_response(repo, task.id)
