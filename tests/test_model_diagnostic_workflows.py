"""Actual HTTP -> reviewed model diagnostic -> subprocess ToolRunner evidence."""

import copy
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.plugins.manifest import ToolRef
from marvis.plugins.runner import ToolRunner
from marvis.repositories.datasets import DatasetRepository
from marvis.repositories.modeling import ModelingRepository


OPERATIONS = ("feature_csi_trend", "segment_value_evaluation")


class ModelDiagnosticLLM:
    def __init__(self, reviewer_intent="model_diagnostic"):
        self.calls = []
        self.reviewer_intent = reviewer_intent

    def complete(self, **kwargs):
        caller = kwargs.get("caller")
        self.calls.append(caller)
        assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
        instruction = json.loads(kwargs["user_prompt"])["instruction"]
        return json.dumps({
            "intent": self.reviewer_intent if caller.endswith("reviewer") else "model_diagnostic",
            "evidence_quote": instruction, "reason": "合成验收：直接请求已有实验诊断。",
            "confidence": "high", "is_question": False, "is_conditional": False,
            "requests_change": False, "withholds_action": False,
        }, ensure_ascii=False)


@pytest.fixture
def model_scenario(tmp_path, monkeypatch, request):
    client = TestClient(create_app(tmp_path / "workspace"))
    source = tmp_path / "workspace" / "source"
    source.mkdir()
    count = 180
    frame = pd.DataFrame({
        "x1": np.sin(np.arange(count)), "x2": np.cos(np.arange(count) / 3),
        "y": np.arange(count) % 3 == 0, "split": ["train"] * 100 + ["test"] * 40 + ["oot"] * 40,
        "month": ["2026-01"] * 100 + ["2026-02"] * 40 + ["2026-04"] * 40,
        "channel": ["A", "B", "C", None] * 45,
    })
    path = source / "training.csv"
    frame.to_csv(path, index=False)
    created = client.post("/api/tasks", json={
        "model_name": "模型诊断合成样本", "validator": "qa", "source_dir": str(source),
        "task_type": "modeling", "run_mode": getattr(request, "param", "manual"), "target_col": "y",
    })
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    settings = client.app.state.settings
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    dataset = registry.register_from_upload(task_id, path, role="sample")
    trained = client.app.state.tool_runner.invoke(ToolRef("modeling", "train_model"), {
        "dataset_id": dataset.id, "recipe": "lr", "features": ["x1", "x2"], "target_col": "y",
        "split_col": "split", "split_values": {"train": "train", "test": "test", "oot": "oot"},
        "params": {}, "seed": 17,
    }, task_id=task_id)
    assert trained.ok, trained.error
    calls = []
    invoke = ToolRunner.invoke

    def tracked(self, ref, inputs, **kwargs):
        calls.append((ref.label(), copy.deepcopy(inputs)))
        return invoke(self, ref, inputs, **kwargs)

    monkeypatch.setattr(ToolRunner, "invoke", tracked)
    return client, task_id, registry, dataset, trained.output, calls


def payload(operation, dataset, trained):
    common = {"operation": operation, "experiment_id": trained["experiment_id"],
              "workspace_revision": 0, "analysis_generation": 0}
    if operation == "feature_csi_trend":
        return {**common, "dataset_id": dataset.id, "month_col": "month", "feature_cols": ["x1", "x2"],
                "source_declaration": "合成申请样本按已记录月份比较"}
    return {**common, "segment_col": "channel", "split": "test", "min_group_rows": 2,
            "label_encoding": "1=bad,0=good", "label_source": "合成观察标签", "missing_label_policy": "exclude"}


def natural_text(operation):
    if operation == "feature_csi_trend":
        return "请检查特征CSI趋势；实验：lr；数据：training.csv；月份列：month；特征：x1、x2；数据口径：合成申请样本按已记录月份比较"
    return "请诊断模型分群表现；实验：lr；分群字段：channel；评估分区：test；最小分群样本：2；标签编码：1坏0好；标签来源：合成观察标签；缺失标签：排除"


def test_monthly_tables_keep_authenticated_transform_space_and_empty_missing_states(model_scenario, tmp_path):
    client, task_id, registry, dataset, _trained, calls = model_scenario
    runner = client.app.state.tool_runner
    frame = registry.read_authenticated_parquet_snapshot(dataset.id)
    frame["event_date"] = frame["month"] + "-15"

    def derive(source, name):
        path = tmp_path / (name + ".parquet")
        source.to_parquet(path, index=False)
        registered = registry.register_existing(path, task_id=task_id, role="sample")
        result = runner.invoke(ToolRef("feature", "derive_date_features"), {
            "dataset_id": registered.id, "recipe": [{"kind": "month", "col": "event_date"}],
        }, task_id=task_id)
        assert result.ok, result.error
        return result.output["result_dataset_id"]

    original = derive(frame, "dated-training")
    features = ["x1", "x2", "event_date__month"]
    trained = runner.invoke(ToolRef("modeling", "train_model"), {
        "dataset_id": original, "recipe": "lr", "features": features, "target_col": "y",
        "split_col": "split", "split_values": {"train": "train", "test": "test", "oot": "oot"},
        "params": {}, "seed": 17,
    }, task_id=task_id)
    assert trained.ok, trained.error
    months = ["2026-05", "2026-06", "2026-07"]
    monthly_ids = []
    for month, size in zip(months, [40, 3, 0], strict=True):
        monthly = frame.iloc[:size].copy()
        monthly["month"] = month
        monthly["event_date"] = month + "-15"
        if size == 3:
            monthly[["x1", "x2"]] = np.nan
        monthly_ids.append(derive(monthly, month))
    calls.clear()
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={
        "content": "发起逐月模型诊断", "model_diagnostic_request": {
            "operation": "feature_csi_trend", "experiment_id": trained.output["experiment_id"],
            "workspace_revision": 0, "analysis_generation": 0, "dataset_ids": monthly_ids,
            "months": months, "month_col": "month", "feature_cols": features,
            "source_declaration": "合成逐月表，复用相同日期衍生口径，包含全缺失与空月份。",
        },
    })
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.json()["messages"][-1]["content"]
    plan = plan_for(client, task_id)
    assert not calls
    completed = confirm(client, task_id, plan)
    assert completed.status_code == 202, completed.text
    actual = client.app.state.plan_repo.load_plan(plan["id"])
    assert actual.status.value == "done", completed.text
    output = client.app.state.plan_repo.load_step_output(actual.steps[0].id)
    assert len(calls) == 1 and calls[0][0] == "analysis.feature_csi_trend"
    assert [row["row_count"] for row in output["diagnostic_context"]["members"]] == [40, 3, 0]
    assert all(row["mode"] == "authenticated_frozen_transform"
               for row in output["diagnostic_context"]["feature_spaces"])
    rows = {(row["month"], row["feature"]): row for row in output["per_feature_trend"]}
    assert len(rows) == 9
    assert rows[("2026-06", "x1")]["sample_status"] == "all_missing"
    assert rows[("2026-06", "x1")]["missing_rate_actual"] == 1.
    assert rows[("2026-06", "x1")]["csi"] is not None
    assert rows[("2026-07", "x1")]["sample_status"] == "empty_month"
    assert rows[("2026-07", "x1")]["csi"] is None


def plan_for(client, task_id):
    plans = client.get(f"/api/tasks/{task_id}/plans").json()["plans"]
    assert len(plans) == 1, plans
    return plans[0]


def confirm(client, task_id, plan, **overrides):
    return client.post(f"/api/tasks/{task_id}/agent/messages", json={
        "content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
        **plan["confirmation_snapshot"], **overrides,
    })


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("natural", [False, True])
def test_model_diagnostic_http_review_and_exact_tool(model_scenario, operation, natural):
    client, task_id, registry, dataset, trained, calls = model_scenario
    body = {"content": natural_text(operation)}
    if not natural:
        body["model_diagnostic_request"] = payload(operation, dataset, trained)
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json=body)
    assert response.status_code == 202, response.text
    plan = plan_for(client, task_id)
    assert plan["template_id"] == "model_diagnostic_" + operation
    assert plan["status"] == "validated" and not calls
    overview = next(m for m in response.json()["messages"] if m["metadata"].get("kind") == "plan_overview")
    assert len(overview["metadata"]["tables"]) == 4
    before = {str(p): p.read_bytes() for p in (client.app.state.settings.tasks_dir / task_id / "modeling_artifacts").iterdir() if p.is_file()}
    completed = confirm(client, task_id, plan)
    assert completed.status_code == 202, completed.text
    actual = client.app.state.plan_repo.load_plan(plan["id"])
    assert actual.status.value == "done", completed.text
    assert len(calls) == 1 and calls[0][0] == ("analysis." if operation == "feature_csi_trend" else "modeling.") + operation
    output = client.app.state.plan_repo.load_step_output(actual.steps[0].id)
    assert output["diagnostic_context"]["acceptance"] == "evidence_only"
    assert output["diagnostic_context"]["label_maturity"] == "unknown"
    assert output["diagnostic_context"]["datasets"][0]["content_hash"] == registry.get(dataset.id).content_hash
    assert any(m["metadata"].get("tables") and m["metadata"].get("kind") != "plan_overview" for m in completed.json()["messages"])
    assert {name: Path(name).read_bytes() for name in before} == before
    if operation == "feature_csi_trend":
        assert len(output["per_feature_trend"]) == 6
        assert output["red_flags"][0]["kind"] == "month_gap"
        assert output["diagnostic_context"]["truncated"] is False
    else:
        assert output["pooled"]["sample_count"] == 40
        assert output["pooled"]["comparable_segment_count"] == 4


@pytest.mark.parametrize("model_scenario", ["agent"], indirect=True)
@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("reviewer", ["model_diagnostic", "none"])
def test_model_diagnostic_agent_keeps_independent_two_pass_authorization(model_scenario, monkeypatch, operation, reviewer):
    client, task_id, _registry, _dataset, _trained, calls = model_scenario
    llm = ModelDiagnosticLLM(reviewer)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda request, task: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: llm)
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": natural_text(operation)})
    assert response.status_code == 202, response.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    assert not calls
    if reviewer == "none":
        assert response.json()["status"] == "clarification_required"
        assert not client.get(f"/api/tasks/{task_id}/plans").json()["plans"]
    else:
        plan = plan_for(client, task_id)
        completed = confirm(client, task_id, plan)
        assert completed.status_code == 202, completed.text
        assert client.app.state.plan_repo.load_plan(plan["id"]).status.value == "done", completed.text
        assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]


@pytest.mark.parametrize("replacement", [
    "不要诊断模型分群表现", "模型分群表现是什么？", "假设诊断模型分群表现", "请解释模型分群表现",
    "“请诊断模型分群表现”", "请诊断模型分群表现，但不执行", "请诊断模型分群表现后部署",
])
def test_non_commands_never_make_a_model_diagnostic_plan(model_scenario, replacement):
    client, task_id, _registry, _dataset, _trained, calls = model_scenario
    text = natural_text("segment_value_evaluation").replace("请诊断模型分群表现", replacement)
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": text})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "clarification_required"
    assert not client.get(f"/api/tasks/{task_id}/plans").json()["plans"] and not calls


@pytest.mark.parametrize("mutation", ["raw_space", "foreign_source", "foreign_experiment", "missing_feature", "train", "missing_label_source"])
def test_model_diagnostic_input_boundaries_fail_before_plan(model_scenario, mutation, tmp_path):
    client, task_id, registry, dataset, trained, calls = model_scenario
    operation = "segment_value_evaluation" if mutation in {"train", "missing_label_source"} else "feature_csi_trend"
    request = payload(operation, dataset, trained)
    if mutation in {"raw_space", "foreign_source"}:
        source = tmp_path / "another.parquet"
        registry.read_authenticated_parquet_snapshot(dataset.id).to_parquet(source, index=False)
        other = registry.register_existing(source, task_id=task_id, role="sample")
        if mutation == "foreign_source":
            foreign = replace(other, id="ds_foreign_model_diagnostic", task_id="other-task")
            DatasetRepository(client.app.state.settings.db_path).create_dataset(foreign)
            other = foreign
        request["dataset_id"] = other.id
    elif mutation == "foreign_experiment":
        request["experiment_id"] = "unowned-experiment"
    elif mutation == "missing_feature":
        request["feature_cols"] = ["not_a_model_feature"]
    elif mutation == "train":
        request["split"] = "train"
    else:
        request.pop("label_source")
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={
        "content": "发起模型诊断", "model_diagnostic_request": request,
    })
    assert response.status_code in {202, 422}, response.text
    if response.status_code == 202:
        assert response.json()["status"] == "clarification_required", response.text
    assert not client.get(f"/api/tasks/{task_id}/plans").json()["plans"] and not calls


@pytest.mark.parametrize("mutation", ["data_bytes", "model_bytes", "model_metadata", "baseline", "workspace"])
@pytest.mark.parametrize("operation", OPERATIONS)
def test_changed_reviewed_sources_do_not_produce_evidence(model_scenario, operation, mutation):
    from marvis.db import connect
    from tests.test_strategy_diagnostic_workflows import _activate
    client, task_id, registry, dataset, trained, calls = model_scenario
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={
        "content": "发起模型诊断", "model_diagnostic_request": payload(operation, dataset, trained),
    })
    assert response.status_code == 202, response.text
    plan = plan_for(client, task_id)
    settings = client.app.state.settings
    repo = ModelingRepository(settings.db_path)
    artifact = repo.get_model_artifact(trained["artifact_id"])
    if mutation in {"data_bytes", "model_bytes"}:
        path = (registry.resolve_path(dataset.id) if mutation == "data_bytes" else
                settings.tasks_dir / task_id / "modeling_artifacts" / artifact.model_path)
        path.chmod(0o644)
        path.write_bytes(path.read_bytes() + b"synthetic-drift")
    elif mutation == "model_metadata":
        repo.set_model_artifact_params(artifact.id, {**artifact.params, "changed_after_review": True})
    elif mutation == "baseline":
        baseline = copy.deepcopy(artifact.baseline_distributions)
        baseline["feature_distributions"]["x1"]["missing_rate"] = 0.9
        with connect(settings.db_path) as conn:
            conn.execute("UPDATE model_artifacts SET baseline_distributions_json=? WHERE id=?", (json.dumps(baseline), artifact.id))
    else:
        _activate(client, task_id, dataset)
    confirmed = confirm(client, task_id, plan)
    assert confirmed.status_code == 202, confirmed.text
    actual = client.app.state.plan_repo.load_plan(plan["id"])
    assert actual.status.value == "failed", confirmed.text
    assert actual.steps[0].output_ref is None
    assert len(calls) <= 1


def test_model_diagnostic_stale_and_cancelled_review_do_not_execute(model_scenario):
    client, task_id, _registry, dataset, trained, calls = model_scenario
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={
        "content": "发起模型诊断", "model_diagnostic_request": payload("segment_value_evaluation", dataset, trained),
    })
    assert response.status_code == 202, response.text
    plan = plan_for(client, task_id)
    stale = confirm(client, task_id, plan, expected_plan_revision=999)
    assert stale.status_code in {202, 409}, stale.text
    assert not calls
    assert client.post(f"/api/plans/{plan['id']}/cancel").status_code == 200
    cancelled = confirm(client, task_id, plan)
    assert cancelled.status_code in {202, 409}, cancelled.text
    assert client.app.state.plan_repo.load_plan(plan["id"]).status.value == "cancelled"
    assert not calls


def test_workspace_change_while_compiling_invalidates_proposal(model_scenario, monkeypatch):
    import marvis.agent.turn_handlers.model_diagnostics as handler
    from tests.test_strategy_diagnostic_workflows import _activate
    client, task_id, _registry, dataset, _trained, calls = model_scenario
    compile_request = handler.compile_model_diagnostic_request

    def change_after_compile(*args, **kwargs):
        request = compile_request(*args, **kwargs)
        _activate(client, task_id, dataset)
        return request

    monkeypatch.setattr(handler, "compile_model_diagnostic_request", change_after_compile)
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": natural_text("feature_csi_trend")})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "clarification_required"
    assert not client.get(f"/api/tasks/{task_id}/plans").json()["plans"] and not calls
