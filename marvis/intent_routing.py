"""Strict independent semantic passes, with bounded repair and no execution.

Scopes supply approved prompts, allowed action values and safety predicates.
The reviewer receives the original request, never the first pass's conclusion.
Budget stops inherit from BaseException and deliberately escape these fallbacks.
"""
from __future__ import annotations

from typing import Callable, Mapping, Sequence

from marvis.intent_contracts import (
    IndependentPassResult, SemanticRoutingProtocol, _FIELDS, _ParseOutcome,
    _PassAttempt, _PassResult,
)
from marvis.intent_diagnostics import decision_fields, json_error_shape, response_shape
from marvis.llm_json import DuplicateDecisionField, decode_decision_json, extract_sole_json_object

def _invoke_and_parse(
    client,
    *,
    system_prompt,
    protocol: SemanticRoutingProtocol,
    user_prompt: str,
    schema: dict,
    caller: str,
    instruction: str,
    allowed: Sequence[str],
) -> _PassAttempt:
    attempts = []
    repair_status = "not_attempted"

    def finish(result=None, failure_code=None):
        return _PassAttempt(
            result=result,
            failure_code=failure_code,
            diagnostics={
                "stage": caller,
                "failure_code": failure_code,
                "repair_status": repair_status,
                "attempts": attempts,
            },
        )

    try:
        raw = client.complete(
            system_prompt=system_prompt.text,
            user_prompt=user_prompt,
            temperature=0.0,
            response_format={"type": "json_object"},
            json_schema=schema,
            max_tokens=protocol.max_completion_tokens,
            stream=False,
            caller=caller,
            prompt_name=system_prompt.name,
            prompt_version=system_prompt.version,
        )
    except protocol.propagated_errors:
        raise
    except Exception:
        return finish(result=None, failure_code="request_failed")

    outcome = _parse(raw, instruction=instruction, allowed=allowed)
    attempts.append({"stage": caller, **(outcome.diagnostics or {})})
    if outcome.result is not None:
        return finish(result=outcome.result, failure_code=None)
    if protocol.repair_builder is None or outcome.parsed_object is None or not _repairable_object(
        outcome.parsed_object,
        allowed=allowed,
    ):
        return finish(result=None, failure_code=outcome.failure_code)

    repair_status = "failed"
    try:
        repair_prompt = _repair_prompt(
            user_prompt=user_prompt,
            repair_builder=protocol.repair_builder,
            first_pass=outcome.parsed_object,
            failure_code=outcome.failure_code or "invalid_object",
            instruction=instruction,
        )
    except (TypeError, ValueError):
        return finish(result=None, failure_code="repair_context_invalid")
    try:
        repaired_raw = client.complete(
            system_prompt=protocol.repair_prompt.text,
            user_prompt=repair_prompt,
            temperature=0.0,
            response_format={"type": "json_object"},
            json_schema=schema,
            max_tokens=protocol.max_completion_tokens,
            stream=False,
            caller=f"{caller}_repair",
            prompt_name=protocol.repair_prompt.name,
            prompt_version=protocol.repair_prompt.version,
        )
    except Exception:
        return finish(result=None, failure_code="repair_request_failed")
    repaired = _parse(
        repaired_raw,
        instruction=instruction,
        allowed=allowed,
    )
    attempts.append({"stage": f"{caller}_repair", **(repaired.diagnostics or {})})
    if repaired.result is None:
        return finish(
            result=None,
            failure_code=f"repair_{repaired.failure_code or 'invalid'}",
        )
    if not _repair_preserves_bounded_semantics(
        outcome.parsed_object,
        repaired.result,
        instruction=instruction,
    ):
        return finish(result=None, failure_code="repair_semantic_drift")
    repair_status = "succeeded"
    return finish(result=repaired.result, failure_code=None)


def _parse(raw, *, instruction: str, allowed: Sequence[str]) -> _ParseOutcome:
    def failure(code, *, parsed_object=None, error=None):
        return _parse_failure(
            code,
            parsed_object=parsed_object,
            diagnostics={
                **response_shape(raw),
                **json_error_shape(error),
                "failure_code": code,
                "parse_valid": False,
                "decision": decision_fields(parsed_object, instruction),
            },
        )

    if not isinstance(raw, str):
        return failure("non_text")
    if not raw.strip():
        return failure("empty_response")

    # Only the wrapper is forgiven (code fence, <think> block, a line of prose
    # around exactly one object). Every field check below still applies, so a
    # weak local model that fences its JSON stops stalling the turn without
    # gaining any way to route on looser evidence.
    wrapper_stripped = False
    try:
        try:
            data = decode_decision_json(raw.strip())
        except DuplicateDecisionField:
            raise
        except (TypeError, ValueError) as exc:
            sole_object = extract_sole_json_object(raw)
            if sole_object is None or sole_object == raw.strip():
                return failure("non_json", error=exc)
            data = decode_decision_json(sole_object)
            wrapper_stripped = True
    except DuplicateDecisionField:
        return failure("duplicate_key")
    except (TypeError, ValueError) as exc:
        return failure("non_json", error=exc)
    if not isinstance(data, dict):
        return failure("non_object")
    missing = set(_FIELDS) - set(data)
    if missing:
        return failure("missing_fields", parsed_object=data)
    extra = set(data) - set(_FIELDS)
    if extra:
        return failure("extra_fields", parsed_object=data)
    flags = (
        data["is_question"],
        data["is_conditional"],
        data["requests_change"],
        data["withholds_action"],
    )
    if not isinstance(data["intent"], str):
        return failure("invalid_intent_type", parsed_object=data)
    if data["intent"] not in allowed:
        return failure("invalid_intent", parsed_object=data)
    if not isinstance(data["evidence_quote"], str):
        return failure("invalid_evidence_quote_type", parsed_object=data)
    if not data["evidence_quote"].strip():
        return failure("empty_evidence_quote", parsed_object=data)
    if data["evidence_quote"] not in instruction:
        return failure(
            "evidence_quote_not_in_instruction",
            parsed_object=data,
        )
    if not isinstance(data["reason"], str):
        return failure("invalid_reason_type", parsed_object=data)
    if not isinstance(data["confidence"], str):
        return failure("invalid_confidence_type", parsed_object=data)
    if data["confidence"] not in {"high", "medium", "low"}:
        return failure("invalid_confidence", parsed_object=data)
    if any(type(flag) is not bool for flag in flags):
        return failure("invalid_flag_type", parsed_object=data)
    return _ParseOutcome(
        result=_PassResult(
            intent=data["intent"],
            evidence_quote=data["evidence_quote"],
            reason=data["reason"],
            confidence=data["confidence"],
            is_question=flags[0],
            is_conditional=flags[1],
            requests_change=flags[2],
            withholds_action=flags[3],
        ),
        failure_code=None,
        parsed_object=data,
        diagnostics={
            **response_shape(raw),
            "failure_code": None,
            "parse_valid": True,
            "wrapper_stripped": wrapper_stripped,
            "decision": decision_fields(data, instruction),
        },
    )


def _parse_failure(
    failure_code: str,
    *,
    parsed_object: dict[str, object] | None = None,
    diagnostics: dict | None = None,
) -> _ParseOutcome:
    return _ParseOutcome(
        result=None,
        failure_code=failure_code,
        parsed_object=parsed_object,
        diagnostics=diagnostics,
    )


def _repairable_object(
    first_pass: Mapping[str, object],
    *,
    allowed: Sequence[str],
) -> bool:
    """Never ask a repair call to invent the operative intent."""

    intent = first_pass.get("intent")
    if not isinstance(intent, str) or intent not in allowed:
        return False
    if _normalizable_confidence(first_pass.get("confidence")) is None:
        return False
    return all(
        _normalizable_bool(first_pass.get(field)) is not None
        for field in (
            "is_question",
            "is_conditional",
            "requests_change",
            "withholds_action",
        )
    )


def _repair_prompt(
    *,
    repair_builder: Callable[..., str],
    user_prompt: str,
    first_pass: Mapping[str, object],
    failure_code: str,
    instruction: str,
) -> str:
    """Build a data-only normalization request without forwarding extra fields."""

    original_request = decode_decision_json(user_prompt)
    if not isinstance(original_request, dict):
        raise ValueError("semantic intent request must be an object")
    intent = first_pass.get("intent")
    confidence = _normalizable_confidence(first_pass.get("confidence"))
    normalized_flags = {
        field: _normalizable_bool(first_pass.get(field))
        for field in (
            "is_question",
            "is_conditional",
            "requests_change",
            "withholds_action",
        )
    }
    if not isinstance(intent, str) or confidence is None or any(
        value is None for value in normalized_flags.values()
    ):
        raise ValueError("semantic intent response is not safely normalizable")
    first_pass_fields: dict[str, object] = {
        "intent": intent,
        "confidence": confidence,
        **normalized_flags,
    }
    quote = first_pass.get("evidence_quote")
    if isinstance(quote, str) and quote.strip() and quote in instruction:
        first_pass_fields["evidence_quote"] = quote
    return repair_builder(
        user_prompt, fields=first_pass_fields, failure_code=failure_code,
        had_unexpected_fields=bool(set(first_pass) - set(_FIELDS)),
    )


def _repair_preserves_bounded_semantics(
    first_pass: Mapping[str, object],
    repaired: _PassResult,
    *,
    instruction: str,
) -> bool:
    if repaired.intent != first_pass.get("intent"):
        return False
    original_quote = first_pass.get("evidence_quote")
    if (
        isinstance(original_quote, str)
        and original_quote.strip()
        and original_quote in instruction
        and repaired.evidence_quote != original_quote
    ):
        return False
    original_confidence = _normalizable_confidence(
        first_pass.get("confidence")
    )
    if original_confidence is None or repaired.confidence != original_confidence:
        return False
    for field in (
        "is_question",
        "is_conditional",
        "requests_change",
        "withholds_action",
    ):
        original = _normalizable_bool(first_pass.get(field))
        if original is None or getattr(repaired, field) is not original:
            return False
    return True


def _normalizable_confidence(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized if normalized in {"high", "medium", "low"} else None


def _normalizable_bool(value: object) -> bool | None:
    if type(value) is bool:
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == "true":
            return True
        if normalized == "false":
            return False
    return None



def route_independent_passes(
    client,
    *,
    protocol: SemanticRoutingProtocol,
    user_prompt: str,
    schema: dict,
    instruction: str,
    allowed: Sequence[str],
    is_safe: Callable[[_PassResult], bool],
) -> IndependentPassResult:
    """Invoke and compare two independent candidates in the original order."""
    first = _invoke_and_parse(
        client, system_prompt=protocol.router_prompt, protocol=protocol,
        user_prompt=user_prompt, schema=schema, caller=protocol.router_caller,
        instruction=instruction, allowed=allowed,
    )
    if first.result is None:
        return IndependentPassResult(protocol.scope, "router_failed", first)
    second = _invoke_and_parse(
        client, system_prompt=protocol.reviewer_prompt, protocol=protocol,
        user_prompt=user_prompt, schema=schema, caller=protocol.reviewer_caller,
        instruction=instruction, allowed=allowed,
    )
    if second.result is None:
        return IndependentPassResult(protocol.scope, "reviewer_failed", first, second)
    if first.result.intent != second.result.intent:
        return IndependentPassResult(protocol.scope, "disagreement", first, second)
    if (first.result.intent == protocol.abstain_action
            or first.result.confidence != "high" or second.result.confidence != "high"):
        return IndependentPassResult(protocol.scope, "unsafe", first, second)
    if not (is_safe(first.result) and is_safe(second.result)):
        return IndependentPassResult(protocol.scope, "unsafe", first, second)
    return IndependentPassResult(protocol.scope, "accepted", first, second)


def review_compiled_intent(client, *, prompt_spec, caller, user_prompt, schema, instruction, allowed):
    """Review a compiled operation without giving its identity or arguments to the reviewer."""
    protocol = SemanticRoutingProtocol(
        scope=caller, router_prompt=prompt_spec, reviewer_prompt=prompt_spec,
        repair_prompt=None, repair_builder=None, max_completion_tokens=2048,
        router_caller=caller, reviewer_caller=caller,
    )
    attempt = _invoke_and_parse(client, system_prompt=prompt_spec, protocol=protocol,
                                user_prompt=user_prompt, schema=schema, caller=caller,
                                instruction=instruction, allowed=allowed)
    result = attempt.result
    if (result is None or result.confidence != "high" or result.is_question or result.is_conditional
            or result.requests_change or result.withholds_action):
        return "none"
    return result.intent
