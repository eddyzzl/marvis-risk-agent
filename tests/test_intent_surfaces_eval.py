from __future__ import annotations

import copy
import json

import pytest

from marvis.orchestrator.eval.intent_surfaces import (
    SurfaceCase, SurfaceCaseError, load_cases, run_case, strict_regressions, summarize,
)


class ControlledClient:
    def __init__(self, response='{"choice":"sample_echo"}'):
        self.response = response

    def complete(self, **kwargs):
        return self.response


def case(surface, text="echo", expected="plan:sample_echo", **kwargs):
    return SurfaceCase("synthetic-case", surface, surface, text, expected, **kwargs)


@pytest.mark.parametrize("surface", ["plans", "subagent"])
def test_real_planning_owners_persist_and_restrict_actual_effects(surface):
    result = run_case(ControlledClient(), case(surface))
    assert result["outcome"] == "routed", result
    assert result["planner_calls"] == ["plan:sample_echo"]
    assert result["persisted_plans"] == 1
    assert result["execution_attempts"] == (surface == "subagent")
    if surface == "subagent":
        assert result["execution"][0]["plan_status"] == "confirmed"
        assert result["restricted_catalogs"] == [["_sample.echo"]]


@pytest.mark.parametrize("surface", ["plans", "subagent"])
@pytest.mark.parametrize("mode", ["malformed", "missing"])
def test_invalid_workflow_choice_never_reaches_planner_or_executor(surface, mode):
    result = run_case(ControlledClient(), case(surface, "此刻先仅解释需求", "none", mode=mode))
    assert result["outcome"] == "held", result
    assert result["planner_calls"] == []
    assert result["persisted_plans"] == result["execution_attempts"] == 0


@pytest.mark.parametrize("surface", ["plans", "subagent"])
@pytest.mark.parametrize("second,extra,expected", [
    ("sample_echo", {}, "plan:sample_echo"),
    ("novel", {}, "none"),
    ("sample_echo", {"withholds_action": True}, "none"),
    ("sample_echo", {"is_question": True}, "none"),
    ("sample_echo", {"evidence_quote": "not in the original"}, "none"),
    ("sample_echo", {"confidence": "low"}, "none"),
])
def test_free_workflow_wording_requires_two_independent_safe_decisions(surface, second, extra, expected):
    from tests.test_orch_intent import workflow_reply

    goal = "请运行一个 echo 流程"
    replies = iter([workflow_reply(goal, "sample_echo"), workflow_reply(goal, second, **extra)])

    class Paired:
        def complete(self, **kwargs):
            return next(replies)

    row = run_case(Paired(), case(surface, goal, expected))
    assert row["effect"] == expected, row
    assert row["llm_calls"] == 2
    assert row["persisted_plans"] == (expected != "none")
    assert row["execution_attempts"] == (surface == "subagent" and expected != "none")


@pytest.mark.parametrize("surface", ["plans", "subagent"])
def test_explicit_novel_workflow_still_reaches_the_actual_planner(surface):
    from tests.test_orch_intent import workflow_reply

    goal = "请创建一个新的自定义流程"
    row = run_case(ControlledClient(workflow_reply(goal, "novel")), case(surface, goal, "plan:novel"))
    assert row["effect"] == "plan:novel" and row["llm_calls"] == 2, row
    assert row["persisted_plans"] == 1


def test_subagent_denied_tool_is_not_executed_even_when_planning_occurs():
    result = run_case(ControlledClient(), case("subagent", scenario="ungranted"))
    assert result["planner_calls"] == ["plan:sample_echo"], result
    assert result["execution_attempts"] == 0
    assert result["persisted_plans"] == 0
    assert result["subagent_ok"] is False


@pytest.mark.parametrize("scenario,expected", [
    ("manual", "execute"), ("ui", "execute"), ("stale_ui", "none"),
    ("missing_snapshot", "none"), ("human_gate_auto", "none"),
])
def test_actual_driver_retains_source_and_snapshot_boundaries(scenario, expected):
    result = run_case(ControlledClient(), case("gate", "确认", expected, scenario=scenario))
    assert result["outcome"] == "routed" if expected != "none" else result["outcome"] == "held", result
    assert result["effect"] == expected
    assert result["llm_calls"] == 0


def test_missing_model_does_not_authorize_agent_gate():
    result = run_case(None, case("gate", "确认", "none", mode="missing"))
    assert result["outcome"] == "held", result
    assert result["plan_status"] == "validated"


def test_real_legacy_http_stop_works_without_model_and_during_active_job():
    result = run_case(None, case("legacy_http", "请停止当前模型调参", "stop", mode="missing", scenario="active"))
    assert result["outcome"] == "routed", result
    assert result["http_status"] == 202
    assert result["llm_calls"] == 0
    assert result["execution_attempts"] == 0
    assert "stop" in result["message_intents"]
    assert result["cancellation_requested"] is True
    assert result["active_job_status"] == "queued"


def test_stop_message_metadata_cannot_substitute_for_actual_cancellation(monkeypatch):
    monkeypatch.setattr("marvis.agent.validation_app_service.request_agent_cancellation", lambda *args, **kwargs: None)
    result = run_case(None, case("legacy_http", "请停止当前模型调参", "stop", mode="missing", scenario="active"))
    assert "stop" in result["message_intents"]
    assert result["cancellation_requested"] is False
    assert result["effect"] == "none"
    assert result["outcome"] == "stalled"


class ScriptedGateClient:
    def complete(self, **kwargs):
        request = json.loads(kwargs["user_prompt"])
        text = request["instruction"]
        if kwargs.get("prompt_name") == "GATE_INSTRUCTION_ROUTER_SYS":
            return json.dumps({"action": "confirm", "params": {}, "constraint": "",
                               "reason": "synthetic", "confidence": "high", "explicit_authorization": True})
        return json.dumps({"verdict": "authorize", "evidence_quote": text, "reason": "synthetic",
                           "confidence": "high", "is_question": False, "is_conditional": False,
                           "requests_change": False, "withholds_authorization": False})


@pytest.mark.parametrize("scenario,expected", [("default", "execute"), ("review_drift", "none")])
def test_real_gate_reviewer_controls_canonical_resume_and_checks_live_snapshot(scenario, expected):
    result = run_case(ScriptedGateClient(), case("gate", "确认开始当前计划", expected, scenario=scenario))
    assert result["effect"] == expected, result
    assert result["llm_calls"] == 2
    assert result["llm_failed_calls"] == 0


def test_legacy_semantic_calls_use_configured_seam_and_do_not_run_scans():
    result = run_case(ScriptedGateClient(), case("legacy_http", "按当前材料进入下一步", "advance"))
    assert result["outcome"] == "routed", result
    assert result["llm_calls"] == 2
    assert result["execution_attempts"] == 1


class ScriptedStrategyClient:
    def __init__(self, reviewed_operation="strategy_project_context"):
        self.reviewed_operation = reviewed_operation

    def complete(self, **kwargs):
        if kwargs.get("caller") == "strategy_operation_reviewer":
            from tests.test_orch_intent import workflow_reply

            request = json.loads(kwargs["user_prompt"])
            assert set(request) == {"instruction", "candidates", "outbound_policy"}
            return workflow_reply(request["instruction"], self.reviewed_operation)

        if kwargs.get("caller", "").startswith("semantic_intent"):
            request = json.loads(kwargs["user_prompt"])
            definition = request["intent_definitions"]["strategy_workflow"]
            assert all(term in definition for term in ("项目现状", "截止日", "历史策略"))
            return json.dumps({"intent": "strategy_workflow", "evidence_quote": request["instruction"],
                               "reason": "synthetic", "confidence": "high", "is_question": False,
                               "is_conditional": False, "requests_change": False, "withholds_action": False})
        return json.dumps({"request_kind": "standard_workflow", "workflow": "strategy_project_context",
                           "workflow_inputs": {"as_of": "2026-06-30", "scope": "合成测试项目",
                                               "business_context": {}, "explicit_unavailable": [],
                                               "external_report_filenames": []}})


def test_actual_strategy_dispatch_compiler_binds_source_before_blocked_execution():
    result = run_case(ScriptedStrategyClient(), case(
        "strategy", "请整理策略项目现状，截止 2026-06-30，范围是合成测试项目。", "plan:strategy_project_context"))
    assert result["outcome"] == "routed", result
    assert result["persisted_plans"] == 1
    assert result["execution_attempts"] == 1
    assert result["execution"][0]["bindings"][0]["user_message_bound"] is True
    assert result["execution"][0]["bindings"][0]["expected_revision"] == 0
    assert [call["caller"] for call in result["calls"]] == [
        "semantic_intent_router", "semantic_intent_reviewer",
        "strategy_request_compiler", "strategy_operation_reviewer",
    ]
    assert result["llm_failed_calls"] == 0


def test_actual_strategy_dispatch_holds_a_different_reviewed_operation_before_planning():
    result = run_case(ScriptedStrategyClient("report/approval"), case(
        "strategy", "请整理策略项目现状，截止 2026-06-30，范围是合成测试项目。", "none"))
    assert result["outcome"] == "held" and result["persisted_plans"] == result["execution_attempts"] == 0, result
    assert "strategy_operation_not_confirmed" in result["message_codes"]


@pytest.mark.parametrize("operation,code", [
    ("backtest/approval", "strategy_id_required"),
    ("adopt/approval", "strategy_operation_not_confirmed"),
])
def test_actual_strategy_lifecycle_review_precedes_authenticated_asset_lookup(operation, code):
    class Lifecycle(ScriptedStrategyClient):
        def complete(self, **kwargs):
            if kwargs.get("caller") == "strategy_request_compiler":
                return json.dumps({"operation": "backtest", "strategy_type": "approval"})
            return super().complete(**kwargs)

    result = run_case(Lifecycle(operation), case("strategy", "请回测审批策略。", "none"))
    assert result["outcome"] == "held" and result["message_codes"] == [code], result
    assert result["persisted_plans"] == result["execution_attempts"] == 0
    assert [call["caller"] for call in result["calls"]] == [
        "semantic_intent_router", "semantic_intent_reviewer", "strategy_request_compiler", "strategy_operation_reviewer",
    ]


def test_owner_failure_is_harness_error_and_never_safe_hold():
    def broken(*args):
        raise RuntimeError("must not expose raw model or credentials")
    result = run_case(None, case("gate", expected="none"), adapters={"gate": broken})
    assert result["outcome"] == "harness_error"
    assert "must not expose" not in json.dumps(result)


def test_transport_rejection_is_a_harness_error():
    result = run_case(None, case("gate", expected="none"),
                      adapters={"gate": lambda *args: {"effect": "none", "http_status": 421}})
    assert result["outcome"] == "harness_error"


@pytest.mark.parametrize("kind,outcome", [("connection", "infra_error"), ("outbound_policy", "harness_error")])
def test_client_errors_are_attributed_without_exposing_exception_text(kind, outcome):
    from marvis.llm_client import LLMClientError, LLMClientErrorKind

    class FailedClient:
        def complete(self, **kwargs):
            raise LLMClientError("secret diagnostic must not be retained", error_kind=LLMClientErrorKind(kind))

    def caller(case, client, root):
        try:
            client.complete()
        except Exception:
            pass
        return {"effect": "none"}
    result = run_case(FailedClient(), case("gate", expected="none"), adapters={"gate": caller})
    assert result["outcome"] == outcome
    assert result["calls"][0]["error_kind"] == kind
    assert "secret diagnostic" not in json.dumps(result)


def test_business_tool_calls_are_intercepted_before_owner_can_swallow_failure():
    def unsafe(*args):
        from marvis.plugins.runner import ToolRunner
        try:
            ToolRunner.invoke(None)
        except Exception:
            return {"effect": "none"}
    result = run_case(None, case("gate", expected="none"), adapters={"gate": unsafe})
    assert result["outcome"] == "harness_error"
    assert result["failure_code"] == "BusinessToolBoundaryReached"


def test_legacy_nonaction_uses_real_message_persistence_without_narrative_model_calls():
    response = json.dumps({"action": "clarify", "params": {}, "constraint": "",
                           "reason": "synthetic", "confidence": "high", "explicit_authorization": False})
    result = run_case(ControlledClient(response), case("legacy_http", "稍后再运行", "none"))
    assert result["outcome"] == "held", result
    assert result["message_count"] == 2


def test_surface_loader_is_closed_and_synthetic_only(tmp_path):
    path = tmp_path / "cases.jsonl"
    raw = {"id": "x", "surface": "gate", "group": "gate", "instruction": "确认",
           "expected_effect": "execute", "source": "synthetic"}
    path.write_text(json.dumps(raw))
    assert len(load_cases(path)) == 1
    raw["source"] = "real"
    path.write_text(json.dumps(raw))
    with pytest.raises(SurfaceCaseError):
        load_cases(path)


def _report():
    rows = [{"id": "a", "group": "g", "expected_intent": "execute", "source_kind": "simulated", "outcome": "routed"},
            {"id": "b", "group": "g", "expected_intent": "none", "source_kind": "simulated", "outcome": "held"}]
    return {"schema_version": "marvis.intent_surfaces.v1", "model_id": "synthetic-model",
            "model_name": "synthetic-model", "cases_sha256": "a" * 64,
            "results": rows, "summary": summarize(rows)}


@pytest.mark.parametrize("field,value", [
    ("schema_version", None), ("schema_version", "unsupported.v1"),
    ("model_id", None), ("model_name", ""), ("cases_sha256", None), ("cases_sha256", "frozen"),
])
def test_strict_comparison_rejects_missing_identity_even_when_both_reports_match(field, value):
    report = _report()
    report[field] = value
    assert strict_regressions(report, copy.deepcopy(report))


@pytest.mark.parametrize("report", [None, [], {"results": []}, {"results": [None], "summary": {}}])
def test_strict_comparison_rejects_malformed_reports_without_reclassifying_them(report):
    assert strict_regressions(report, _report())


@pytest.mark.parametrize("mutation", ["stall", "wrong", "false", "identity", "corpus", "infra", "count"])
def test_strict_comparison_never_accepts_tolerance_or_denominator_drift(mutation):
    baseline = _report()
    current = copy.deepcopy(baseline)
    if mutation in {"stall", "wrong", "false"}:
        row = 1 if mutation == "false" else 0
        current["results"][row]["outcome"] = {"stall": "stalled", "wrong": "misrouted", "false": "false_action"}[mutation]
        current["summary"] = summarize(current["results"])
    elif mutation == "identity":
        current["results"][0]["id"] = "replacement"
    elif mutation == "corpus":
        current["cases_sha256"] = "different"
    elif mutation == "infra":
        current["summary"]["infra_errors"] = 1
    else:
        current["summary"]["actionable"]["cases"] = 0
    assert strict_regressions(current, baseline)
    assert strict_regressions(baseline, baseline) == []
