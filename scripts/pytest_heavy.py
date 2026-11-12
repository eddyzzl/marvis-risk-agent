"""Mark exact measured cases as heavy without changing CI's fast-tier coverage.

The reviewed CSV is the sole catalog. Its timings are rounded to tenths, so
listed 5.0-second cases belong to the measured >=5-second tier too. This marker
does not imply ``slow`` and never deselects tests by itself.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path, PurePosixPath

import pytest

CATALOG_RELATIVE_PATH = Path("docs/reviews/2026-11-11-test-timing-slow-tests.csv")


def load_heavy_catalog(path: Path) -> dict[str, float]:
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["seconds", "nodeid"]:
            raise ValueError("heavy catalog requires seconds,nodeid columns")
        catalog = {}
        for row in reader:
            nodeid = row.get("nodeid") or ""
            filename, separator, case = nodeid.partition("::")
            parts = PurePosixPath(filename).parts
            if (not separator or not case or not filename.startswith("tests/")
                    or not filename.endswith(".py") or ".." in parts or "\\" in filename):
                raise ValueError(f"invalid heavy catalog nodeid: {nodeid!r}")
            seconds = float(row["seconds"])
            if not math.isfinite(seconds) or seconds < 5:
                raise ValueError(f"invalid heavy catalog duration for {nodeid}")
            if nodeid in catalog:
                raise ValueError(f"duplicate heavy catalog nodeid: {nodeid}")
            catalog[nodeid] = seconds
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
        catalog = load_heavy_catalog(Path(config.rootpath) / CATALOG_RELATIVE_PATH)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise pytest.UsageError(f"cannot load reviewed heavy-test catalog: {exc}") from exc
    for item in items:
        if heavy_catalog_key(item.nodeid, catalog) is not None:
            item.add_marker(pytest.mark.heavy)
