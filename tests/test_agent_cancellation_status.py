"""A cancellation request must not hide a failure to persist its status."""

from types import SimpleNamespace

from marvis.agent import validation_service


def test_cancellation_status_failure_is_visible_without_replaying_stop(monkeypatch):
    calls, messages = [], []

    def get_task(task_id):
        raise OSError("private database details")

    def add_message(task_id, **message):
        messages.append(message)
        return message

    repo = SimpleNamespace(
        get_latest_job=lambda task_id: {"id": "job-1", "kind": "driver", "status": "running"},
        get_task=get_task,
        add_agent_message=add_message,
        list_agent_messages=lambda task_id: messages,
    )
    monkeypatch.setattr(validation_service, "agent_has_cancellable_work", lambda *_: True)
    result = validation_service.handle_agent_stop_message_with_callbacks(
        repo, SimpleNamespace(id="task-1"),
        request_agent_cancellation_fn=lambda *a, **k: calls.append("agent"),
        request_notebook_cancellation_fn=lambda *a, **k: calls.append("notebook"),
        request_job_cancellation_fn=lambda *a, **k: calls.append("job"),
    )
    assert calls == ["job", "notebook"]
    assert result["code"] == "cancellation_status_update_failed"
    assert "任务状态更新失败" in result["message"]
    assert "已停止当前动作" not in result["message"]
    assert "private database details" not in str(result)
