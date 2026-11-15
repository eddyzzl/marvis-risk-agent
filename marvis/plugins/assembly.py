"""Shared trusted Tool runtime for HTTP and independent operations workers."""

from dataclasses import dataclass
from pathlib import Path
import sys

from marvis.execution_environment import load_execution_environment
from marvis.governance.service import GovernanceService
from marvis.plugins.loader import load_builtin_packs, sync_builtin_packs
from marvis.plugins.registry import PluginRegistry, ToolRegistry
from marvis.plugins.runner import ToolRunner
from marvis.repositories.plugins import PluginRepository
from marvis.repositories.plans import PlanRepository
from marvis.repositories.strategy import StrategyRepository
from marvis.task_environment import task_python_resolver


@dataclass(frozen=True)
class ToolRuntime:
    plugin_repo: PluginRepository
    plugin_registry: PluginRegistry
    tool_registry: ToolRegistry
    plan_repo: PlanRepository
    governance_service: GovernanceService
    tool_runner: ToolRunner
    python_executable: str
    rss_memory_limit_mb: int | None


def build_tool_runtime(settings, governance_repo) -> ToolRuntime:
    plugin_repo = PluginRepository(settings.db_path)
    plugin_registry = PluginRegistry(plugin_repo)
    packs_root = Path(__file__).resolve().parent.parent / "packs"
    sync_builtin_packs(plugin_repo, packs_root)
    plugin_registry.load_from_db()
    load_builtin_packs(plugin_registry, packs_root)
    tool_registry = ToolRegistry(plugin_registry)
    plan_repo = PlanRepository(settings.db_path)
    governance_service = GovernanceService(
        plan_repo=plan_repo,
        tool_registry=tool_registry,
        strategy_repo=StrategyRepository(settings.db_path),
        governance_repo=governance_repo,
    )
    environment = load_execution_environment(settings.workspace)
    python_executable = environment.python_executable or sys.executable
    tool_runner = ToolRunner(
        tool_registry,
        plugin_repo,
        python_executable=python_executable,
        datasets_root=settings.datasets_dir,
        workspace=settings.workspace,
        plugin_paths=[settings.plugins_dir],
        rss_memory_limit_mb=environment.rss_memory_limit_mb,
        governance=governance_repo,
        binding_resolver=governance_service,
        task_python_resolver=task_python_resolver(settings.tasks_dir),
    )
    return ToolRuntime(
        plugin_repo, plugin_registry, tool_registry, plan_repo,
        governance_service, tool_runner, python_executable,
        environment.rss_memory_limit_mb,
    )
