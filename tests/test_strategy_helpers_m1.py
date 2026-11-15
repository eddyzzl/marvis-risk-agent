"""Frozen behavior and artifact-byte checks for the two bounded M1 families."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
import hashlib
import importlib
import inspect
import json
from pathlib import Path
import re

import numpy as np
import pytest

from marvis.packs.strategy import _shared
from marvis.packs.strategy.errors import StrategyError


_FROZEN = json.loads(
    (Path(__file__).parent / "fixtures/strategy_helpers_before_m1.json").read_text()
)
_REFERENCES = _FROZEN["references"]
_BY_MODULE = defaultdict(list)
for _reference in _REFERENCES:
    _BY_MODULE[_reference["module"]].append(_reference)


@lru_cache(maxsize=None)
def _old_namespace(module_name):
    namespace = dict(vars(importlib.import_module(module_name)))
    for reference in _BY_MODULE[module_name]:
        source = "from __future__ import annotations\n" + reference["source"]
        exec(compile(source, "<frozen-m1-helper>", "exec"), namespace)
    return namespace


class ObservedText(str):
    def __new__(cls, value):
        result = super().__new__(cls, value)
        result.events = []
        result.marker = {"untouched": [1, 2]}
        return result

    def __bool__(self):
        self.events.append("bool")
        return str.__len__(self) != 0

    def strip(self, *args):
        self.events.append("strip")
        return super().strip(*args)

    def __ne__(self, other):
        self.events.append("ne")
        return super().__ne__(other)

    def __contains__(self, item):
        self.events.append("contains")
        return super().__contains__(item)


class FalseText(ObservedText):
    def __bool__(self):
        self.events.append("false-bool")
        return False


class FailingStrip(ObservedText):
    def strip(self, *args):
        self.events.append("failing-strip")
        raise RuntimeError("strip failed") from ValueError("original cause")


class FailingComparison(ObservedText):
    def __ne__(self, other):
        self.events.append("failing-ne")
        raise LookupError("comparison failed") from TypeError("original cause")


_VALUES = [
    ("none", lambda: None),
    ("bool", lambda: True),
    ("int", lambda: 1),
    ("float", lambda: 1.0),
    ("numpy-int", lambda: np.int64(1)),
    ("empty", lambda: ""),
    ("space", lambda: " "),
    ("tab", lambda: "\t"),
    ("text", lambda: "中文"),
    ("padded-text", lambda: " 中文 "),
    ("nul", lambda: "a\x00b"),
    ("nul-only", lambda: "\x00"),
    ("composed", lambda: "é"),
    ("decomposed", lambda: "e\u0301"),
    ("surrogate", lambda: "\ud800"),
    ("hash", lambda: "a" * 64),
    ("mixed-hex", lambda: "0123456789abcdef" * 4),
    ("uppercase", lambda: "A" * 64),
    ("mixed-case", lambda: "aA" * 32),
    ("short", lambda: "a" * 63),
    ("long", lambda: "a" * 65),
    ("newline", lambda: "a" * 64 + "\n"),
    ("padded-hash", lambda: " " + "a" * 64 + " "),
    ("nul-hash", lambda: "a" * 63 + "\x00"),
    ("bytes", lambda: b"a" * 64),
    ("bytearray", lambda: bytearray(b"a" * 64)),
    ("list", lambda: ["a" * 64]),
    ("dict", lambda: {"value": ["a" * 64]}),
    ("subclass-hash", lambda: ObservedText("a" * 64)),
    ("subclass-text", lambda: ObservedText("中文")),
    ("subclass-empty", lambda: ObservedText("")),
    ("subclass-padded", lambda: ObservedText(" a ")),
    ("subclass-nul", lambda: ObservedText("a\x00b")),
    ("subclass-false", lambda: FalseText("a" * 64)),
    ("subclass-strip-error", lambda: FailingStrip("a" * 64)),
    ("subclass-compare-error", lambda: FailingComparison("a" * 64)),
]


def _state(value):
    return repr(value), deepcopy(getattr(value, "__dict__", {}))


def _exception_signature(exc):
    if exc is None:
        return None
    return (
        type(exc),
        str(exc),
        repr(exc.args),
        _exception_signature(exc.__cause__),
        exc.__suppress_context__,
    )


def _outcome(function, value, *, keyword):
    before = _state(value)
    try:
        result = function(value=value, name="输入") if keyword else function(value, "输入")
    except Exception as exc:
        outcome = ("error", _exception_signature(exc))
    else:
        outcome = ("value", type(result), repr(result), result is value)
    after = _state(value)
    if isinstance(value, ObservedText):
        assert value.marker == {"untouched": [1, 2]}
    else:
        assert after == before
    return outcome, after


@pytest.mark.parametrize("reference", _REFERENCES, ids=lambda value: f"{value['module'].rsplit('.', 1)[-1]}.{value['name']}")
@pytest.mark.parametrize("label,factory", _VALUES, ids=[value[0] for value in _VALUES])
@pytest.mark.parametrize("keyword", [False, True], ids=["positional", "keyword"])
def test_frozen_helper_contract_and_input_effects(reference, label, factory, keyword):
    module = importlib.import_module(reference["module"])
    old = _old_namespace(reference["module"])[reference["name"]]
    current = getattr(module, reference["name"])
    assert _outcome(current, factory(), keyword=keyword) == _outcome(
        old, factory(), keyword=keyword,
    )


@pytest.mark.parametrize("reference", _REFERENCES, ids=lambda value: f"{value['module'].rsplit('.', 1)[-1]}.{value['name']}")
def test_frozen_signatures_domain_errors_and_regexes(reference):
    module = importlib.import_module(reference["module"])
    current = getattr(module, reference["name"])
    assert str(inspect.signature(current)) == reference["signature"]
    assert hashlib.sha256(reference["source"].encode()).hexdigest() == reference["source_sha256"]
    error_type = getattr(module, reference["error_name"])
    qualified = f"{error_type.__module__}.{error_type.__qualname__}"
    assert qualified == reference["error_class"]
    assert inspect.getsource(error_type) == _FROZEN["domain_classes"][qualified]["source"]
    with pytest.raises(error_type) as caught:
        current(None, "field")
    assert type(caught.value) is error_type
    assert caught.value.__cause__ is None
    if reference["name"] == "_hash":
        pattern = getattr(module, reference["pattern_binding"])
        assert (pattern.pattern, pattern.flags) == (reference["pattern"], reference["pattern_flags"])


@pytest.mark.parametrize("reference", _REFERENCES, ids=lambda value: f"{value['module'].rsplit('.', 1)[-1]}.{value['name']}")
@pytest.mark.parametrize("arguments,keywords", [
    ((), {}),
    (("a" * 64,), {}),
    (("a" * 64, "field", "extra"), {}),
    ((), {"value": "a" * 64, "field": "field"}),
    (("a" * 64, "field"), {"name": "duplicate"}),
])
def test_frozen_calling_errors(reference, arguments, keywords):
    module = importlib.import_module(reference["module"])
    signatures = []
    for function in [getattr(module, reference["name"]), _old_namespace(reference["module"])[reference["name"]]]:
        with pytest.raises(TypeError) as caught:
            function(*arguments, **keywords)
        signatures.append(_exception_signature(caught.value))
    assert signatures[0] == signatures[1]


@pytest.mark.parametrize("helper_name,extra", [
    ("lowercase_sha256", {"pattern": re.compile(r"^[0-9a-f]{64}$")}),
    ("canonical_nonempty_text", {}),
])
def test_shared_error_factories_preserve_default_and_custom_errors(helper_name, extra):
    helper = getattr(_shared, helper_name)
    with pytest.raises(StrategyError) as caught:
        helper(None, "field", **extra)
    default_message = str(caught.value)
    calls = []
    expected = LookupError("custom")
    expected.__cause__ = ValueError("original cause")

    def error_factory(message):
        calls.append(message)
        return expected

    with pytest.raises(LookupError) as caught:
        helper(None, "field", error=error_factory, **extra)
    assert caught.value is expected
    assert caught.value.__cause__.args == ("original cause",)
    assert calls == [default_message]
    value = ObservedText("a" * 64)
    assert helper(value, "field", error=error_factory, **extra) is value
    assert calls == [default_message]


_ARTIFACTS = [
    ("sample_design", "_build", "canonical_strategy_sample_design_bundle_json"),
    ("sample_design_v2", "_bundle", "canonical_strategy_sample_design_v2_bundle_json"),
    ("voting_candidate", "_asset", "canonical_voting_candidate_asset_json"),
    ("cross_matrix_candidate", "_build", "canonical_cross_matrix_candidate_asset_json"),
    ("cross_rule_candidate", "_asset", "canonical_cross_rule_candidate_json"),
    ("report_bundle", "_bundle", "canonical_strategy_report_bundle_json"),
    ("model_evidence", "_bundle", "canonical_strategy_model_evidence_bundle_json"),
    ("sample_membership", "_membership_masks", None),
]


def _artifact_bytes(stem, builder_name, encoder_name):
    fixtures = importlib.import_module(f"tests.test_strategy_{stem}")
    module = importlib.import_module(f"marvis.packs.strategy.{stem}")
    payload = getattr(fixtures, builder_name)()
    if stem == "sample_membership":
        return module.encode_sample_membership(
            task_id="task-1", dataset_id="dataset-1", dataset_content_hash="a" * 64, masks=payload,
        )
    encoder = getattr(module, encoder_name)
    if stem == "model_evidence":
        sample_design, payload = payload
        return encoder(payload, sample_design_bundle=sample_design).encode()
    return encoder(payload).encode()


@pytest.mark.parametrize("stem,builder_name,encoder_name", _ARTIFACTS, ids=[value[0] for value in _ARTIFACTS])
def test_artifact_bytes_and_identity_match_frozen_helpers(monkeypatch, stem, builder_name, encoder_name):
    current = _artifact_bytes(stem, builder_name, encoder_name)
    with monkeypatch.context() as old_helpers:
        for reference in _REFERENCES:
            old_helpers.setattr(
                importlib.import_module(reference["module"]),
                reference["name"],
                _old_namespace(reference["module"])[reference["name"]],
            )
        frozen = _artifact_bytes(stem, builder_name, encoder_name)
    assert current == frozen
    assert hashlib.sha256(current).digest() == hashlib.sha256(frozen).digest()
