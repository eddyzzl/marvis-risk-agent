"""Cross-task and review-publication races must leave no executable plan."""
# ruff: noqa: F811 - imported pytest fixture is injected by argument name

from tests.test_preprocessing_workflows import scenario, post, plans  # noqa: F401
from tests.test_reviewed_preprocessing import TRANSFORMS, request_for


def test_other_tasks_dataset_cannot_be_submitted(scenario):
    client, task_id, registry, dataset, calls = scenario
    other = client.post("/api/tasks", json={"model_name": "另一任务", "validator": "qa",
        "source_dir": str(client.app.state.settings.workspace / "source"), "task_type": "feature_analysis", "run_mode": "manual"})
    assert other.status_code == 200, other.text
    foreign = registry.register_existing(registry.resolve_path(dataset.id), task_id=other.json()["id"], role="sample")
    assert foreign.task_id != task_id
    response = post(scenario, {"content": "发起预处理", "feature_preprocessing_request":
                              request_for(foreign, TRANSFORMS[3]).model_dump(exclude_none=True)})
    assert response.status_code == 202 and response.json()["status"] == "clarification_required", response.text
    assert not plans(scenario) and not calls


def test_source_changed_during_review_publication_leaves_no_plan(scenario, monkeypatch):
    from marvis.agent.turn_handlers import feature_preprocessing

    _client, _task_id, registry, dataset, calls = scenario
    original = feature_preprocessing.prepare_preprocessing
    count = 0
    def prepare(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 2:
            registry.resolve_path(dataset.id).write_bytes(b"changed during plan publication")
        return original(*args, **kwargs)
    monkeypatch.setattr(feature_preprocessing, "prepare_preprocessing", prepare)
    response = post(scenario, {"content": "发起预处理", "feature_preprocessing_request":
                              request_for(dataset, TRANSFORMS[3]).model_dump(exclude_none=True)})
    assert response.status_code == 409, response.text
    assert count == 2 and not plans(scenario) and not calls
