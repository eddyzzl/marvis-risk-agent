"""Every decision-carrying parser rejects ambiguous or non-finite JSON before authorization."""

import pytest

from marvis.agent.instruction_router import _parse_route
from marvis.agent.semantic_authorization import _parse_review
from marvis.intent_routing import _parse
from marvis.llm_json import decode_decision_json


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e400", "-1e999"])
def test_nonfinite_nested_parameters_cannot_create_a_gate_decision(token):
    text = '{"action":"adjust","params":{"threshold":' + token + '},"constraint":"","reason":"adjust","confidence":"high","explicit_authorization":true}'
    decision, valid = _parse_route(text, strict_contract=True)
    assert not valid and decision["action"] == "clarify"
    assert not _parse_review(text, instruction="adjust").authorized
    assert _parse(text, instruction="adjust", allowed=("none",)).result is None


@pytest.mark.parametrize("text", ['{"x":{"a":1,"a":2}}', '{"x":1} {"y":2}', "[" * 1500],
                         ids=["duplicate", "multiple_objects", "truncated_deep_value"])
def test_ambiguous_and_overdeep_decisions_fail_closed_in_all_scopes(text):
    with pytest.raises(ValueError):
        decode_decision_json(text)
    assert not _parse_route(text, strict_contract=True)[1]
    assert not _parse_review(text, instruction="go").authorized
    assert _parse(text, instruction="go", allowed=("none",)).result is None
