from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    shutil.copytree(ROOT / "scripts", root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "tests").mkdir()
    (root / "pytest.ini").write_text("[pytest]\nmarkers =\n    slow: expensive\n", encoding="utf-8")
    return root


def _check(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    for name in ("CHECK_DIFF_RANGE", "PYTEST_ADDOPTS", "PYTEST_SHARD_INDEX", "PYTEST_SHARD_TOTAL"):
        env.pop(name, None)
    env.update(PYTHON=sys.executable, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    return subprocess.run(
        [str(root / "scripts/check"), "--skip-contracts", "--skip-ruff", "--skip-node", "--skip-diff", "--skip-bandit", *args],
        cwd=root, env=env, text=True, capture_output=True, timeout=60,
    )


def test_parallel_check_keeps_file_fixtures_together_and_reports_groups(tmp_path):
    root = _project(tmp_path)
    for letter in "ab":
        (root / f"tests/test_{letter}.py").write_text(
            "from pathlib import Path\nimport pytest\n"
            "@pytest.fixture(scope='module', autouse=True)\n"
            "def once():\n"
            f"    with Path('{letter}.count').open('a') as stream: stream.write('setup\\n')\n"
            "def test_one(): pass\ndef test_two(): pass\n", encoding="utf-8",
        )
    result = _check(root, "--fast", "--jobs", "8")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (root / "a.count").read_text() == "setup\n"
    assert (root / "b.count").read_text() == "setup\n"
    assert "group 1/2" in result.stdout
    assert "group 2/2" in result.stdout
    assert result.stdout.count("2 passed") == 2


def test_parallel_check_propagates_failure_and_prints_the_failed_test(tmp_path):
    root = _project(tmp_path)
    (root / "tests/test_a.py").write_text("def test_good(): pass\n", encoding="utf-8")
    (root / "tests/test_b.py").write_text("def test_deliberate_failure(): assert False\n", encoding="utf-8")
    result = _check(root, "--jobs", "2")
    assert result.returncode == 1
    assert "test_deliberate_failure" in result.stdout
    assert "1 passed" in result.stdout
    assert "1 failed" in result.stdout


def test_parallel_check_preserves_node_selectors_markers_and_keyword_filters(tmp_path):
    root = _project(tmp_path)
    (root / "tests/test_a.py").write_text(
        "import pytest\ndef test_chosen(): pass\ndef test_not_chosen(): assert False\n"
        "@pytest.mark.slow\ndef test_slow_chosen(): assert False\n", encoding="utf-8",
    )
    (root / "tests/test_b.py").write_text(
        "def test_chosen(): pass\ndef test_not_chosen(): assert False\n", encoding="utf-8",
    )
    result = _check(root, "--fast", "--jobs", "2", "--", "-q", "tests/test_a.py::test_chosen", "tests/test_b.py", "-k", "not not_chosen")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("1 passed") == 2


def test_parallel_check_has_no_success_when_collection_fails(tmp_path):
    root = _project(tmp_path)
    (root / "tests/test_a.py").write_text("def invalid syntax\n", encoding="utf-8")
    result = _check(root, "--jobs", "2")
    assert result.returncode != 0
    assert "SyntaxError" in result.stdout


@pytest.mark.parametrize("jobs", ["0", "-1", "abc"])
def test_check_rejects_invalid_job_counts(tmp_path, jobs):
    result = _check(_project(tmp_path), "--jobs", jobs)
    assert result.returncode == 2
    assert "positive integer" in result.stderr


def test_parallel_check_writes_separate_junit_reports(tmp_path):
    root = _project(tmp_path)
    for letter in "ab":
        (root / f"tests/test_{letter}.py").write_text("def test_good(): pass\n", encoding="utf-8")
    result = _check(root, "--jobs", "2", "--", "-q", "--junitxml=result.xml")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (root / "result-group-1.xml").is_file()
    assert (root / "result-group-2.xml").is_file()
    assert not (root / "result.xml").exists()


def test_balanced_groups_use_line_counts_for_unmeasured_files(tmp_path):
    from scripts.test_file_groups import balanced_file_groups

    for letter, count in zip("abc", (10, 9, 1), strict=True):
        (tmp_path / f"test_{letter}.py").write_text("# line\n" * count, encoding="utf-8")
    groups = balanced_file_groups(["test_c.py", "test_a.py", "test_b.py"], 2, root=tmp_path)
    assert groups == [["test_a.py"], ["test_b.py", "test_c.py"]]


def test_parallel_check_limits_workers_to_nonempty_groups(tmp_path):
    root = _project(tmp_path)
    (root / "tests/test_a.py").write_text("def test_one(): pass\n", encoding="utf-8")
    result = _check(root, "--jobs", "8")
    assert result.returncode == 0, result.stdout + result.stderr
    reports = list((root / ".pytest_cache/check-runs").glob("*/summary.json"))
    summary = json.loads(reports[0].read_text())
    assert len(summary["groups"]) == 1
    assert summary["groups"][0]["exit_code"] == 0


@pytest.mark.parametrize("mode,status", [("--affected", 0), ("--affected-full", 1)])
def test_parallel_check_preserves_affected_tiers_and_excludes_unchanged_files(tmp_path, mode, status):
    root = _project(tmp_path)
    changed = root / "tests/test_a.py"
    changed.write_text(
        "import pytest\ndef test_fast(): pass\n"
        "@pytest.mark.slow\ndef test_slow(): assert False\n", encoding="utf-8",
    )
    (root / "tests/test_unrelated.py").write_text("def test_unrelated(): assert False\n", encoding="utf-8")
    (root / ".gitignore").write_text(".pytest_cache/\n__pycache__/\n", encoding="utf-8")
    for command in (
        ["git", "init", "-q"], ["git", "add", "."],
        ["git", "-c", "user.name=MARVIS Tests", "-c", "user.email=tests@example.invalid", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=root, check=True, capture_output=True)
    with changed.open("a", encoding="utf-8") as stream:
        stream.write("# changed\n")
    result = _check(root, mode, "--jobs", "2")
    assert result.returncode == status, result.stdout + result.stderr
    assert "1 passed" in result.stdout
    assert "test_unrelated" not in result.stdout


def test_parallel_check_empty_selection_keeps_pytest_exit_code(tmp_path):
    root = _project(tmp_path)
    (root / "tests/test_a.py").write_text("def test_one(): pass\n", encoding="utf-8")
    result = _check(root, "--jobs", "2", "--", "-k", "does_not_exist")
    assert result.returncode == 5, result.stdout + result.stderr


def test_parallel_check_collect_only_never_executes_a_test(tmp_path):
    root = _project(tmp_path)
    (root / "tests/test_a.py").write_text("def test_one(): assert False\n", encoding="utf-8")
    result = _check(root, "--jobs", "2", "--", "--collect-only", "-q")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "test_one" in result.stdout
    assert not (root / ".pytest_cache/check-runs").exists()


def test_parallel_check_unexpected_empty_worker_is_not_an_empty_initial_selection(tmp_path):
    root = _project(tmp_path)
    (root / "tests/test_a.py").write_text("def test_one(): pass\n", encoding="utf-8")
    (root / "conftest.py").write_text(
        "import os\ndef pytest_collection_modifyitems(items):\n"
        "    if os.getenv('MARVIS_CHECK_SELECTION'): items[:] = []\n", encoding="utf-8",
    )
    result = _check(root, "--jobs", "2")
    # Exit 5 is reserved for the initial empty selection. scripts/check accepts
    # that result in ordinary affected mode; losing a nonempty worker is a fault.
    assert result.returncode == 1, result.stdout + result.stderr
