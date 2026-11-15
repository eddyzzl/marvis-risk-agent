"""Freeze legacy JOIN warning decisions while moving the marker out of prose."""

from copy import deepcopy
from itertools import product
import re

import pytest

from marvis.agent.auto_drive import _extract_red_flags, _halt_confirm_on_severe_red_flags, _severe_red_flags
from marvis.agent.gate_adapters import render_gate_dependencies
from marvis.agent.plan_message_composer import PlanMessageComposer
from marvis.agent.renderers import render_tool_output
from marvis.orchestrator.contracts import Plan, PlanStep, StepStatus
from marvis.plugins.manifest import ToolRef
from marvis.ui_locale import localize_payload
from tests.test_agent_platform_copy import _assert_platform_body


def _output(conflict=False, fingerprint=False, dtype=False):
    return {"joins": [{
        "feature_name": "特征表", "feature_id": "user_feature_1",
        "key_pairs": [{"anchor_col": "id", "feature_col": "id",
                       "transform_side": "feature" if fingerprint else "both"}],
        "diagnostics": {
            # Keep these true/false even when conflict is set: the old broad
            # body warning alone must still halt, independent of table signals.
            "feature_key_unique": True, "fan_out_detected": False,
            "conflict_report": {"n_conflict_keys": 1 if conflict else 0},
            "key_dtype_divergences": [{"level": "red"}] if dtype else [],
        },
    }]}


def _plan():
    source = PlanStep(id="proposal", plan_id="p", index=0, title="拼接诊断",
                      tool_ref=ToolRef("data_ops", "propose_join"), inputs={}, depends_on=[],
                      post_checks=[], output_ref="output", status=StepStatus.DONE)
    gate = PlanStep(id="confirm", plan_id="p", index=1, title="确认拼接",
                    tool_ref=ToolRef("data_ops", "confirm_join"), inputs={}, depends_on=[source.id],
                    post_checks=[], needs_confirmation=True)
    return Plan(id="p", task_id="t", goal="join", source="template", template_id="join",
                steps=[source, gate], autonomy_level=1), gate


def _legacy_body(body):
    # Frozen former producer prefixes: each created the same broad legacy halt
    # because the shared diagnostic introduction contains “是否膨胀”.
    for phrase in ("检测到**同键值冲突**", "检测到**键指纹不一致**", "检测到**键类型不一致**"):
        body = body.replace(phrase, "⚠️ " + phrase)
    return body


@pytest.mark.parametrize("conflict,fingerprint,dtype", list(product([False, True], repeat=3)))
def test_eight_warning_combinations_keep_flags_rows_and_confirm_halt_identical(conflict, fingerprint, dtype):
    output = _output(conflict, fingerprint, dtype)
    original = deepcopy(output)
    plan, gate_step = _plan()
    composer = PlanMessageComposer(load_output=lambda output_ref: output)
    message = composer.gate_message(plan, gate_step, run_seq=1)
    _assert_platform_body(message.content)
    assert output == original
    contract = message.metadata["join_warning_contract"]
    codes = [code for code, present in (
        ("same_key_conflict", conflict), ("key_fingerprint_mismatch", fingerprint),
        ("key_type_mismatch", dtype),
    ) if present]
    assert contract == {"schema_version": "join-warning.v1", "source_tool": "propose_join", "codes": codes}
    tables = message.metadata["tables"]
    assert tables[0]["rows"] == [[
        "特征表", "id=id", "✗ raw≠md5" if fingerprint else "✓",
        "✗ text≠float" if dtype else "✓", "n/a", "是", "否", "-",
    ]]
    modern = {"content": message.content, "metadata": message.metadata}
    legacy = {"content": _legacy_body(message.content), "metadata": {"tables": tables}}
    assert _extract_red_flags(modern) == _extract_red_flags(legacy)
    assert _severe_red_flags(modern) == _severe_red_flags(legacy)
    expected = "halt" if any((conflict, fingerprint, dtype)) else "confirm"
    assert _halt_confirm_on_severe_red_flags({"action": "confirm"}, modern)["action"] == expected
    assert _halt_confirm_on_severe_red_flags({"action": "confirm"}, legacy)["action"] == expected

    english = localize_payload({"role": "assistant", "content": message.content, "metadata": message.metadata}, locale="en")
    assert english["metadata"]["join_warning_contract"] == contract
    assert english["metadata"]["tables"][0]["join_warning_contract"] == contract
    assert english["metadata"]["tables"][0]["rows"] == tables[0]["rows"]
    assert not re.search(r"[\u4e00-\u9fff]", english["content"])


@pytest.mark.parametrize("contract", [
    None, "join-warning.v1", [],
    {"schema_version": "join-warning.v2", "source_tool": "propose_join", "codes": ["same_key_conflict"]},
    {"schema_version": "join-warning.v1", "source_tool": "other_tool", "codes": ["same_key_conflict"]},
    {"schema_version": "join-warning.v1", "source_tool": "propose_join", "codes": "same_key_conflict"},
    {"schema_version": "join-warning.v1", "source_tool": "propose_join", "codes": [False]},
    {"schema_version": "join-warning.v1", "source_tool": "propose_join", "codes": ["unknown_code"]},
    {"schema_version": "join-warning.v1", "source_tool": "propose_join", "codes": ["same_key_conflict", "unknown_code"]},
])
def test_unknown_contracts_never_replace_or_suppress_legacy_risk_detection(contract):
    for body in ("历史提示：⚠ 有膨胀风险", "行数发生变化"):
        plain = {"content": body, "metadata": {}}
        with_contract = {"content": body, "metadata": {"join_warning_contract": contract}}
        assert _extract_red_flags(with_contract) == _extract_red_flags(plain)
        assert _severe_red_flags(with_contract) == _severe_red_flags(plain)
        assert _halt_confirm_on_severe_red_flags({"action": "confirm"}, with_contract)["action"] == "halt"
    assert _severe_red_flags({"content": "无风险", "metadata": {"join_warning_contract": contract}}) == []


def test_mixed_dependencies_keep_an_unrelated_legacy_warning_even_with_empty_new_contract():
    plan, gate = _plan()
    other = PlanStep(id="other", plan_id="p", index=2, title="另一个结果",
                     tool_ref=ToolRef("data_ops", "other_tool"), inputs={}, depends_on=[],
                     post_checks=[], status=StepStatus.DONE, output_ref="other-output")
    plan.steps.append(other)
    gate.depends_on.append(other.id)

    def render(step, output, state):
        if step.tool_ref.tool == "propose_join":
            return render_tool_output("propose_join", output)
        return "历史提示：⚠ 存在膨胀风险。", []

    result = render_gate_dependencies(plan, gate, lambda step_id: _output(), render_output=render)
    assert result.join_warning_contract["codes"] == []
    mixed = {"content": "\n\n".join(result.parts), "metadata": {
        "tables": result.tables, "join_warning_contract": result.join_warning_contract,
    }}
    assert _halt_confirm_on_severe_red_flags({"action": "confirm"}, mixed)["action"] == "halt"


def test_adapter_never_accepts_warning_contract_from_raw_output_or_other_tool():
    output = _output()
    output["join_warning_contract"] = {"schema_version": "join-warning.v1",
        "source_tool": "propose_join", "codes": ["same_key_conflict"]}
    plan, gate = _plan()
    actual = render_gate_dependencies(plan, gate, lambda step_id: output)
    assert actual.join_warning_contract["codes"] == []

    def render_failure(*args):
        raise ValueError("presentation failed")

    failed = render_gate_dependencies(plan, gate, lambda step_id: output, render_output=render_failure)
    assert failed.join_warning_contract is None
    plan.steps[0].tool_ref = ToolRef("data_ops", "other_tool")
    unrelated = render_gate_dependencies(plan, gate, lambda step_id: output,
        render_output=lambda *args: render_tool_output("propose_join", _output(conflict=True)))
    assert unrelated.join_warning_contract is None
