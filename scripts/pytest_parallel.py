"""Private pytest hooks used by ``scripts.parallel_pytest``.

The parent first collects the user's exact selection. Each worker gets the
selected node ids for whole files through a manifest, keeping the original
pytest options without reimplementing pytest's argument parser.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session):
    manifest = os.environ.get("MARVIS_CHECK_SELECTION")
    if manifest:
        session.config.args = json.loads(Path(manifest).read_text(encoding="utf-8"))


def pytest_sessionfinish(session, exitstatus):
    output = os.environ.get("MARVIS_CHECK_COLLECTION")
    if output and exitstatus in (0, 5):
        Path(output).write_text(
            json.dumps([item.nodeid for item in session.items], ensure_ascii=False),
            encoding="utf-8",
        )
