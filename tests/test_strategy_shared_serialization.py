"""Keep persisted strategy identities compatible with their frozen producers."""

from __future__ import annotations

import ast
from collections import defaultdict
from functools import lru_cache
import hashlib
from importlib import import_module
import json
from pathlib import Path
from typing import Any

import pytest


_FROZEN = json.loads(
    (Path(__file__).parent / "fixtures/strategy_serialization_before_s3s4.json").read_text()
)
_REFERENCES = _FROZEN["references"]
_MODULE_REFERENCES = defaultdict(list)
for _reference in _REFERENCES:
    _MODULE_REFERENCES[_reference["module"]].append(_reference)


@lru_cache(maxsize=None)
def _frozen_functions(module_name: str) -> dict[str, Any]:
    module = import_module(f"marvis.packs.strategy.{module_name}")
    namespace = vars(module).copy()
    namespace.update(json=json, hashlib=hashlib)
    # Each module gets its complete old serialization family so a frozen hash
    # helper calls its frozen serializer, never its replacement.
    for reference in _MODULE_REFERENCES[module_name]:
        source = "from __future__ import annotations\n" + _FROZEN["sources"][
            reference["source"]
        ]
        exec(compile(source, "<frozen-strategy-serialization>", "exec"), namespace)
    return namespace


def _exception_signature(exc: BaseException | None) -> object:
    if exc is None:
        return None
    return (
        type(exc),
        str(exc),
        _exception_signature(exc.__cause__),
        exc.__suppress_context__,
    )


def _outcome(function, value, **kwargs):
    try:
        result = function(value, **kwargs)
    except Exception as exc:
        return ("error", _exception_signature(exc))
    if isinstance(result, str):
        # surrogatepass also lets the raw serializer's accepted lone-surrogate
        # strings be compared without changing its input contract.
        return ("text", result.encode("utf-8", errors="surrogatepass"))
    return ("value", type(result), result)


def _value(case: str):
    if case == "chinese":
        return {"名称": "授信模型", "空格": "a b", "emoji": "🦊"}
    if case == "float":
        return {"decimal": 0.1, "negative_zero": -0.0, "small": 1e-18, "large": 1e30}
    if case == "nested":
        return {"z": [None, True, 1, {"乙": "中文", "a": [2.5]}], "a": {"b": 0}}
    if case == "none":
        return None
    if case == "text":
        return '{"名称":"中文"}'
    if case == "bytes":
        return '{"名称":"中文"}'.encode()
    if case == "bytearray":
        return bytearray(b"existing bytes")
    if case == "memoryview":
        return memoryview(b"existing bytes")
    if case == "nan":
        return {"value": float("nan")}
    if case == "infinity":
        return [float("inf"), float("-inf")]
    if case == "unsupported":
        return {"value": object()}
    if case == "mixed_keys":
        return {1: "number", "1": "text"}
    if case == "cycle":
        value = []
        value.append(value)
        return value
    if case == "deep":
        value = None
        for _ in range(1100):
            value = [value]
        return value
    if case == "surrogate":
        return {"text": "\ud800"}
    if case == "unique_pairs":
        return [("名称", "中文"), ("a", {"b": 1.25}), ("empty", None)]
    if case == "duplicate_pairs":
        return [("名称", "first"), ("名称", "second")]
    if case == "duplicate_nested_pairs":
        return [("a", [("x", 1), ("x", 2)]), ("a", None)]
    if case == "unhashable_pair_key":
        return [([], "value")]
    if case == "malformed_pairs":
        return [("a", "b", "c")]
    raise AssertionError(case)


_CASES = (
    "chinese",
    "float",
    "nested",
    "none",
    "text",
    "bytes",
    "bytearray",
    "memoryview",
    "nan",
    "infinity",
    "unsupported",
    "mixed_keys",
    "cycle",
    "deep",
    "surrogate",
    "unique_pairs",
    "duplicate_pairs",
    "duplicate_nested_pairs",
    "unhashable_pair_key",
    "malformed_pairs",
)


@pytest.mark.parametrize(
    "reference",
    _REFERENCES,
    ids=lambda item: f"{item['module']}.{item['name']}",
)
@pytest.mark.parametrize("case", _CASES)
def test_strategy_serialization_matches_frozen_producer(reference, case):
    module_name, name = reference["module"], reference["name"]
    current = getattr(import_module(f"marvis.packs.strategy.{module_name}"), name)
    previous = _frozen_functions(module_name)[name]
    assert _outcome(current, _value(case)) == _outcome(previous, _value(case))


@pytest.mark.parametrize(
    "reference",
    _REFERENCES,
    ids=lambda item: f"{item['module']}.{item['name']}",
)
def test_strategy_serialization_preserves_keyword_input(reference):
    """Aliases must preserve raw/value/pairs keyword callers as well as values."""
    function_node = ast.parse(_FROZEN["sources"][reference["source"]]).body[0]
    argument = function_node.args.args[0].arg
    name, module_name = reference["name"], reference["module"]
    current = getattr(import_module(f"marvis.packs.strategy.{module_name}"), name)
    previous = _frozen_functions(module_name)[name]
    case = "unique_pairs" if "duplicate" in name else "text"
    assert _outcome(lambda value: current(**{argument: value}), _value(case)) == _outcome(
        lambda value: previous(**{argument: value}), _value(case)
    )


def test_candidate_evidence_keeps_field_specific_failure_and_cause():
    from marvis.packs.strategy.candidate_evidence import _canonical_json

    previous = _frozen_functions("candidate_evidence")["_canonical_json"]
    assert _outcome(
        _canonical_json, _value("nan"), field_name="selected evidence"
    ) == _outcome(previous, _value("nan"), field_name="selected evidence")
