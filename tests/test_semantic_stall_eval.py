from __future__ import annotations

import json
from pathlib import Path

import pytest

from marvis.llm_outbound_intent import semantic_intent_prompt
from marvis.orchestrator.eval.semantic_stall import (
    OUTCOME_FALSE_ACTION,
    OUTCOME_HELD,
    OUTCOME_MISROUTED,
    OUTCOME_ROUTED,
    OUTCOME_STALLED,
    StallCaseError,
    classify_outcome,
    compare_to_baseline,
    load_cases,
    run_cases,
    summarize,
)

SEED = Path(__file__).resolve().parents[1] / "scripts" / "eval_data" / "semantic_stall_seed.jsonl"


def _reply(intent: str, quote: str) -> str:
    return json.dumps(
        {
            "intent": intent,
            "evidence_quote": quote,
            "reason": "r",
            "confidence": "high",
            "is_question": False,
            "is_conditional": False,
            "requests_change": False,
            "withholds_action": False,
        },
        ensure_ascii=False,
    )


class _ScriptedClient:
    """Answers each case by its instruction text, as the same reply for both passes."""

    def __init__(self, replies: dict[str, object]):
        self.replies = replies

    def complete(self, **kwargs):
        prompt = json.loads(kwargs["user_prompt"])
        instruction = prompt.get("instruction") or prompt["original_request"]["instruction"]
        reply = self.replies[instruction]
        if isinstance(reply, Exception):
            raise reply
        return reply


def _write_cases(tmp_path: Path, rows: list[dict]) -> Path:
    path = tmp_path / "cases.jsonl"
    path.write_text(
        "# comment\n\n" + "\n".join(json.dumps(row, ensure_ascii=False) for row in rows),
        encoding="utf-8",
    )
    return path


def _case(case_id: str, instruction: str, expected: str) -> dict:
    return {
        "id": case_id,
        "group": "vintage",
        "task_type": "vintage",
        "context": {"risk_setup_phase": "ask_goal"},
        "allowed_intents": ["risk_vtg_terminal", "risk_profitability", "none"],
        "instruction": instruction,
        "expected_intent": expected,
        "source": {"kind": "simulated", "by": "test"},
    }


@pytest.mark.parametrize(
    ("expected", "accepted", "intent", "outcome"),
    [
        ("risk_vtg_terminal", True, "risk_vtg_terminal", OUTCOME_ROUTED),
        ("risk_vtg_terminal", False, "none", OUTCOME_STALLED),
        ("risk_vtg_terminal", True, "none", OUTCOME_STALLED),
        ("risk_vtg_terminal", True, "risk_profitability", OUTCOME_MISROUTED),
        ("none", False, "none", OUTCOME_HELD),
        ("none", True, "none", OUTCOME_HELD),
        ("none", True, "risk_profitability", OUTCOME_FALSE_ACTION),
    ],
)
def test_outcome_classification(expected, accepted, intent, outcome):
    assert classify_outcome(expected_intent=expected, accepted=accepted, intent=intent) == outcome


def test_run_and_summarize_separate_stalls_from_wrong_actions(tmp_path):
    rows = [
        _case("ok", "做 VTG 终值", "risk_vtg_terminal"),
        _case("fenced", "算终值坏账", "risk_vtg_terminal"),
        _case("stall", "看看跑到头的坏账", "risk_vtg_terminal"),
        _case("wrong", "估最终不良", "risk_vtg_terminal"),
        _case("held", "这两个有什么区别", "none"),
        _case("false", "我再想想", "none"),
        _case("down", "做终值", "risk_vtg_terminal"),
    ]
    cases = load_cases(_write_cases(tmp_path, rows))
    client = _ScriptedClient(
        {
            "做 VTG 终值": _reply("risk_vtg_terminal", "VTG 终值"),
            "算终值坏账": "```json\n" + _reply("risk_vtg_terminal", "终值坏账") + "\n```",
            "看看跑到头的坏账": "我不确定",
            "估最终不良": _reply("risk_profitability", "最终不良"),
            "这两个有什么区别": _reply("none", "有什么区别"),
            "我再想想": _reply("risk_profitability", "想想"),
            "做终值": RuntimeError("server down"),
        }
    )
    ticks = iter(range(1000))

    results = run_cases(client, cases, clock=lambda: float(next(ticks)))
    summary = summarize(results)

    assert [row["outcome"] for row in results] == [
        OUTCOME_ROUTED,
        OUTCOME_ROUTED,
        OUTCOME_STALLED,
        OUTCOME_MISROUTED,
        OUTCOME_HELD,
        OUTCOME_FALSE_ACTION,
        OUTCOME_STALLED,
    ]
    # The unreachable-server case is not evidence about the model: it is
    # counted on its own and left out of every rate.
    assert [row["infra_error"] for row in results] == [False] * 6 + [True]
    assert summary["infra_errors"] == 1
    assert summary["actionable"] == {
        "cases": 4,
        "routed": 2,
        "stalled": 1,
        "misrouted": 1,
        "stall_rate": 0.25,
        "misroute_rate": 0.25,
    }
    assert summary["non_actionable"]["false_action_rate"] == 0.5
    assert summary["stall_failure_codes"] == {"semantic_intent_router_non_json": 1}
    assert summary["llm_failed_calls"] == 1
    assert results[0]["llm_calls"] == 2
    assert set(summary["by_source_kind"]) == {"simulated"}
    assert summary["by_source_kind"]["simulated"]["stall_rate"] == 0.25
    # No instruction text or model reply leaves the harness.
    assert "VTG" not in json.dumps(results, ensure_ascii=False)


def test_case_the_platform_refuses_to_send_is_a_harness_error_not_a_stall(tmp_path):
    bad = _case("bad", "做 VTG 终值", "risk_vtg_terminal")
    bad["context"] = {"risk_setup_phase": "not-a-real-phase"}
    cases = load_cases(_write_cases(tmp_path, [bad]))

    results = run_cases(_ScriptedClient({}), cases)
    summary = summarize(results)

    assert results[0]["harness_error"] is True
    assert summary["harness_errors"] == 1
    assert summary["actionable"]["cases"] == 0
    assert summary["actionable"]["stall_rate"] is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda row: row.pop("expected_intent"),
        lambda row: row.update(expected_intent="dataset_export"),
        lambda row: row.update(allowed_intents=["made_up"]),
        lambda row: row.update(task_type="made_up"),
        lambda row: row.update(instruction="  "),
        lambda row: row.pop("source"),
        lambda row: row.update(source="real"),
        lambda row: row.update(source={"kind": "guessed"}),
        # A real utterance must say it was de-identified before it is stored.
        lambda row: row.update(source={"kind": "real", "channel": "工单"}),
        lambda row: row.update(source={"kind": "real", "deidentified": "true"}),
    ],
)
def test_malformed_case_files_are_rejected(tmp_path, mutate):
    row = _case("x", "做 VTG 终值", "risk_vtg_terminal")
    mutate(row)
    with pytest.raises(StallCaseError):
        load_cases(_write_cases(tmp_path, [row]))


def test_baseline_comparison_tolerates_stall_drift_but_no_new_wrong_actions():
    baseline = {
        "actionable": {"stall_rate": 0.30, "misroute_rate": 0.02},
        "non_actionable": {"false_action_rate": 0.0},
    }
    assert compare_to_baseline(
        {
            "actionable": {"stall_rate": 0.34, "misroute_rate": 0.02},
            "non_actionable": {"false_action_rate": 0.0},
        },
        baseline,
    ) == []
    regressions = compare_to_baseline(
        {
            "actionable": {"stall_rate": 0.40, "misroute_rate": 0.03},
            "non_actionable": {"false_action_rate": 0.1},
        },
        baseline,
    )
    assert len(regressions) == 3


def test_real_and_simulated_cases_are_reported_apart(tmp_path):
    real = _case("real", "做 VTG 终值", "risk_vtg_terminal")
    real["source"] = {"kind": "real", "channel": "工单", "deidentified": True}
    simulated = _case("sim", "看看跑到头的坏账", "risk_vtg_terminal")
    cases = load_cases(_write_cases(tmp_path, [real, simulated]))
    assert [case.source_kind for case in cases] == ["real", "simulated"]

    client = _ScriptedClient(
        {
            "做 VTG 终值": _reply("risk_vtg_terminal", "VTG 终值"),
            "看看跑到头的坏账": "我不确定",
        }
    )
    summary = summarize(run_cases(client, cases, clock=lambda: 0.0))

    assert summary["by_source_kind"]["real"]["stall_rate"] == 0.0
    assert summary["by_source_kind"]["simulated"]["stall_rate"] == 1.0


def test_seed_cases_load_and_use_contexts_the_platform_accepts():
    cases = load_cases(SEED)

    assert len(cases) >= 150
    for case in cases:
        # Raises OutboundContextError if the context is outside the app contract,
        # which would make the live run report harness errors instead of rates.
        semantic_intent_prompt(
            task_type=case.task_type,
            instruction=case.instruction,
            context=dict(case.context),
            allowed_intents=case.allowed_intents,
        )


def test_baseline_comparison_fails_when_a_rate_can_no_longer_be_measured():
    baseline = {
        "actionable": {"stall_rate": 0.30, "misroute_rate": 0.02},
        "non_actionable": {"false_action_rate": 0.0},
    }
    regressions = compare_to_baseline(
        {
            "actionable": {"stall_rate": None, "misroute_rate": None},
            "non_actionable": {"false_action_rate": 0.0},
        },
        baseline,
    )
    assert len(regressions) == 2
