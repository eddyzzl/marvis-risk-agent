"""Deterministically shard collected pytest items for parallel CI jobs.

Load with ``-p scripts.pytest_shard`` and set both ``PYTEST_SHARD_INDEX``
(zero-based) and ``PYTEST_SHARD_TOTAL``. Files stay together and are balanced
using recorded durations (line counts for new files). No test is skipped from
the aggregate matrix, and marker filtering does not change file ownership.
"""

from __future__ import annotations

import hashlib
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
        help="CSV of per-file scheduling costs, relative to the repository root.",
    )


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
    if override := config.getoption("--shard-timings"):
        timings = override
        if not (root / timings).is_file():
            raise pytest.UsageError(f"Missing shard timing file: {timings}")
    groups = balanced_file_groups(repository_test_files(root), total, root=root, timings=timings)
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
