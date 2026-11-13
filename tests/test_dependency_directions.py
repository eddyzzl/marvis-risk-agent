"""Low-level LLM and deterministic Plugin code cannot depend on the Agent/UI."""

from __future__ import annotations

import ast
from importlib.util import resolve_name
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def _imports(path: Path):
    package = ".".join(path.relative_to(ROOT).with_suffix("").parts[:-1])
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            module = resolve_name(module, package) if node.level else module
            yield module
            for alias in node.names:
                yield module + "." + alias.name
        elif isinstance(node, ast.Call) and node.args:
            name = (
                node.func.id
                if isinstance(node.func, ast.Name)
                else (node.func.attr if isinstance(node.func, ast.Attribute) else "")
            )
            if name in {"import_module", "__import__"}:
                argument = node.args[0]
                if isinstance(argument, ast.Constant) and isinstance(
                    argument.value, str
                ):
                    yield argument.value


def test_deterministic_packs_do_not_import_agent_or_http_layers():
    violations = [
        f"{path.relative_to(ROOT)}: {module}"
        for path in (ROOT / "marvis/packs").rglob("*.py")
        for module in _imports(path)
        if module == "marvis.agent"
        or module.startswith("marvis.agent.")
        or module == "marvis.routers"
        or module.startswith("marvis.routers.")
    ]
    assert not violations, "\n".join(violations)


def test_llm_transport_and_json_do_not_import_agent_layer():
    for name in ("llm_client.py", "llm_json.py", "llm_prompts.py"):
        path = ROOT / "marvis" / name
        assert not [
            module
            for module in _imports(path)
            if module == "marvis.agent" or module.startswith("marvis.agent.")
        ]


def test_report_plugin_and_transport_import_without_loading_upper_layers():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import importlib.abc
import sys

class NoUpperLayers(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == name or fullname.startswith(name + ".")
               for name in ("marvis.agent", "marvis.routers")):
            raise AssertionError("forbidden import: " + fullname)

sys.meta_path.insert(0, NoUpperLayers())
import marvis.packs.strategy.asset_stability_report_service
import marvis.llm_client
""",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_prompt_workflow_ids_match_the_executable_catalog():
    from marvis.agent.strategy_workflows import FRESH_STANDARD_STRATEGY_WORKFLOWS
    from marvis.strategy_workflow_ids import (
        FRESH_STANDARD_STRATEGY_WORKFLOWS as prompt_ids,
    )

    assert prompt_ids == FRESH_STANDARD_STRATEGY_WORKFLOWS
