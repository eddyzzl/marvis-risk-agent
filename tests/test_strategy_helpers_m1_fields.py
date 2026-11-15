"""Frozen key-boundary contracts for the two M1 field-message families."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from copy import deepcopy
from functools import lru_cache
import hashlib
import importlib
import inspect
import json
from pathlib import Path
from types import MappingProxyType

import pytest


_FROZEN = json.loads(
    (Path(__file__).parent / "fixtures/strategy_helpers_before_m1_fields.json").read_text()
)
_REFERENCES = _FROZEN["references"]


@lru_cache(maxsize=None)
def _old_helper(module_name):
    reference = next(ref for ref in _REFERENCES if ref["module"] == module_name)
    namespace = dict(vars(importlib.import_module(module_name)))
    exec(
        compile("from __future__ import annotations\n" + reference["source"], "<frozen-m1-fields>", "exec"),
        namespace,
    )
    return namespace["_exact_fields"]


def _exception_signature(exc):
    if exc is None:
        return None
    return (
        type(exc), str(exc), repr(exc.args), deepcopy(exc.__dict__),
        _exception_signature(exc.__cause__), exc.__suppress_context__,
    )


class ObservedMapping(Mapping):
    def __init__(self, sequences, events, *, fail=False):
        self.sequences = sequences
        self.events = events
        self.iterations = 0
        self.fail = fail
        self.marker = {"untouched": [1, 2]}

    def __iter__(self):
        self.events.append("mapping.iter")
        self.iterations += 1
        if self.fail:
            raise LookupError("iteration failed") from ValueError("original cause")
        return iter(self.sequences[min(self.iterations - 1, len(self.sequences) - 1)])

    def __len__(self):
        self.events.append("mapping.len")
        return len(self.sequences[0])

    def __getitem__(self, key):
        self.events.append(("mapping.getitem", str(key)))
        return self.marker


class ObservedKey(str):
    def __new__(cls, value, events, *, fail=False):
        result = super().__new__(cls, value)
        result.events = events
        result.fail = fail
        return result

    def __lt__(self, other):
        self.events.append(("key.lt", str.__str__(self), str.__str__(other)))
        if self.fail:
            raise ArithmeticError("sort failed") from ValueError("original cause")
        return str.__lt__(self, other)

    def __str__(self):
        self.events.append(("key.str", str.__str__(self)))
        return str.__str__(self)


class ObservedName:
    def __init__(self, events, *, fail=False):
        self.events = events
        self.fail = fail

    def __format__(self, spec):
        self.events.append(("name.format", spec))
        if self.fail:
            raise LookupError("format failed") from TypeError("original cause")
        return "输入"


class ObservedExpected(set):
    def __init__(self, values, events, *, contradictory=False):
        super().__init__(values)
        self.events = events
        self.contradictory = contradictory

    def __eq__(self, other):
        self.events.append("expected.eq")
        return True if self.contradictory else super().__eq__(other)

    def __ne__(self, other):
        self.events.append("expected.ne")
        return True if self.contradictory else super().__ne__(other)

    def __sub__(self, other):
        self.events.append("expected.sub")
        return super().__sub__(other)

    def __rsub__(self, other):
        self.events.append("expected.rsub")
        return super().__rsub__(other)


_CASES = [
    "valid", "missing", "extra", "both", "empty", "integer-key", "mixed-keys",
    "bytes-key", "none", "list", "proxy", "observed-valid", "observed-invalid",
    "changing-keys", "iteration-error", "observed-sort", "sort-error",
    "format-error", "expected-set", "expected-contradictory", "empty-expected",
]


def _arguments(label):
    events = []
    value = {"a": {"untouched": [1, 2]}, "b": 2}
    expected = frozenset({"a", "b"})
    name = ObservedName(events)
    if label == "missing":
        value = {"a": 1}
    elif label == "extra":
        value = {"a": 1, "b": 2, "z": 3, "y": 4}
    elif label == "both":
        value = {"z": 1, "y": 2}
    elif label == "empty":
        value = {}
    elif label == "integer-key":
        value = {1: 1}
    elif label == "mixed-keys":
        value = {1: 1, "z": 2}
    elif label == "bytes-key":
        value = {b"z": 1}
    elif label == "none":
        value = None
    elif label == "list":
        value = ["a", "z"]
    elif label == "proxy":
        value = MappingProxyType({"a": 1})
    elif label.startswith("observed-") or label in {"changing-keys", "iteration-error", "sort-error"}:
        sequences = [["a", "b"]] if label == "observed-valid" else [["y", "z"]]
        if label == "changing-keys":
            sequences = [["a", "b"], ["z"], ["q"]]
        elif label in {"observed-sort", "sort-error"}:
            sequences = [[ObservedKey(key, events, fail=label == "sort-error") for key in ("z", "y")]]
        value = ObservedMapping(sequences, events, fail=label == "iteration-error")
    elif label == "format-error":
        value = {"z": 1}
        name = ObservedName(events, fail=True)
    elif label in {"expected-set", "expected-contradictory"}:
        expected = ObservedExpected({"a", "b"}, events, contradictory=label == "expected-contradictory")
    elif label == "empty-expected":
        expected = frozenset()
    return value, expected, name, events


def _outcome(function, label, *, keyword):
    value, expected, name, events = _arguments(label)
    if isinstance(value, ObservedMapping):
        before = deepcopy(value.marker)
    elif isinstance(value, MappingProxyType):
        before = dict(value)
    else:
        before = deepcopy(value)
    expected_before = set(expected)
    try:
        result = function(value=value, expected=expected, name=name) if keyword else function(value, expected, name)
    except Exception as exc:
        outcome = ("error", _exception_signature(exc))
    else:
        outcome = ("value", type(result), repr(result), result is value)
    assert set(expected) == expected_before
    if isinstance(value, ObservedMapping):
        assert value.marker == before
        state = (value.iterations, value.marker)
    else:
        assert value == before
        state = None
    return outcome, events, state


@pytest.mark.parametrize("reference", _REFERENCES, ids=lambda ref: f"{ref['family']}-{ref['module'].rsplit('.', 1)[-1]}")
@pytest.mark.parametrize("label", _CASES)
@pytest.mark.parametrize("keyword", [False, True], ids=["positional", "keyword"])
def test_frozen_fields_contract_and_input_effects(reference, label, keyword):
    module = importlib.import_module(reference["module"])
    assert _outcome(module._exact_fields, label, keyword=keyword) == _outcome(
        _old_helper(reference["module"]), label, keyword=keyword,
    )


@pytest.mark.parametrize("reference", _REFERENCES, ids=lambda ref: f"{ref['family']}-{ref['module'].rsplit('.', 1)[-1]}")
def test_frozen_signatures_and_domain_errors(reference):
    module = importlib.import_module(reference["module"])
    assert str(inspect.signature(module._exact_fields)) == reference["signature"]
    assert hashlib.sha256(reference["source"].encode()).hexdigest() == reference["source_sha256"]
    error = getattr(module, reference["error_name"])
    assert f"{error.__module__}.{error.__qualname__}" == reference["error_class"]
    assert inspect.getsource(error) == _FROZEN["domain_classes"][reference["error_class"]]["source"]
    with pytest.raises(error) as caught:
        module._exact_fields({"unknown": 1}, frozenset({"required"}), "输入")
    assert type(caught.value) is error
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("reference", _REFERENCES, ids=lambda ref: f"{ref['family']}-{ref['module'].rsplit('.', 1)[-1]}")
@pytest.mark.parametrize("arguments,keywords", [
    ((), {}), (({},), {}), (({}, frozenset(), "name", "extra"), {}),
    ((), {"value": {}, "expected": frozenset(), "field": "field"}),
    (({}, frozenset(), "name"), {"name": "duplicate"}),
])
def test_frozen_calling_errors(reference, arguments, keywords):
    module = importlib.import_module(reference["module"])
    outcomes = []
    for function in [module._exact_fields, _old_helper(reference["module"])]:
        with pytest.raises(TypeError) as caught:
            function(*arguments, **keywords)
        outcomes.append(_exception_signature(caught.value))
    assert outcomes[0] == outcomes[1]


def _patch_helpers(monkeypatch, family, *, frozen):
    calls = Counter()
    for reference in _REFERENCES:
        if reference["family"] != family:
            continue
        module = importlib.import_module(reference["module"])
        helper = _old_helper(reference["module"]) if frozen else module._exact_fields

        def observed(*args, _helper=helper, _module=reference["module"], **kwargs):
            calls[_module] += 1
            return _helper(*args, **kwargs)

        monkeypatch.setattr(module, "_exact_fields", observed)
    return calls


def _registered_bytes(fixture):
    from marvis.repositories.task_artifacts import TaskArtifactRepository

    result = {}
    for record in TaskArtifactRepository(fixture["settings"].db_path).list_for_task(fixture["task"].id):
        path = Path(record["path"])
        if not path.is_absolute():
            path = Path(fixture["settings"].tasks_dir) / fixture["task"].id / path
        data = path.read_bytes()
        assert hashlib.sha256(data).hexdigest() == record["content_hash"]
        result[record["id"]] = (record["kind"], data, record["content_hash"])
    return result


def _assert_tool_replay(monkeypatch, family, fixture, run, required_module):
    with monkeypatch.context() as current_helpers:
        current_calls = _patch_helpers(current_helpers, family, frozen=False)
        current = run()
        current_bytes = _registered_bytes(fixture)
    with monkeypatch.context() as old_helpers:
        old_calls = _patch_helpers(old_helpers, family, frozen=True)
        old = run()
        old_bytes = _registered_bytes(fixture)
    assert current == old
    assert current_bytes == old_bytes
    assert current_calls[required_module] > 0
    assert old_calls[required_module] > 0
    return current


@pytest.mark.parametrize("stem", ["sample_design_v2", "model_evidence", "voting_candidate", "scorecard_candidate"], ids=lambda stem: "K1-" + stem)
def test_k1_produced_artifact_bytes_and_verified_replay(monkeypatch, tmp_path, stem):
    fixture_module = importlib.import_module(f"tests.test_strategy_{stem}_tool" + ("s" if stem == "scorecard_candidate" else ""))
    module = importlib.import_module(f"marvis.packs.strategy.{stem}_tools")
    if stem == "sample_design_v2":
        fixture = fixture_module._setup(tmp_path)

        def run():
            return module.run_materialize_sample_design_v2(fixture["request"], fixture["ctx"], fixture["runtime"])
    elif stem == "model_evidence":
        fixture = fixture_module._fixture(tmp_path)

        def run():
            return module.run_materialize_model_evidence_v2(fixture["inputs"], fixture["ctx"], fixture["runtime"])
    elif stem == "voting_candidate":
        fixture = fixture_module._setup(tmp_path)

        def run():
            return module.run_build_voting_candidate(fixture["inputs"], fixture["ctx"], fixture["runtime"])
    else:
        real = fixture_module._real_scorecard(tmp_path)
        fixture = real["fx"]
        inputs = {**fixture_module._build_inputs(real), "banding": {"method": "equal_frequency", "bin_count": 5}}

        def run():
            return module.run_build_scorecard_band_asset(inputs, fixture["ctx"], real["runtime"])
    _assert_tool_replay(monkeypatch, "K1", fixture, run, module.__name__)


def test_k1_requirement_projection_keeps_order_and_canonical_bytes(monkeypatch):
    from marvis.packs.strategy import pool_requirement_resolver as module

    vector_id = "0123456789abcdef" + "a" * 48
    requirement = {
        "type": "model_score_vector.v1",
        "virtual_field": module.model_score_virtual_field(vector_id),
        "score_product": "raw_native_uncalibrated_bad_probability",
        "score_evidence_artifact_id": "1" * 64,
        "score_evidence_artifact_content_hash": "2" * 64,
        "score_vector_artifact_id": vector_id,
        "score_vector_artifact_content_hash": "3" * 64,
    }
    entries = [{"rule_id": "rule-1", "source": {"fragment_id": "fragment-1"}, "execution": {"requirements": [requirement, requirement]}}]
    outputs = []
    for frozen in [False, True]:
        with monkeypatch.context() as helpers:
            calls = _patch_helpers(helpers, "K1", frozen=frozen)
            projected = module.project_pool_entry_requirements(entries)
            normalized = module.normalize_pool_requirements(projected)
            assert len(normalized) == 2
            raw = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            provenance = module.validate_pool_requirement_bindings_provenance({
                "requirements": list(normalized),
                "requirements_hash": hashlib.sha256(raw).hexdigest(),
                "virtual_fields": [requirement["virtual_field"]],
            })
            outputs.append((provenance, raw, hashlib.sha256(raw).digest()))
            assert calls[module.__name__] > 0
    assert outputs[0] == outputs[1]


def _k2_artifact_bytes(stem):
    fixtures = importlib.import_module(f"tests.test_strategy_{stem}")
    module = importlib.import_module(f"marvis.packs.strategy.{stem}")
    if stem == "candidate_fragment":
        asset, binding, evidence = fixtures._asset_and_binding()
        payload = module.univariate_asset_to_verified_fragment(
            asset, source_binding=binding, candidate_evidence=evidence,
        )
        return module.canonical_verified_candidate_fragment_json(payload).encode()
    if stem == "candidate_stability":
        return module.canonical_candidate_stability_artifact_json(fixtures._build()).encode()
    if stem == "pool_stability":
        return module.canonical_strategy_pool_stability_json(fixtures._build()).encode()
    if stem == "automatic_tree_leaf_fragment":
        payload = fixtures._selection(fixtures._asset())
        return module.canonical_automatic_tree_leaf_fragment_json(payload).encode()
    if stem == "cross_matrix_cell_selection":
        asset = fixtures._build()
        cell = next(cell for cell in asset["matrix"]["cells"] if cell["effect"]["count"] > 0)
        payload = fixtures._selection(asset, [cell["cell_id"]])
        return module.canonical_cross_matrix_cell_selection_json(payload).encode()
    assert stem == "interactive_tree_frontier_group_selection"
    asset = fixtures._automatic_asset()
    revision = fixtures._revision(asset)
    payload = module.build_interactive_tree_frontier_group_selection(
        revision,
        asset,
        revision_artifact_binding=fixtures._revision_binding(asset, revision),
        source_node_ids=revision["tree"]["frontier_node_ids"][:2],
        selection_reason="Combine policy-equivalent branches.",
    )
    return module.canonical_interactive_tree_frontier_group_selection_json(payload).encode()


@pytest.mark.parametrize("stem", [
    "candidate_fragment", "interactive_tree_frontier_group_selection", "candidate_stability",
    "pool_stability", "automatic_tree_leaf_fragment", "cross_matrix_cell_selection",
], ids=lambda stem: "K2-" + stem)
def test_k2_artifact_construction_bytes_and_identity(monkeypatch, stem):
    results = []
    for frozen in [False, True]:
        with monkeypatch.context() as helpers:
            calls = _patch_helpers(helpers, "K2", frozen=frozen)
            raw = _k2_artifact_bytes(stem)
            results.append((raw, hashlib.sha256(raw).digest()))
            assert calls[f"marvis.packs.strategy.{stem}"] > 0
    assert results[0] == results[1]


def test_k2_persisted_pool_stability_bytes_and_verified_replay(monkeypatch, tmp_path):
    from marvis.packs.strategy import pool_stability_tools as module
    from tests.test_strategy_pool_stability_tools import _setup

    fixture = _setup(tmp_path)

    def run():
        return module.run_measure_strategy_pool_stability(
            fixture["stability_request"], fixture["ctx"], fixture["runtime"],
        )

    _assert_tool_replay(monkeypatch, "K2", fixture, run, module.__name__)
