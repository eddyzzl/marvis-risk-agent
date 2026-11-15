"""Named status-module bindings for existing isolated frontend consumers."""

import json
from pathlib import Path


def workbench_status_fixture(names: str, *, options: str = "") -> str:
    module = (Path(__file__).parent / "js/workbench-status-fixture.mjs").as_uri()
    return (
        f"const {{createWorkbenchStatusFixture}} = await import({json.dumps(module)});\n"
        f"const {{{names}}} = await createWorkbenchStatusFixture(taskSession, {{{options}}});"
    )
