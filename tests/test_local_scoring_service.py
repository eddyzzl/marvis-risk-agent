"""Task-scoped HTTP scoring against a registered scorecard, its exported PMML and a real JVM."""

from copy import deepcopy
import hashlib

from fastapi.testclient import TestClient
import pytest

from marvis.app import create_app
from marvis.db_schema import connect
from marvis.plugins.manifest import ToolRef
from tests.test_modeling_reason_delivery import _train


@pytest.fixture
def serving(tmp_path):
    runner, registry, _, settings, task, dataset, dictionary, trained, frame = _train(
        tmp_path, "scorecard"
    )
    result = runner.invoke(
        ToolRef("modeling", "export_pmml"),
        {"artifact_id": trained["artifact_id"]},
        task_id=task.id,
    )
    assert result.ok, result.error
    app = create_app(settings.workspace)
    client = TestClient(app)
    base = f"/api/tasks/{task.id}/scoring"
    resource = base + "/models/" + trained["artifact_id"]
    response = client.get(resource)
    assert response.status_code == 200, response.text
    version = response.json()
    payload = {
        "request_id": "synthetic-run",
        "model": version["model"],
        "dataset": {"id": dataset.id, "sha256": dataset.content_hash},
        "dictionary": {"id": dictionary.id, "sha256": dictionary.content_hash},
        "output_field": "probability_1",
        "decimals": 6,
        "reason_top_n": 2,
    }
    return client, base, payload, frame, settings


def test_real_batch_recovery_and_single_pmml_score(serving):
    client, base, payload, frame, settings = serving
    reply = client.post(base + "/batches", json=payload)
    assert reply.status_code == 200, reply.text
    run = reply.json()
    assert run["comparison"]["matched"] == len(frame)
    assert run["comparison"]["mismatched"] == 0
    assert run["realtime_eligible"] is True
    assert run["reasons"]["status"] == "available"
    assert "rows" not in run
    result = client.get(run["download_url"])
    assert result.status_code == 200, result.text
    assert hashlib.sha256(result.content).hexdigest() == run["result_sha256"]
    rows = result.json()["rows"]
    assert [r["position"] for r in rows] == list(range(len(frame)))
    assert all(r["matched"] for r in rows)
    assert {
        reason["reason_code"]
        for row in rows
        for reason in row["explanation"]["reasons"]
    } == {"STABILITY", "LIABILITY"}
    assert client.post(base + "/batches", json=payload).json() == run
    assert (
        client.post(base + "/batches", json={**payload, "decimals": 5}).status_code
        == 409
    )
    second = TestClient(create_app(settings.workspace), cookies=client.cookies)
    assert second.get(base + "/batches/synthetic-run").json() == run
    assert second.get(run["download_url"]).content == result.content
    for i in [0, len(frame) - 1]:
        values = frame.iloc[i][["x1", "x2"]].to_dict()
        online = second.post(
            base + "/batches/synthetic-run/predict", json={"features": values}
        )
        assert online.status_code == 200, online.text
        assert online.json()["score"] == pytest.approx(rows[i]["pmml_score"], abs=1e-12)
    assert (
        second.post(
            base + "/batches/synthetic-run/predict", json={"features": {"x1": 1}}
        ).status_code
        == 422
    )
    assert (
        second.post(
            base + "/batches/synthetic-run/predict",
            json={"features": {"x1": 1, "x2": 1, "extra": 3}},
        ).status_code
        == 422
    )


def test_wrong_hashes_domains_and_session_cannot_replay(serving):
    client, base, payload, _, _ = serving
    modified = deepcopy(payload)
    modified["model"]["pmml_sha256"] = "a" * 64
    assert client.post(base + "/batches", json=modified).status_code == 409
    modified = deepcopy(payload)
    modified["dataset"]["sha256"] = "b" * 64
    assert client.post(base + "/batches", json=modified).status_code == 409
    assert client.get(base + "/batches/synthetic-run").status_code == 404
    result = client.post(base + "/batches", json=payload)
    assert result.status_code == 200, result.text
    other = TestClient(client.app)
    assert other.get(result.json()["download_url"]).status_code in {403, 404}
    assert other.post(
        base + "/batches/synthetic-run/predict", json={"features": {"x1": 0, "x2": 0}}
    ).status_code in {403, 404}


def test_mismatch_publishes_comparison_but_blocks_online(serving):
    client, base, payload, _, _ = serving
    result = client.post(
        base + "/batches", json={**payload, "output_field": "probability_0"}
    )
    assert result.status_code == 200, result.text
    run = result.json()
    assert run["comparison"]["mismatched"] > 0
    assert not run["realtime_eligible"]
    assert (
        client.post(
            base + "/batches/synthetic-run/predict",
            json={"features": {"x1": 0, "x2": 0}},
        ).status_code
        == 409
    )


def test_legacy_model_requires_producer_evidence(serving):
    client, base, payload, _, settings = serving
    model = payload["model"]
    # A historical model can have its native file and export without the later producer receipt.
    with connect(settings.db_path) as conn:
        conn.execute(
            "DELETE FROM task_artifacts WHERE id=?", (model["native_receipt_id"],)
        )
    for response in (
        client.get(base + "/models/" + model["artifact_id"]),
        client.post(base + "/batches", json=payload),
    ):
        assert response.status_code == 409
        assert (
            response.json()["detail"]["code"]
            == "scoring_native_producer_evidence_unavailable"
        )
    assert client.get(base + "/batches/synthetic-run").status_code == 404


def test_single_scores_only_for_inputs_the_batch_comparison_covered(serving):
    client, base, payload, frame, _settings = serving
    run = client.post(base + "/batches", json=payload).json()
    domain = run["input_domain"]
    assert domain["x1"]["kind"] == "numeric" and domain["x1"]["missing_seen"] is False
    predict = base + "/batches/synthetic-run/predict"
    inside = frame.iloc[0][["x1", "x2"]].to_dict()
    assert client.post(predict, json={"features": inside}).json()["outside_validated_range"] == []
    # Wrong types are refused, never scored as if missing.
    for bad in ("abc", True, "1.5"):
        reply = client.post(predict, json={"features": {**inside, "x1": bad}})
        assert reply.status_code == 422 and reply.json()["detail"]["code"] == "scoring_input_type_invalid", reply.text
    # A missing value the batch never contained has no native/PMML evidence.
    reply = client.post(predict, json={"features": {**inside, "x1": None}})
    assert reply.status_code == 422 and reply.json()["detail"]["code"] == "scoring_input_missing_not_validated"
    # Numeric extrapolation is scored but named.
    far = client.post(predict, json={"features": {**inside, "x1": domain["x1"]["max"] + 1000}})
    assert far.status_code == 200 and far.json()["outside_validated_range"] == ["x1"]


def test_rounded_comparison_cannot_open_the_realtime_entry(serving):
    client, base, payload, _frame, _settings = serving
    run = client.post(base + "/batches", json={**payload, "request_id": "coarse", "decimals": 0}).json()
    assert run["comparison"]["mismatched"] == 0
    assert run["realtime_eligible"] is False
    reply = client.post(base + "/batches/coarse/predict", json={"features": {"x1": 0, "x2": 0}})
    assert reply.status_code == 409
