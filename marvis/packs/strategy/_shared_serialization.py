"""Deterministic primitives shared by strategy artifact producers.

Domain preflight checks and error translation stay with their artifact contracts.
The three hash entry points deliberately preserve their different input forms.
"""

from __future__ import annotations

from collections.abc import Callable
import hashlib
import json
from typing import Any

from marvis.packs.strategy.errors import StrategyError


def canonical_json(value: object) -> str:
    """Serialize the existing compact, sorted, finite UTF-8 JSON convention."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_text_or_bytes(value: str | bytes) -> str:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(raw).hexdigest()


def _duplicate_key_error(key: str) -> Exception:
    return StrategyError(f"JSON contains duplicate key: {key}")


def object_without_duplicate_keys(
    pairs: list[tuple[str, Any]],
    *,
    error: Callable[[str], Exception] = _duplicate_key_error,
) -> dict[str, Any]:
    """Build a JSON object while preserving each caller's duplicate-key error."""

    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise error(key)
        result[key] = value
    return result
