"""Behavior-preserving primitives for strategy input and file checks.

Different text, numeric, and missing-value contracts remain separate. Callers
supply family-specific validators and regexes where the old helper used them.
No workflow, repository, artifact addressing, or metric calculation lives here.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import hmac
import json
from numbers import Integral, Real
import os
from pathlib import Path
import re
import stat
from typing import Any
import unicodedata

import numpy as np
import pandas as pd

from .errors import StrategyError


def non_negative_int(value: object, name: str) -> int:
    return _non_negative_int(value, name)


def _non_negative_int(
    value: object, name: str, *, error: Callable[[str], Exception] | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be a non-negative integer")
    return value


def stripped_string(value: object, name: str) -> str:
    return _stripped_string(value, name)


def _stripped_string(
    value: object, name: str, *, error: Callable[[str], Exception] | None = None,
) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be a non-empty string")
    return value.strip()


def exact_fields_with_details(
    value: Mapping[str, Any],
    expected: frozenset[str],
    name: str,
) -> None:
    if set(value) != expected:
        unexpected = sorted(set(value) - expected)
        missing = sorted(expected - set(value))
        details: list[str] = []
        if unexpected:
            details.append("unsupported fields: " + ", ".join(unexpected))
        if missing:
            details.append("missing fields: " + ", ".join(missing))
        raise StrategyError(f"{name} has invalid fields ({'; '.join(details)})")


def optional_str(value) -> str | None:
    if value in (None, ""):
        return None
    return str(value)


def canonical_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise StrategyError(f"{name} must be a non-empty string")
    if "\x00" in value:
        raise StrategyError(f"{name} must not contain NUL")
    normalized = unicodedata.normalize("NFC", value)
    if value != normalized or value != value.strip():
        raise StrategyError(f"{name} must be canonical text")
    return value


def canonical_nonempty_text(
    value: object,
    name: str,
    *,
    error: Callable[[str], Exception] | None = None,
) -> str:
    """Require unpadded nonempty text without NUL, preserving its Unicode form."""
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or "\x00" in value
    ):
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be non-empty canonical text")
    return value


def file_identity(value: os.stat_result) -> tuple[int, int, int]:
    return (
        int(value.st_dev),
        int(value.st_ino),
        int(stat.S_IFMT(value.st_mode)),
    )


def object_with_string_keys(value: object, name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        raise StrategyError(f"{name} must be an object")
    return dict(value)


def timestamped_file_identity(value) -> tuple[int, int, int, int, int]:
    return (
        int(value.st_dev),
        int(value.st_ino),
        int(value.st_size),
        int(value.st_mtime_ns),
        int(value.st_ctime_ns),
    )


def assert_columns(df: pd.DataFrame, columns: list[str]) -> None:
    missing = [column for column in columns if column not in df.columns]
    if missing:
        raise StrategyError(f"missing columns: {', '.join(missing)}")


def positive_int(value: object, name: str) -> int:
    return _positive_int(value, name)


def _positive_int(
    value: object, name: str, *, error: Callable[[str], Exception] | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be a positive integer")
    return value


def stripped_text(value: object, name: str) -> str:
    return _stripped_text(value, name)


def _stripped_text(
    value: object, name: str, *, error: Callable[[str], Exception] | None = None,
) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be non-empty text")
    return value.strip()


def exact_fields(
    value: Mapping[str, Any],
    expected: frozenset[str],
    name: str,
) -> None:
    if set(value) != expected:
        raise StrategyError(f"{name} fields are invalid")


def invalid_fields_message(
    missing: Sequence[str], unsupported: Sequence[str], name: str,
) -> str:
    """Format precomputed field differences without inspecting the input object."""
    details = []
    if missing:
        details.append("missing: " + ", ".join(missing))
    if unsupported:
        details.append("unsupported: " + ", ".join(unsupported))
    return f"{name} fields are invalid ({'; '.join(details)})"


def missing_unsupported_fields_message(
    missing: Sequence[str], unsupported: Sequence[str], name: str,
) -> str:
    """Format caller-ordered field names, preserving missing-first diagnostics."""
    details = []
    if missing:
        details.append("missing " + ", ".join(missing))
    if unsupported:
        details.append("unsupported fields " + ", ".join(unsupported))
    return f"{name} has " + "; ".join(details)


def missing_scalar(value: object) -> bool:
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return False
    try:
        return bool(missing)
    except (TypeError, ValueError):
        return False


def format_general_number(value) -> str:
    if value is None:
        return ""
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return str(value)


def missing_boolean_scalar(value: object) -> bool:
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return False
    return isinstance(missing, (bool, np.bool_)) and bool(missing)


def non_empty_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise StrategyError(f"{name} must be non-empty text")
    return value


def split_search_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise StrategyError(f"interactive-tree split search {name} is invalid")
    return value.strip()


def assert_columns_value_error(df: pd.DataFrame, columns: list[str]) -> None:
    missing = [column for column in columns if column not in df.columns]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")


def non_negative_integral(value: object, name: str) -> int:
    return _non_negative_integral(value, name)


def _non_negative_integral(
    value: object, name: str, *, error: Callable[[str], Exception] | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral) or int(value) < 0:
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be a non-negative integer")
    return int(value)


def positive_integral(value: object, name: str) -> int:
    return _positive_integral(value, name)


def _positive_integral(
    value: object, name: str, *, error: Callable[[str], Exception] | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral) or int(value) < 1:
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be a positive integer")
    return int(value)


def stripped_text_allow_nul(value: object, name: str) -> str:
    return _stripped_text_allow_nul(value, name)


def _stripped_text_allow_nul(
    value: object, name: str, *, error: Callable[[str], Exception] | None = None,
) -> str:
    if not isinstance(value, str) or not value.strip():
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be non-empty text")
    return value.strip()


def numeric_literal(value: object) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool)


def binary_path_sort_key(value: Sequence[str]) -> tuple[int, ...]:
    return tuple(0 if item == "left" else 1 for item in value)


def reject_json_constant(value: str) -> Any:
    raise StrategyError(f"JSON contains non-finite constant: {value}")


def raw_file_identity(value) -> tuple[int, int, int, int]:
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size)


def lowercase_sha256(
    value: object,
    name: str,
    *,
    pattern: re.Pattern[str],
    error: Callable[[str], Exception] | None = None,
) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        error_factory = StrategyError if error is None else error
        raise error_factory(f"{name} must be a lowercase SHA-256 hash")
    return value


def optional_value(value: object, name: str, *, validator: Callable) -> Any:
    if value is None:
        return None
    return validator(value, name)


def positive_from_non_negative(value: object, name: str, *, validator: Callable) -> int:
    normalized = validator(value, name)
    if normalized < 1:
        raise StrategyError(f"{name} must be at least 1")
    return normalized


def safe_artifact_component(value: object, name: str, *, validator: Callable) -> str:
    normalized = validator(value, name)
    if Path(normalized).name != normalized or normalized in {".", ".."}:
        raise StrategyError(f"{name} is unsafe for artifact storage")
    return normalized


def safe_path_component(value: object, name: str, *, validator: Callable) -> str:
    normalized = validator(value, name)
    if normalized in {".", ".."} or Path(normalized).name != normalized:
        raise StrategyError(f"{name} must be a safe path component")
    return normalized


def hash_from_text(
    value: object,
    name: str,
    *,
    validator: Callable,
    pattern: re.Pattern[str],
    suffix: str = " hash",
) -> str:
    normalized = validator(value, name)
    if not pattern.fullmatch(normalized):
        raise StrategyError(f"{name} must be a lowercase SHA-256{suffix}")
    return normalized


def matches_hash(value: object, expected: str, *, pattern: re.Pattern[str]) -> bool:
    return (
        isinstance(value, str)
        and pattern.fullmatch(value) is not None
        and hmac.compare_digest(value, expected)
    )


def canonical_object_from_value(
    value: object, name: str, *, validator: Callable
) -> dict[str, Any]:
    normalized = validator(value, name)
    if not isinstance(normalized, dict):
        raise StrategyError(f"{name} must be an object")
    if normalized != value:
        raise StrategyError(f"{name} contains non-canonical JSON values")
    return normalized


def finite_canonical_object(
    value: object, name: str, *, encoder: Callable
) -> dict[str, Any]:
    try:
        raw = encoder(value)
        normalized = json.loads(raw)
    except (TypeError, ValueError, RecursionError, MemoryError) as exc:
        raise StrategyError(f"{name} must be finite canonical JSON") from exc
    if not isinstance(normalized, dict):
        raise StrategyError(f"{name} must be an object")
    return normalized


def finite_json_object(
    value: object, name: str, *, encoder: Callable
) -> dict[str, Any]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        raise StrategyError(f"{name} must be a JSON object")
    try:
        return json.loads(encoder(value))
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise StrategyError(f"{name} must contain finite JSON") from exc


def require_file_content_hash(
    path: Path, expected: str, message: str, *, hash_file: Callable
) -> None:
    try:
        actual = hash_file(path)
    except OSError as exc:
        raise StrategyError(message) from exc
    if not hmac.compare_digest(actual, expected):
        raise StrategyError(message)
