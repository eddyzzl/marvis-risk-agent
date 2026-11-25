"""Review an exact source-bound candidate without adopting a labeling rule."""

from marvis.agent.plan_driver import DriverError
from marvis.agent.bad_definition_setup import (
    BAD_DEFINITION_TASK_TYPES, BadDefinitionSetupError, compile_bad_definition_request,
)
from marvis.agent.presenters.bad_definition import bad_definition_tables
from marvis.data.errors import DataLayerError
from marvis.orchestrator.evidence import payload_hash
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.labeling.suggestion_contracts import BadDefinitionRequest
from marvis.packs.labeling.suggestion_review import prepare_bad_definition
from . import responses as responses_lane
from . import shared as shared_lane


def handle_bad_definition_request(runtime, repo, task, *, user_text, bad_definition_request=None):
    if task.task_type not in BAD_DEFINITION_TASK_TYPES:
        raise DriverError("请在支持的数据分析任务中发起坏定义建议。")
    if (shared_lane._active_plan(runtime.plan_repo, task.id) is not None
            or shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起坏定义建议。")
    errors = (ValueError, ModelingError, KeyError, DataLayerError, OSError)
    try:
        request = (BadDefinitionRequest.model_validate(bad_definition_request) if bad_definition_request is not None
                   else compile_bad_definition_request(runtime.settings, task.id, str(user_text or "")))
        proposal = prepare_bad_definition(runtime.settings, task.id, request)
    except errors as exc:
        repo.add_agent_message(task.id, role="user", stage="chat", content=str(user_text or ""), metadata={"intent": "bad_definition"})
        repo.add_agent_message(task.id, role="assistant", stage="chat", content=(str(exc) if isinstance(exc, BadDefinitionSetupError)
            else "坏定义建议来源或口径未通过核验。请核对已完成的滚动率步骤、准确输出版本、账龄字段和状态语义后重新发起。"),
            metadata={"intent": "bad_definition", "kind": "clarification", "code": "bad_definition_inputs_not_grounded"})
        return {"task_id": task.id, "status": "clarification_required", "messages": repo.list_agent_messages(task.id)}
    digest = payload_hash(proposal)

    def persist(conn, turn):
        try:
            current = prepare_bad_definition(runtime.settings, task.id, request)
        except errors as exc:
            raise DriverError("坏定义来源在发布审阅前变化，请重新发起。") from exc
        if payload_hash(current) != digest:
            raise DriverError("坏定义来源在发布审阅前变化，请重新发起。")
        repo.add_agent_message_on_connection(conn, task.id, role="user", stage="chat", content=str(user_text or ""),
            metadata={"intent": "bad_definition", "request_source": "typed_user_request" if bad_definition_request is not None else "natural_request"})
        for message in turn.messages:
            metadata = {**message.metadata, "bad_definition_proposal": proposal, "bad_definition_proposal_hash": digest}
            content = message.content
            if metadata.get("kind") == "plan_overview":
                metadata["tables"] = bad_definition_tables(proposal["slots"]["suggestion_review"])
                content = "坏定义建议：请审阅来源、准确账龄窗口与分母。本次仅生成候选，不采用标签口径；单月转移不证明标签成熟。\n" + content
            repo.add_agent_message_on_connection(conn, task.id, role="assistant", stage="chat", content=content, metadata=metadata)

    shared_lane._driver(runtime).start(task_id=task.id, template_id=proposal["template_id"], tier=runtime.tier,
                                      slots=proposal["slots"], _persist_start_turn=persist)
    return responses_lane.join_turn_response(repo, task.id)
