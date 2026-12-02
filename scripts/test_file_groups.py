"""Shared deterministic, file-sized pytest scheduling for local checks and CI."""

from __future__ import annotations

import csv
import math
from pathlib import Path
from statistics import median
from collections.abc import Iterable


DEFAULT_TIMINGS = Path("docs/reviews/2026-11-11-test-timing-by-file.csv")


def file_for_nodeid(nodeid: str) -> str:
    return nodeid.split("::", 1)[0].replace("\\", "/").removeprefix("./")


def _line_count(path: Path) -> int:
    try:
        with path.open("rb") as stream:
            return max(1, sum(1 for _ in stream))
    except OSError:
        # Virtual/external collectors need a nonzero scheduling weight too.
        return 1


def file_weights(
    files: Iterable[str], *, root: Path, timings: Path = DEFAULT_TIMINGS,
) -> dict[str, float]:
    """Prefer measured seconds; estimate new files from their line counts.

    Convert line counts to seconds using the median measured seconds per line,
    so an unmeasured 100-line file does not outweigh a measured 90-second file
    merely because their input units differ. This is scheduling, not a timing
    guarantee; the actual durations remain in each pytest report.
    """
    paths = sorted(set(files))
    measured: dict[str, float] = {}
    timing_path = root / timings
    if timing_path.is_file():
        with timing_path.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                seconds = float(row["total_seconds"])
                if not math.isfinite(seconds) or seconds < 0:
                    raise ValueError(f"invalid test duration for {row['file']}")
                measured[file_for_nodeid(row["file"])] = seconds
    counts = {path: _line_count(root / path) for path in paths}
    rates = [measured[path] / counts[path] for path in paths if measured.get(path, 0) > 0]
    seconds_per_line = median(rates) if rates else 1.0
    return {
        path: measured.get(path, counts[path] * seconds_per_line)
        for path in paths
    }


def balanced_file_groups(
    files: Iterable[str], total: int, *, root: Path, timings: Path = DEFAULT_TIMINGS,
    fixed_assignments: dict[str, int] | None = None,
) -> list[list[str]]:
    """Longest files first, each assigned to the currently lightest group."""
    if total < 1:
        raise ValueError("total must be at least 1")
    weights = file_weights(files, root=root, timings=timings)
    groups: list[list[str]] = [[] for _ in range(total)]
    loads = [0.0] * total
    assigned = fixed_assignments or {}
    for path in sorted(weights.keys() & assigned.keys()):
        index = assigned[path]
        groups[index].append(path)
        loads[index] += weights[path]
    for path in sorted(weights.keys() - assigned.keys(), key=lambda path: (-weights[path], path)):
        index = min(range(total), key=lambda index: (loads[index], len(groups[index]), index))
        groups[index].append(path)
        loads[index] += weights[path]
    return groups


def repository_test_files(root: Path) -> set[str]:
    """Use the same universe for full and marker-filtered CI invocations."""
    tests = root / "tests"
    return {
        path.relative_to(root).as_posix()
        for pattern in ("test_*.py", "*_test.py")
        for path in tests.rglob(pattern)
    }
