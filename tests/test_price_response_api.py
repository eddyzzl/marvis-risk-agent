"""Price scenarios must use the frozen, task-owned training result and observed offer support."""

import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.repositories.datasets import DatasetRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository


@pytest.fixture
def setup(tmp_path):
    client = TestClient(create_app(tmp_path / "workspace"))
    settings = client.app.state.settings
    inputs = settings.workspace / "inputs"
    inputs.mkdir()
    def task():
        response = client.post("/api/tasks", json={"task_type": "strategy", "model_name": "pricing",
            "validator": "qa", "run_mode": "manual", "source_dir": str(inputs)})
        assert response.status_code == 200, response.text
        return response.json()["id"]
    owner, other = task(), task()
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    def upload(frame, name):
        path = inputs / (name + ".parquet")
        frame.to_parquet(path, index=False)
        ds = registry.register_from_upload(owner, path, role="sample")
        return {"dataset_id": ds.id, "content_hash": ds.content_hash}
    columns = ["offer_id", "entity_id", "offered_at", "features_available_at", "segment", "annual_rate",
               "offered_limit", "window_complete", "outcome_available_at", "drawn_amount"]
    data = []
    train = {"columns": {name: name for name in columns}, "min_offers": 2, "min_draws": 1,
             "observation_days": 1, "account_overlap": "disjoint_accounts"}
    def ts(month, day):
        return f"2025-{month:02d}-{day:02d}T00:00:00Z"
    for month, partition in enumerate(("train", "validation", "oot"), 1):
        train[partition] = {"observation_start": ts(month, 1), "observation_end_exclusive": ts(month, 10),
                            "knowledge_cutoff": ts(month, 12)}
        for i, (rate, drawn) in enumerate(((0.12, 1000), (0.12, 1000), (0.24, 500), (0.24, 0))):
            data.append((f"offer-{month}-{i}", f"entity-{month}-{i}", ts(month, 3), ts(month, 2),
                         "standard", rate, 1000, True, ts(month, 5), drawn))
    training = {"source": upload(pd.DataFrame(data, columns=columns), "offers"), "training": train}
    grid = {"source": upload(pd.DataFrame({"score": [0.6], "pd": [0.0], "segment": ["standard"],
                                           "as_of": [ts(5, 3)], "available": [ts(5, 1)]}), "apply"),
            "columns": {"score_col": "score", "pd_col": "pd", "observed_at_col": "as_of",
                        "features_available_at_col": "available", "segment_col": "segment"},
            "limit_grid": [1000.0], "rate_grid": [0.12, 0.24], "band_edges": [0.0, 1.0],
            "assumptions": {"lgd": 0.5, "funding_rate": 0.0, "term_months": 1, "monthly_prepayment_rate": 0,
                            "pd_horizon_months": 1, "cost_per_loan": 2, "el_ead_max": 0.3}}
    return client, settings, owner, other, training, grid


def test_register_reopen_and_price_with_conditional_utilization(setup):
    client, settings, owner, other, train, grid = setup
    url = f"/api/tasks/{owner}/price-response"
    fitted = client.post(url + "/models", json=train)
    assert fitted.status_code == 200, fitted.text
    fit = fitted.json()
    assert fit["evaluation"]["partitions"]["oot"]["supported"] == 4
    assert fit["artifact_id"] == client.post(url + "/models", json=train).json()["artifact_id"]
    assert len(TaskArtifactRepository(settings.db_path).list_for_task(owner)) == 1
    doc = client.get(fit["download_url"]).json()
    assert doc["report"]["dataset_content_hash"] == train["source"]["content_hash"]
    assert "entity-1-0" not in json.dumps(doc)
    model = {key: fit[key] for key in ("artifact_id", "artifact_content_hash", "model_hash")}
    grid = {**grid, "model": model}
    reopened = TestClient(create_app(settings.workspace))
    priced = reopened.post(url + "/scenarios", json=grid)
    assert priced.status_code == 200, priced.text
    receipt = priced.json()
    assert reopened.get(receipt["download_url"]).json()["result"] == receipt["result"]
    low, high = receipt["result"]["matrix"]
    assert low["expected_profit"] == pytest.approx(1000 * 0.12 / 12 - 2)
    assert high["expected_profit"] == pytest.approx(0.5 * (500 * 0.24 / 12 - 2))
    assert reopened.post(url + "/scenarios", json=grid).json()["artifact_id"] == receipt["artifact_id"]
    assert reopened.post(f"/api/tasks/{other}/price-response/scenarios", json=grid).status_code == 404
    assert reopened.post(url + "/scenarios", json={**grid, "model": {**model, "model_hash": "c" * 64}}).status_code in {409, 422}
    assert reopened.post(url + "/scenarios", json={**grid, "band_edges": [0.0, 0.5]}).status_code == 422


def test_unbound_input_and_failed_registration_leave_no_evidence(setup, monkeypatch):
    client, settings, owner, other, train, _ = setup
    endpoint = f"/api/tasks/{owner}/price-response/models"
    changed = {**train, "source": {**train["source"], "content_hash": "f" * 64}}
    assert client.post(endpoint, json=changed).status_code == 409
    assert client.post(f"/api/tasks/{other}/price-response/models", json=train).status_code in {404, 409}
    def fail(*args, **kwargs):
        raise OSError("simulated write failure")
    monkeypatch.setattr(TaskArtifactRepository, "register_on_connection", fail)
    with pytest.raises(OSError):
        client.post(endpoint, json=train)
    assert not TaskArtifactRepository(settings.db_path).list_for_task(owner)
    assert not list((settings.tasks_dir / owner / "pricing").rglob("*.json"))
