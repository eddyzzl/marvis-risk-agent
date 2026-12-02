"""Actual HTTP -> fixed workflow -> human gate -> native binding producer."""
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.db_schema import connect
from marvis.plugins.runner import ToolRunner
from marvis.repositories.task_artifacts import TaskArtifactRepository
from tests.test_modeling_training_evidence_tool import _native_fixture
from tests.test_business_context_producers import declaration


class BusinessContextLLM:
    def __init__(self):
        self.calls = []

    def complete(self, **kwargs):
        caller = kwargs["caller"]
        self.calls.append(caller)
        request = json.loads(kwargs["user_prompt"])
        if caller == "strategy_operation_reviewer":
            intent = "bind_business_context"
            assert intent in request["candidates"]
        else:
            assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}, caller
            intent = "strategy_workflow"
        return json.dumps({"intent": intent, "evidence_quote": request["instruction"],
            "reason": "合成测试：明确业务声明绑定", "confidence": "high", "is_question": False,
            "is_conditional": False, "requests_change": False, "withholds_action": False}, ensure_ascii=False)


@pytest.fixture
def scenario(tmp_path, monkeypatch, request):
    fx = _native_fixture(tmp_path)
    from pathlib import Path
    Path(fx["task"].source_dir).mkdir(parents=True, exist_ok=True)
    run_mode = getattr(request, "param", "manual")
    with connect(fx["settings"].db_path) as conn:
        conn.execute("UPDATE tasks SET run_mode=? WHERE id=?", (run_mode, fx["task"].id))
    client, calls = TestClient(create_app(fx["settings"].workspace)), []
    invoke = ToolRunner.invoke
    def tracked(self, ref, inputs, **kwargs):
        calls.append((ref.label(), deepcopy(inputs)))
        return invoke(self, ref, inputs, **kwargs)
    monkeypatch.setattr(ToolRunner, "invoke", tracked)
    llm = BusinessContextLLM()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm)
    fx.update(client=client, calls=calls, registry=fx["runtime"].registry, llm=llm, run_mode=run_mode)
    return fx


def payload(fx):
    return {"request_kind": "standard_workflow", "workflow": "bind_business_context", "workflow_inputs": {
        "bundle_artifact_id": fx["sample_ref"]["bundle_artifact_id"],
        "bundle_content_hash": fx["sample_ref"]["expected_bundle_artifact_content_hash"],
        "declaration": declaration(), "acknowledgement": "declaration_does_not_certify_labels_or_effects",
    }}


def natural(fx):
    body = payload(fx)["workflow_inputs"]
    return (f"绑定业务上下文；样本产物：{body['bundle_artifact_id']}；样本版本：{body['bundle_content_hash']}；"
            "业务线：consumer_credit；决策环节：approval；总体：existing_customers；责任来源：owner:independent-dataset-review；"
            "分区：时间外；声明标签来源：观察；用途确认：声明不证明标签来源或业务效果")


def post(fx, body):
    return fx["client"].post(f"/api/tasks/{fx['task'].id}/agent/messages", json=body)


def plans(fx):
    response = fx["client"].get(f"/api/tasks/{fx['task'].id}/plans")
    assert response.status_code == 200, response.text
    return response.json()["plans"]


def contexts(fx):
    return [r for r in TaskArtifactRepository(fx["settings"].db_path).list_for_task(fx["task"].id)
            if r["origin_tool"] == "strategy.bind_business_context"]


def start(fx, plan):
    return post(fx, {"content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
                     **plan["confirmation_snapshot"]})


def confirm(fx, plan):
    step = plan["steps"][0]
    return post(fx, {"content": "确认绑定独立业务声明", "ui_action": "confirm_gate", "expected_plan_id": plan["id"],
                     "expected_step_id": step["id"], **step["confirmation_snapshot"]})


@pytest.mark.parametrize("scenario", ["manual", "agent"], indirect=True)
@pytest.mark.parametrize("use_natural", [False, True])
def test_business_context_requires_two_reviews_and_keeps_observed_unverified(scenario, use_natural):
    fx = scenario
    before = fx["registry"].resolve_path(fx["dataset"].id).read_bytes()
    response = post(fx, {"content": natural(fx)} if use_natural else {"content": "绑定业务上下文", "strategy_request": payload(fx)})
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(fx)[0]
    assert plan["template_id"] == "strategy_bind_business_context" and plan["status"] == "validated"
    if use_natural and fx["run_mode"] == "agent":
        assert fx["llm"].calls == ["semantic_intent_router", "semantic_intent_reviewer", "strategy_operation_reviewer"]
    assert not fx["calls"] and not contexts(fx)
    overview = next(m for m in response.json()["messages"] if m["metadata"].get("kind") == "plan_overview")
    assert len(overview["metadata"]["tables"]) == 3
    response = start(fx, plan)
    assert response.status_code == 202, response.text
    plan = plans(fx)[0]
    assert plan["status"] == "awaiting_confirm" and not fx["calls"] and not contexts(fx)
    response = confirm(fx, plan)
    assert response.status_code == 202, response.text
    assert plans(fx)[0]["status"] == "done", response.text
    assert len(contexts(fx)) == 1 and [r[0] for r in fx["calls"]] == ["strategy.bind_business_context"]
    output = fx["client"].app.state.plan_repo.load_step_output(plan["steps"][0]["id"])
    assert output["declaration"]["declared_label_origin"] == "observed"
    assert "labeling_evidence_ref" not in output
    assert output["sample_design_ref"] == fx["sample_ref"]
    assert before == fx["registry"].resolve_path(fx["dataset"].id).read_bytes()
    assert confirm(fx, plan).status_code == 409 and len(contexts(fx)) == 1


@pytest.mark.parametrize("change", ["missing", "hash", "foreign", "partition", "receipt"])
def test_unbound_requests_do_not_create_plan(scenario, change):
    body = payload(scenario)
    inputs = body["workflow_inputs"]
    if change == "missing":
        del inputs["declaration"]["declared_label_origin"]
    elif change == "hash":
        inputs["bundle_content_hash"] = "0" * 64
    elif change == "foreign":
        inputs["bundle_artifact_id"] = "a" * 64
    elif change == "partition":
        inputs["declaration"]["partition"] = "all"
    else:
        inputs["labeling_evidence_ref"] = {"artifact_id": "absent", "content_hash": "b" * 64}
    response = post(scenario, {"content": "绑定业务上下文", "strategy_request": body})
    assert response.status_code in {202, 422}, response.text
    assert not plans(scenario) and not contexts(scenario) and not scenario["calls"]


@pytest.mark.parametrize("content", ["不要绑定业务上下文", "如何绑定业务上下文？", "绑定业务上下文；不要执行"])
def test_typed_negative_and_mixed_commands_rejected(scenario, content):
    response = post(scenario, {"content": content, "strategy_request": payload(scenario)})
    assert response.status_code == 422, response.text
    assert not plans(scenario) and not contexts(scenario)


def test_changed_workspace_after_review_never_writes(scenario):
    fx = scenario
    response = post(fx, {"content": "绑定业务上下文", "strategy_request": payload(fx)})
    assert response.status_code == 202, response.text
    plan = plans(fx)[0]
    assert start(fx, plan).status_code == 202
    plan = plans(fx)[0]
    from marvis.repositories.data_workspace import DataWorkspaceRepository
    repo = DataWorkspaceRepository(fx["settings"].db_path)
    current = repo.get_or_default(fx["task"].id)
    with connect(fx["settings"].db_path) as conn:
        conn.execute("UPDATE data_workspaces SET revision=revision+1 WHERE task_id=?", (fx["task"].id,))
    assert repo.get_or_default(fx["task"].id).revision == current.revision + 1
    response = confirm(fx, plan)
    assert response.status_code == 202, response.text
    assert plans(fx)[0]["status"] != "done" and not contexts(fx)


def test_options_authenticate_current_samples_and_exclude_drift(scenario):
    fx = scenario
    url = f"/api/tasks/{fx['task'].id}/business-context-options"
    response = fx["client"].get(url)
    assert response.status_code == 200, response.text
    options = response.json()
    assert len(options["samples"]) == 1
    assert options["samples"][0]["bundle_artifact_id"] == fx["sample_ref"]["bundle_artifact_id"]
    assert options["samples"][0]["partitions"]["oot"] > 0
    assert "masks" not in str(options) and "dataset_path" not in str(options)
    source = fx["registry"].resolve_path(fx["dataset"].id)
    source.write_bytes(source.read_bytes() + b"drift")
    response = fx["client"].get(url)
    assert response.status_code == 200, response.text
    assert response.json()["samples"] == [] and response.json()["unavailable_samples"] == 1


def test_actual_other_task_cannot_reference_sample(scenario):
    from marvis.domain import TaskCreate
    from marvis.repositories.tasks import TaskRepository
    fx = scenario
    other = TaskRepository(fx["settings"].db_path).create_task(TaskCreate(model_name="other", model_version="test",
        validator="qa", source_dir=fx["task"].source_dir, task_type="strategy", target_col="bad"))
    response = fx["client"].post(f"/api/tasks/{other.id}/agent/messages", json={"content": "绑定业务上下文", "strategy_request": payload(fx)})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "clarification_required"
    assert not fx["client"].app.state.plan_repo.list_plans_for_task(other.id) and not contexts(fx)


@pytest.mark.parametrize("text", ["不要绑定业务上下文", "如何绑定业务上下文？", "绑定业务上下文", "绑定业务上下文；不要执行"])
def test_natural_incomplete_or_negative_never_creates_plan(scenario, text):
    response = post(scenario, {"content": text})
    assert response.status_code == 202, response.text
    assert not plans(scenario) and not contexts(scenario) and not scenario["calls"]


def test_source_change_while_publishing_review_creates_no_plan(scenario, monkeypatch):
    from marvis.agent.plan_driver import PlanDriver
    fx = scenario
    original = PlanDriver._prepare_plan
    def drift(self, **kwargs):
        plan = original(self, **kwargs)
        with connect(fx["settings"].db_path) as conn:
            conn.execute("UPDATE data_workspaces SET revision=revision+1 WHERE task_id=?", (fx["task"].id,))
        return plan
    monkeypatch.setattr(PlanDriver, "_prepare_plan", drift)
    response = post(fx, {"content": "绑定业务上下文", "strategy_request": payload(fx)})
    assert response.status_code in {409, 422}, response.text
    assert not plans(fx) and not contexts(fx) and not fx["calls"]


def test_new_binding_request_cannot_execute_current_human_gate(scenario):
    fx = scenario
    response = post(fx, {"content": "绑定业务上下文", "strategy_request": payload(fx)})
    assert response.status_code == 202
    assert start(fx, plans(fx)[0]).status_code == 202
    assert plans(fx)[0]["status"] == "awaiting_confirm"
    response = post(fx, {"content": natural(fx)})
    assert response.status_code in {202, 409}, response.text
    assert len(plans(fx)) == 1 and plans(fx)[0]["status"] == "awaiting_confirm" and not contexts(fx) and not fx["calls"]


@pytest.mark.parametrize("at_step", [False, True])
def test_cancelled_plan_never_writes_business_context(scenario, at_step):
    fx = scenario
    response = post(fx, {"content": "绑定业务上下文", "strategy_request": payload(fx)})
    assert response.status_code == 202
    plan = plans(fx)[0]
    if at_step:
        assert start(fx, plan).status_code == 202
        assert plans(fx)[0]["status"] == "awaiting_confirm"
    response = fx["client"].post(f"/api/plans/{plan['id']}/cancel")
    assert response.status_code == 200, response.text
    assert plans(fx)[0]["status"] == "cancelled" and not contexts(fx) and not fx["calls"]


@pytest.mark.parametrize("flaw", [None, "missing_member"])
def test_optional_label_receipt_is_replayed_for_exact_selected_members(tmp_path, flaw):
    from pathlib import Path
    from tests.test_business_label_provenance import _observed_fixture
    fx = _observed_fixture(tmp_path, flaw=flaw)
    Path(fx["task"].source_dir).mkdir(parents=True, exist_ok=True)
    fx["client"] = TestClient(create_app(fx["settings"].workspace))
    body = payload(fx)
    body["workflow_inputs"]["labeling_evidence_ref"] = fx["labeling_ref"]
    response = post(fx, {"content": "绑定业务上下文", "strategy_request": body})
    assert response.status_code == 202, response.text
    if flaw:
        assert response.json()["status"] == "clarification_required" and not plans(fx) and not contexts(fx)
        return
    assert start(fx, plans(fx)[0]).status_code == 202
    response = confirm(fx, plans(fx)[0])
    assert response.status_code == 202, response.text
    assert plans(fx)[0]["status"] == "done" and len(contexts(fx)) == 1
    output = fx["client"].app.state.plan_repo.load_step_output(plans(fx)[0]["steps"][0]["id"])
    assert output["labeling_evidence_ref"] == fx["labeling_ref"]
    from marvis.business_context import load_business_context, _sample_measurement
    context, sample = load_business_context(fx["runtime"], fx["task"].id, output["business_context_ref"])
    measured = _sample_measurement(fx["runtime"], context, sample)
    assert measured["label_origin"] == "observed"
    assert measured["label_provenance"]["scope"] == "agreement_with_registered_label_producer"
    assert measured["label_provenance"]["covered_member_count"] == 6


def test_context_field_in_another_workflow_does_not_claim_binding_intent():
    from marvis.agent.business_context_setup import business_context_intent
    assert not business_context_intent("更新项目现状；业务上下文：支用环节风险管理")
    assert not business_context_intent("诊断选择偏差；审批总体：业务上下文中的通过客群")
    assert business_context_intent("绑定业务上下文；业务线：消费贷")
    assert business_context_intent("不要绑定业务上下文")
