"""Strict, in-memory dictionary mapping for deterministic model explanations."""

from __future__ import annotations

from collections.abc import Mapping
import math

import numpy as np
import pandas as pd


class ReasonDictionaryError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


_ALIASES = {
    "feature": ("feature", "feature_name", "column", "特征名", "特征名称", "字段名", "列名"),
    "importance": ("importance", "feature_importance", "gain", "权重", "特征重要性", "score"),
    "meaning": ("meaning", "description", "含义", "业务名称", "业务含义"),
    "reason_code": ("reason_code", "原因码"),
    "reason_text_adverse": ("reason_text_adverse", "不利原因文案"),
    "reason_text_missing": ("reason_text_missing", "缺失原因文案"),
}
_REASON_FIELDS = frozenset(_ALIASES) - {"feature", "importance"}


def _missing(value: object) -> bool:
    if value is None or value is pd.NA:
        return True
    return isinstance(value, (float, np.floating)) and math.isnan(float(value))


def _text(value: object) -> str:
    if _missing(value):
        return ""
    if not isinstance(value, str) or "\0" in value:
        raise ReasonDictionaryError("reason_dictionary_text_invalid")
    return value.strip()


def _column(frame: pd.DataFrame, field: str, *, required: bool = False) -> str | None:
    columns = [name for name in _ALIASES[field] if name in frame.columns]
    if len(columns) > 1:
        # Choosing one of competing aliases silently can change customer text.
        raise ReasonDictionaryError("reason_dictionary_ambiguous_column")
    if not columns:
        if required:
            raise ReasonDictionaryError(f"reason_dictionary_{field}_required")
        return None
    return columns[0]


def parse_reason_dictionary(frame: pd.DataFrame) -> dict[str, dict[str, str]]:
    """Read a supplied frame; never fill a missing importance with a default.

    Importance remains required metadata, but does not weight or rank measured
    contributions. No file, registry, task, or model state is read here.
    """
    if not isinstance(frame, pd.DataFrame) or not frame.columns.is_unique:
        raise ReasonDictionaryError("reason_dictionary_columns_invalid")
    feature_column = _column(frame, "feature", required=True)
    importance_column = _column(frame, "importance", required=True)
    columns = {field: _column(frame, field) for field in _REASON_FIELDS}
    if frame.empty:
        raise ReasonDictionaryError("reason_dictionary_empty")
    result: dict[str, dict[str, str]] = {}
    for _, row in frame.iterrows():
        feature = row[feature_column]
        if not isinstance(feature, str) or not feature.strip() or "\0" in feature:
            raise ReasonDictionaryError("reason_dictionary_feature_invalid")
        if feature in result:
            raise ReasonDictionaryError("reason_dictionary_duplicate_feature")
        importance = row[importance_column]
        if isinstance(importance, (bool, np.bool_)) or _missing(importance):
            raise ReasonDictionaryError("reason_dictionary_importance_invalid")
        try:
            finite = math.isfinite(float(importance))
        except (TypeError, ValueError, OverflowError):
            finite = False
        if not finite:
            raise ReasonDictionaryError("reason_dictionary_importance_invalid")
        result[feature] = {
            field: _text(row[column]) if column is not None else ""
            for field, column in columns.items()
        }
    return validate_reason_dictionary(result)


def validate_reason_dictionary(value: Mapping | None) -> dict[str, dict[str, str]]:
    """Validate the normalized mapping accepted by the explanation kernel."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ReasonDictionaryError("reason_dictionary_mapping_invalid")
    result = {}
    codes: dict[str, str] = {}
    for feature, entry in value.items():
        if not isinstance(feature, str) or not feature.strip() or "\0" in feature:
            raise ReasonDictionaryError("reason_dictionary_feature_invalid")
        if not isinstance(entry, Mapping) or set(entry) - _REASON_FIELDS:
            raise ReasonDictionaryError("reason_dictionary_mapping_invalid")
        normalized = {field: _text(entry.get(field)) for field in sorted(_REASON_FIELDS)}
        code = normalized["reason_code"]
        if code:
            if code in codes and codes[code] != feature:
                raise ReasonDictionaryError("reason_dictionary_duplicate_code")
            codes[code] = feature
        result[feature] = normalized
    return result


__all__ = [
    "ReasonDictionaryError", "parse_reason_dictionary", "validate_reason_dictionary",
]
