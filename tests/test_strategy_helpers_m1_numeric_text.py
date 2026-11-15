"""Frozen numeric and stripped-text contracts; each family keeps its own policy."""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from functools import lru_cache
import hashlib
import importlib
import inspect
import json
from numbers import Integral
from pathlib import Path

import numpy as np
import pytest

from marvis.packs.strategy import _shared
from marvis.packs.strategy.errors import StrategyError


_FROZEN = json.loads(
    (Path(__file__).parent / "fixtures/strategy_helpers_before_m1_numeric_text.json").read_text()
)
_REFERENCES = _FROZEN["references"]
_BY_MODULE = defaultdict(list)
for _reference in _REFERENCES:
    _BY_MODULE[_reference["module"]].append(_reference)
_SHARED_FAMILY = {ref["shared_name"]: ref["family"] for ref in _REFERENCES}


@lru_cache(maxsize=None)
def _old_shared():
    namespace = dict(vars(_shared))
    for reference in _FROZEN["shared_references"]:
        exec(compile("from __future__ import annotations\n" + reference["source"], "<frozen-m1-shared>", "exec"), namespace)
    return namespace


@lru_cache(maxsize=None)
def _old_namespace(module_name):
    namespace = dict(vars(importlib.import_module(module_name)))
    if module_name.endswith(".sample_design_v2_tools"):
        namespace["_non_negative_int"] = _old_shared()["non_negative_int"]
    for reference in _BY_MODULE[module_name]:
        exec(compile("from __future__ import annotations\n" + reference["source"], "<frozen-m1-numeric-text>", "exec"), namespace)
    return namespace


class ObservedInt(int):
    def __new__(cls, value, *, fail=False, disagree=False):
        result = super().__new__(cls, value)
        result.events = []
        result.fail = fail
        result.disagree = disagree
        result.marker = {"untouched": [1, 2]}
        return result

    def __lt__(self, other):
        self.events.append(("lt", other))
        if self.fail:
            raise LookupError("comparison failed") from ValueError("original cause")
        return False if self.disagree else int.__lt__(self, other)

    def __le__(self, other):
        self.events.append(("le", other))
        return True if self.disagree else int.__le__(self, other)

    def __int__(self):
        self.events.append("int")
        if self.fail:
            raise ArithmeticError("conversion failed") from TypeError("original cause")
        return int.__int__(self)


class ObservedIntegral:
    def __init__(self, values, *, fail=False, wrong_type=False):
        self.values = values
        self.events = []
        self.fail = fail
        self.wrong_type = wrong_type
        self.marker = {"untouched": [1, 2]}

    def __int__(self):
        self.events.append("int")
        if self.fail:
            raise LookupError("conversion failed") from ValueError("original cause")
        if self.wrong_type:
            return "wrong"
        return self.values[min(len(self.events) - 1, len(self.values) - 1)]

    def __repr__(self):
        return f"ObservedIntegral({self.values!r})"


Integral.register(ObservedIntegral)


class ObservedText(str):
    def __new__(cls, value, *, identity=False, changing=False, fail_at=None, false=False):
        result = super().__new__(cls, value)
        result.events = []
        result.identity = identity
        result.changing = changing
        result.fail_at = fail_at
        result.false = false
        result.strip_count = 0
        result.marker = {"untouched": [1, 2]}
        return result

    def strip(self, *args):
        self.events.append("strip")
        self.strip_count += 1
        if self.strip_count == self.fail_at:
            raise LookupError("strip failed") from TypeError("original cause")
        if self.identity:
            return self
        if self.changing:
            return "first" if self.strip_count == 1 else "second"
        return super().strip(*args)

    def __bool__(self):
        self.events.append("bool")
        return False if self.false else str.__len__(self) != 0

    def __contains__(self, needle):
        self.events.append(("contains", needle))
        return super().__contains__(needle)


class ObservedName:
    def __init__(self, events, *, fail=False):
        self.events = events
        self.fail = fail

    def __format__(self, spec):
        self.events.append(("name.format", spec))
        if self.fail:
            raise LookupError("name failed") from ValueError("original cause")
        return "输入"


_NUMERIC = [
    ("none", lambda: None), ("true", lambda: True), ("false", lambda: False),
    ("numpy-bool", lambda: np.bool_(True)), ("zero", lambda: 0), ("one", lambda: 1),
    ("negative", lambda: -1), ("huge", lambda: 2**100), ("float", lambda: 1.0),
    ("nan", lambda: float("nan")), ("infinity", lambda: float("inf")),
    ("numpy-int", lambda: np.int64(1)), ("numpy-zero", lambda: np.int64(0)),
    ("numpy-negative", lambda: np.int64(-1)), ("string", lambda: "1"),
    ("list", lambda: [1]), ("mapping", lambda: {"value": [1]}),
    ("observed-int", lambda: ObservedInt(2)), ("observed-zero", lambda: ObservedInt(0)),
    ("observed-negative", lambda: ObservedInt(-1)),
    ("comparison-disagrees", lambda: ObservedInt(1, disagree=True)),
    ("comparison-error", lambda: ObservedInt(1, fail=True)),
    ("integral", lambda: ObservedIntegral([2])), ("integral-zero", lambda: ObservedIntegral([0])),
    ("integral-negative", lambda: ObservedIntegral([-1])),
    ("integral-changing", lambda: ObservedIntegral([1, 2])),
    ("integral-error", lambda: ObservedIntegral([1], fail=True)),
    ("integral-wrong-type", lambda: ObservedIntegral([1], wrong_type=True)),
]
_TEXT = [
    ("none", lambda: None), ("true", lambda: True), ("int", lambda: 1),
    ("numpy-int", lambda: np.int64(1)), ("bytes", lambda: b"text"),
    ("list", lambda: ["text"]), ("mapping", lambda: {"value": [1]}),
    ("empty", lambda: ""), ("space", lambda: " "), ("tab", lambda: "\t"),
    ("text", lambda: "中文"), ("padded", lambda: " 中文 "),
    ("nul", lambda: "a\x00b"), ("nul-only", lambda: "\x00"),
    ("composed", lambda: "é"), ("decomposed", lambda: "e\u0301"),
    ("surrogate", lambda: "\ud800"), ("observed", lambda: ObservedText("text")),
    ("observed-empty", lambda: ObservedText("")),
    ("observed-nul", lambda: ObservedText("a\x00b")),
    ("observed-padded", lambda: ObservedText(" text ")),
    ("identity", lambda: ObservedText("text", identity=True)),
    ("false-identity", lambda: ObservedText("text", identity=True, false=True)),
    ("changing-strip", lambda: ObservedText("text", changing=True)),
    ("first-strip-error", lambda: ObservedText("text", fail_at=1)),
    ("second-strip-error", lambda: ObservedText("text", fail_at=2)),
]


def _exception_signature(exc):
    if exc is None:
        return None
    return (type(exc), str(exc), repr(exc.args), deepcopy(exc.__dict__), _exception_signature(exc.__cause__), exc.__suppress_context__)


def _outcome(function, factory, *, keyword=False, name_fails=False):
    value = factory()
    observed = isinstance(value, (ObservedInt, ObservedIntegral, ObservedText))
    events = value.events if observed else []
    name = ObservedName(events, fail=name_fails)
    before = repr(value)
    try:
        if keyword:
            parameters = list(inspect.signature(function).parameters)[:2]
            result = function(**dict(zip(parameters, (value, name), strict=True)))
        else:
            result = function(value, name)
    except Exception as exc:
        outcome = ("error", _exception_signature(exc))
    else:
        outcome = ("value", type(result), repr(result), result is value)
    assert repr(value) == before
    if observed:
        assert value.marker == {"untouched": [1, 2]}
    return outcome, events, getattr(value, "strip_count", None)


_CASES = [
    pytest.param(ref, factory, keyword, id=f"{ref['family']}-{ref['module'].rsplit('.', 1)[-1]}-{ref['name']}-{label}-{'keyword' if keyword else 'positional'}")
    for ref in _REFERENCES
    for label, factory in (_NUMERIC if ref["family"].startswith("N") else _TEXT)
    for keyword in (False, True)
]


@pytest.mark.parametrize("reference,factory,keyword", _CASES)
def test_frozen_contract_return_identity_and_side_effects(reference, factory, keyword):
    module = importlib.import_module(reference["module"])
    assert _outcome(getattr(module, reference["name"]), factory, keyword=keyword) == _outcome(
        _old_namespace(reference["module"])[reference["name"]], factory, keyword=keyword,
    )


@pytest.mark.parametrize("reference", _REFERENCES, ids=lambda ref: f"{ref['family']}-{ref['module'].rsplit('.', 1)[-1]}-{ref['name']}")
def test_frozen_signatures_errors_and_name_failure(reference):
    module = importlib.import_module(reference["module"])
    current = getattr(module, reference["name"])
    old = _old_namespace(reference["module"])[reference["name"]]
    assert str(inspect.signature(current)) == reference["signature"]
    assert hashlib.sha256(reference["source"].encode()).hexdigest() == reference["source_sha256"]
    error = getattr(module, reference["error_name"])
    assert f"{error.__module__}.{error.__qualname__}" == reference["error_class"]
    assert inspect.getsource(error) == _FROZEN["domain_classes"][reference["error_class"]]["source"]
    assert _outcome(current, lambda: None, name_fails=True) == _outcome(old, lambda: None, name_fails=True)
    with pytest.raises(error) as caught:
        current(None, "field")
    assert type(caught.value) is error
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("reference", _REFERENCES, ids=lambda ref: f"{ref['family']}-{ref['module'].rsplit('.', 1)[-1]}-{ref['name']}")
@pytest.mark.parametrize("arguments,keywords", [
    ((), {}), ((1,), {}), ((1, "field", "extra"), {}),
    ((), {"value": 1, "unexpected_name": "field"}), ((1, "field"), {"value": 2}),
])
def test_frozen_calling_errors(reference, arguments, keywords):
    module = importlib.import_module(reference["module"])
    outcomes = []
    for function in [getattr(module, reference["name"]), _old_namespace(reference["module"])[reference["name"]]]:
        with pytest.raises(TypeError) as caught:
            function(*arguments, **keywords)
        outcomes.append(_exception_signature(caught.value))
    assert outcomes[0] == outcomes[1]


_SHARED_CASES = [
    pytest.param(ref["name"], factory, id=f"{_SHARED_FAMILY[ref['name']]}-{ref['name']}-{label}")
    for ref in _FROZEN["shared_references"] if ref["name"] != "positive_from_non_negative"
    for label, factory in (_NUMERIC if _SHARED_FAMILY[ref["name"]].startswith("N") else _TEXT)
]


@pytest.mark.parametrize("name,factory", _SHARED_CASES)
def test_existing_shared_default_contracts(name, factory):
    assert _outcome(getattr(_shared, name), factory) == _outcome(_old_shared()[name], factory)


@pytest.mark.parametrize("name", [ref["name"] for ref in _FROZEN["shared_references"] if ref["name"] != "positive_from_non_negative"], ids=lambda name: f"{_SHARED_FAMILY[name]}-{name}")
def test_shared_error_factory_preserves_message_cause_and_success(name):
    helper = getattr(_shared, "_" + name)
    with pytest.raises(StrategyError) as default:
        helper(None, "field")
    calls = []
    custom = LookupError("custom")
    custom.__cause__ = ValueError("original cause")

    def error_factory(message):
        calls.append(message)
        return custom

    with pytest.raises(LookupError) as caught:
        helper(None, "field", error=error_factory)
    assert caught.value is custom
    assert caught.value.__cause__.args == ("original cause",)
    assert calls == [str(default.value)]
    valid = "text" if name.startswith("stripped") else 1
    assert helper(valid, "field", error=error_factory) == valid
    assert calls == [str(default.value)]


@pytest.mark.parametrize("reference", _FROZEN["shared_references"], ids=lambda ref: f"{_SHARED_FAMILY[ref['name']]}-{ref['name']}")
def test_shared_public_signatures_remain_compatible_with_imported_aliases(reference):
    assert str(inspect.signature(getattr(_shared, reference["name"]))) == reference["signature"]


def test_N1_positive_from_non_negative_keeps_callback_and_zero_errors(monkeypatch):
    module = importlib.import_module("marvis.packs.strategy.sample_design_v2_tools")
    old_namespace = dict(_old_namespace(module.__name__))
    reference = next(ref for ref in _REFERENCES if ref["module"] == module.__name__)
    exec(compile("from __future__ import annotations\n" + reference["source"], "<frozen-callback>", "exec"), old_namespace)
    for returned in (ObservedInt(0), ObservedInt(2), ObservedInt(-1, fail=True)):
        outcomes = []
        for frozen in (False, True):
            calls = []
            value = deepcopy(returned)

            def callback(raw, name):
                calls.append((raw, name))
                return value

            old_namespace["_non_negative_int"] = callback
            with monkeypatch.context() as patch:
                patch.setattr(module, "_non_negative_int", callback)
                function = old_namespace["_positive_int"] if frozen else module._positive_int
                try:
                    result = function("original", "field")
                except Exception as exc:
                    result = ("error", _exception_signature(exc))
                else:
                    result = ("value", type(result), repr(result), result is value)
                outcomes.append((result, calls, value.events))
        assert outcomes[0] == outcomes[1]


def _patch_family(monkeypatch, family, *, frozen):
    calls = Counter()
    for reference in _REFERENCES:
        if reference["family"] != family:
            continue
        module = importlib.import_module(reference["module"])
        helper = _old_namespace(reference["module"])[reference["name"]] if frozen else getattr(module, reference["name"])

        def observed(*args, _helper=helper, _name=(reference["module"], reference["name"]), **kwargs):
            calls[_name] += 1
            return _helper(*args, **kwargs)

        monkeypatch.setattr(module, reference["name"], observed)
    return calls


_COMMON_ARTIFACTS = {
    "sample_design": ("_build", "canonical_strategy_sample_design_bundle_json"),
    "sample_design_v2": ("_bundle", "canonical_strategy_sample_design_v2_bundle_json"),
    "report_bundle": ("_bundle", "canonical_strategy_report_bundle_json"),
    "model_evidence": ("_bundle", "canonical_strategy_model_evidence_bundle_json"),
    "voting_candidate": ("_asset", "canonical_voting_candidate_asset_json"),
    "cross_matrix_candidate": ("_build", "canonical_cross_matrix_candidate_asset_json"),
    "automatic_tree_asset": ("_asset", "canonical_automatic_tree_asset_json"),
    "candidate_evidence": ("_build", "canonical_candidate_evidence_json"),
    "pool_stability": ("_build", "canonical_strategy_pool_stability_json"),
    "cross_rule_candidate": ("_asset", "canonical_cross_rule_candidate_json"),
}


def _artifact_bytes(stem):
    fixtures = importlib.import_module(f"tests.test_strategy_{stem}")
    module = importlib.import_module(f"marvis.packs.strategy.{stem}")
    if stem in _COMMON_ARTIFACTS:
        builder, encoder_name = _COMMON_ARTIFACTS[stem]
        payload = getattr(fixtures, builder)()
        encoder = getattr(module, encoder_name)
        if stem == "model_evidence":
            sample, payload = payload
            return encoder(payload, sample_design_bundle=sample).encode()
        return encoder(payload).encode()
    if stem == "sample_membership":
        raw = module.encode_sample_membership(
            task_id="task-1", dataset_id="dataset-1", dataset_content_hash="a" * 64,
            masks=fixtures._membership_masks(),
        )
        assert module.decode_sample_membership(raw)["header"]["row_count"] > 0
        return raw
    if stem == "project_context":
        return module._canonical_json(fixtures._minimal_history()).encode()
    if stem == "automatic_tree_leaf_fragment":
        return module.canonical_automatic_tree_leaf_fragment_json(fixtures._selection(fixtures._asset())).encode()
    if stem == "cross_matrix_cell_selection":
        asset = fixtures._build()
        cell = next(cell for cell in asset["matrix"]["cells"] if cell["effect"]["count"] > 0)
        return module.canonical_cross_matrix_cell_selection_json(fixtures._selection(asset, [cell["cell_id"]])).encode()
    if stem == "cross_rule_search":
        return module.canonical_cross_rule_search_result_json(module.search_cross_threshold_rules(fixtures._request())).encode()
    if stem == "interactive_tree_frontier_group_selection":
        asset = fixtures._automatic_asset()
        revision = fixtures._revision(asset)
        payload = module.build_interactive_tree_frontier_group_selection(
            revision, asset, revision_artifact_binding=fixtures._revision_binding(asset, revision),
            source_node_ids=revision["tree"]["frontier_node_ids"][:2], selection_reason="Reviewed branches.",
        )
        return module.canonical_interactive_tree_frontier_group_selection_json(payload).encode()
    raise AssertionError(stem)


_ARTIFACT_CASES = [
    ("N1", stem) for stem in ["automatic_tree_asset", "model_evidence", "report_bundle", "sample_design", "sample_design_v2", "automatic_tree_leaf_fragment", "project_context", "sample_membership", "candidate_evidence"]
] + [("N2", stem) for stem in ["voting_candidate", "cross_matrix_cell_selection", "cross_matrix_candidate"]] + [
    ("T1", "pool_stability"), ("T2", "cross_rule_search"), ("T2", "cross_rule_candidate"),
    ("T3", "report_bundle"), ("T3", "interactive_tree_frontier_group_selection"),
]


@pytest.mark.parametrize("family,stem", _ARTIFACT_CASES, ids=[f"{family}-{stem}" for family, stem in _ARTIFACT_CASES])
def test_production_artifact_bytes_and_hashes(monkeypatch, family, stem):
    outputs = []
    for frozen in (False, True):
        with monkeypatch.context() as patch:
            calls = _patch_family(patch, family, frozen=frozen)
            raw = _artifact_bytes(stem)
            outputs.append((raw, hashlib.sha256(raw).digest()))
            required = [(ref["module"], ref["name"]) for ref in _REFERENCES if ref["family"] == family and ref["module"].endswith("." + stem)]
            assert all(calls[key] > 0 for key in required), calls
    assert outputs[0] == outputs[1]


def _registered_bytes(settings, task):
    from marvis.repositories.task_artifacts import TaskArtifactRepository

    values = {}
    for record in TaskArtifactRepository(settings.db_path).list_for_task(task.id):
        path = Path(record["path"])
        if not path.is_absolute():
            path = Path(settings.tasks_dir) / task.id / path
        raw = path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == record["content_hash"]
        values[record["id"]] = (raw, record["content_hash"])
    return values


def _assert_tool_bytes(monkeypatch, family, stem, settings, task, run, *, replay_changes=None):
    outcomes = []
    for frozen in (False, True):
        with monkeypatch.context() as patch:
            calls = _patch_family(patch, family, frozen=frozen)
            output = run()
            outcomes.append((output, _registered_bytes(settings, task)))
            required = [(ref["module"], ref["name"]) for ref in _REFERENCES if ref["family"] == family and ref["module"].endswith("." + stem)]
            assert all(calls[key] > 0 for key in required), calls
    assert {**outcomes[0][0], **(replay_changes or {})} == outcomes[1][0]
    assert outcomes[0][1] == outcomes[1][1]


@pytest.mark.parametrize("stem", ["dsl_delivery_tools", "sample_design_v2_tools"], ids=lambda stem: "N1-" + stem)
def test_numeric_N1_tool_artifact_bytes_and_replay(monkeypatch, tmp_path, stem):
    if stem == "dsl_delivery_tools":
        from tests import test_strategy_dsl_delivery_tools as fixtures

        fixture = fixtures._runtime_fixture(tmp_path, "approval")
        settings, task = fixture[:2]

        def run():
            return fixtures._run(fixture)[0]
    else:
        from marvis.packs.strategy import sample_design_v2_tools as module
        from tests import test_strategy_sample_design_v2_tool as fixtures

        fixture = fixtures._setup(tmp_path)
        settings, task = fixture["settings"], fixture["task"]

        def run():
            return module.run_materialize_sample_design_v2(fixture["request"], fixture["ctx"], fixture["runtime"])
    _assert_tool_bytes(monkeypatch, "N1", stem, settings, task, run)


def test_numeric_N2_automatic_tree_tool_artifact_bytes_and_replay(monkeypatch, tmp_path):
    from tests import test_strategy_automatic_tree_tool as fixtures

    settings, _runner, _registry, task, _other, dataset, workspace, mapping = fixtures._runtime(tmp_path)
    inputs = fixtures._inputs(dataset, workspace, mapping)
    context = fixtures._tool_context(settings, task)

    def run():
        return fixtures.strategy_tools.tool_build_automatic_tree_candidate(inputs, context)

    _assert_tool_bytes(monkeypatch, "N2", "automatic_tree_tools", settings, task, run)


@pytest.mark.parametrize("family,stem", [
    ("T1", "project_context_tools"), ("T1", "automatic_tree_apply_tools"),
    ("T2", "candidate_asset_tools"),
], ids=lambda value: value)
def test_text_tool_artifact_bytes_and_replay(monkeypatch, tmp_path, family, stem):
    replay_changes = None
    if stem == "project_context_tools":
        from marvis.packs.strategy import project_context_tools as module
        from tests import test_strategy_project_context_tool as fixtures

        fixture = fixtures._setup(tmp_path)
        settings, task = fixture["settings"], fixture["task"]
        replay_changes = {"created": False}

        def run():
            return module.run_materialize_project_context(fixture["request"], fixture["ctx"], fixture["runtime"])
    elif stem == "automatic_tree_apply_tools":
        from tests import test_strategy_automatic_tree_apply_tool as fixtures

        scenario = fixtures.scenario.__wrapped__(tmp_path)
        settings, task = scenario.settings, scenario.task
        replay_changes = {"cached": True}

        def run():
            return fixtures.strategy_tools.tool_apply_automatic_tree(fixtures._inputs(scenario), scenario.ctx)
    else:
        from marvis.packs.strategy import candidate_asset_tools as module
        from tests import test_strategy_candidate_asset_tool as fixtures

        fixture = fixtures._setup(tmp_path)
        settings, task = fixture["settings"], fixture["task"]

        def run():
            return module.run_refine_univariate_candidate(fixture["inputs"], fixture["ctx"], fixture["runtime"])
    _assert_tool_bytes(monkeypatch, family, stem, settings, task, run, replay_changes=replay_changes)


def test_text_T2_authenticated_projection_bytes_and_source_artifacts(monkeypatch, tmp_path):
    from marvis.packs.strategy import candidate_lab_projection as module
    from tests.test_strategy_candidate_lab_api import _searched_candidate_lab_fixture

    fixture = _searched_candidate_lab_fixture(tmp_path)
    outputs = []
    for frozen in (False, True):
        with monkeypatch.context() as patch:
            calls = _patch_family(patch, "T2", frozen=frozen)
            projection = module.build_strategy_candidate_lab_projection(fixture["settings"], fixture["task"].id)
            raw = json.dumps(projection, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            outputs.append((raw, hashlib.sha256(raw).digest(), _registered_bytes(fixture["settings"], fixture["task"])))
            assert calls[(module.__name__, "_text")] > 0
    assert outputs[0] == outputs[1]


def test_text_T3_revision_constructor_preserves_frozen_bytes(monkeypatch):
    from marvis.packs.strategy import interactive_tree_revision_v2 as module
    from tests.test_strategy_interactive_tree_v2_prune import _frozen

    source, _ = _frozen("v2", "automatic_source")
    parent, _ = _frozen("v2", "v2_adjusted")
    expected, expected_bytes = _frozen("v2", "v2_pruned")
    outputs = []
    for frozen in (False, True):
        with monkeypatch.context() as patch:
            calls = _patch_family(patch, "T3", frozen=frozen)
            revision = module.build_pruned_interactive_tree_revision_v2(
                source, node_id=expected["edit"]["node_id"], reason=expected["edit"]["reason"], parent_revision=parent,
            )
            raw = module.canonical_interactive_tree_revision_v2_json(revision, source, parent_revision=parent).encode()
            assert raw == expected_bytes
            outputs.append((raw, hashlib.sha256(raw).digest()))
            assert calls[(module.__name__, "_text")] > 0
    assert outputs[0] == outputs[1]
