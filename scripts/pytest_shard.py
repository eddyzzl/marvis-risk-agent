"""Deterministically shard collected pytest items for parallel CI jobs.

Load with ``-p scripts.pytest_shard`` and set both ``PYTEST_SHARD_INDEX``
(zero-based) and ``PYTEST_SHARD_TOTAL``. Files stay together and are balanced
using recorded durations (line counts for new files). No test is skipped from
the aggregate matrix, and marker filtering does not change file ownership.
"""

from __future__ import annotations

from collections import defaultdict
import csv
import hashlib
import json
import os
from pathlib import Path

import pytest

from scripts.test_file_groups import (
    DEFAULT_TIMINGS,
    balanced_file_groups,
    file_for_nodeid,
    repository_test_files,
)


def pytest_addoption(parser):
    parser.addoption(
        "--shard-timings", type=Path,
        help="CSV of per-file costs and optional one-based shard_N owners for N runners.",
    )
    parser.addoption("--shard-phase-summary", action="store_true",
                     help="Write aggregate per-file pytest setup, call and teardown seconds to the test log.")


class _FilePhaseTimes:
    def __init__(self):
        self.times = defaultdict(lambda: {"setup": 0.0, "call": 0.0, "teardown": 0.0})

    def pytest_runtest_logreport(self, report):
        filename = file_for_nodeid(report.nodeid)
        if filename.startswith("tests/") and report.when in ("setup", "call", "teardown"):
            self.times[filename][report.when] += report.duration

    def pytest_terminal_summary(self, terminalreporter):
        for filename, phases in sorted(self.times.items()):
            seconds = {phase: round(duration, 4) for phase, duration in phases.items()}
            terminalreporter.write_line("shard_file_seconds " + json.dumps({"file": filename, **seconds}))


def pytest_configure(config):
    if config.getoption("--shard-phase-summary"):
        config.pluginmanager.register(_FilePhaseTimes())


def _recorded_assignments(path: Path, total: int) -> dict[str, int]:
    owners = {}
    column = f"shard_{total}"
    labels = {str(i) for i in range(1, total + 1)}
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream)
        if column not in (rows.fieldnames or ()):
            return owners
        for row in rows:
            filename = file_for_nodeid(row["file"])
            label = row[column]
            if filename in owners or label not in labels:
                raise pytest.UsageError(f"Invalid {column} assignment for {filename}: {label}")
            owners[filename] = int(label) - 1
    return owners


def shard_for_nodeid(nodeid: str, total: int) -> int:
    """Stable file-based fallback for external/virtual pytest collectors."""
    if total < 1:
        raise ValueError("total must be at least 1")
    digest = hashlib.blake2b(
        file_for_nodeid(nodeid).encode("utf-8"),
        digest_size=8,
        person=b"marvis-ci",
    ).digest()
    return int.from_bytes(digest, "big") % total


def shard_config() -> tuple[int, int] | None:
    raw_index = os.getenv("PYTEST_SHARD_INDEX")
    raw_total = os.getenv("PYTEST_SHARD_TOTAL")
    if raw_index is None and raw_total is None:
        return None
    if raw_index is None or raw_total is None:
        raise pytest.UsageError(
            "PYTEST_SHARD_INDEX and PYTEST_SHARD_TOTAL must be set together"
        )
    try:
        index = int(raw_index)
        total = int(raw_total)
    except ValueError as exc:
        raise pytest.UsageError("pytest shard values must be integers") from exc
    if total < 1 or index < 0 or index >= total:
        raise pytest.UsageError(
            "pytest shard requires total >= 1 and 0 <= index < total"
        )
    return index, total


def pytest_collection_modifyitems(config, items) -> None:
    resolved = shard_config()
    if resolved is None:
        return
    index, total = resolved
    root = Path(config.rootpath)
    timings = DEFAULT_TIMINGS
    owners = {}
    if override := config.getoption("--shard-timings"):
        timings = override
        if not (root / timings).is_file():
            raise pytest.UsageError(f"Missing shard timing file: {timings}")
        owners = _recorded_assignments(root / timings, total)
    groups = balanced_file_groups(repository_test_files(root), total, root=root,
                                  timings=timings, fixed_assignments=owners)
    assignments = {filename: shard for shard, files in enumerate(groups) for filename in files}

    def assigned_shard(item):
        filename = file_for_nodeid(item.nodeid)
        return assignments.get(filename, shard_for_nodeid(item.nodeid, total))

    selected = [
        item
        for item in items
        if assigned_shard(item) == index
    ]
    deselected = [
        item
        for item in items
        if assigned_shard(item) != index
    ]
    if deselected:
        config.hook.pytest_deselected(items=deselected)
    items[:] = selected


__all__ = ["shard_config", "shard_for_nodeid"]
