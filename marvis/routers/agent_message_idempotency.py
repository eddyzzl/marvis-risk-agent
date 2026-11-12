"""Durable, task-scoped receipts for one logical Agent message submission.

The SQLite claim is committed before dispatch and never held across a turn.
If a process dies after an effect but before recording its response, its claim
remains pending: retrying the same id must not execute that uncertain turn again.
"""

from collections.abc import Callable
import hashlib
import json
import time

from fastapi import HTTPException

from marvis.api_schemas import AgentMessageRequest
from marvis.errors import conflict, domain_error
from marvis.repositories.tasks import TaskRepository


_DUPLICATE_WAIT_SECONDS = 2.0
_DUPLICATE_POLL_SECONDS = 0.05


def run_message_submission(
    repo: TaskRepository,
    task_id: str,
    *,
    payload: AgentMessageRequest,
    operation: Callable[[], dict],
) -> dict:
    client_id = payload.client_message_id
    if client_id is None:
        return operation()
    # Preserve omitted-vs-null fields: business_objective uses that distinction.
    request_body = payload.model_dump(mode="json", exclude_unset=True)
    request_body.pop("client_message_id", None)
    request_hash = hashlib.sha256(
        json.dumps(request_body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    owned, receipt = repo.claim_agent_message_submission(task_id, client_id, request_hash)
    if not owned:
        if receipt["request_hash"] != request_hash:
            raise conflict({
                "code": "client_message_id_conflict",
                "next_action": "这条消息编号已经用于另一项请求，请重新发送修改后的内容。",
            })
        deadline = time.monotonic() + _DUPLICATE_WAIT_SECONDS
        while receipt["state"] == "processing" and time.monotonic() < deadline:
            time.sleep(_DUPLICATE_POLL_SECONDS)
            receipt = repo.get_agent_message_submission(task_id, client_id) or receipt
        if receipt["state"] == "failed":
            # Do not persist or replay arbitrary exception text, credentials or
            # internal provider bodies. A new deliberate send may use a new id.
            raise domain_error(
                status_code=receipt["error_status"] or 409,
                detail={
                    "code": "client_message_previous_failure",
                    "next_action": "这条消息此前未能完成，已避免重复执行。请先查看任务当前状态，再决定是否重新发送。",
                },
            )
        if receipt["state"] == "processing":
            return {
                "task_id": task_id,
                "status": "message_processing",
                "client_message_pending": True,
                "message": "消息仍在处理或等待恢复，已避免重复执行。请稍后刷新任务状态。",
                "messages": repo.list_agent_messages(task_id),
            }
        return {
            **json.loads(receipt["response_json"]),
            "messages": repo.list_agent_messages(task_id),
        }
    try:
        with repo.client_message_scope(task_id, client_id):
            response = operation()
    except HTTPException as exc:
        repo.finish_agent_message_submission(task_id, client_id, error_status=exc.status_code)
        raise
    except Exception:
        repo.finish_agent_message_submission(task_id, client_id, error_status=409)
        raise
    repo.finish_agent_message_submission(task_id, client_id, response=response)
    return response
