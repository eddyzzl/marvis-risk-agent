from copy import deepcopy
from types import SimpleNamespace

from fastapi.testclient import TestClient

from marvis.agent_memory.models import MemoryCandidate
from marvis.agent_memory.store import AgentMemoryStore
from marvis.api_memory_reference_payloads import enrich_message_memory_references
from marvis.app import create_app
from marvis.domain import TaskCreate
from marvis.repositories.tasks import TaskRepository


def test_conversation_citation_names_are_read_only_and_keep_audit_fields(tmp_path):
    app = create_app(tmp_path / "workspace")
    repo = TaskRepository(app.state.settings.db_path)
    source = repo.create_task(TaskCreate(model_name="用户自己的模型名称", model_version="", validator="pytest", source_dir=str(tmp_path)))
    task = repo.create_task(TaskCreate(model_name="当前任务", model_version="", validator="pytest", source_dir=str(tmp_path)))
    store = AgentMemoryStore(app.state.settings.db_path)
    memory = store.create(MemoryCandidate(memory_type="task_experience", summary="任务执行经验", payload={"status": "succeeded"}, source_task_id=source.id, confidence="medium"))
    reference = {"id": memory.id, "kind": "raw", "scope": "historical:scope", "use_reason": "workflow_insight"}
    message = repo.add_agent_message(task.id, role="assistant", stage="chat", content="原消息保留。", metadata={"memory_references": [reference]})
    before = deepcopy(repo.list_agent_messages(task.id))
    events = store.list_events(memory.id)
    with TestClient(app) as client:
        response = client.get(f"/api/tasks/{task.id}/agent/messages")
        assert response.status_code == 200, response.text
        rendered = response.json()["messages"][0]["metadata"]["memory_references"][0]
        assert {key: value for key, value in rendered.items() if key != "display"} == reference
        assert rendered["display"] == {
            "memory_type": "task_experience", "recorded_at": memory.created_at,
            "source_available": True, "has_source": True,
            "source_task_name": source.model_name, "source_task_created_at": source.created_at,
        }
        detail = client.get(f"/api/tasks/{task.id}/agent/messages/{message['id']}/memory-references")
        assert detail.status_code == 200, detail.text
        assert detail.json()["memory_references"] == [rendered]
    assert repo.list_agent_messages(task.id) == before
    assert store.list_events(memory.id) == events


def test_citation_source_lookup_honors_authorization_and_caches_only_within_response():
    class Store:
        reads = 0

        def get_entry(self, memory_id, *, audit):
            assert memory_id == "memory" and audit is False
            self.reads += 1
            return SimpleNamespace(source_task_id="forbidden", memory_type="task_experience", created_at="2026-11-01T00:00:00Z")

    class Repo:
        reads = 0
        allowed = False

        def get_task(self, task_id):
            assert task_id == "forbidden"
            self.reads += 1
            if not self.allowed:
                raise PermissionError("identity_resource_forbidden")
            return SimpleNamespace(model_name="后来有权读取的任务", created_at="2026-10-31T00:00:00Z")

    repo, store = Repo(), Store()
    original = [{"metadata": {"memory_references": [{"id": "memory"}]}} for _ in range(2)]
    denied = deepcopy(original)
    enrich_message_memory_references(repo, store, denied)
    assert repo.reads == store.reads == 1
    for message in denied:
        display = message["metadata"]["memory_references"][0]["display"]
        assert display["has_source"] and not display["source_available"]
        assert "source_task_name" not in display and "source_task_created_at" not in display
    repo.allowed = True
    allowed = deepcopy(original)
    enrich_message_memory_references(repo, store, allowed)
    assert repo.reads == store.reads == 2
    assert allowed[0]["metadata"]["memory_references"][0]["display"]["source_task_name"] == "后来有权读取的任务"
    assert original == [{"metadata": {"memory_references": [{"id": "memory"}]}} for _ in range(2)]
