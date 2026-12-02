"""Frozen-preimage differentials for the neutral semantic protocol extraction."""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import types

import pytest

from marvis.agent.semantic_intent import route_semantic_intent
from marvis.orchestrator.eval.semantic_stall import load_cases

FIXTURES = Path(__file__).parent / "fixtures/m5_semantic_before"
ROOT = Path(__file__).parents[1]


def _frozen_module(name):
    key = "_m5_frozen_" + name
    if key not in sys.modules:
        module = types.ModuleType(key)
        module.__file__ = str(FIXTURES / (name + ".py.txt"))
        sys.modules[key] = module
        exec(compile(Path(module.__file__).read_text(), module.__file__, "exec"), module.__dict__)
    return sys.modules[key]


class SequenceClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        value = self.replies.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value


def _reply(text, intent, **changes):
    value = dict(intent=intent, evidence_quote=text, reason="synthetic frozen comparison", confidence="high",
                 is_question=False, is_conditional=False, requests_change=False, withholds_action=False)
    value.update(changes)
    return json.dumps(value, ensure_ascii=False)


def _compare(replies, **kwargs):
    traces = []
    for router in (_frozen_module("semantic_intent").route_semantic_intent, route_semantic_intent):
        client = SequenceClient(replies)
        try:
            decision = router(client, **kwargs)
            traces.append((asdict(decision), decision.as_metadata(), client.calls))
        except BaseException as exc:
            traces.append((type(exc), str(exc), client.calls))
    assert traces[0] == traces[1]
    return traces[1]


def test_preimage_bytes_are_pinned():
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    assert manifest == {
        "semantic_intent.py": "d72c78e7c361f50e61b0ad09d6ecf0bc30426eb0ac61baa1a46eba205647bbd2",
        "semantic_diagnostics.py": "bc57f45cc8dfb3b85782a00229f982af719ffe28e77f238db74600eee90479ba",
    }
    for name, expected in manifest.items():
        assert hashlib.sha256((FIXTURES / (name + ".txt")).read_bytes()).hexdigest() == expected


CASES = load_cases(ROOT / "scripts/eval_data/semantic_stall_seed.jsonl")


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.case_id)
def test_all_204_contexts_preserve_decisions_prompt_bytes_schema_budget_and_call_order(case):
    raw = _reply(case.instruction, case.expected_intent)
    _compare([raw, raw], task_type=case.task_type, instruction=case.instruction,
             context=case.context, allowed_intents=case.allowed_intents)


BASE = dict(task_type="vintage", instruction="请计算风险收益", context={"risk_setup_phase": "ask_goal"},
            allowed_intents=("risk_profitability", "risk_vtg_terminal", "none"))
VALID = _reply(BASE["instruction"], "risk_profitability")


def _response_sequences():
    rows = {
        "empty": [""], "nontext": [None], "array": ["[]"], "nonjson": ["bad response"],
        "duplicate": ['{"intent":"none","intent":"risk_profitability"}'],
        "nonfinite": [VALID.replace('"high"', 'NaN')],
        "wrapped": ["```json\n" + VALID + "\n```", VALID],
        "two_objects": [VALID + VALID], "request_failure": [RuntimeError("synthetic request failure")],
        "review_failure": [VALID, RuntimeError("synthetic review failure")],
        "disagreement": [VALID, _reply(BASE["instruction"], "risk_vtg_terminal")],
    }
    for field in json.loads(VALID):
        obj = json.loads(VALID)
        obj.pop(field)
        rows["missing_" + field] = [json.dumps(obj), VALID, VALID]
    for field, value in [("evidence_quote", "not in source"), ("confidence", "HIGH"),
                         ("confidence", "medium"), ("intent", "unknown"),
                         ("is_question", "false"), ("is_conditional", True),
                         ("requests_change", True), ("withholds_action", True), ("extra", "private")]:
        obj = json.loads(VALID)
        obj[field] = value
        rows["field_" + field + "_" + str(value)] = [json.dumps(obj), VALID, VALID]
    obj = json.loads(VALID)
    obj.pop("reason")
    rows["repair_action_drift"] = [json.dumps(obj), _reply(BASE["instruction"], "risk_vtg_terminal")]
    rows["repair_unsafe_drift"] = [json.dumps(obj), _reply(BASE["instruction"], "risk_profitability", withholds_action=True)]
    rows["repair_failure"] = [json.dumps(obj), RuntimeError("synthetic repair failure")]
    return rows


SEQUENCES = _response_sequences()


@pytest.mark.parametrize("name", list(SEQUENCES))
def test_strict_parse_repair_and_independent_acceptance_match_preimage(name):
    _compare(SEQUENCES[name], **BASE)


@pytest.mark.parametrize("pass_index", [0, 1])
def test_turn_budget_base_exception_is_never_converted_to_a_hold(pass_index):
    from marvis.agent.llm_turn_budget import TurnBudget, TurnBudgetExceeded
    failure = TurnBudgetExceeded(TurnBudget(max_calls=1, max_seconds=10), "deadline")
    replies = [VALID, VALID]
    replies[pass_index] = failure
    trace = _compare(replies, **BASE)
    assert trace[0] is TurnBudgetExceeded
    assert len(trace[2]) == pass_index + 1


@pytest.mark.parametrize("context", [None, {"has_ready_dataset": "yes"}, {"risk_setup_phase": "unknown"}])
def test_invalid_context_fails_before_calling_shared_kernel(context):
    kwargs = {**BASE, "context": context}
    trace = _compare([], **kwargs)
    assert trace[2] == []


def test_neutral_kernel_imports_without_agent_or_http_layers():
    import subprocess
    code = '''
import importlib.abc, sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(("marvis.agent", "marvis.routers")):
            raise ImportError("forbidden higher layer: " + fullname)
sys.meta_path.insert(0, Block())
from marvis.intent_contracts import SemanticRoutingProtocol
from marvis.intent_routing import route_independent_passes
from marvis.intent_diagnostics import sanitize_diagnostics
assert callable(route_independent_passes)
'''
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("intent,confidence,status", [
    ("approve", "high", "accepted"), ("approve", "medium", "unsafe"), ("none", "high", "unsafe"),
])
def test_neutral_protocol_enforces_high_confidence_and_abstention_before_scope_policy(intent, confidence, status):
    from marvis.intent_contracts import SemanticRoutingProtocol, _schema
    from marvis.intent_routing import route_independent_passes
    from marvis.llm_prompts import PromptSpec

    prompt = PromptSpec("SYNTHETIC_SCOPE", 1, "synthetic protocol")
    protocol = SemanticRoutingProtocol("synthetic", prompt, prompt, prompt, lambda *args, **kwargs: "{}",
                                       31, "synthetic_route", "synthetic_review")
    raw = _reply("synthetic instruction", intent, confidence=confidence)
    client = SequenceClient([raw, raw])
    result = route_independent_passes(client, protocol=protocol, user_prompt="{}",
                                     schema=_schema(("approve", "none")), instruction="synthetic instruction",
                                     allowed=("approve", "none"), is_safe=lambda value: True)
    assert result.status == status
    assert result.scope == "synthetic"
    assert [call["caller"] for call in client.calls] == ["synthetic_route", "synthetic_review"]
    assert [call["max_tokens"] for call in client.calls] == [31, 31]
    assert client.calls[0]["user_prompt"] == client.calls[1]["user_prompt"]


@pytest.mark.parametrize("task_type,intent,instruction", [
    ("feature_analysis", "feature_diagnostic", "发起单变量分箱"),
    ("strategy", "post_loan", "发起贷后预警"),
    ("strategy", "post_loan", "发起额度调整测算"),
    ("strategy", "post_loan", "训练催收评分卡"),
])
@pytest.mark.parametrize("review", ["agree", "disagree", "withhold"])
def test_new_decision_and_diagnostic_intents_match_current_preimage(task_type, intent, instruction, review):
    raw = _reply(instruction, intent)
    reviewed = _reply(instruction, "none" if review == "disagree" else intent, withholds_action=review == "withhold")
    trace = _compare([raw, reviewed], task_type=task_type, instruction=instruction, context={},
                     allowed_intents=(intent, "none"))
    assert trace[0]["accepted"] is (review == "agree")


def test_catalogue_and_wire_schema_match_current_frozen_owner():
    from marvis import intent_contracts

    frozen = _frozen_module("semantic_intent")
    assert intent_contracts.ALL_SEMANTIC_INTENTS == frozen.ALL_SEMANTIC_INTENTS
    # The project-context description extends the existing strategy workflow.
    # All other candidate descriptions retain their preimage bytes.
    strategy = intent_contracts.INTENT_STRATEGY_WORKFLOW
    current = dict(intent_contracts._INTENT_DEFINITIONS)
    previous = dict(frozen._INTENT_DEFINITIONS)
    updated = current.pop(strategy)
    assert updated.startswith(previous.pop(strategy))
    assert hashlib.sha256(updated.encode()).hexdigest() == '6a3e0f3650a85c79456335d9ee7f97ca8c22d7cc62c2a36066b8e7dec977c1ec'
    assert current == previous
    allowed = sorted(frozen.ALL_SEMANTIC_INTENTS)
    assert intent_contracts._schema(allowed) == frozen._schema(allowed)
