"""User intake must reach the same reviewed native factory in both modes."""
# ruff: noqa: F811 - imported pytest fixture is injected by argument name

import hashlib
import json
from pathlib import Path

import pytest

from marvis.db_schema import connect
from tests.test_feature_factory_runtime import runtime  # noqa: F401


def natural_request(rt):
    request = rt.proposal["request"]
    contract = request["contract"]
    fields = {
        "观察表": request["observation_dataset_id"], "明细表": request["detail_dataset_id"],
        "观察ID": contract["observation"]["observation_id"], "观察实体": contract["observation"]["entity"],
        "观察时点": contract["observation"]["observation_at"], "事件ID": contract["detail"]["event_id"],
        "明细实体": contract["detail"]["entity"], "发生时间": contract["detail"]["event_at"],
        "可知时间": contract["detail"]["known_at"], "金额列": contract["detail"]["amount"],
        "去重列": contract["detail"]["distinct_value"], "实体口径": contract["entity_namespace"],
        "时区": contract["timezone"], "金额单位": contract["amount_unit"], "金额小数位": contract["amount_scale"],
        "覆盖起点": contract["coverage_start"], "覆盖终点": contract["coverage_end"],
        "覆盖依据": contract["coverage_basis"], "可知时间依据": contract["known_at_basis"],
    }
    return "请生成明细特征；" + "；".join(f"{key}：{value}" for key, value in fields.items())


def plans(rt):
    response = rt.client.get(f"/api/tasks/{rt.task}/plans")
    assert response.status_code == 200, response.text
    return response.json()["plans"]


def post(rt, body):
    return rt.client.post(f"/api/tasks/{rt.task}/agent/messages", json=body)


def start(rt, plan):
    response = post(rt, {"content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
                         **plan["confirmation_snapshot"]})
    assert response.status_code == 202, response.text
    plan = plans(rt)[0]
    assert plan["status"] == "awaiting_confirm", plan
    step = plan["steps"][0]
    response = post(rt, {"content": "确认明细来源与计算口径", "ui_action": "confirm_gate", "expected_plan_id": plan["id"],
                         "expected_step_id": step["id"], **step["confirmation_snapshot"]})
    assert response.status_code == 202, response.text
    return response


class FactoryLLM:
    def __init__(self, reviewer="feature_factory"):
        self.calls, self.reviewer = [], reviewer

    def complete(self, **kwargs):
        caller = kwargs.get("caller")
        assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
        self.calls.append(caller)
        instruction = json.loads(kwargs["user_prompt"])["instruction"]
        return json.dumps({"intent": self.reviewer if caller.endswith("reviewer") else "feature_factory",
                           "evidence_quote": instruction, "reason": "合成明细特征请求", "confidence": "high",
                           "is_question": False, "is_conditional": False, "requests_change": False,
                           "withholds_action": False}, ensure_ascii=False)


@pytest.mark.parametrize("natural", [False, True])
def test_typed_and_natural_review_reach_same_confirmed_native_tool(runtime, natural):
    rt = runtime
    body = {"content": natural_request(rt)} if natural else {
        "content": "发起明细特征工厂", "feature_factory_request": rt.proposal["request"],
    }
    response = post(rt, body)
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(rt)[0]
    assert plan["template_id"] == "detail_feature_factory"
    messages = response.json()["messages"]
    overview = next(m for m in messages if m["metadata"].get("kind") == "plan_overview")
    assert len(overview["metadata"]["tables"]) == 4
    with connect(rt.app.state.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM feature_factory_executions").fetchone()[0] == 0
    completed = start(rt, plan)
    assert plans(rt)[0]["status"] == "done"
    result_message = next(m for m in completed.json()["messages"] if m["metadata"].get("feature_factory_result"))
    assert result_message["metadata"]["tables"][0]["title"] == "特征可用性"
    assert "未自动训练" in result_message["content"]
    metadata = result_message["metadata"]
    table_url, evidence_url = [item["download_url"] for item in metadata["feature_factory_result"]["downloads"]]
    table = rt.client.get(table_url)
    assert table.status_code == 200, table.text
    assert hashlib.sha256(table.content).hexdigest() == metadata["feature_factory_result"]["content_hash"]
    partial = rt.client.get(table_url, headers={"range": "bytes=0-7"})
    assert partial.status_code == 206 and partial.content == table.content[:8]
    evidence = rt.client.get(evidence_url)
    assert evidence.status_code == 200 and evidence.json()["body"]["contract"]["known_at_basis"]
    assert rt.other.get(table_url).status_code in {403, 404}
    assert rt.other.get(evidence_url).status_code in {403, 404}
    with connect(rt.app.state.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM feature_factory_executions WHERE state='completed'").fetchone()[0] == 1
        evidence_id = conn.execute("SELECT id FROM task_artifacts WHERE task_id=? AND kind='detail_feature_evidence'", (rt.task,)).fetchone()[0]
        assert rt.client.get(f"/api/tasks/{rt.task}/task-artifacts/{evidence_id}/download").status_code == 403


@pytest.mark.parametrize("text", ["请生成明细特征", "不要生成明细特征", "怎样生成明细特征？"])
def test_missing_or_non_executable_text_never_creates_a_plan(runtime, text):
    response = post(runtime, {"content": text})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "clarification_required"
    assert plans(runtime) == []
    assert response.json()["messages"][-1]["metadata"]["feature_factory_setup_required"] is True


def test_typed_request_cannot_mix_controls_or_silently_accept_stale_source(runtime):
    rt = runtime
    for extra in ({"ui_action": "start_plan"}, {"business_objective": None}, {"selection": []}):
        response = post(rt, {"content": "发起明细特征工厂", "feature_factory_request": rt.proposal["request"], **extra})
        assert response.status_code == (409 if "ui_action" in extra else 422), response.text
    request = {**rt.proposal["request"], "observation_content_hash": "0" * 64}
    response = post(rt, {"content": "发起明细特征工厂", "feature_factory_request": request})
    assert response.status_code == 202 and response.json()["status"] == "clarification_required", response.text
    assert plans(rt) == []


@pytest.mark.parametrize("reviewer", ["feature_factory", "none"])
def test_agent_intake_requires_independent_semantic_agreement(runtime, monkeypatch, reviewer):
    rt = runtime
    with connect(rt.app.state.settings.db_path) as conn:
        conn.execute("UPDATE tasks SET run_mode='agent' WHERE id=?", (rt.task,))
    llm = FactoryLLM(reviewer)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda request, task: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: llm)
    response = post(rt, {"content": natural_request(rt)})
    assert response.status_code == 202, response.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    if reviewer == "none":
        assert response.json()["status"] == "clarification_required" and plans(rt) == []
    else:
        plan = plans(rt)[0]
        start(rt, plan)
        assert plans(rt)[0]["status"] == "done"
        assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]


@pytest.mark.parametrize("damage", ["table", "evidence", "revocation"])
def test_download_rechecks_integrity_and_current_authority(runtime, damage):
    rt = runtime
    assert post(rt, {"content": natural_request(rt)}).status_code == 202
    completed = start(rt, plans(rt)[0]).json()
    result = next(m["metadata"]["feature_factory_result"] for m in completed["messages"] if m["metadata"].get("feature_factory_result"))
    with connect(rt.app.state.settings.db_path) as conn:
        if damage == "revocation":
            conn.execute("UPDATE production_principals SET status='revoked' WHERE local_principal_id=?", (rt.actor,))
        else:
            row = conn.execute("SELECT path FROM task_artifacts WHERE task_id=? AND kind=?", (rt.task, "detail_feature_" + damage)).fetchone()
            Path(row[0]).write_bytes(b"tampered synthetic material")
    for item in result["downloads"]:
        response = rt.client.get(item["download_url"])
        assert response.status_code in {403, 409}, response.text
        assert response.headers.get("content-disposition") is None


def test_access_revoked_while_copying_download_never_returns_the_snapshot(runtime, monkeypatch):
    import tempfile
    from marvis.risk_context import feature_factory_service

    rt = runtime
    assert post(rt, {"content": natural_request(rt)}).status_code == 202
    completed = start(rt, plans(rt)[0]).json()
    result = next(m["metadata"]["feature_factory_result"] for m in completed["messages"] if m["metadata"].get("feature_factory_result"))
    original = tempfile.SpooledTemporaryFile
    snapshots = []

    def revoked_copy(*args, **kwargs):
        snapshot = original(*args, **kwargs)
        write = snapshot.write

        def revoke_then_write(data):
            with connect(rt.app.state.settings.db_path) as conn:
                conn.execute("UPDATE production_principals SET status='revoked' WHERE local_principal_id=?", (rt.actor,))
            return write(data)

        snapshot.write = revoke_then_write
        snapshots.append(snapshot)
        return snapshot

    monkeypatch.setattr(feature_factory_service.tempfile, "SpooledTemporaryFile", revoked_copy)
    response = rt.client.get(result["downloads"][0]["download_url"])
    assert response.status_code == 403, response.text
    assert snapshots and all(snapshot.closed for snapshot in snapshots)
    assert response.headers.get("content-disposition") is None


@pytest.mark.parametrize("task_type", ["data_join", "feature_analysis", "modeling", "portfolio", "strategy", "vintage"])
def test_all_exposed_task_types_route_factory_intake_through_two_pass_review(runtime, monkeypatch, task_type):
    rt = runtime
    with connect(rt.app.state.settings.db_path) as conn:
        conn.execute("UPDATE tasks SET task_type=?,run_mode='agent' WHERE id=?", (task_type, rt.task))
    llm = FactoryLLM()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda request, task: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: llm)
    response = post(rt, {"content": natural_request(rt)})
    assert response.status_code == 202, response.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    created = plans(rt)
    assert len(created) == 1 and created[0]["template_id"] == "detail_feature_factory", response.text
    with connect(rt.app.state.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM feature_factory_executions").fetchone()[0] == 0
