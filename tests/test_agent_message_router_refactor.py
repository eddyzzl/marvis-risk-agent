"""Executable before/after contract for the HTTP single-submission orchestrator.

The frozen function is exercised with the same dependency events as production,
not with calls to the new helpers. Real HTTP/SQLite consumers run alongside this
matrix; this isolates ordering, lazy model selection and exact forwarding.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field, is_dataclass
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import BackgroundTasks, HTTPException
from pydantic import BaseModel
import pytest

from marvis.api_schemas import AgentMessageRequest
from marvis.routers import validation_agent as router
from tests.test_business_acceptance import objective


BASELINE = Path(__file__).parent / "fixtures" / "m6_http_before"
SNAPSHOT = {
    "expected_step_id": "step", "expected_plan_id": "plan",
    "expected_plan_status": "awaiting_approval", "expected_plan_revision": 4,
    "expected_plan_fingerprint": "a" * 64, "expected_step_fingerprint": "b" * 64,
}
DTOS = {
    "strategy_request": ("strategy", {
        "request_kind": "standard_workflow", "workflow": "univariate_candidate_analysis",
        "workflow_inputs": {"features": ["score"]},
    }),
    "portfolio_request": ("portfolio", {
        "id_col": "loan_id", "snapshot_col": "snapshot_month", "bucket_col": "bucket",
        "balance_col": "balance", "segment_col": "segment", "loss_state": "charged_off",
        "lgd": 0.45, "horizon_months": 18,
    }),
    "labeling_request": ("data_join", {
        "dataset_id": "source-1", "expected_content_hash": "a" * 64,
        "workspace_revision": 3, "analysis_generation": 2, "id_col": "loan_id",
        "mob_col": "mob", "cohort_col": "cohort", "date_col": "snapshot_date",
        "as_of_date": "2026-07-31", "target_col": "bad_90d_6m", "observation_window": 0,
        "performance_window": 6, "at_mob": 6, "rule_kind": "dpd", "dpd_col": "dpd",
        "threshold_dpd": 90,
    }),
    "model_monitoring_request": ("modeling", {
        "experiment_id": "model", "dataset_id": "new", "expected_content_hash": "a" * 64,
        "workspace_revision": 0, "analysis_generation": 0,
    }),
}
DRAFT = {
    "values": {"TEXT:summary": "existing measured draft"}, "report_revision": 7,
    "message_id": "draft-1", "draft_edit_revision": 3,
}


@dataclass(frozen=True)
class Scenario:
    name: str
    task_type: str = "validation"
    payload: dict = field(default_factory=dict)
    behavior: dict = field(default_factory=dict)
    run_mode: str = "agent"
    fail_at: str | None = None


CASES = [
    Scenario("driver_default", "modeling"),
    Scenario("driver_explicit_model", "strategy", {"model_id": "chosen", "effort": "high", "acceptance_mode": "manual"}),
    Scenario("driver_all_tokens", "data_join", {**SNAPSHOT, "selection": ["x"], "dedup_strategies": {"x": "last"}, "adjust_params": {"keep": False}}),
    Scenario("driver_typed_ui", "modeling", {**SNAPSHOT, "ui_action": "confirm_gate", "adjust_params": {"selected_experiment_id": "experiment"}}),
    Scenario("driver_manual_ui", "strategy", {**SNAPSHOT, "ui_action": "confirm_gate"}, run_mode="manual"),
    Scenario("driver_labeling_deterministic", "data_join", behavior={"labeling": True}),
    Scenario("driver_portfolio_deterministic", "portfolio", behavior={"portfolio": True}),
    Scenario("objective_null", "modeling", {"business_objective": None}),
    Scenario("objective_value", "modeling", {"business_objective": objective().to_dict()}),
    Scenario("objective_ui_conflict", "modeling", {"business_objective": None, "ui_action": "unknown"}),
    Scenario("objective_stop_empty_order", "modeling", {"business_objective": None, "content": " "}, {"stop": True}),
    Scenario("empty_after_mode", payload={"content": " "}, run_mode="manual"),
    Scenario("empty_content", payload={"content": "  "}),
    Scenario("unwired_before_empty", "unknown", {"content": " "}),
    Scenario("metric_refusal_before_snapshot", payload={"ui_action": "confirm_gate"}, behavior={"metric_rewrite": True}),
    Scenario("batch_confirm_before_snapshot", "validation_batch", {"ui_action": "confirm_gate"}, {"batch_confirm": True}),
    Scenario("batch_confirm_partial", "validation_batch", behavior={"batch_confirm": True, "batch_outcome": {"confirmed": ["one"], "skipped": ["two"], "failed": ["three"]}}),
    Scenario("batch_confirm_empty", "validation_batch", behavior={"batch_confirm": True, "batch_outcome": {"confirmed": [], "skipped": [], "failed": []}}),
    Scenario("snapshot_before_ui_invalid", "modeling", {"ui_action": "unknown", "expected_step_fingerprint": "a" * 64}),
    Scenario("ui_contract_before_withheld", "data_join", {"ui_action": "confirm_roles", "selection": ["x"]}, {"withheld": True}),
    Scenario("ui_invalid_before_stop", "modeling", {"ui_action": "unknown"}, {"stop": True}),
    Scenario("typed_ui_withheld", "modeling", {**SNAPSHOT, "ui_action": "confirm_gate"}, {"withheld": True}),
    Scenario("strategy_input_domain", "strategy", {"strategy_input": {"entry_mode": "strategy_analysis"}}),
    Scenario("strategy_input_stop", "strategy", {"strategy_input": {"entry_mode": "strategy_analysis"}}, {"stop": True}),
    Scenario("strategy_input_clarification", "strategy", {"strategy_input": {}}, {"development_clarification": "need explicit objective"}),
    Scenario("stop_active_no_model", behavior={"stop": True, "active_job": True}),
    Scenario("repair_empty_result", behavior={"repair_result": {}, "materials": True}),
    Scenario("materials", behavior={"materials": True}),
    Scenario("materials_active", behavior={"materials": True, "active_job": True}),
    Scenario("exact_report_no_model", behavior={"pending": True, "exact_report": True}),
    Scenario("rerun_scan_continue", payload={"content": "重新扫描材料并继续验证"}, behavior={"rerun_stage": "scan", "continue": True}),
    Scenario("rerun_report_regenerate", behavior={"rerun_stage": "word_conclusion_draft", "regenerate": True}),
    Scenario("rerun_report_generic", payload={"content": "重新写报告"}, behavior={"rerun_stage": "word_conclusion_draft"}),
    Scenario("rerun_report_revision", behavior={"rerun_stage": "word_conclusion_draft", "revision": True}),
    Scenario("revision_clarifies_without_reset", behavior={"rerun_stage": "word_conclusion_draft", "revision": True, "revision_clarification": ("ambiguous field", "invalid_field")}),
    Scenario("rerun_active", payload={"content": "重跑第三步"}, behavior={"rerun_stage": "metrics", "active_job": True}),
    Scenario("pending_regenerate", behavior={"pending": True, "regenerate": True}),
    Scenario("pending_semantic_confirm_empty", behavior={"pending": True, "semantic": {}}),
    Scenario("pending_semantic_declined_chat", behavior={"pending": True}),
    Scenario("lexical_advance", behavior={"advance": True}),
    Scenario("semantic_advance", behavior={"semantic": {"authorized": True, "stage": "scan"}}),
    Scenario("plain_confirm_no_semantic", behavior={"confirm": True}),
    Scenario("chat_with_memory"),
]
for _field, (_kind, _body) in DTOS.items():
    CASES.extend([
        Scenario(f"typed_{_field}", _kind, {_field: _body}),
        Scenario(f"wrong_task_{_field}", "validation", {_field: _body, "content": " "}),
        Scenario(f"mixed_{_field}", _kind, {_field: _body, "selection": ["x"], "dedup_strategies": {"x": "first"}}, {"stop": True}),
        Scenario(f"stop_{_field}", _kind, {_field: _body}, {"stop": True}),
    ])


def _error_snapshot(error):
    return {
        "type": f"{type(error).__module__}.{type(error).__qualname__}",
        "message": str(error), "status": getattr(error, "status_code", None),
        "detail": getattr(error, "detail", None), "headers": getattr(error, "headers", None),
        "cause": _error_snapshot(error.__cause__) if error.__cause__ is not None else None,
    }


def _run(monkeypatch, scenario, *, original):
    events = []
    behavior = scenario.behavior
    task = SimpleNamespace(id="task-1", task_type=scenario.task_type, run_mode=scenario.run_mode, revision=11)
    settings = SimpleNamespace(db_path="fixed-db", tasks_dir="fixed-tasks")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        settings=settings, plan_repo=object(), hook_dispatcher=object(),
    )))
    background = BackgroundTasks()
    client, model = object(), object()
    payload = AgentMessageRequest(content="  original user text  ", **scenario.payload) if "content" not in scenario.payload else AgentMessageRequest(**scenario.payload)
    markers = {id(request): "request", id(settings): "settings", id(background): "background",
               id(client): "selected_client", id(model): "model_profile",
               id(request.app.state.plan_repo): "plan_repo", id(request.app.state.hook_dispatcher): "hook_dispatcher"}

    def snap(value):
        if id(value) in markers:
            return {"resource": markers[id(value)]}
        if value is task:
            return {"task": vars(task).copy()}
        if isinstance(value, BaseModel):
            return {"dto": type(value).__name__, "value": BaseModel.model_dump(value, mode="python"),
                    "provided": sorted(value.model_fields_set)}
        if is_dataclass(value):
            return {"domain": type(value).__name__, "value": asdict(value)}
        if isinstance(value, dict):
            return {key: snap(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [snap(item) for item in value]
        if isinstance(value, (set, frozenset)):
            return sorted(value)
        if value is None or isinstance(value, (str, bool, int, float)):
            return value
        raise AssertionError(f"Uncaptured argument type: {type(value)!r}")

    def hit(name, *args, **kwargs):
        events.append({"name": name, "args": snap(args), "kwargs": snap(kwargs)})
        if scenario.fail_at == name:
            try:
                raise ValueError("fixed dependency cause")
            except ValueError as cause:
                raise HTTPException(418, {"event": name, "reason": "fixed failure"}, headers={"X-Probe": "fixed"}) from cause

    class Repo:
        def __init__(self):
            self.messages = [{"id": "history-1", "role": "assistant", "stage": "scan", "content": "existing history", "metadata": {}}]

        def add_agent_message(self, task_id, **values):
            hit("add_message", task_id, **values)
            message = {"id": f"message-{len(self.messages)}", **deepcopy(values)}
            self.messages.append(message)
            return deepcopy(message)

        def list_agent_messages(self, task_id):
            hit("list_messages", task_id)
            return deepcopy(self.messages)

    repo = Repo()
    markers[id(repo)] = "repo"

    def fixed(name, value=None):
        def call(*args, **kwargs):
            hit(name, *args, **kwargs)
            return deepcopy(value)
        return call

    def traced(name, function):
        def call(*args, **kwargs):
            hit(name, *args, **kwargs)
            return function(*args, **kwargs)
        return call

    def selected(name, resource):
        def call(*args, **kwargs):
            hit(name, *args, **kwargs)
            return resource
        return call

    def active_guard(*args):
        hit("active_guard", *args)
        if behavior.get("active_job"):
            raise HTTPException(409, "active job")

    def reset(*args):
        hit("reset", *args)
        task.revision += 1
        return task

    def stream(repo_arg, task_id, *, stage, model_profile, producer):
        hit("stream", repo_arg, task_id, stage=stage, model_profile=model_profile)
        result = producer(lambda _delta: None)
        return repo.add_agent_message(task_id, role="assistant", stage=stage, content=result, metadata={"streamed": True})

    def answer(*, on_delta, **kwargs):
        hit("chat_answer", **kwargs)
        on_delta("fixed answer")
        return "fixed answer"

    def dispatch(name):
        def call(*args, **kwargs):
            if original and name == "driver_dispatch":
                # Historical requests omit the eight later workflow DTOs.
                # The current HTTP adapter must forward exactly None for each.
                kwargs.update(dict.fromkeys((
                    "model_diagnostic_request", "feature_factory_request",
                    "feature_preprocessing_request", "feature_diagnostic_request",
                    "post_loan_request", "reject_inference_request",
                    "calibration_request", "bad_definition_request",
                )))
            hit(name, *args, **kwargs)
            return {"task_id": task.id, "status": name, "messages": deepcopy(repo.messages)}
        return call

    predicates = {
        "is_stop_validation_intent": "stop", "looks_like_metric_rewrite_request": "metric_rewrite",
        "looks_like_accept_suggested_contracts": "batch_confirm", "confirmation_is_explicitly_withheld": "withheld",
        "is_labeling_deterministic_turn": "labeling", "is_portfolio_deterministic_turn": "portfolio",
        "is_agent_material_reselection_intent": "materials", "is_agent_report_confirm_intent": "exact_report",
        "text_may_request_stop": "stop", "is_agent_report_regenerate_intent": "regenerate",
        "is_agent_report_revision_intent": "revision", "is_agent_advance_intent": "advance", "is_confirm": "confirm",
    }
    with monkeypatch.context() as patch:
        for name, key in predicates.items():
            patch.setattr(router, name, fixed(name, behavior.get(key, False)))
        for name in ("require_agent_task", "require_wired_agent_task_type", "_validate_confirmation_snapshot", "_validate_ui_action_contract", "_domain_strategy_input", "is_exact_rerun", "is_rerun_and_continue"):
            patch.setattr(router, name, traced(name, getattr(router, name)))
        for name, dto in ((name, getattr(payload, name)) for name in DTOS):
            if dto is not None:
                method = type(dto).model_dump

                def dump(self, *args, _method=method, _name=name, **kwargs):
                    hit("dto_dump", _name, *args, **kwargs)
                    return _method(self, *args, **kwargs)

                patch.setattr(type(dto), "model_dump", dump)
        replacements = {
            "get_task_or_404": selected("get_task", task),
            "capture_user_preference_memory": fixed("capture_preference"),
            "confirm_unambiguous_batch_contracts": fixed("batch_confirm", behavior.get("batch_outcome", {"confirmed": ["one"], "skipped": [], "failed": []})),
            "strategy_development_clarification": fixed("development_clarification", behavior.get("development_clarification")),
            "resolve_driver_agent_client": selected("resolve_driver_model", client),
            "dispatch_driver_turn": dispatch("driver_dispatch"),
            "handle_agent_stop_message": dispatch("stop"),
            "_handle_validation_repair_command": fixed("repair", behavior.get("repair_result")),
            "reject_if_task_has_active_job": active_guard,
            "latest_pending_agent_report_draft": fixed("pending_draft", DRAFT if behavior.get("pending") else None),
            "confirm_agent_report_conclusions": dispatch("report_confirm"),
            "resolve_agent_model": selected("resolve_model", model),
            "agent_rerun_stage": fixed("rerun_stage", behavior.get("rerun_stage")),
            "require_agent_rerun_stage_reached": fixed("require_reached"),
            "_report_revision_clarification": fixed("revision_clarification", behavior.get("revision_clarification")),
            "model_metadata": fixed("model_metadata", {"model_id": "fixed-model", "effort": "high"}),
            "reset_agent_task_for_rerun": reset,
            "dispatch_agent_validation_job": dispatch("validation_dispatch"),
            "review_validation_semantic_authorization": fixed("semantic_review", behavior.get("semantic")),
            "agent_chat_evidence": fixed("chat_evidence", {"metrics": "measured evidence"}),
            "agent_memory_context": fixed("memory_context", "fixed memory references"),
            "add_and_stream_agent_message": stream,
            "answer_chat_message": answer,
            "audit_agent_memory_use": fixed("audit_memory"),
        }
        for name, replacement in replacements.items():
            patch.setattr(router, name, replacement)
        before = snap(payload)
        before_task = vars(task).copy()
        if original:
            namespace = vars(router).copy()
            namespace["is_continue_validation_intent"] = fixed("is_continue_validation_intent", behavior.get("continue", False))
            exec(compile((BASELINE / "post_agent_message_once.py.txt").read_text(), "frozen_m6_http", "exec"), namespace)
            operation = namespace["_post_agent_message_once"]
        else:
            operation = router._post_agent_message_once
        try:
            response = operation(task.id, payload, request, background, repo=repo)
            outcome = {"response": deepcopy(response)}
        except Exception as error:
            outcome = {"error": _error_snapshot(error)}
        return {
            **outcome, "events": events, "messages": deepcopy(repo.messages),
            "payload_before": before, "payload_after": snap(payload),
            "task_before": before_task, "task_after": vars(task).copy(),
            "background_tasks": len(background.tasks),
        }


def test_frozen_http_baseline_is_pinned():
    manifest = json.loads((BASELINE / "manifest.json").read_text())
    assert manifest["source_sha256"] == "3c8fbbc7c4d8302e51933c7c3a1dffcf9c49a32189d7e2e17348b6d2f5eee74c"
    assert manifest["function_sha256"] == "094cad2d7ec5c82727f085500de8eac16ec2bda30b2c0cbf28dd5cc80e3da612"
    assert hashlib.sha256((BASELINE / "post_agent_message_once.py.txt").read_bytes()).hexdigest() == manifest["function_sha256"]


def _expected_current_trace(baseline, scenario):
    """Apply only M5's declared predicate changes to the frozen execution trace."""
    events = []
    # A conflicting structured instruction can veto execution. Only a direct stop
    # command later in the route can actually cancel the task.
    first_stop_is_veto = bool(scenario.payload.keys() & {
        "ui_action", "business_objective", "strategy_input", *DTOS,
    })
    extra_rerun_checks = {
        "rerun_report_regenerate": ["is_agent_report_regenerate_intent"],
        "rerun_report_revision": ["is_agent_report_regenerate_intent", "is_agent_report_revision_intent"],
        "revision_clarifies_without_reset": ["is_agent_report_regenerate_intent", "is_agent_report_revision_intent"],
    }
    for event in baseline["events"]:
        name = event["name"]
        if name == "is_stop_validation_intent" and first_stop_is_veto:
            event = {**event, "name": "text_may_request_stop"}
            first_stop_is_veto = False
        elif name == "is_continue_validation_intent":
            event = {**event, "name": "is_rerun_and_continue"}
        events.append(event)
        if name == "rerun_stage" and scenario.behavior.get("rerun_stage"):
            # Exact commands short circuit. Report generation and revision use
            # their own predicates before any semantic review or state change.
            for check in ["is_exact_rerun", *extra_rerun_checks.get(scenario.name, [])]:
                events.append({**event, "name": check})
    return {**baseline, "events": events}


@pytest.mark.parametrize("scenario", CASES, ids=lambda scenario: scenario.name)
def test_http_entry_matches_frozen_outcome_events_and_mutations(monkeypatch, scenario):
    before = _run(monkeypatch, scenario, original=True)
    after = _run(monkeypatch, scenario, original=False)
    assert after == _expected_current_trace(before, scenario)
    assert after["payload_after"] == after["payload_before"]
    expected_errors = {
        "objective_ui_conflict": 422, "objective_stop_empty_order": 422,
        "empty_after_mode": 409, "empty_content": 422, "unwired_before_empty": 501,
        "snapshot_before_ui_invalid": 409, "ui_contract_before_withheld": 422,
        "ui_invalid_before_stop": 422, "typed_ui_withheld": 409,
        "strategy_input_stop": 422, "strategy_input_clarification": 422,
        "materials_active": 409, "rerun_active": 409,
    }
    for prefix in ("wrong_task_", "mixed_", "stop_"):
        if scenario.name.removeprefix(prefix) in DTOS:
            expected_errors[scenario.name] = 422
    if scenario.name in expected_errors:
        assert after["error"]["status"] == expected_errors[scenario.name]
    else:
        assert "error" not in after, after.get("error")
        assert "response" in after
    names = [event["name"] for event in after["events"]]
    if scenario.name.removeprefix("typed_") in DTOS or scenario.name in {
        "driver_typed_ui", "driver_manual_ui", "driver_labeling_deterministic", "driver_portfolio_deterministic",
    }:
        assert "resolve_driver_model" not in names and "resolve_model" not in names
        assert "driver_dispatch" in names and "add_message" not in names
    if scenario.name in {"stop_active_no_model", "exact_report_no_model"}:
        assert "resolve_model" not in names and "active_guard" not in names
    if scenario.name in {"metric_refusal_before_snapshot", "batch_confirm_before_snapshot"}:
        assert "_validate_confirmation_snapshot" not in names and "resolve_model" not in names
    if scenario.name == "revision_clarifies_without_reset":
        assert "reset" not in names and "validation_dispatch" not in names
    if scenario.name == "plain_confirm_no_semantic":
        assert "semantic_review" not in names and "chat_answer" in names
    if scenario.name == "repair_empty_result":
        assert after["response"] == {} and "is_agent_material_reselection_intent" not in names
    if scenario.name in {"driver_default", "objective_null", "objective_value"}:
        forwarded = next(event["kwargs"] for event in after["events"] if event["name"] == "driver_dispatch")
        assert forwarded["business_objective_provided"] is (scenario.name != "driver_default")
        assert (forwarded["business_objective"] is None) is (scenario.name != "objective_value")
    if scenario.name.removeprefix("typed_") in DTOS:
        dumped = next(event for event in after["events"] if event["name"] == "dto_dump")
        expected = {"exclude_none": True}
        if scenario.name != "typed_model_monitoring_request":
            expected["mode"] = "python"
        assert dumped["kwargs"] == expected


@pytest.mark.parametrize(("case_name", "event"), [
    ("driver_default", "resolve_driver_model"), ("driver_default", "driver_dispatch"),
    ("materials", "capture_preference"), ("exact_report_no_model", "report_confirm"),
    ("chat_with_memory", "resolve_model"), ("chat_with_memory", "semantic_review"),
    ("chat_with_memory", "chat_evidence"), ("chat_with_memory", "chat_answer"),
    ("chat_with_memory", "audit_memory"), ("rerun_scan_continue", "require_reached"),
    ("rerun_scan_continue", "reset"), ("rerun_scan_continue", "validation_dispatch"),
])
def test_http_entry_preserves_exception_status_detail_cause_and_prior_effects(monkeypatch, case_name, event):
    base = next(scenario for scenario in CASES if scenario.name == case_name)
    scenario = Scenario(base.name, base.task_type, base.payload, base.behavior, base.run_mode, event)
    before = _run(monkeypatch, scenario, original=True)
    after = _run(monkeypatch, scenario, original=False)
    assert after == _expected_current_trace(before, scenario)
    assert after["error"]["status"] == 418
    assert after["error"]["detail"] == {"event": event, "reason": "fixed failure"}
    assert after["error"]["cause"]["message"] == "fixed dependency cause"


@pytest.mark.parametrize("authorized", [False, True])
def test_free_text_rerun_reviews_the_target_before_any_reset(monkeypatch, authorized):
    evidence = {"authorized": True, "stage": "metrics"} if authorized else None
    scenario = Scenario("free_text_rerun", payload={"content": "这批数据的指标需要再算一次"},
                        behavior={"rerun_stage": "metrics", "semantic": evidence})
    result = _run(monkeypatch, scenario, original=False)
    names = [event["name"] for event in result["events"]]
    start = names.index("rerun_stage")
    assert names[start:start + 5] == [
        "rerun_stage", "is_exact_rerun", "is_agent_report_regenerate_intent",
        "is_agent_report_revision_intent", "semantic_review",
    ]
    assert result["events"][start + 4]["kwargs"] == {
        "instruction": scenario.payload["content"], "model_id": None, "effort": None,
        "target_stage": "metrics", "rerun": True,
    }
    assert result["payload_after"] == result["payload_before"]
    if authorized:
        assert names[start + 5:start + 8] == ["active_guard", "require_reached", "is_rerun_and_continue"]
        assert names[-2:] == ["reset", "validation_dispatch"]
        assert result["response"]["status"] == "validation_dispatch"
        assert result["messages"][-1]["metadata"]["semantic_authorization"] == evidence
        assert result["task_after"]["revision"] == result["task_before"]["revision"] + 1
    else:
        assert all(name not in names for name in ("active_guard", "require_reached", "reset", "validation_dispatch"))
        assert result["response"]["status"] == "message_saved"
        assert "chat_answer" in names
        assert result["task_after"] == result["task_before"]
