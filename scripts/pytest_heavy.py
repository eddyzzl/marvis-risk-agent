"""Mark exact measured cases as heavy without changing CI's fast-tier coverage.

The historical catalog retains its legacy family matches. The dated supplement
adds only exact nodeids passing in five seconds or more in all three recorded
runs. CI fast retains both sets.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path, PurePosixPath

import pytest

CATALOG_RELATIVE_PATH = Path("docs/reviews/2026-11-11-test-timing-slow-tests.csv")
REPEAT_CATALOG_RELATIVE_PATH = Path("docs/reviews/2026-12-02-test-timing-repeat-heavy.csv")
REPEAT_DURATION_COLUMNS = ("full_5f221053_seconds", "full_afe8b5d5_seconds", "daily_afe8b5d5_seconds")


def load_heavy_catalog(path: Path, *, duration_columns: tuple[str, ...] = ("seconds",)) -> dict[str, float]:
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = [*duration_columns, "nodeid"]
        if reader.fieldnames != columns:
            raise ValueError(f"heavy catalog requires {','.join(columns)} columns")
        catalog = {}
        for row in reader:
            nodeid = row.get("nodeid") or ""
            filename, separator, case = nodeid.partition("::")
            parts = PurePosixPath(filename).parts
            if (not separator or not case or not filename.startswith("tests/")
                    or not filename.endswith(".py") or ".." in parts or "\\" in filename):
                raise ValueError(f"invalid heavy catalog nodeid: {nodeid!r}")
            durations = [float(row[key]) for key in duration_columns]
            if any(not math.isfinite(value) or value < 5 for value in durations):
                raise ValueError(f"invalid heavy catalog duration for {nodeid}")
            if nodeid in catalog:
                raise ValueError(f"duplicate heavy catalog nodeid: {nodeid}")
            catalog[nodeid] = min(durations)
    return catalog


def heavy_catalog_key(nodeid: str, catalog: dict[str, float]) -> str | None:
    filename, separator, case = nodeid.partition("::")
    normalized = filename.replace("\\", "/") + separator + case
    if normalized in catalog:
        return normalized
    # A formerly unparameterized measured case may later gain parameters.
    # Explicit parameter rows in the catalog still match only that parameter.
    family = normalized.split("[", 1)[0]
    return family if family in catalog else None


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    # Must precede pytest's -m filtering and optional CI shard selection.
    try:
        root = Path(config.rootpath)
        catalog = load_heavy_catalog(root / CATALOG_RELATIVE_PATH)
        repeated = load_heavy_catalog(root / REPEAT_CATALOG_RELATIVE_PATH, duration_columns=REPEAT_DURATION_COLUMNS)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise pytest.UsageError(f"cannot load reviewed heavy-test catalog: {exc}") from exc
    for item in items:
        if item.nodeid in repeated or heavy_catalog_key(item.nodeid, catalog) is not None:
            item.add_marker(pytest.mark.heavy)
