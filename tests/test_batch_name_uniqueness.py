"""New batch names remain distinct through concurrent creation and API projection."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.domain import TaskCreate
from marvis.repositories.tasks import TaskRepository
from marvis.repositories.validation_batches import ValidationBatchRepository
from marvis.settings import build_settings


def test_same_day_batches_get_atomic_sequence_without_renaming_existing(tmp_path):
    settings = build_settings(tmp_path)
    app = create_app(settings)
    repo = ValidationBatchRepository(settings.db_path)
    tasks = TaskRepository(settings.db_path)
    base = f"{date.today():%Y-%m-%d} 模型验证批次 (2个模型)"
    parent = TaskCreate(model_name=base, model_version="", validator="fixture",
                        source_dir=str(tmp_path), task_type="validation_batch")
    children = [TaskCreate(model_name=f"model-{i}", model_version="", validator="fixture",
                           source_dir=str(tmp_path)) for i in range(2)]
    first = repo.create_batch(parent, children)
    with ThreadPoolExecutor(max_workers=2) as pool:
        concurrent = list(pool.map(lambda _: repo.create_batch(parent, children), range(2)))
    assert tasks.get_task(first.parent_task_id).model_name == base
    assert {tasks.get_task(batch.parent_task_id).model_name for batch in concurrent} == {
        base + " · 2", base + " · 3",
    }
    with TestClient(app) as client:
        listed = {row["id"]: row["model_name"] for row in client.get("/api/tasks").json()}
        for batch in [first, *concurrent]:
            stored = tasks.get_task(batch.parent_task_id).model_name
            assert listed[batch.parent_task_id] == stored
            assert client.get(f"/api/tasks/{batch.parent_task_id}").json()["model_name"] == stored
