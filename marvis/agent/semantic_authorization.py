"""Independent, fail-closed semantic authorization review for confirmation gates."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from marvis.agent.semantic_diagnostics import (
    decision_fields,
    diagnostic,
    json_error_shape,
    response_shape,
)
from marvis.llm_client import LLMClientError
from marvis.llm_json import DuplicateDecisionField, decode_decision_json
from marvis.llm_prompts import (
    GATE_SEMANTIC_AUTHORIZATION_REVIEW_SYS as _REVIEW_PROMPT,
)

_VERDICTS = ("authorize", "reject", "ambiguous")
_CONFIDENCE_LEVELS = ("high", "medium", "low")
_RESPONSE_FIELDS = (
    "verdict",
    "evidence_quote",
    "reason",
    "confidence",
    "is_question",
    "is_conditional",
    "requests_change",
    "withholds_authorization",
)
# DeepSeek V4 may charge hidden reasoning against max_tokens even when visible
# thinking is disabled.  Keep enough bounded headroom for the final strict JSON;
# an empty/length-finished response still fails closed below.
_MAX_COMPLETION_TOKENS = 1024

# Source evidence may veto a model-approved confirmation. It never grants one.
_ZH_GATE_ACTION = r"(?:开始|继续|执行|运行|启动|推进|恢复|放行|往下做|进入下一步)"
_EN_GATE_ACTION = r"\b(?:start|proceed|continue|execute|run|resume|go ahead|move forward)\b"
_ZH_CONDITION = r"(?:如果|假如|要是|若(?!干)|一旦|除非|(?<!\w)等到)"
_EN_CONDITION = r"\b(?:if|unless|once|when|provided(?: that)?|only after|upon|contingent on)\b"
_PREFIX_CONDITION = re.compile(rf"^(?:{_ZH_CONDITION}|(?:only\s+)?{_EN_CONDITION}\s+)", re.I)
_CLAUSE = r'[^，,。.!！？?；;\n“”‘’「」『』"`]*'
_GATE_PRECONDITION = re.compile(
    # Match the conditional consequence even if the reviewer instead cites
    # an earlier "yes" elsewhere in the same message.
    rf"(?:{_ZH_CONDITION}{_CLAUSE}(?:就|再|才|便|方可|即可|[，,\n])"
    rf"|(?:只有|只要|(?<!\w)[等待]){_CLAUSE}[，,]?\s*(?:就|再|才|方可|便))\s*"
    rf"(?:请|再|才|就|可以|立即|马上|直接|按原计划|按当前计划)*{_ZH_GATE_ACTION}"
    rf"|(?:通过|批准|获批|齐全|达标|核实|就绪|完成)(?:之后|以后|的话|后|时|就|才|再|方可|便)+(?:请|立即)?{_ZH_GATE_ACTION}"
    rf"|{_ZH_GATE_ACTION}{_CLAUSE}[，,]?\s*(?:但|不过)?(?:前提是|条件是|只有在|取决于|须先|需先)"
    rf"|{_EN_CONDITION}\s+{_CLAUSE}(?:,\s*|\n\s*|\s+then\s+)(?:then\s+|please\s+)?{_EN_GATE_ACTION}"
    rf"|{_EN_GATE_ACTION}{_CLAUSE}?[,，]?\s+"
    rf"{_EN_CONDITION}\s+(?!and\b|then\b|more\b|again\b|per\b)\w",
    re.IGNORECASE,
)


def _has_confirmation_precondition(instruction: str, evidence_quote: str) -> bool:
    if _GATE_PRECONDITION.search(instruction):
        return True
    # The confirmed operation can be a domain action, e.g. exporting a report.
    # Its supporting words cannot be lifted out of a condition-led sentence.
    quote = evidence_quote.strip(" \t\r\n。.!！？?；;")
    return any(
        quote in sentence and _PREFIX_CONDITION.match(sentence.strip())
        for sentence in re.split(r"[。.!！？?；;\n]", instruction)
    )


_REVIEW_SCHEMA = {
    "name": "gate_semantic_authorization_review",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "verdict": {
                "type": "string",
                "enum": list(_VERDICTS),
            },
            "evidence_quote": {"type": "string"},
            "reason": {"type": "string"},
            "confidence": {
                "type": "string",
                "enum": list(_CONFIDENCE_LEVELS),
            },
            "is_question": {"type": "boolean"},
            "is_conditional": {"type": "boolean"},
            "requests_change": {"type": "boolean"},
            "withholds_authorization": {"type": "boolean"},
        },
        "required": list(_RESPONSE_FIELDS),
        "additionalProperties": False,
    },
}


@dataclass(frozen=True)
class SemanticAuthorizationReview:
    """The model's strict review plus the platform-owned authorization verdict."""

    authorized: bool
    verdict: str
    evidence_quote: str
    reason: str
    confidence: str
    is_question: bool
    is_conditional: bool
    requests_change: bool
    withholds_authorization: bool
    diagnostics: dict | None = field(default=None, compare=False)


def review_semantic_authorization(
    client,
    *,
    gate_context,
    instruction,
    proposed_params,
) -> SemanticAuthorizationReview:
    """Run exactly one independent review and fail closed on every invalid result."""

    request_started = False
    try:
        if not isinstance(instruction, str):
            return _failed_review(
                diagnostic("authorization", failure_code="input_invalid")
            )
        from marvis.llm_outbound import gate_instruction_prompt
        user_prompt = gate_instruction_prompt(gate_context, instruction, proposed_params=proposed_params)
        request_started = True
        raw = client.complete(
            system_prompt=_REVIEW_PROMPT.text,
            user_prompt=user_prompt,
            temperature=0.0,
            response_format={"type": "json_object"},
            json_schema=_REVIEW_SCHEMA,
            max_tokens=_MAX_COMPLETION_TOKENS,
            stream=False,
            caller="semantic_authorization_reviewer",
            prompt_name=_REVIEW_PROMPT.name,
            prompt_version=_REVIEW_PROMPT.version,
        )
    except LLMClientError:
        return _failed_review(
            diagnostic("authorization", failure_code="request_failed")
        )
    except Exception:
        return _failed_review(
            diagnostic(
                "authorization",
                failure_code="request_failed" if request_started else "context_invalid",
            )
        )

    try:
        return _parse_review(raw, instruction=instruction)
    except Exception:
        return _failed_review(
            diagnostic("authorization", failure_code="unexpected_parser_failure")
        )


def _parse_review(raw, *, instruction: str) -> SemanticAuthorizationReview:
    def failed(code, *, error=None, data=None):
        return _failed_review(
            diagnostic(
                "authorization",
                failure_code=code,
                passes=[
                    {
                        "stage": "authorization",
                        "failure_code": code,
                        "repair_status": "not_attempted",
                        "attempts": [
                            {
                                **response_shape(raw),
                                **json_error_shape(error),
                                "failure_code": code,
                                "parse_valid": False,
                                "decision": decision_fields(data, instruction),
                            }
                        ],
                    }
                ],
            )
        )

    if not isinstance(raw, str):
        return failed("non_text")

    try:
        data = decode_decision_json(raw.strip())
    except DuplicateDecisionField:
        return failed("duplicate_key")
    except (TypeError, ValueError) as exc:
        return failed("non_json", error=exc)
    if not isinstance(data, dict) or set(data) != set(_RESPONSE_FIELDS):
        code = (
            "non_object"
            if not isinstance(data, dict)
            else "missing_fields"
            if set(_RESPONSE_FIELDS) - set(data)
            else "extra_fields"
        )
        return failed(code, data=data)

    verdict = data["verdict"]
    evidence_quote = data["evidence_quote"]
    reason = data["reason"]
    confidence = data["confidence"]
    flags = (
        data["is_question"],
        data["is_conditional"],
        data["requests_change"],
        data["withholds_authorization"],
    )
    if (
        not isinstance(verdict, str)
        or verdict not in _VERDICTS
        or not isinstance(evidence_quote, str)
        or not isinstance(reason, str)
        or not isinstance(confidence, str)
        or confidence not in _CONFIDENCE_LEVELS
        or any(type(flag) is not bool for flag in flags)
    ):
        return failed("invalid_field_type", data=data)

    authorized = (
        verdict == "authorize"
        and confidence == "high"
        and bool(evidence_quote.strip())
        and evidence_quote in instruction
        and not any(flags)
    )
    failure_code = None if authorized else "unauthorized"
    if authorized and _has_confirmation_precondition(instruction, evidence_quote):
        authorized = False
        reason = "原话为执行设置了前置条件，请在条件满足后重新确认。"
        failure_code = "conditional_instruction"
    return SemanticAuthorizationReview(
        authorized=authorized,
        verdict=verdict,
        evidence_quote=evidence_quote,
        reason=reason,
        confidence=confidence,
        is_question=flags[0],
        is_conditional=flags[1] or failure_code == "conditional_instruction",
        requests_change=flags[2],
        withholds_authorization=flags[3],
        diagnostics=diagnostic(
            "authorization",
            failure_code=failure_code,
            accepted=authorized,
            passes=[
                {
                    "stage": "authorization",
                    "failure_code": None,
                    "repair_status": "not_attempted",
                    "attempts": [
                        {
                            **response_shape(raw),
                            "failure_code": None,
                            "parse_valid": True,
                            "decision": decision_fields(data, instruction),
                        }
                    ],
                }
            ],
        ),
    )


def _failed_review(diagnostics=None) -> SemanticAuthorizationReview:
    return SemanticAuthorizationReview(
        authorized=False,
        verdict="ambiguous",
        evidence_quote="",
        reason="语义授权复核失败，已按未授权处理。",
        confidence="low",
        is_question=False,
        is_conditional=False,
        requests_change=False,
        withholds_authorization=True,
        diagnostics=diagnostics,
    )


__all__ = ["SemanticAuthorizationReview", "review_semantic_authorization"]
