"""Differential checks against the frozen pre-S3 strategy helper contracts."""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import hashlib
import importlib
import inspect
import json
from numbers import Real
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
import unicodedata

import numpy as np
import pandas as pd
import pytest


_FROZEN = json.loads(
    (Path(__file__).parent / "fixtures/strategy_helpers_before_s3.json").read_text()
)
_MODULE_REFERENCES = defaultdict(list)
for _reference in _FROZEN["references"]:
    _MODULE_REFERENCES[_reference["module"]].append(_reference)


@lru_cache(maxsize=None)
def _old_namespace(module_name):
    module = importlib.import_module(f"marvis.packs.strategy.{module_name}")
    namespace = dict(vars(module))
    namespace.update(unicodedata=unicodedata, Real=Real, json=json)
    # Compile every changed helper into one namespace so old wrappers call their
    # old siblings, not the new shared implementation.
    for reference in _MODULE_REFERENCES[module_name]:
        source = (
            "from __future__ import annotations\n"
            + _FROZEN["sources"][reference["source"]]
        )
        exec(compile(source, "<frozen-strategy-helper>", "exec"), namespace)
    return namespace


def _exception_signature(exc):
    if exc is None:
        return None
    return (
        type(exc),
        str(exc),
        _exception_signature(exc.__cause__),
        exc.__suppress_context__,
    )


def _outcome(function, arguments, *, keywords=False):
    try:
        if keywords:
            parameters = list(inspect.signature(function).parameters)
            value = function(**dict(zip(parameters, arguments, strict=True)))
        else:
            value = function(*arguments)
    except Exception as exc:
        return ("error", _exception_signature(exc))
    return ("value", type(value), repr(value))


def _values():
    return [
        None,
        True,
        False,
        0,
        1,
        -1,
        1.5,
        float("nan"),
        float("inf"),
        np.int64(1),
        np.int64(-1),
        np.bool_(True),
        "",
        " ",
        "中文",
        " 中文 ",
        "a\x00b",
        "e\u0301",
        "é",
        "a" * 64,
        "A" * 64,
        "a" * 63,
        "a" * 64 + "\n",
        ".",
        "..",
        "a/b",
        "a\\b",
        b"abc",
        [],
        [None],
        {},
        {"a": 1},
        {1: "a"},
        MappingProxyType({"a": 1}),
        np.array([]),
        np.array([1]),
        np.array([None]),
        np.array([1, None]),
        pd.NA,
        pd.NaT,
        pd.Series([1, None]),
        {"nested": [None, "中文", 1.5]},
        {"value": float("nan")},
        {"value": (1, 2)},
    ]


def _arguments(name):
    if name in {"_canonical_object", "_canonical_json_object", "_json_object"}:
        cycle = {}
        cycle["self"] = cycle
        deep = None
        for _ in range(1200):
            deep = {"next": deep}
        return [
            (value, "输入") for value in [*_values(), cycle, deep, {"text": "\ud800"}]
        ]
    if name == "_require_file_content_hash":
        path = Path(__file__)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return [
            (path, digest, "内容不匹配"),
            (path, "0" * 64, "内容不匹配"),
            (path, None, "内容不匹配"),
            (path.with_suffix(".missing"), digest, "文件不可读"),
            (None, digest, "文件不可读"),
        ]
    if name in {"_file_identity", "_stat_identity"}:
        return [
            (
                SimpleNamespace(
                    st_dev=1,
                    st_ino=2,
                    st_mode=0o100644,
                    st_size=3,
                    st_mtime_ns=4,
                    st_ctime_ns=5,
                ),
            ),
            (
                SimpleNamespace(
                    st_dev="1",
                    st_ino="2",
                    st_mode=0o100644,
                    st_size="3",
                    st_mtime_ns="4",
                    st_ctime_ns="5",
                ),
            ),
            (SimpleNamespace(st_dev="invalid", st_ino=2),),
            (None,),
        ]
    if name in {"_exact_fields", "_require_exact_fields"}:
        return [
            (value, frozenset({"a", "b"}), "输入")
            for value in (
                {"a": 1, "b": 2},
                {"a": 1},
                {"x": 1},
                {},
                {1: "a"},
                {1: "a", "x": 2},
                None,
                ["a", "b"],
                MappingProxyType({"a": 1}),
            )
        ]
    if name == "_assert_columns":
        return [
            (pd.DataFrame(columns=columns), requested)
            for columns, requested in [
                (["a", "b"], ["b", "a"]),
                (["a"], ["b", "b", "c"]),
                ([], []),
                ([1], ["a"]),
                ([], [1]),
            ]
        ]
    if name in {
        "_optional_str",
        "_is_missing_scalar",
        "_is_missing",
        "_g",
        "_numeric_literal",
        "_reject_json_constant",
    }:
        return [(value,) for value in _values()]
    if name == "_path_sort_key":
        return [(value,) for value in ([], ["left", "right", "other"], "left", None)]
    if name == "_matches_hash":
        return [
            (value, expected)
            for value in _values()
            for expected in ("a" * 64, "b" * 64, "中文", None)
        ]
    return [(value, "输入") for value in _values()]


_CASES = [
    pytest.param(
        reference,
        arguments,
        keywords,
        id=f"{reference['module']}.{reference['name']}-{index}-{'kw' if keywords else 'pos'}",
    )
    for reference in _FROZEN["references"]
    for index, arguments in enumerate(_arguments(reference["name"]))
    for keywords in (False, True)
]


@pytest.mark.parametrize("reference,arguments,keywords", _CASES)
def test_shared_helpers_preserve_frozen_contract(reference, arguments, keywords):
    module = importlib.import_module(f"marvis.packs.strategy.{reference['module']}")
    old = _old_namespace(reference["module"])[reference["name"]]
    current = getattr(module, reference["name"])
    assert _outcome(current, arguments, keywords=keywords) == _outcome(
        old, arguments, keywords=keywords
    )


@pytest.mark.parametrize(
    "module_name,name",
    [
        ("impact_cube_binding", "_canonical_object"),
        ("report_bundle_tools", "_canonical_object"),
        ("automatic_tree_leaf_tools", "_canonical_json_object"),
        ("interactive_tree_tools", "_canonical_json_object"),
    ],
)
@pytest.mark.parametrize(
    "error_type", [TypeError, ValueError, RecursionError, MemoryError]
)
def test_json_wrappers_preserve_caller_encoder_errors(
    monkeypatch, module_name, name, error_type
):
    module = importlib.import_module(f"marvis.packs.strategy.{module_name}")
    namespace = dict(_old_namespace(module_name))

    def failing_encoder(value):
        raise error_type("调用方编码器失败")

    namespace["_canonical_json"] = failing_encoder
    reference = next(
        ref for ref in _MODULE_REFERENCES[module_name] if ref["name"] == name
    )
    exec(
        compile(
            "from __future__ import annotations\n"
            + _FROZEN["sources"][reference["source"]],
            "<frozen-strategy-helper>",
            "exec",
        ),
        namespace,
    )
    monkeypatch.setattr(module, "_canonical_json", failing_encoder)
    assert _outcome(getattr(module, name), ({"a": 1}, "输入")) == _outcome(
        namespace[name], ({"a": 1}, "输入")
    )
