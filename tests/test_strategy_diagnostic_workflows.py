"""The actual Agent HTTP -> reviewed plan -> deterministic diagnostics path."""

from __future__ import annotations

import copy
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.repositories.datasets import DatasetRepository
from marvis.repositories.tasks import TaskRepository
from marvis.plugins.runner import ToolRunner


WORKFLOWS = ("diagnose_time_leakage", "diagnose_selection_bias", "segment_disparity_evidence")


class DiagnosticLLM:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        return json.dumps(self.payload, ensure_ascii=False)


@pytest.fixture
def scenario(tmp_path, monkeypatch, request):
    client = TestClient(create_app(tmp_path / "workspace"))
    source = tmp_path / "workspace" / "source"
    source.mkdir()
    frame = pd.DataFrame({
        "score": [0.1, 0.2, 0.3, 0.4], "bad": [0.0, 1.0, None, 0.0],
        "observed_at": ["2026-01-01", "2026-03-10", None, "2026-04-02"],
        "segment": ["A", "A", None, "small"],
        "action": ["approval", "reject", None, "approval"],
        "reason": [None, "R1", None, None],
    })
    frame.to_csv(source / "risk.csv", index=False)
    frame.iloc[:2].to_csv(source / "approval.csv", index=False)
    created = client.post("/api/tasks", json={
        "model_name": "诊断合成样本", "validator": "qa", "source_dir": str(source),
        "task_type": "strategy", "run_mode": getattr(request, "param", "manual"), "target_col": "bad",
    })
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    settings = client.app.state.settings
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    risk = registry.register_from_upload(task_id, source / "risk.csv", role="sample")
    approval = registry.register_from_upload(task_id, source / "approval.csv", role="sample")
    calls = []
    invoke = ToolRunner.invoke

    def tracked(self, ref, inputs, **kwargs):
        calls.append((ref.label(), copy.deepcopy(inputs)))
        return invoke(self, ref, inputs, **kwargs)

    monkeypatch.setattr(ToolRunner, "invoke", tracked)
    return client, task_id, registry, risk, approval, calls


def _payload(workflow, risk, approval):
    inputs = {
        "diagnose_time_leakage": {
            "dataset_id": risk.id, "feature_cols": ["score"], "observation_time_col": "observed_at",
            "label_window_start": "2026-03-01", "label_window_end": "2026-03-31",
            "declarations": {"feature_observation": "特征观测时点", "label_window": "表现期起止日期"},
        },
        "diagnose_selection_bias": {
            "approval_dataset_id": approval.id, "risk_dataset_id": risk.id, "columns": ["score"],
            "target": "bad", "target_bad_value": 1,
            "declarations": {"approval_population": "审批通过总体", "risk_population": "申请进入总体",
                             "selection_stage": "审批通过筛选", "label_definition": "bad 列 1为坏，0为好",
                             "maturity_note": "历史成熟度缺少可验证来源"},
        },
        "segment_disparity_evidence": {
            "dataset_id": risk.id, "segment_col": "segment", "action_col": "action", "target_col": "bad",
            "reason_code_col": "reason",
            "declarations": {"population": "当前任务应用结果", "action_definition": "approval 通过 reject 拒绝",
                             "label_definition": "bad 列 1为坏，0为好", "maturity_note": "历史成熟度缺少可验证来源"},
        },
    }[workflow]
    return {"request_kind": "standard_workflow", "workflow": workflow, "workflow_inputs": inputs}


def _technical_text(payload):
    def controls(items, prefix=""):
        for key, value in items.items():
            name = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                yield from controls(value, name)
            else:
                if isinstance(value, list):
                    value = ",".join(value)
                yield name + "=" + json.dumps(value, ensure_ascii=False)
    return "执行 " + payload["workflow"] + "；" + "；".join(controls(payload["workflow_inputs"]))


def _natural_text(payload):
    return {
        "diagnose_time_leakage": (
            "请检查时间泄漏；数据用 risk.csv；特征是 score；观测时间列是 observed_at；"
            "窗口开始是 2026-03-01；窗口结束是 2026-03-31；"
            "特征观测口径是 特征观测时点；窗口口径是 表现期起止日期"
        ),
        "diagnose_selection_bias": (
            "请诊断选择偏差；审批总体数据用 approval.csv；风险总体数据用 risk.csv；"
            "比较字段是 score；目标列是 bad；坏标签值是 1；"
            "审批总体是 审批通过总体；风险总体是 申请进入总体；筛选阶段是 审批通过筛选；"
            "标签口径是 bad 列 1为坏，0为好；成熟度是 历史成熟度缺少可验证来源"
        ),
        "segment_disparity_evidence": (
            "请生成分群差异证据；数据用 risk.csv；按 segment 分群；动作列是 action；"
            "目标列是 bad；原因码列是 reason；总体是 当前任务应用结果；"
            "动作口径是 approval 通过 reject 拒绝；标签口径是 bad 列 1为坏，0为好；"
            "成熟度是 历史成熟度缺少可验证来源"
        ),
    }[payload["workflow"]]


def _open(client, task_id, payload, *, natural=False, monkeypatch=None, text=None):
    request = {"content": text or _natural_text(payload)}
    if natural:
        llm = DiagnosticLLM(payload)
        monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda request, task: llm)
        client.app.state.diagnostic_test_llm = llm
    else:
        request["strategy_request"] = payload
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json=request)
    assert response.status_code == 202, response.text
    return response


def _plan(client, task_id):
    plans = client.get(f"/api/tasks/{task_id}/plans").json()["plans"]
    assert len(plans) == 1, plans
    return plans[0]


def _confirm(client, task_id, plan, **overrides):
    return client.post(f"/api/tasks/{task_id}/agent/messages", json={
        "content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
        **plan["confirmation_snapshot"], **overrides,
    })


@pytest.mark.parametrize("workflow", WORKFLOWS)
@pytest.mark.parametrize("natural", [False, True])
def test_diagnostic_request_executes_exact_tool_only_after_review(scenario, monkeypatch, workflow, natural):
    client, task_id, registry, risk, approval, calls = scenario
    opened = _open(client, task_id, _payload(workflow, risk, approval), natural=natural, monkeypatch=monkeypatch)
    assert opened.json().get("status") != "clarification_required", opened.text
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"], opened.text
    plan = _plan(client, task_id)
    assert plan["template_id"] == f"strategy_{workflow}"
    assert plan["status"] == "validated"
    assert calls == []
    if natural:
        assert client.app.state.diagnostic_test_llm.calls == []
    overview = next(message for message in reversed(opened.json()["messages"])
                    if message.get("metadata", {}).get("kind") == "plan_overview")
    assert [table["title"] for table in overview["metadata"]["tables"]] == [
        "诊断输入审阅", "诊断口径声明（未核实）", "数据版本绑定",
    ]
    confirmed = _confirm(client, task_id, plan)
    assert confirmed.status_code == 202, confirmed.text
    stored = client.app.state.plan_repo.load_plan(plan["id"])
    assert stored.status.value == "done", confirmed.text
    assert [label for label, _inputs in calls] == [f"strategy.{workflow}"]
    step = stored.steps[0]
    output = client.app.state.plan_repo.load_step_output(step.id)
    assert output["evidence_only"] is True
    assert output["diagnostic_context"]["declaration_status"] == "unverified"
    assert output["diagnostic_context"]["label_maturity"] == "unknown"
    binding = calls[0][1]["diagnostic_binding"]
    assert binding["task_id"] == task_id
    assert binding["target_col"] == "bad"
    assert all(row["content_hash"] == registry.get(row["dataset_id"]).content_hash for row in binding["datasets"])
    result_messages = [message for message in confirmed.json()["messages"]
                       if message.get("metadata", {}).get("tables") and message["id"] != overview["id"]]
    assert result_messages, confirmed.text
    if workflow == "diagnose_time_leakage":
        assert output["features"][0]["in_window_count"] == 1
        assert output["features"][0]["missing_rows"] == 1
    elif workflow == "diagnose_selection_bias":
        assert output["approval"]["count"] == 2
        assert output["risk"]["count"] == 4
        assert output["risk"]["labeled_count"] == 3
    else:
        groups = {row["segment"]: row for row in output["segments"]}
        assert groups["<missing>"]["count"] == 1
        assert groups["<missing>"]["bad_rate"] is None
        assert groups["small"]["count"] == 1


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_missing_declarations_clarify_without_plan_or_tool(scenario, workflow):
    client, task_id, _registry, risk, approval, calls = scenario
    payload = _payload(workflow, risk, approval)
    del payload["workflow_inputs"]["declarations"]
    response = _open(client, task_id, payload)
    assert response.json()["status"] == "clarification_required"
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


def test_bound_source_bytes_changed_after_review_cannot_produce_evidence(scenario):
    client, task_id, registry, risk, approval, _calls = scenario
    _open(client, task_id, _payload("segment_disparity_evidence", risk, approval))
    plan = _plan(client, task_id)
    path = registry.resolve_path(risk.id)
    path.chmod(0o644)
    path.write_bytes(path.read_bytes() + b"drift")
    response = _confirm(client, task_id, plan)
    assert response.status_code == 202, response.text
    stored = client.app.state.plan_repo.load_plan(plan["id"])
    assert stored.status.value == "failed"
    assert stored.steps[0].output_ref is None


def test_target_changed_after_review_cannot_produce_evidence(scenario):
    client, task_id, _registry, risk, approval, _calls = scenario
    _open(client, task_id, _payload("segment_disparity_evidence", risk, approval))
    plan = _plan(client, task_id)
    TaskRepository(client.app.state.settings.db_path).update_target_col(task_id, "score")
    response = _confirm(client, task_id, plan)
    assert response.status_code == 202, response.text
    stored = client.app.state.plan_repo.load_plan(plan["id"])
    assert stored.status.value == "failed"
    assert stored.steps[0].output_ref is None


@pytest.mark.parametrize("replacement", [
    "不要生成分群差异证据", "分群差异证据是什么？", "假设生成分群差异证据",
    "请解释分群差异证据", '“请生成分群差异证据”', "请生成分群差异证据后部署策略",
    "请生成分群差异证据？", "以后请生成分群差异证据", "仅讨论分群差异证据",
    "请生成分群差异证据，但不执行", "请生成分群差异证据可不可以",
    "请检查“生成分群差异证据”这句话的语法", "请生成分群差异证据，禁止执行",
    "请生成分群差异证据，待批准后再运行",
])
def test_non_commands_cannot_create_or_run_diagnostic(scenario, monkeypatch, replacement):
    client, task_id, _registry, risk, approval, calls = scenario
    payload = _payload("segment_disparity_evidence", risk, approval)
    text = _natural_text(payload).replace("请生成分群差异证据", replacement)
    _open(client, task_id, payload, natural=True, monkeypatch=monkeypatch, text=text)
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


@pytest.mark.parametrize("text_change", [
    lambda text: text.replace("；成熟度是 历史成熟度缺少可验证来源", ""),
    lambda text: text.replace("数据用 risk.csv", "数据用 当前数据"),
    lambda text: text.replace("动作列是 action", "动作列是 invented"),
    lambda text: text.replace("目标列是 bad", "目标列是 score"),
    lambda text: text.replace("数据用 risk.csv", "数据用 other-task.csv"),
    lambda text: text + "；动作列是 segment",
])
def test_missing_ambiguous_or_changed_semantics_do_not_create_plan(scenario, monkeypatch, text_change):
    client, task_id, _registry, risk, approval, calls = scenario
    payload = _payload("segment_disparity_evidence", risk, approval)
    response = _open(client, task_id, payload, natural=True, monkeypatch=monkeypatch,
                     text=text_change(_natural_text(payload)))
    assert response.json()["status"] == "clarification_required", response.text
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


def test_cross_task_dataset_is_rejected_before_plan(scenario):
    from dataclasses import replace
    client, task_id, registry, risk, approval, calls = scenario
    other = client.post("/api/tasks", json={
        "model_name": "另一个任务", "validator": "qa", "source_dir": str(client.app.state.settings.workspace / "source"),
        "task_type": "strategy", "run_mode": "manual", "target_col": "bad",
    }).json()["id"]
    foreign = replace(risk, id="ds_foreign", task_id=other)
    DatasetRepository(client.app.state.settings.db_path).create_dataset(foreign)
    response = _open(client, task_id, _payload("segment_disparity_evidence", foreign, approval))
    assert response.json()["status"] == "clarification_required", response.text
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


def test_stale_confirmation_and_rejection_never_execute(scenario):
    client, task_id, _registry, risk, approval, calls = scenario
    _open(client, task_id, _payload("segment_disparity_evidence", risk, approval))
    plan = _plan(client, task_id)
    stale = _confirm(client, task_id, plan, expected_plan_id="not-the-reviewed-plan")
    assert stale.status_code in {202, 409}, stale.text
    assert calls == []
    rejected = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "取消当前计划，不执行"})
    assert rejected.status_code == 202, rejected.text
    assert calls == []
    assert client.app.state.plan_repo.load_plan(plan["id"]).status.value != "done"
    cancelled = client.post(f"/api/plans/{plan['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    _confirm(client, task_id, plan)
    assert calls == []
    assert client.app.state.plan_repo.load_plan(plan["id"]).status.value == "cancelled"


def test_existing_technical_controls_still_use_the_guarded_compiler(scenario, monkeypatch):
    client, task_id, _registry, risk, approval, calls = scenario
    payload = _payload("diagnose_selection_bias", risk, approval)
    opened = _open(client, task_id, payload, natural=True, monkeypatch=monkeypatch,
                   text=_technical_text(payload))
    assert _plan(client, task_id)["template_id"] == "strategy_diagnose_selection_bias", opened.text
    assert calls == []


def _activate(client, task_id, dataset):
    from marvis.data.workspace import DataWorkspaceDraft
    from marvis.repositories.data_workspace import DataWorkspaceRepository
    repository = DataWorkspaceRepository(client.app.state.settings.db_path)
    snapshot = repository.get_or_default(task_id)
    repository.save(task_id, DataWorkspaceDraft(
        active_dataset_id=dataset.id, active_dataset_content_hash=dataset.content_hash,
    ), expected_revision=snapshot.revision)


def test_current_data_binds_the_active_dataset_and_change_invalidates_review(scenario, monkeypatch):
    client, task_id, _registry, risk, approval, calls = scenario
    _activate(client, task_id, risk)
    payload = _payload("segment_disparity_evidence", risk, approval)
    text = _natural_text(payload).replace("数据用 risk.csv", "数据用 当前数据")
    _open(client, task_id, payload, natural=True, monkeypatch=monkeypatch, text=text)
    plan = _plan(client, task_id)
    assert plan["steps"][0]["inputs"]["dataset_id"] == risk.id
    assert calls == []
    _activate(client, task_id, approval)
    response = _confirm(client, task_id, plan)
    assert response.status_code == 202, response.text
    stored = client.app.state.plan_repo.load_plan(plan["id"])
    assert stored.status.value == "failed"
    assert stored.steps[0].output_ref is None


def test_duplicate_original_names_need_explicit_disambiguation(scenario, monkeypatch, tmp_path):
    client, task_id, registry, risk, approval, calls = scenario
    folder = tmp_path / "duplicate"
    folder.mkdir()
    pd.DataFrame({"score": [9.0], "bad": [0]}).to_csv(folder / "risk.csv", index=False)
    registry.register_from_upload(task_id, folder / "risk.csv", role="sample")
    payload = _payload("segment_disparity_evidence", risk, approval)
    opened = _open(client, task_id, payload, natural=True, monkeypatch=monkeypatch)
    assert opened.json()["status"] == "clarification_required", opened.text
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


def test_source_literal_outbound_policy_remains_closed(scenario, monkeypatch):
    client, task_id, _registry, risk, approval, calls = scenario
    payload = _payload("diagnose_time_leakage", risk, approval)
    text = "执行 diagnose_time_leakage；workflow_inputs=" + json.dumps(payload["workflow_inputs"], ensure_ascii=False)
    opened = _open(client, task_id, payload, natural=True, monkeypatch=monkeypatch, text=text)
    assert opened.json()["status"] == "clarification_required", opened.text
    assert opened.json()["code"] == "outbound_policy", opened.text
    assert client.app.state.diagnostic_test_llm.calls == []
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


def test_current_data_cannot_change_between_parsing_and_binding(scenario, monkeypatch):
    from marvis.agent.turn_handlers import strategy_request
    client, task_id, _registry, risk, approval, calls = scenario
    _activate(client, task_id, risk)
    original = strategy_request.compile_chinese_diagnostic
    def raced(runtime, task, text):
        result = original(runtime, task, text)
        _activate(client, task_id, approval)
        return result
    monkeypatch.setattr(strategy_request, "compile_chinese_diagnostic", raced)
    payload = _payload("segment_disparity_evidence", risk, approval)
    response = _open(client, task_id, payload, natural=True, monkeypatch=monkeypatch,
                     text=_natural_text(payload).replace("risk.csv", "当前数据"))
    assert response.json()["status"] == "clarification_required", response.text
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


@pytest.mark.parametrize("replacement", [
    "bad 列 0为坏，1为好", "bad 列记录", "bad 列 1为坏，0为好，但0为坏",
    "并非1为坏、0为好", "1 bad 0 good, actual 0 bad 1 good",
])
def test_unknown_or_conflicting_label_meaning_requires_clarification(scenario, monkeypatch, replacement):
    client, task_id, _registry, risk, approval, calls = scenario
    payload = _payload("segment_disparity_evidence", risk, approval)
    response = _open(client, task_id, payload, natural=True, monkeypatch=monkeypatch,
                     text=_natural_text(payload).replace("bad 列 1为坏，0为好", replacement))
    assert response.json()["status"] == "clarification_required", response.text
    assert "bad" in response.text and "1 为坏" in response.text
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


@pytest.mark.parametrize("declaration", ["1通过0拒绝", "approval 通过 reject 拒绝", "不是 approval 通过 reject 拒绝"])
def test_numeric_actions_cannot_be_silently_treated_as_rejected(scenario, tmp_path, declaration):
    client, task_id, registry, _risk, approval, calls = scenario
    path = tmp_path / "numeric-actions.csv"
    pd.DataFrame({"segment": ["A", "B"], "action": [1, 0], "bad": [0, 1], "reason": [None, "R1"]}).to_csv(path, index=False)
    risk = registry.register_from_upload(task_id, path, role="sample")
    payload = _payload("segment_disparity_evidence", risk, approval)
    payload["workflow_inputs"]["declarations"]["action_definition"] = declaration
    response = _open(client, task_id, payload)
    assert response.json()["status"] == "clarification_required", response.text
    assert "action" in response.text and "approval" in response.text and "数据工作区" in response.text
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []


class DiagnosticSemanticLLM:
    """Supply each independent review through the real Agent message entry."""
    def __init__(self, *, reviewer_intent="strategy_workflow", reviewed_workflow=None):
        self.calls = []
        self.reviewer_intent = reviewer_intent
        self.reviewed_workflow = reviewed_workflow

    def complete(self, **kwargs):
        caller = kwargs.get("caller")
        self.calls.append(caller)
        request = json.loads(kwargs["user_prompt"])
        instruction = request["instruction"]
        if caller == "strategy_operation_reviewer":
            assert self.reviewed_workflow in request["candidates"]
            intent = self.reviewed_workflow
        else:
            assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}, caller
            intent = self.reviewer_intent if caller == "semantic_intent_reviewer" else "strategy_workflow"
        return json.dumps({
            "intent": intent,
            "evidence_quote": instruction, "reason": "合成验收：用户明确请求策略诊断证据。",
            "confidence": "high", "is_question": False, "is_conditional": False,
            "requests_change": False, "withholds_action": False,
        }, ensure_ascii=False)


@pytest.mark.parametrize("scenario", ["agent"], indirect=True)
@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_agent_diagnostic_keeps_two_pass_authorization_and_review(scenario, monkeypatch, workflow):
    client, task_id, _registry, risk, approval, calls = scenario
    llm = DiagnosticSemanticLLM(reviewed_workflow=workflow)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda request, task: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: llm)
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={
        "content": _natural_text(_payload(workflow, risk, approval)),
    })
    assert response.status_code == 202, response.text
    plan = _plan(client, task_id)
    assert plan["template_id"] == f"strategy_{workflow}"
    assert plan["status"] == "validated" and calls == []
    expected_reviews = ["semantic_intent_router", "semantic_intent_reviewer", "strategy_operation_reviewer"]
    assert llm.calls == expected_reviews
    confirmed = _confirm(client, task_id, plan)
    assert confirmed.status_code == 202, confirmed.text
    assert client.app.state.plan_repo.load_plan(plan["id"]).status.value == "done"
    assert [name for name, _ in calls] == [f"strategy.{workflow}"]
    assert llm.calls == expected_reviews
    assert any(message.get("metadata", {}).get("tables")
               and message.get("metadata", {}).get("kind") != "plan_overview"
               for message in confirmed.json()["messages"])


@pytest.mark.parametrize("scenario", ["agent"], indirect=True)
@pytest.mark.parametrize("reviewer_intent,missing_declaration", [("none", False), ("strategy_workflow", True)])
def test_agent_diagnostic_cannot_skip_semantic_or_input_review(scenario, monkeypatch, reviewer_intent, missing_declaration):
    client, task_id, _registry, risk, approval, calls = scenario
    llm = DiagnosticSemanticLLM(reviewer_intent=reviewer_intent)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda request, task: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: llm)
    text = _natural_text(_payload("segment_disparity_evidence", risk, approval))
    if missing_declaration:
        text = text.replace("；成熟度是 历史成熟度缺少可验证来源", "")
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": text})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "clarification_required", response.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
    assert calls == []
