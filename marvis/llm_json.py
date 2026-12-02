"""Utilities for normalizing LLM JSON replies."""

from __future__ import annotations

import json
import math
import re
from typing import Any


_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_OPEN_THINK_RE = re.compile(r"<think>.*\Z", re.IGNORECASE | re.DOTALL)
_POSITIVE_DECISION_REJECTION_PATTERNS = (
    re.compile(
        r"(?:拒绝|不同意|不认可|不接受|不通过|不行|否决|驳回|拒批|反对|"
        r"(?:尚未|还未|未|未经)(?:授权|批准|同意|确认|审核|审查))",
    ),
    re.compile(
        r"(?:不能|无法|不可|不应(?:该)?|不要|禁止|拒绝|不同意)"
        r".{0,8}(?:确认|继续|执行|通过|采纳|批准)",
    ),
    re.compile(
        r"(?:确认|继续|执行|通过|采纳|批准)"
        r".{0,6}(?:不了|不行|不可|禁止|拒绝)",
    ),
    re.compile(
        r"\b(?:cannot|can't|must\s+not|should\s+not|do\s+not|reject|disagree)"
        r".{0,24}\b(?:confirm|continue|proceed|execute|pass|adopt|approve)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:no|nope|nah)\s*[.!?。！？]?\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:decline|reject(?:ed|ing)?|not\s+acceptable|"
        r"unauthori[sz]ed|not\s+authori[sz]ed|not\s+approved|approval\s+pending)\b",
        re.IGNORECASE,
    ),
)


def strip_thinking(text: str) -> str:
    """Remove paired <think>...</think> blocks (and a trailing unclosed one).

    An unclosed <think> at the very end of a *complete* reply means the model
    never emitted an answer after it, so dropping from the open tag to the end
    is safe for the final-content case this is used in.
    """
    if not text:
        return text
    stripped = _THINK_BLOCK_RE.sub("", text)
    if "<think>" in stripped.lower():
        stripped = _OPEN_THINK_RE.sub("", stripped)
    return stripped


class DuplicateDecisionField(ValueError):
    """The same field appeared twice in a decision object."""


def _unique_decision_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateDecisionField("duplicate decision field")
        result[key] = value
    return result


def _finite_decision_number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite decision number")
    return value


def decode_decision_json(text):
    """Decode one JSON value for a decision. Callers own envelope and schema policy."""
    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_decision_fields,
            parse_constant=_finite_decision_number,
            parse_float=_finite_decision_number,
        )
    except RecursionError as exc:
        raise ValueError("decision JSON exceeds nesting limit") from exc


class AmbiguousDecisionObject(ValueError):
    """A completion could select multiple operations or contains invalid decision values."""


def decode_single_decision_object(raw):
    """Accept one JSON object, including the established single-object model wrapper."""
    if isinstance(raw, dict):
        # Local structured providers can already return a decoded object.
        return raw
    if not isinstance(raw, str):
        raise ValueError("decision is not text")
    text = strip_thinking(raw).strip()
    try:
        try:
            data = decode_decision_json(text)
        except json.JSONDecodeError:
            objects = _top_level_objects(text)
            if objects and len(objects) > 1:
                raise AmbiguousDecisionObject("multiple decision objects") from None
            if not objects or text.startswith(("{", "[")) or objects[0] == text:
                raise
            data = decode_decision_json(objects[0])
    except json.JSONDecodeError:
        raise
    except ValueError as exc:
        raise AmbiguousDecisionObject("invalid or ambiguous decision") from exc
    if not isinstance(data, dict):
        raise ValueError("decision is not an object")
    return data


def load_json_object(raw: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Load a JSON object from a strict or lightly wrapped LLM reply."""
    if isinstance(raw, dict):
        return raw, None
    if not isinstance(raw, str):
        return None, "reply is not text"
    text = strip_thinking(raw).strip()
    candidates = [text]
    last_object = _extract_last_object(text)
    if last_object and last_object not in candidates:
        candidates.append(last_object)
    first_object = _extract_first_object(text)
    if first_object and first_object not in candidates:
        candidates.append(first_object)
    last_error = "no JSON object found"
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except (RecursionError, TypeError, ValueError) as exc:
            last_error = str(exc)
            continue
        if isinstance(data, dict):
            return data, None
        last_error = "JSON value is not an object"
    return None, last_error


def extract_sole_json_object(raw: str) -> str | None:
    """Return the one top-level ``{...}`` block of a wrapped reply, else ``None``.

    Local models often wrap an otherwise valid object in a code fence, a
    ``<think>`` block or a sentence of prose. Callers that must stay strict
    about *content* can use this to drop the wrapper only: the text is returned
    verbatim for the caller's own parser, and a reply holding two different
    objects is refused because choosing between them would be a guess.
    """
    text = strip_thinking(raw).strip()
    blocks = _top_level_objects(text)
    if blocks is None or len(blocks) != 1:
        return None
    return blocks[0]


def _top_level_objects(text: str) -> list[str] | None:
    """Every top-level balanced ``{...}`` block, or ``None`` if a brace never closes.

    An opener that never balances means the reply was cut off or malformed.
    Skipping past it would surface an object nested *inside* the broken one as
    if it were the reply, so the whole text is refused instead.
    """
    blocks: list[str] = []
    index = text.find("{")
    while index >= 0:
        depth = 0
        in_string = False
        escape = False
        end = -1
        for position in range(index, len(text)):
            char = text[position]
            if in_string:
                if escape:
                    escape = False
                elif char == "\\":
                    escape = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = position
                    break
        if end < 0:
            return None
        blocks.append(text[index:end + 1])
        index = text.find("{", end + 1)
    return blocks


def rejects_positive_decision(value: Any) -> bool:
    """Whether explanatory text explicitly rejects a positive action."""

    text = str(value or "").strip()
    return bool(text) and any(
        pattern.search(text)
        for pattern in _POSITIVE_DECISION_REJECTION_PATTERNS
    )


def _extract_first_object(text: str) -> str | None:
    start = text.find("{")
    while start >= 0:
        depth = 0
        in_string = False
        escape = False
        for idx in range(start, len(text)):
            char = text[idx]
            if in_string:
                if escape:
                    escape = False
                elif char == "\\":
                    escape = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return text[start:idx + 1]
        start = text.find("{", start + 1)
    return None


def _extract_last_object(text: str) -> str | None:
    """Return the last top-level balanced ``{...}`` block, or ``None``."""
    last: str | None = None
    start = text.find("{")
    while start >= 0:
        depth = 0
        in_string = False
        escape = False
        end = -1
        for idx in range(start, len(text)):
            char = text[idx]
            if in_string:
                if escape:
                    escape = False
                elif char == "\\":
                    escape = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = idx
                    break
        if end >= 0:
            last = text[start:end + 1]
            start = text.find("{", end + 1)
        else:
            start = text.find("{", start + 1)
    return last


__all__ = [
    "extract_sole_json_object",
    "load_json_object",
    "rejects_positive_decision",
    "strip_thinking",
]
