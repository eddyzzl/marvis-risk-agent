"""Daily-only heavy filtering preserves CI coverage and real failure exits."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts.pytest_heavy import (
    CATALOG_RELATIVE_PATH, REPEAT_CATALOG_RELATIVE_PATH, REPEAT_DURATION_COLUMNS,
    heavy_catalog_key, load_heavy_catalog,
)

ROOT = Path(__file__).resolve().parents[1]
FAST = "not slow and not e2e and not llm and not pmml_runtime"


def test_reviewed_catalog_marks_exact_parameter_cases_and_preserves_durations():
    catalog = load_heavy_catalog(ROOT / CATALOG_RELATIVE_PATH)
    repeated = load_heavy_catalog(ROOT / REPEAT_CATALOG_RELATIVE_PATH, duration_columns=REPEAT_DURATION_COLUMNS)
    assert len(repeated) == 62
    assert all(heavy_catalog_key(nodeid, catalog) is None for nodeid in repeated)
    assert len(catalog) == 487
    assert all(seconds >= 5 for seconds in catalog.values())
    assert catalog["tests/test_runtime_workflow_families.py::test_portfolio_and_vintage_real_runtime_journeys"] == 73.5


def test_catalog_matching_preserves_escaped_parameter_ids_and_old_case_families():
    escaped = r"tests/test_sample.py::test_value[\u4e2d\u6587]"
    catalog = {escaped: 6., "tests/test_sample.py::test_old": 8.}
    assert heavy_catalog_key(escaped, catalog) == escaped
    assert heavy_catalog_key(r"tests\test_sample.py::test_value[\u4e2d\u6587]", catalog) == escaped
    assert heavy_catalog_key("tests/test_sample.py::test_value[other]", catalog) is None
    assert heavy_catalog_key("tests/test_sample.py::test_old[new-param]", catalog) == "tests/test_sample.py::test_old"


@pytest.mark.parametrize("body", [
    "seconds,nodeid\n6,tests/test_x.py::test_x\n7,tests/test_x.py::test_x\n",
    "seconds,nodeid\nnan,tests/test_x.py::test_x\n",
    "seconds,nodeid\n4,tests/test_x.py::test_x\n",
    "seconds,nodeid\n6,../tests/test_x.py::test_x\n",
    "seconds,nodeid\n6,tests/test_x.py\n",
    "nodeid,other\ntests/test_x.py::test_x,6\n",
])
def test_invalid_timing_catalog_fails_explicitly(tmp_path, body):
    catalog = tmp_path / "catalog.csv"
    catalog.write_text(body)
    with pytest.raises(ValueError):
        load_heavy_catalog(catalog)


def _project(tmp_path):
    root = tmp_path / "project"
    (root / "tests").mkdir(parents=True)
    (root / "marvis").mkdir()
    shutil.copytree(ROOT / "scripts", root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "marvis/__init__.py").write_text("")
    (root / "marvis/core.py").write_text("VALUE = 1\n")
    (root / "tests/conftest.py").write_text('pytest_plugins = ("scripts.pytest_heavy",)\n')
    (root / "pytest.ini").write_text("[pytest]\naddopts = --strict-markers\nmarkers =\n"
        "    heavy: measured expensive case retained in CI\n    slow: slow\n    e2e: e2e\n"
        "    llm: llm\n    pmml_runtime: pmml_runtime\n")
    (root / "tests/test_core.py").write_text(
        "import marvis.core\nimport pytest\n"
        "def test_light(): assert marvis.core.VALUE == 2\n"
        "@pytest.mark.parametrize('case', [0, 1])\n"
        "def test_measured(case): assert case != 0, 'intentional heavy failure'\n"
        "@pytest.mark.parametrize('label', ['中文'])\n"
        "def test_unicode(label): assert label\n")
    (root / "tests/test_other.py").write_text("import marvis.core\ndef test_other(): assert marvis.core.VALUE == 2\n")
    catalog = root / CATALOG_RELATIVE_PATH
    catalog.parent.mkdir(parents=True)
    catalog.write_text("seconds,nodeid\n6.1,tests/test_core.py::test_measured[0]\n"
                      r"6.5,tests/test_core.py::test_unicode[\u4e2d\u6587]" + "\n")
    repeated = root / REPEAT_CATALOG_RELATIVE_PATH
    repeated.write_text(",".join((*REPEAT_DURATION_COLUMNS, "nodeid")) + "\n"
                        "5.0,5.1,5.2,tests/test_core.py::test_measured\n"
                        "7.0,8.0,6.0,tests/test_other.py::test_other\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "baseline"], cwd=root, check=True)
    (root / "marvis/core.py").write_text("VALUE = 2\n")
    return root


def _env():
    env = os.environ.copy()
    for key in ("CHECK_DIFF_RANGE", "PYTEST_ADDOPTS", "PYTEST_SHARD_INDEX", "PYTEST_SHARD_TOTAL"):
        env.pop(key, None)
    env.update(PYTHON=sys.executable, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    return env


def _check(root, *args):
    return subprocess.run([str(root / "scripts/check"), "--skip-contracts", "--skip-ruff", "--skip-node", "--skip-diff",
                           "--skip-bandit", *args], cwd=root, env=_env(), capture_output=True, text=True, timeout=60)


def _collected(root, *args):
    result = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", *args],
                            cwd=root, env=_env(), capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return {line for line in result.stdout.splitlines() if line.startswith("tests/") and "::" in line}


def test_collection_is_unchanged_for_ci_and_only_exact_heavy_parameter_is_filtered(tmp_path):
    root = _project(tmp_path)
    before = _collected(root, "-p", "no:scripts.pytest_heavy", "-m", FAST)
    ci_fast = _collected(root, "-m", FAST)
    daily = _collected(root, "-m", FAST + " and not heavy")
    full = _collected(root)
    assert before == ci_fast == full
    assert len(full) == 5
    assert daily == full - {
        "tests/test_core.py::test_measured[0]", r"tests/test_core.py::test_unicode[\u4e2d\u6587]",
        "tests/test_other.py::test_other",
    }
    assert "tests/test_core.py::test_measured[1]" in daily


@pytest.mark.parametrize("jobs", [1, 2])
def test_only_daily_affected_skips_heavy_and_other_modes_propagate_its_failure(tmp_path, jobs):
    root = _project(tmp_path)
    daily = _check(root, "--affected", "--jobs", str(jobs))
    assert daily.returncode == 0, daily.stdout + daily.stderr
    assert "intentional heavy failure" not in daily.stdout
    for mode in ("--fast", "--affected-full"):
        result = _check(root, mode, "--jobs", str(jobs))
        assert result.returncode == 1, result.stdout + result.stderr
        assert "intentional heavy failure" in result.stdout


def test_uncertain_mapping_still_excludes_heavy_only_for_daily_mode(tmp_path):
    root = _project(tmp_path)
    (root / "pytest.ini").write_text((root / "pytest.ini").read_text() + "\n# shared configuration changed\n")
    daily = _check(root, "--affected")
    full = _check(root, "--affected-full")
    assert "mapping uncertain" in daily.stderr
    assert daily.returncode == 0, daily.stdout + daily.stderr
    assert full.returncode == 1 and "intentional heavy failure" in full.stdout
