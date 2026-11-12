from __future__ import annotations

import inspect
import logging
import threading
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from marvis.canonical_results import CANONICAL_RESULT_TOOLS
from marvis.governance.errors import AuthorizationError
from marvis.feature.screen_fit_gate import is_full_fit_screen
from marvis.job_cancellation import JobCancelled
from marvis.llm_client import LLMBudgetStop, llm_review_budget
from marvis.orchestrator.capability import CapabilityTier, resolve_tier
from marvis.orchestrator.context.observation import summarize_failure, summarize_output
from marvis.orchestrator.contracts import (
    Plan,
    PlanStatus,
    PlanStep,
    StepStatus,
)
from marvis.orchestrator.errors import RefResolutionError
from marvis.orchestrator.evidence import (
    artifact_bindings as _artifact_bindings,
    artifact_refs as _artifact_refs,
    dataset_refs as _dataset_refs,
    payload_hash as _payload_hash,
    result_dataset_ids,
)
from marvis.llm_client import LLMClientError
from marvis.llm_settings import LLMSettingsError
from marvis.plugins.errors import SchemaValidationError
from marvis.plugins.schema_validation import validate_against_schema
from marvis.orchestrator.planner import PlanningError, ReplanError
from marvis.orchestrator.plan_recovery import PlanStepRecovery
from marvis.orchestrator.completion import (
    CompletionError, complete_step, complete_workflow,
    pending_workflow_completion, prepare_workflow_completion,
)
from marvis.orchestrator.references import parse_step_output_ref
from marvis.orchestrator.reviewer import FinalReview
from marvis.orchestrator.safety import is_safety_step
from marvis.plugins.manifest import manifest_to_dict
from marvis.plugins.invocation import retry_safe_invocation, valid_invocation_contract
from marvis.plugins.runner import ToolResult
from marvis.repositories.datasets import DatasetRepository
from marvis.repositories.tasks import TaskRepository
from marvis.process_timing import timed
from marvis.state_machine import ConflictError


MAX_STEP_RETRIES = 1
logger = logging.getLogger(__name__)
NO_PROGRESS_WINDOW = 4
NO_PROGRESS_THRESHOLD = 2
_DETERMINISTIC_TEMPLATE_IDS = frozenset(
    {
        "risk_analysis_report",
        "strategy_project_context",
        "strategy_roll_rate_analysis",
    }
)


class PreflightCheckError(RuntimeError):
    """An admission checker failed before tool dispatch."""


def _accepts_progress_callback(invoke) -> bool:
    """Keep lightweight test/custom runners source-compatible."""

    try:
        parameters = inspect.signature(invoke).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name == "progress_callback"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def _accepts_cancellation_check(invoke) -> bool:
    """Keep lightweight test/custom runners source-compatible."""

    try:
        parameters = inspect.signature(invoke).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name == "cancellation_check"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def _accepts_invocation_id(invoke) -> bool:
    """Keep custom runners compatible while recognizing signed runners."""

    try:
        parameters = inspect.signature(invoke).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name == "invocation_id"
        for parameter in parameters
    )


def _tool_progress_content(progress: dict, *, status: str) -> str:
    if progress.get('kind') == 'strategy_candidate_search':
        state = progress.get('state')
        label = ('策略搜索已暂停，检查点已保存' if state == 'paused' else
                 '策略搜索已取消，已保留已完成进度' if state == 'cancelled' else
                 '策略搜索已完成' if status == 'succeeded' else
                 '策略搜索执行失败，已保留最后进度' if status == 'failed' else '策略搜索正在计算')
        return f"{label}：{progress.get('completed_candidates', 0)}/{progress.get('total_candidates', '?')} 候选。"
    labels = {
        "running": "模型调参正在执行",
        "succeeded": "模型调参已完成",
        "failed": "模型调参执行失败，已保留最后进度",
        "cancelled": "模型调参已取消，已保留最后进度",
        "interrupted": "模型调参已中断，已保留最后进度",
    }
    details = []
    algorithm = str(progress.get("algorithm") or "").strip()
    if algorithm:
        details.append(algorithm)
    trial = progress.get("trial")
    trial_total = progress.get("trial_total")
    if trial is not None or trial_total is not None:
        details.append(f"当前轮次 {trial or 0}/{trial_total or '?'}")
    completed = progress.get("completed_trials")
    total = progress.get("total_trials")
    if completed is not None or total is not None:
        details.append(f"总进度 {completed or 0}/{total or '?'}")
    prefix = labels.get(status, labels["running"])
    return f"{prefix}：{'，'.join(details)}。" if details else f"{prefix}。"


class _ToolProgressPublisher:
    """Mirror one tool run into the run ledger and one stable timeline message."""

    def __init__(
        self,
        *,
        plan_repo,
        task_repo,
        fallback_task_repo,
        task_id: str,
        plan_id: str,
        step_id: str,
        run_id: str,
    ):
        self._plan_repo = plan_repo
        self._task_repo = task_repo
        self._fallback_task_repo = fallback_task_repo
        self._task_id = task_id
        self._plan_id = plan_id
        self._step_id = step_id
        self._run_id = run_id
        self._message_id: str | None = None
        self._last_progress: dict | None = None
        self._closed = False
        self._lock = threading.Lock()

    def publish(self, payload: dict) -> None:
        if not isinstance(payload, dict):
            return
        snapshot = dict(payload)
        with self._lock:
            if self._closed:
                return
            self._last_progress = snapshot
            try:
                self._plan_repo.update_step_run_progress(self._run_id, snapshot)
            except Exception as exc:
                # Progress is observability, never a reason to fail the tool.
                logger.debug("step_progress_persistence_failed error_type=%s", type(exc).__name__)
            self._write_message(snapshot, status="running", streaming=True)

    def flush(self) -> None:
        """Wait for an in-flight watcher callback before the run is finalized."""

        with self._lock:
            return

    def finish(self, status: str) -> None:
        with self._lock:
            if self._closed:
                return
            if self._last_progress is None:
                self._closed = True
                return
            status = self._terminal_status(status)
            # A transient SQLite lock must not leave a completed run presented
            # as permanently streaming. Both attempts remain best-effort.
            for _attempt in range(3):
                if self._write_message(
                    self._last_progress,
                    status=status,
                    streaming=False,
                ):
                    break
            self._closed = True

    def _terminal_status(self, fallback: str) -> str:
        if fallback == "cancelled":
            return fallback
        try:
            plan = self._plan_repo.load_plan(self._plan_id)
        except Exception as exc:
            logger.debug("progress_terminal_lookup_failed error_type=%s", type(exc).__name__)
            return fallback
        return "cancelled" if plan.status == PlanStatus.CANCELLED else fallback

    def _write_message(
        self,
        progress: dict,
        *,
        status: str,
        streaming: bool,
    ) -> bool:
        repositories = [
            repository
            for repository in (self._task_repo, self._fallback_task_repo)
            if repository is not None
        ]
        if not repositories:
            return False
        metadata = {
            "kind": "tool_progress",
            "plan_id": self._plan_id,
            "step_id": self._step_id,
            "run_id": self._run_id,
            "status": status,
            "streaming": streaming,
            "progress": progress,
            "progress_updated_at": datetime.now(UTC).isoformat(),
        }
        content = _tool_progress_content(progress, status=status)
        for repository in repositories:
            try:
                if self._message_id is None:
                    message = repository.add_agent_message(
                        self._task_id,
                        role="assistant",
                        stage="chat",
                        content=content,
                        metadata=metadata,
                    )
                    message_id = (
                        message.get("id") if isinstance(message, dict) else None
                    )
                    if message_id:
                        self._message_id = str(message_id)
                        return True
                    continue
                repository.update_agent_message(
                    self._message_id,
                    content=content,
                    metadata=metadata,
                )
                return True
            except Exception as exc:
                # Conversation persistence is best-effort and must not change
                # the deterministic result. Try the canonical repository next.
                logger.debug("progress_message_persistence_failed error_type=%s", type(exc).__name__)
                continue
        return False


@dataclass
class ExecutionResult:
    plan_id: str
    status: PlanStatus
    summary_ref: str | None
    final_review: FinalReview | None


class PlanExecutor:
    def __init__(
        self,
        plan_repo,
        tool_runner,
        reviewer,
        subagent_dispatcher,
        hook_dispatcher,
        harness_state,
        planner=None,
        authorizer=None,
        task_repo=None,
        preflight_checks=None,
    ):
        self._repo = plan_repo
        self._runner = tool_runner
        # B-line extension (2026-10-23 spec §1.1): deterministic, read-only
        # admission checks keyed by tool label. A rejection is recorded before
        # dispatch, so the failed step stays retryable instead of turning into
        # an unknown side effect that needs reconciliation.
        self._preflight_checks = dict(preflight_checks or {})
        self._reviewer = reviewer
        self._subagents = subagent_dispatcher
        self._hooks = hook_dispatcher
        self._state = harness_state
        self._planner = planner
        self._authorizer = authorizer
        self._task_repo = task_repo
        self._progress_fallback_task_repo = None
        db_path = getattr(plan_repo, "db_path", None)
        if db_path is not None:
            canonical_task_repo = TaskRepository(db_path)
            if self._task_repo is None:
                self._task_repo = canonical_task_repo
            else:
                self._progress_fallback_task_repo = canonical_task_repo
        self._step_recovery = PlanStepRecovery(plan_repo, reviewer, hook_dispatcher, harness_state)
        from marvis.orchestrator.reconciliation import ExecutionReconciler
        self.reconciler = ExecutionReconciler(self)

    def reconcile_execution(self, plan_id: str, target_id: str, *, actor_id=None) -> dict:
        return self.reconciler.reconcile(plan_id, target_id, actor_id=actor_id)

    def resume_completion(self, plan_id: str, target_id: str, *, actor_id=None) -> dict:
        return self.reconciler.reconcile(plan_id, target_id, resume_completion=True, actor_id=actor_id)

    def run(self, plan_id: str, *, cancellation_check=None) -> ExecutionResult:
        from marvis.institution.policy import plan_execution_scope
        with plan_execution_scope(self._repo.db_path, plan_id):
            try:
                return self._run_identity_bound(plan_id, cancellation_check=cancellation_check)
            except LLMBudgetStop:
                self._stop_for_llm_budget(plan_id)
                raise

    def _stop_for_llm_budget(self, plan_id: str) -> None:
        """Retain successful tool receipts and make the stopped state visible."""
        plan = self._repo.load_plan(plan_id)
        for run in self._repo.list_running_step_runs(plan.id):
            self._repo.finish_step_run(
                run["id"], status="interrupted",
                error="llm_turn_budget_exhausted; explicit reconciliation required",
                error_kind="unknown_effect",
            )
        for step in plan.steps:
            if step.status in {StepStatus.RUNNING, StepStatus.CHECKING}:
                step.error = (
                    "llm_turn_budget_exhausted; completed tool outputs preserved; "
                    "explicit reconciliation required"
                )
                self._set_step_status(step, StepStatus.FAILED)
        if plan.status in {PlanStatus.RUNNING, PlanStatus.REVIEW}:
            self._set_plan_status(plan, PlanStatus.FAILED)
        self._repo.append_loop_event(plan.id, {
            "type": "llm_turn_budget_exhausted",
            "reason": "model budget exhausted; completed tool outputs preserved; explicit reconciliation required",
        })

    def _run_identity_bound(self, plan_id: str, *, cancellation_check=None) -> ExecutionResult:
        plan = self._repo.load_plan(plan_id)
        tier = resolve_tier(plan.tier)
        if plan.status in {PlanStatus.DONE, PlanStatus.FAILED, PlanStatus.CANCELLED}:
            return ExecutionResult(plan.id, plan.status, None, None)
        if not self._validate_capabilities(plan):
            return ExecutionResult(plan.id, plan.status, None, None)
        if plan.status in {PlanStatus.RUNNING, PlanStatus.REVIEW}:
            try:
                completion = pending_workflow_completion(self._repo, plan)
            except ConflictError:
                self._repo.append_loop_event(plan.id, {
                    "type": "hook_completion_failed",
                    "reason": "workflow completion binding changed; explicit reconciliation required",
                })
                self._set_plan_status(plan, PlanStatus.FAILED)
                return ExecutionResult(plan.id, PlanStatus.FAILED, None, None)
            if completion is not None:
                return self._complete_workflow(plan, completion)
        if plan.status == PlanStatus.REVIEW:
            return ExecutionResult(
                plan.id,
                PlanStatus.REVIEW,
                self._repo.latest_plan_summary_ref(plan.id),
                None,
            )
        if plan.status not in {
            PlanStatus.CONFIRMED,
            PlanStatus.AWAITING_CONFIRM,
            PlanStatus.RUNNING,
        }:
            return ExecutionResult(plan.id, plan.status, None, None)
        try:
            self._raise_if_cancelled(cancellation_check)
        except JobCancelled:
            self._cancel_plan(plan)
            return ExecutionResult(plan.id, PlanStatus.CANCELLED, None, None)
        if plan.status in {PlanStatus.CONFIRMED, PlanStatus.AWAITING_CONFIRM}:
            self._set_plan_status(plan, PlanStatus.RUNNING)
        self._step_recovery.recover_inflight_steps(plan)

        while True:
            plan = self._repo.load_plan(plan_id)
            if plan.status == PlanStatus.CANCELLED:
                # Cooperative cancel checkpoint (REL-5): a cancel request can
                # land between two step executions (each _execute_step call is
                # itself uninterruptible mid-tool-invocation). Recognize the
                # externally-applied CANCELLED status here instead of trying
                # another _set_plan_status transition, which would raise
                # IllegalPlanTransition since CANCELLED has no further moves.
                return ExecutionResult(plan.id, PlanStatus.CANCELLED, None, None)
            try:
                self._raise_if_cancelled(cancellation_check)
            except JobCancelled:
                self._cancel_plan(plan)
                return ExecutionResult(plan.id, PlanStatus.CANCELLED, None, None)
            failed = [step for step in plan.steps if step.status == StepStatus.FAILED]
            if failed:
                no_progress_step = None
                replanned = False
                for step in failed:
                    if not self._should_failure_replan(tier, plan, step):
                        continue
                    if self._no_progress(plan, step):
                        no_progress_step = no_progress_step or step
                        continue
                    if self._try_replan(plan, step, reason="failure", tier=tier):
                        replanned = True
                        break
                if replanned:
                    continue
                if no_progress_step is not None:
                    self._repo.append_loop_event(
                        plan.id,
                        {
                            "type": "no_progress",
                            "reason": "failure",
                            "trigger_step_id": no_progress_step.id,
                            "tool_ref": no_progress_step.tool_ref.label(),
                        },
                    )
                self._set_plan_status(plan, PlanStatus.FAILED)
                return ExecutionResult(plan.id, PlanStatus.FAILED, None, None)

            step = self._next_ready_step(plan)
            if step is None:
                if plan.novel_mode == "explore" and self._try_append_explore_segment(plan, tier):
                    continue
                result = self._finalize(plan, tier)
                if result.status == PlanStatus.RUNNING:
                    continue
                return result
            if (
                is_full_fit_screen(step.tool_ref, step.inputs)
                and step.policy.human_decision_gate != "required"
            ):
                self._request_full_fit_confirmation(plan, step)
                return ExecutionResult(plan.id, PlanStatus.AWAITING_CONFIRM, None, None)
            if (
                self._requires_human_decision(step)
                and self._special_value_requires_decision(plan, step)
                and not self._repo.is_step_confirmed(step.id)
            ):
                self._set_step_status(step, StepStatus.AWAITING_CONFIRM)
                self._set_plan_status(plan, PlanStatus.AWAITING_CONFIRM)
                return ExecutionResult(plan.id, PlanStatus.AWAITING_CONFIRM, None, None)
            if not self._validate_capabilities(plan):
                return ExecutionResult(plan.id, plan.status, None, None)
            self._execute_step(plan, step, cancellation_check=cancellation_check)
            plan = self._repo.load_plan(plan_id)
            last = _find_step(plan, step.id)
            if (
                last is not None
                and last.status == StepStatus.DONE
                and last.decision_point
                and tier.decision_point_replan
                and not is_safety_step(last)
                and not self._requires_effect_authorization(last)
            ):
                self._try_replan(plan, last, reason="decision_point", tier=tier)

    def _validate_capabilities(self, plan: Plan) -> bool:
        from marvis.plugins.governed_install import validate_plan_capabilities
        try:
            validate_plan_capabilities(self._repo.db_path,plan)
        except PermissionError as exc:
            self._repo.append_loop_event(plan.id, {'type':'capability_admission_rejected','reason':str(exc)})
            target = PlanStatus.CANCELLED if plan.status in {PlanStatus.CONFIRMED,PlanStatus.AWAITING_CONFIRM} else PlanStatus.FAILED
            self._set_plan_status(plan,target)
            return False
        return True

    def _next_ready_step(self, plan: Plan) -> PlanStep | None:
        complete = {
            step.id
            for step in plan.steps
            if step.status in {StepStatus.DONE, StepStatus.SKIPPED}
        }
        for step in sorted(plan.steps, key=lambda item: (item.index, item.id)):
            if step.status not in {
                StepStatus.PENDING,
                StepStatus.BLOCKED,
                StepStatus.AWAITING_CONFIRM,
            }:
                continue
            if all(dependency in complete for dependency in step.depends_on):
                return step
        return None

    def _execute_step(self, plan: Plan, step: PlanStep, *, cancellation_check=None) -> None:
        run_id = None
        result = None
        progress_publisher = None
        try:
            self._set_step_status(step, StepStatus.RUNNING)
            resolved_inputs = self._resolve_refs(step.inputs)
            invocation_contract = self._prepare_invocation(step)
            run_id = self._repo.start_step_run(
                plan_id=plan.id,
                step_id=step.id,
                tool_ref=step.tool_ref.label(),
                inputs=resolved_inputs,
                invocation_contract=invocation_contract,
            )
            rejection_kind = "preflight_rejected"
            try:
                rejection = self._preflight_rejection(plan, step, resolved_inputs)
            except PreflightCheckError as exc:
                rejection = str(exc)
                rejection_kind = "preflight_check_failed"
            if rejection is not None:
                self._finish_step_run(
                    run_id,
                    status="failed",
                    error=rejection,
                    error_kind=rejection_kind,
                    duration_ms=0,
                )
                self._handle_step_failure(
                    step,
                    ToolResult(
                        ok=False,
                        output=None,
                        error=rejection,
                        error_kind=rejection_kind,
                        duration_ms=0,
                    ),
                    apply_policy=False,
                )
                return
            progress_publisher = self._step_progress_publisher(plan, step, run_id)
            try:
                result = self._invoke_step(
                    plan,
                    step,
                    resolved_inputs,
                    run_id=run_id,
                    invocation_contract=invocation_contract,
                    progress_callback=(
                        progress_publisher.publish if progress_publisher else None
                    ),
                    cancellation_check=cancellation_check,
                )
            except BaseException as exc:
                if progress_publisher is not None:
                    progress_publisher.finish(
                        "cancelled"
                        if isinstance(exc, JobCancelled) or not isinstance(exc, Exception)
                        else "failed"
                    )
                raise
            if progress_publisher is not None:
                progress_publisher.flush()
            if result.ok and not result.output:
                tool = self._tool_spec(step)
                schema = getattr(tool, "output_schema", None)
                if schema:
                    try:
                        validate_against_schema({}, schema, label="tool output")
                    except SchemaValidationError:
                        # A reported success can already have side effects. Do
                        # not replay it or mark the missing evidence as skipped.
                        result = replace(
                            result, ok=False, output=None,
                            error="工具未返回约定的结果，请检查执行记录后重试。",
                            error_kind="tool_empty_output",
                        )
            if not result.ok:
                if result.error_kind == "cancelled":
                    self._finish_cancelled_step(
                        plan,
                        step,
                        run_id=run_id,
                        progress_publisher=progress_publisher,
                        duration_ms=result.duration_ms,
                        error=result.error,
                    )
                    return
                self._finish_step_run(
                    run_id,
                    status="failed",
                    error=result.error or "step failed",
                    error_kind=result.error_kind,
                    duration_ms=result.duration_ms,
                )
                if progress_publisher is not None:
                    progress_publisher.finish("failed")
                if (
                    result.error_kind == "fit_requires_split"
                    and step.tool_ref.plugin in {"feature", "modeling"}
                    and step.tool_ref.tool == "screen_features"
                ):
                    self._request_full_fit_confirmation(plan, step)
                    return
                self._handle_step_failure(step, result, apply_policy=result.error_kind not in {"unknown_effect", "search_paused", "search_cancelled", "tool_empty_output"})
                return

            output = result.output or {}
            self._require_result_receipt(step, run_id, output, result)
            self._set_step_status(step, StepStatus.CHECKING)
            step.output_ref = self._repo.store_step_output(
                step.id,
                output,
                evidence=self._step_evidence(
                    plan,
                    step,
                    resolved_inputs,
                    output,
                    run_id=run_id,
                    result=result,
                ),
            )
            self._finish_step_run(
                run_id,
                status="succeeded",
                output_ref=step.output_ref,
                duration_ms=result.duration_ms,
            )
            self._repo.update_step(step)
            try:
                complete_step(self._repo, self._reviewer, self._hooks, plan, step, output)
            except Exception as exc:
                raise CompletionError(
                    f"step completion interrupted: {exc}; explicit reconciliation required"
                ) from exc
            if step.status == StepStatus.FAILED:
                if progress_publisher is not None:
                    progress_publisher.finish("failed")
                return
            if progress_publisher is not None:
                progress_publisher.finish("succeeded")
        except LLMBudgetStop:
            if progress_publisher is not None:
                progress_publisher.finish("failed")
            raise
        except CompletionError as exc:
            # The tool already has an immutable successful receipt. Do not
            # rewrite its ledger or re-run it to repair a Hook failure.
            step.error = str(exc)
            self._set_step_status(step, StepStatus.FAILED)
            if progress_publisher is not None:
                progress_publisher.finish("failed")
        except JobCancelled as exc:
            self._finish_cancelled_step(
                plan,
                step,
                run_id=run_id,
                progress_publisher=progress_publisher,
                error=str(exc),
            )
        except Exception as exc:
            if progress_publisher is not None:
                progress_publisher.finish("failed")
            if run_id is not None:
                try:
                    self._finish_step_run(
                        run_id,
                        status="failed",
                        error=str(exc),
                        error_kind=exc.__class__.__name__,
                    )
                except Exception as finish_exc:
                    step.error = f"{exc}; step run finalization failed: {finish_exc}; explicit reconciliation required"
                    self._set_step_status(step, StepStatus.FAILED)
                    return
            if run_id is not None and (result is not None and result.ok or not self._repo.step_run_retry_safe(run_id)):
                exc = CompletionError(
                    f"tool execution outcome requires checking after {type(exc).__name__}; explicit reconciliation required"
                )
            self._handle_step_exception(step, exc)

    def _finish_step_run(self, run_id: str, **kwargs) -> None:
        self._repo.finish_step_run(run_id, **kwargs)

    def _step_evidence(
        self,
        plan: Plan,
        step: PlanStep,
        resolved_inputs: dict,
        output: dict,
        *,
        run_id: str,
        result: ToolResult,
    ) -> dict:
        seed = resolved_inputs.get("seed")
        resolved_version, resolved_manifest_hash = _tool_manifest_details(
            getattr(self._runner, "_tools", None),
            step.tool_ref,
        )
        tool_version = result.tool_version or resolved_version
        manifest_hash = result.manifest_hash or resolved_manifest_hash
        return {
            "step_run_id": run_id,
            "producer_invocation_id": result.invocation_id,
            "raw_output_hash": result.raw_output_hash,
            "canonical_binding_verified": bool(
                result.canonical_binding_verified
            ),
            "tool_name": step.tool_ref.label(),
            "tool_version": tool_version,
            "manifest_hash": manifest_hash,
            "input_hash": _payload_hash(resolved_inputs),
            "input_summary": _bounded_input_summary(resolved_inputs),
            "source_dataset_refs": _dataset_refs(resolved_inputs),
            "artifact_refs": _artifact_refs(output),
            "artifact_bindings": _artifact_bindings(output),
            "result_dataset_bindings": _result_dataset_bindings(
                output,
                task_id=plan.task_id,
                db_path=self._repo.db_path,
            ),
            "parent_output_refs": _parent_output_refs(self._repo, step),
            "random_seed": seed if isinstance(seed, int) else None,
            "renderer_hint": step.tool_ref.tool,
        }

    @staticmethod
    def _require_result_receipt(
        step: PlanStep,
        run_id: str,
        output: dict,
        result: ToolResult,
    ) -> None:
        """Reject unsigned or mismatched canonical Tool results before commit."""

        if step.tool_ref.tool not in CANONICAL_RESULT_TOOLS:
            return
        if (
            result.canonical_binding_verified is not True
            or result.invocation_id != run_id
            or result.raw_output_hash != _payload_hash(output)
            or not str(result.tool_version or "").strip()
            or not _is_sha256_ref(result.manifest_hash)
            or (
                bool(step.tool_ref.version)
                and result.tool_version != step.tool_ref.version
            )
        ):
            raise ValueError(
                "canonical Tool result is missing its exact invocation receipt"
            )

    @timed("tool", "plan_step")
    def _invoke_step(
        self,
        plan: Plan,
        step: PlanStep,
        resolved_inputs: dict,
        *,
        run_id: str,
        invocation_contract: dict | None = None,
        progress_callback=None,
        cancellation_check=None,
    ) -> ToolResult:
        policy = self._failure_policy(step)
        protected_execution = (
            self._is_governed_step(step)
            and self._special_value_requires_decision(plan, step)
        )
        attempts = (
            MAX_STEP_RETRIES + 1
            if policy == "retry" and not protected_execution and retry_safe_invocation(invocation_contract)
            else 1
        )
        execution_context = None
        if protected_execution:
            if step.sub_agent_scope:
                return ToolResult(
                    ok=False,
                    output=None,
                    error="governed steps cannot run in a sub-agent",
                    error_kind="authorization",
                    duration_ms=0,
                )
            try:
                execution_context = self._resolve_execution_context(
                    plan,
                    step,
                    resolved_inputs,
                )
            except AuthorizationError as exc:
                return ToolResult(
                    ok=False,
                    output=None,
                    error=f"governed execution context unavailable: {exc}",
                    error_kind="authorization",
                    duration_ms=0,
                )
            if execution_context is None:
                return ToolResult(
                    ok=False,
                    output=None,
                    error="governed execution context unavailable",
                    error_kind="authorization",
                    duration_ms=0,
                )
        last_result = None
        for _attempt in range(attempts):
            self._raise_if_cancelled(cancellation_check)
            if step.sub_agent_scope:
                sub = self._subagents.spawn(step, parent_task_id=plan.task_id)
                step.sub_agent_id = sub.id
                result = self._subagents.run(sub, goal_inputs=resolved_inputs)
            else:
                invoke_kwargs = {"task_id": plan.task_id}
                if invocation_contract is not None:
                    invoke_kwargs["expected_invocation"] = invocation_contract
                    invoke_kwargs["on_dispatch"] = lambda: self._repo.mark_step_run_dispatched(run_id)
                if protected_execution:
                    invoke_kwargs["execution_context"] = execution_context
                if progress_callback is not None and _accepts_progress_callback(
                    self._runner.invoke
                ):
                    invoke_kwargs["progress_callback"] = progress_callback
                if cancellation_check is not None and _accepts_cancellation_check(
                    self._runner.invoke
                ):
                    invoke_kwargs["cancellation_check"] = cancellation_check
                if _accepts_invocation_id(self._runner.invoke):
                    invoke_kwargs["invocation_id"] = run_id
                if protected_execution:
                    result = self._runner.invoke(
                        step.tool_ref,
                        resolved_inputs,
                        **invoke_kwargs,
                    )
                else:
                    result = self._runner.invoke(
                        step.tool_ref,
                        resolved_inputs,
                        **invoke_kwargs,
                    )
            if result.ok:
                return result
            if result.error_kind in {"cancelled", "search_paused", "search_cancelled"}:
                return result
            if not self._repo.step_run_retry_safe(run_id):
                # Keep the original kind and message after the stop marker so a
                # later diagnosis can say what failed (for example a tuning
                # timeout); the marker alone still decides the reconciliation.
                original = str(result.error or "").strip().replace("\n", " ")[:300]
                return replace(
                    result, error_kind="unknown_effect",
                    error=(
                        "tool failure may have left side effects; explicit reconciliation required"
                        + (
                            f"; original error_kind={result.error_kind}: {original}"
                            if result.error_kind or original
                            else ""
                        )
                    ),
                )
            last_result = result
        return last_result or ToolResult(
            ok=False,
            output=None,
            error="step execution failed",
            error_kind="execution",
            duration_ms=0,
        )

    def _preflight_rejection(
        self,
        plan: Plan,
        step: PlanStep,
        resolved_inputs: dict,
    ) -> str | None:
        """Run the tool's read-only admission check, if one is registered.

        The check never writes and never decides success; it can only reject
        inputs the tool would reject anyway. An unavailable check stops dispatch
        because admission has not been established.
        """
        if step.sub_agent_scope:
            return None
        check = self._preflight_checks.get(step.tool_ref.label())
        if check is None:
            return None
        try:
            return check(resolved_inputs, task_id=plan.task_id)
        except Exception as exc:
            logger.warning("preflight_check_failed error_type=%s", type(exc).__name__)
            raise PreflightCheckError("预检未能完成，尚未执行工具；请检查运行环境后重试。") from exc

    def _prepare_invocation(self, step: PlanStep) -> dict | None:
        """Only runners enforcing the dispatch handshake can prove safety."""
        if step.sub_agent_scope:
            return None
        prepare = getattr(self._runner, "prepare_invocation", None)
        if not callable(prepare):
            return None
        try:
            parameters = inspect.signature(self._runner.invoke).parameters
        except (TypeError, ValueError):
            return None
        if not {"expected_invocation", "on_dispatch"}.issubset(parameters):
            return None
        contract = prepare(step.tool_ref)
        return contract if valid_invocation_contract(contract) else None

    def _finish_cancelled_step(
        self,
        plan: Plan,
        step: PlanStep,
        *,
        run_id: str | None,
        progress_publisher,
        duration_ms: int | None = None,
        error: str | None = None,
    ) -> None:
        message = (
            "用户已停止当前动作；已完成步骤、调参检查点和最后进度均已保留，"
            "可重新执行当前步骤。"
        )
        uncertain = run_id is not None and not self._repo.step_run_retry_safe(run_id)
        if uncertain:
            message = "用户已停止当前动作；执行结果尚未核对，不能直接重跑；explicit reconciliation required"
        if run_id is not None:
            try:
                self._finish_step_run(
                    run_id,
                    status="interrupted",
                    error=error or message,
                    error_kind="unknown_effect" if uncertain else "user_cancelled",
                    duration_ms=duration_ms,
                )
            except KeyError:
                # A concurrent recovery pass may already have closed the run.
                pass
        if progress_publisher is not None:
            progress_publisher.finish("cancelled")
        step.error = message
        if step.status in {StepStatus.RUNNING, StepStatus.CHECKING}:
            self._set_step_status(step, StepStatus.FAILED)
        else:
            self._repo.update_step(step)
        self._cancel_plan(plan, trigger_step_id=step.id)

    def _cancel_plan(self, plan: Plan, *, trigger_step_id: str | None = None) -> None:
        latest = self._repo.load_plan(plan.id)
        if latest.status != PlanStatus.CANCELLED:
            self._set_plan_status(latest, PlanStatus.CANCELLED)
        plan.status = PlanStatus.CANCELLED
        try:
            self._repo.append_loop_event(
                plan.id,
                {
                    "type": "cancelled",
                    "reason": "user_cancelled",
                    "trigger_step_id": trigger_step_id,
                },
            )
        except Exception as exc:
            # Cancellation is already durable; event telemetry cannot undo it.
            logger.warning("cancellation_event_persistence_failed error_type=%s", type(exc).__name__)
        self._dispatch(
            "workflow.cancelled",
            {"plan_id": plan.id, "step_id": trigger_step_id},
            task_id=plan.task_id,
        )

    @staticmethod
    def _raise_if_cancelled(cancellation_check) -> None:
        if cancellation_check is not None:
            cancellation_check()

    def _step_progress_publisher(
        self,
        plan: Plan,
        step: PlanStep,
        run_id: str | None,
    ) -> _ToolProgressPublisher | None:
        from marvis.strategy_workbench.contracts import SEARCH_TOOLS
        if run_id is None or (step.tool_ref.tool != "tune_hyperparameters" and step.tool_ref.label() not in SEARCH_TOOLS):
            return None
        return _ToolProgressPublisher(
            plan_repo=self._repo,
            task_repo=self._task_repo,
            fallback_task_repo=self._progress_fallback_task_repo,
            task_id=plan.task_id,
            plan_id=plan.id,
            step_id=step.id,
            run_id=run_id,
        )

    def _handle_step_failure(
        self,
        step: PlanStep,
        result: ToolResult,
        *,
        apply_policy: bool = True,
    ) -> None:
        policy = self._failure_policy(step) if apply_policy else "fail"
        step.error = result.error or "step failed"
        if policy == "skip":
            self._set_step_status(step, StepStatus.SKIPPED)
        else:
            self._set_step_status(step, StepStatus.FAILED)

    def _handle_step_exception(self, step: PlanStep, exc: Exception) -> None:
        step.error = str(exc)
        if step.status in {StepStatus.PENDING, StepStatus.BLOCKED, StepStatus.AWAITING_CONFIRM}:
            self._set_step_status(step, StepStatus.RUNNING)
        if step.status == StepStatus.CHECKING:
            self._set_step_status(step, StepStatus.FAILED)
        elif step.status == StepStatus.RUNNING:
            self._set_step_status(step, StepStatus.FAILED)
        else:
            self._repo.update_step(step)

    def _resolve_refs(self, inputs: dict) -> dict:
        return {key: self._resolve_value(value) for key, value in inputs.items()}

    def _resolve_value(self, value):
        if isinstance(value, str) and value.startswith("$ref:"):
            try:
                step_id, field = parse_step_output_ref(value)
            except ValueError as exc:
                raise RefResolutionError(value, str(exc)) from exc
            try:
                output = self._load_bound_step_output(step_id)
            except (KeyError, TypeError, ValueError) as exc:
                raise RefResolutionError(value, f"upstream output {step_id} is missing") from exc
            return _dig(output, field, ref=value) if field else output
        if isinstance(value, list):
            return [self._resolve_value(item) for item in value]
        if isinstance(value, dict):
            return {key: self._resolve_value(item) for key, item in value.items()}
        return value

    def _load_bound_step_output(self, step_id: str) -> dict:
        loader = getattr(self._repo, "load_bound_step_output", None)
        if callable(loader):
            return loader(step_id)
        return self._repo.load_step_output(step_id)

    def _finalize(self, plan: Plan, tier: CapabilityTier) -> ExecutionResult:
        incomplete = [
            step
            for step in plan.steps
            if step.status not in {StepStatus.DONE, StepStatus.SKIPPED}
        ]
        if incomplete:
            self._set_plan_status(plan, PlanStatus.FAILED)
            return ExecutionResult(plan.id, PlanStatus.FAILED, None, None)

        outputs = {
            step.id: self._load_bound_step_output(step.id)
            for step in plan.steps
            if step.status == StepStatus.DONE and step.output_ref
        }
        with llm_review_budget(f"workflow:{plan.id}:{plan.replan_count}"):
            review = self._reviewer.final_review(plan, outputs, plan.goal)
        summary_ref = self._repo.store_plan_summary(plan.id, review)
        if review.execution_completed is None and review.goal_doubt:
            self._set_plan_status(plan, PlanStatus.REVIEW)
            return ExecutionResult(plan.id, PlanStatus.REVIEW, summary_ref, review)
        if (
            review.execution_completed is None
            and not review.goal_met
            and _final_review_failure_replannable(review)
            and self._try_final_review_replan(plan, review, tier)
        ):
            return ExecutionResult(plan.id, PlanStatus.RUNNING, summary_ref, review)
        snapshot = prepare_workflow_completion(self._repo, plan, summary_ref, review, hooks=self._hooks)
        return self._complete_workflow(plan, snapshot)

    def _complete_workflow(self, plan: Plan, snapshot: dict) -> ExecutionResult:
        try:
            complete_workflow(self._repo, self._hooks, self._state, plan, snapshot)
        except Exception as exc:
            self._repo.append_loop_event(plan.id, {"type": "hook_completion_failed", "reason": str(exc)})
            self._set_plan_status(plan, PlanStatus.FAILED)
        return ExecutionResult(plan.id, plan.status, snapshot["summary_ref"], FinalReview(**snapshot["review"]))

    def _failure_policy(self, step: PlanStep) -> str:
        if self._is_governed_step(step):
            return "fail"
        tools = getattr(self._runner, "_tools", None)
        if tools is None:
            return "fail"
        try:
            return str(tools.resolve(step.tool_ref).failure_policy)
        except Exception:
            return "fail"

    def _should_failure_replan(
        self,
        tier: CapabilityTier,
        plan: Plan,
        step: PlanStep,
    ) -> bool:
        if self._planner is None:
            return False
        failure_kind = getattr(self._repo, "latest_failed_step_run_error_kind", None)
        if callable(failure_kind) and failure_kind(step.id) in {
            "search_paused", "search_cancelled", "unknown_effect",
        }:
            # A native halt has a durable checkpoint or unresolved effects.
            # Only its dedicated recovery path may decide what runs next.
            return False
        # These templates have already bound a deterministic, governed business
        # contract. A generic LLM replan after an execution/environment failure
        # must not replace that Tool family with an unrelated search, portfolio,
        # or modeling workflow; leave the exact failed step in place so the
        # explicit recovery turn can retry it.
        if plan.template_id in _DETERMINISTIC_TEMPLATE_IDS:
            return False
        if self._is_governed_step(step):
            return False
        if not tier.failure_driven_replan:
            return False
        if plan.replan_count >= tier.max_replan_iterations:
            return False
        if _has_deterministic_failure(step):
            return False
        return not _is_fatal_error(step.error)

    def _try_replan(
        self,
        plan: Plan,
        trigger_step: PlanStep,
        *,
        reason: str,
        tier: CapabilityTier,
    ) -> bool:
        if self._planner is None:
            return False
        try:
            new_plan = self._planner.replan(
                plan,
                completed_summaries=self._summaries(plan),
                observation=self._observation(trigger_step, reason),
                reason=reason,
                tier=tier,
            )
            self._repo.replace_remaining_steps(
                plan.id,
                new_plan,
                loop_event={
                    "type": "replan",
                    "reason": reason,
                    "trigger_step_id": trigger_step.id,
                    "tool_ref": trigger_step.tool_ref.label(),
                },
            )
            self._dispatch(
                "plan.replanned",
                {"plan_id": plan.id, "reason": reason, "trigger_step_id": trigger_step.id},
                task_id=plan.task_id,
            )
            return True
        except (
            KeyError,
            PlanningError,
            LLMClientError,
            LLMSettingsError,
            ConflictError,
        ):
            # Replan is a best-effort enhancement. In manual mode (no LLM configured) the
            # planner cannot replan — that is NOT a flow error; swallow it and let the plan
            # continue to its confirmation gate. PlanningError covers ReplanError + invalid
            # replans; LLMClientError/LLMSettingsError cover unavailable models.
            return False

    def _try_final_review_replan(
        self,
        plan: Plan,
        review: FinalReview,
        tier: CapabilityTier,
    ) -> bool:
        if (
            self._planner is None
            or not tier.decision_point_replan
            or plan.template_id in _DETERMINISTIC_TEMPLATE_IDS
        ):
            return False
        if plan.replan_count >= tier.max_replan_iterations:
            return False
        trigger = _last_executed_step(plan)
        if trigger is None:
            return False
        if self._requires_effect_authorization(trigger):
            return False
        try:
            new_plan = self._planner.replan(
                plan,
                completed_summaries=self._summaries(plan),
                observation={
                    "reason": "final_review",
                    "summary": review.summary,
                    "open_items": review.open_items,
                    "goal_met": review.goal_met,
                },
                reason="final_review",
                tier=tier,
            )
            self._repo.replace_remaining_steps(
                plan.id,
                new_plan,
                loop_event={
                    "type": "replan",
                    "reason": "final_review",
                    "trigger_step_id": trigger.id,
                },
            )
            self._dispatch(
                "plan.replanned",
                {"plan_id": plan.id, "reason": "final_review", "trigger_step_id": trigger.id},
                task_id=plan.task_id,
            )
            return True
        except (
            KeyError,
            PlanningError,
            LLMClientError,
            LLMSettingsError,
            ConflictError,
        ):
            return False

    def replan_from_instruction(self, plan_id: str, instruction: str) -> bool:
        """User-driven structural replan (driver §3 提指令→重规划): regenerate the
        remaining steps to satisfy a free-text instruction, then persist. Returns True on
        success, False when no planner, the replan budget is exhausted, or the LLM cannot
        produce a valid revised plan (the caller then keeps the current plan)."""
        if self._planner is None:
            return False
        plan = self._repo.load_plan(plan_id)
        tier = resolve_tier(plan.tier)
        if plan.replan_count >= tier.max_replan_iterations:
            return False
        pending = [s for s in plan.steps if s.status not in {StepStatus.DONE, StepStatus.SKIPPED}]
        trigger = pending[0] if pending else (plan.steps[-1] if plan.steps else None)
        if trigger is None:
            return False
        try:
            new_plan = self._planner.replan(
                plan,
                completed_summaries=self._summaries(plan),
                observation={"reason": "user_instruction", "instruction": instruction},
                reason="user_instruction",
                tier=tier,
                instruction=instruction,
            )
            self._repo.replace_remaining_steps(
                plan.id,
                new_plan,
                loop_event={"type": "replan", "reason": "user_instruction", "instruction": instruction},
            )
            self._dispatch(
                "plan.replanned",
                {"plan_id": plan.id, "reason": "user_instruction", "trigger_step_id": trigger.id},
                task_id=plan.task_id,
            )
            return True
        except (
            KeyError,
            PlanningError,
            LLMClientError,
            LLMSettingsError,
            ConflictError,
        ):
            # Replan is a best-effort enhancement. In manual mode (no LLM configured) the
            # planner cannot replan — that is NOT a flow error; swallow it and let the plan
            # continue to its confirmation gate. PlanningError covers ReplanError + invalid
            # replans; LLMClientError/LLMSettingsError cover unavailable models.
            return False

    def _try_append_explore_segment(self, plan: Plan, tier: CapabilityTier) -> bool:
        if self._planner is None:
            return False
        try:
            segment, done = self._planner.next_explore_segment(
                plan,
                completed_summaries=self._summaries(plan),
                tier=tier,
            )
        except (ReplanError, LLMClientError, LLMSettingsError):
            return False
        if done or not segment:
            return False
        self._repo.append_steps(
            plan.id,
            segment,
            loop_event={
                "type": "explore_segment",
                "reason": "explore_segment",
            },
        )
        self._dispatch(
            "plan.replanned",
            {"plan_id": plan.id, "reason": "explore_segment"},
            task_id=plan.task_id,
        )
        return True

    def _summaries(self, plan: Plan) -> dict[str, dict]:
        summaries = {}
        for step in plan.steps:
            if step.status not in {StepStatus.DONE, StepStatus.SKIPPED} or not step.output_ref:
                continue
            try:
                output = self._load_bound_step_output(step.id)
            except (KeyError, TypeError, ValueError):
                continue
            summaries[step.id] = summarize_output(output, self._tool_spec(step))
        return summaries

    def _observation(self, step: PlanStep, reason: str) -> dict:
        if reason == "failure":
            return summarize_failure(step.error or "", "execution")
        try:
            return summarize_output(self._load_bound_step_output(step.id), self._tool_spec(step))
        except (KeyError, TypeError, ValueError):
            return {}

    def _tool_spec(self, step: PlanStep):
        tools = getattr(self._runner, "_tools", None)
        if tools is None:
            return None
        try:
            return tools.resolve(step.tool_ref)
        except Exception:
            return None

    def _requires_effect_authorization(self, step: PlanStep) -> bool:
        step_policy = getattr(step, "policy", None)
        if getattr(step_policy, "effect_authorization", "none") == "required":
            return True
        tool = self._tool_spec(step)
        tool_policy = getattr(tool, "policy", None)
        return getattr(tool_policy, "effect_authorization", "none") == "required"

    def _requires_human_decision(self, step: PlanStep) -> bool:
        return self._requires_governed_human_decision(step) or bool(
            step.needs_confirmation
        )

    def _request_full_fit_confirmation(self, plan: Plan, step: PlanStep) -> None:
        """Turn an unsplit screen into a fresh, governed human decision.

        Persist the stronger policy BEFORE enabling the full-pool flag. A
        crash between writes therefore remains fail-closed. Resetting clears
        any earlier setup confirmation; its old decision cannot authorize the
        changed fit scope or its new input fingerprint.
        """
        step.policy = replace(step.policy, human_decision_gate="required")
        step.needs_confirmation = True
        self._repo.update_step(step)
        step.inputs = {**step.inputs, "allow_full_fit": True}
        self._repo.reset_step(step.id, inputs=step.inputs)
        step.status = StepStatus.PENDING
        step.output_ref = None
        step.error = None
        step.review_verdicts = []
        self._set_step_status(step, StepStatus.AWAITING_CONFIRM)
        self._set_plan_status(plan, PlanStatus.AWAITING_CONFIRM)

    def _special_value_requires_decision(
        self,
        plan: Plan,
        step: PlanStep,
    ) -> bool:
        """Return whether ``resolve_special_values`` has a real HITL decision.

        The template marks the step as a canonical human-decision gate so AUTO
        can never silently choose mask/retain/drop.  That policy is conditional
        on actual evidence, though: when the completed screen selected no
        sentinel-bearing columns, the tool is a deterministic no-op and should
        run without showing an empty confirmation or requiring an authorization
        binding. Missing/malformed screen evidence fails closed.
        """

        if step.tool_ref.tool != "resolve_special_values":
            return True
        for dependency_id in step.depends_on or []:
            dependency = _find_step(plan, dependency_id)
            if (
                dependency is None
                or dependency.tool_ref.tool != "screen_features"
            ):
                continue
            try:
                output = self._load_bound_step_output(dependency.id)
            except (KeyError, TypeError, ValueError):
                return True
            if not isinstance(output, dict):
                return True
            raw_selected = output.get("selected")
            if not isinstance(raw_selected, list):
                return True
            selected = {
                str(item).strip()
                for item in raw_selected
                if str(item).strip()
            }
            sentinel_columns = output.get("sentinel_columns")
            if not isinstance(sentinel_columns, dict):
                return True
            return any(
                str(column) in selected and bool(rows)
                for column, rows in sentinel_columns.items()
            )
        return True

    def _requires_governed_human_decision(self, step: PlanStep) -> bool:
        step_policy = getattr(step, "policy", None)
        if (
            getattr(step_policy, "human_decision_gate", "none") == "required"
            or getattr(step_policy, "effect_authorization", "none") == "required"
        ):
            return True
        tool = self._tool_spec(step)
        tool_policy = getattr(tool, "policy", None)
        if (
            getattr(tool_policy, "human_decision_gate", "none") == "required"
            or getattr(tool_policy, "effect_authorization", "none") == "required"
        ):
            return True
        return False

    def _is_governed_step(self, step: PlanStep) -> bool:
        return self._requires_governed_human_decision(
            step
        ) or self._requires_effect_authorization(step)

    def _resolve_execution_context(
        self,
        plan: Plan,
        step: PlanStep,
        resolved_inputs: dict,
    ):
        authorizer = self._authorizer
        if authorizer is None:
            return None
        resolve = getattr(authorizer, "execution_context_for", None)
        if callable(resolve):
            return resolve(plan=plan, step=step, inputs=resolved_inputs)
        if not callable(authorizer):
            raise TypeError("authorizer must be callable or expose execution_context_for")
        return authorizer(plan=plan, step=step, inputs=resolved_inputs)

    def _no_progress(self, plan: Plan, failed_step: PlanStep) -> bool:
        try:
            recent = self._repo.recent_failed_tool_refs(plan.id, limit=NO_PROGRESS_WINDOW)
        except Exception as exc:
            logger.warning("failure_history_unavailable error_type=%s", type(exc).__name__)
            failed_step.error = (
                "failure_history_unavailable：无法核对失败历史，已停止自动重规划；"
                "请检查执行记录后重试。"
            )
            self._repo.update_step(failed_step)
            return True
        return recent.count(failed_step.tool_ref.label()) >= NO_PROGRESS_THRESHOLD

    def _set_plan_status(self, plan: Plan, status: PlanStatus) -> None:
        if plan.status == status:
            return
        self._repo.set_plan_status(plan.id, status)
        plan.status = status

    def _set_step_status(self, step: PlanStep, status: StepStatus) -> None:
        if step.status != status:
            self._state.assert_step_transition(step.status, status)
            step.status = status
        self._repo.update_step(step)

    def _dispatch(self, event: str, payload: dict, *, task_id: str) -> None:
        if self._hooks is None:
            return
        try:
            self._hooks.dispatch(event, payload, task_id=task_id)
        except Exception as exc:
            # These notifications follow a durable state change. Completion
            # hooks use complete_step/complete_workflow and remain fail-closed.
            logger.warning("hook_dispatch_failed event=%s error_type=%s", event, type(exc).__name__)
            return


def _dig(value: Any, path: str, *, ref: str):
    current: Any = value
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
            continue
        if isinstance(current, (list, tuple)) and part.isdigit():
            index = int(part)
            if index < len(current):
                current = current[index]
                continue
        raise RefResolutionError(ref, f"path segment {part!r} is missing")
    return current


def _bounded_input_summary(payload: dict) -> dict:
    summary = {}
    for key, value in payload.items():
        if isinstance(value, (str, int, float, bool)) or value is None:
            summary[key] = value
        elif isinstance(value, list):
            summary[key] = {"type": "list", "len": len(value), "sample": value[:5]}
        elif isinstance(value, dict):
            summary[key] = {"type": "dict", "keys": sorted(str(item) for item in value.keys())[:20]}
        else:
            summary[key] = {"type": type(value).__name__}
    return summary


def _tool_manifest_details(registry, ref) -> tuple[str | None, str | None]:
    if registry is None or not hasattr(registry, "resolve_with_manifest"):
        return ref.version or None, None
    try:
        manifest, _tool = registry.resolve_with_manifest(ref)
    except Exception:
        return ref.version or None, None
    version = str(getattr(manifest, "version", "") or ref.version or "").strip() or None
    checksum = str(getattr(manifest, "checksum", "") or "").strip()
    if checksum:
        manifest_hash = checksum if checksum.startswith("sha256:") else f"sha256:{checksum}"
    else:
        manifest_hash = _payload_hash(manifest_to_dict(manifest))
    return version, manifest_hash


def _is_sha256_ref(value: object) -> bool:
    text = str(value or "")
    digest = text.removeprefix("sha256:")
    return (
        text.startswith("sha256:")
        and len(digest) == 64
        and all(character in "0123456789abcdefABCDEF" for character in digest)
    )


def _result_dataset_bindings(
    output: dict,
    *,
    task_id: str,
    db_path,
) -> list[dict[str, str]]:
    """Freeze task ownership and content identity for materialized results."""

    repository = DatasetRepository(db_path)
    bindings: list[dict[str, str]] = []
    for dataset_id in result_dataset_ids(output):
        try:
            dataset = repository.get_dataset(dataset_id)
        except KeyError:
            continue
        content_hash = str(getattr(dataset, "content_hash", "") or "")
        if (
            dataset is None
            or str(dataset.task_id) != str(task_id)
            or len(content_hash) != 64
            or any(character not in "0123456789abcdef" for character in content_hash)
        ):
            continue
        bindings.append(
            {
                "dataset_id": str(dataset.id),
                "content_hash": content_hash,
            }
        )
    return bindings


def _parent_output_refs(repo, step: PlanStep) -> list[str]:
    refs = []
    for dep_id in step.depends_on:
        try:
            ref = repo.latest_step_output_ref(dep_id)
        except Exception:
            ref = None
        if ref:
            refs.append(ref)
    return refs


def _find_step(plan: Plan, step_id: str) -> PlanStep | None:
    for step in plan.steps:
        if step.id == step_id:
            return step
    return None


def _last_executed_step(plan: Plan) -> PlanStep | None:
    executed = [
        step
        for step in plan.steps
        if step.status in {StepStatus.DONE, StepStatus.SKIPPED}
    ]
    return max(executed, key=lambda step: (step.index, step.id), default=None)


def _final_review_failure_replannable(review: FinalReview) -> bool:
    return not any(
        "invalid " in item and " threshold" in item
        for item in review.open_items
    )


def _has_deterministic_failure(step: PlanStep) -> bool:
    return any(
        verdict.reviewer == "deterministic" and not verdict.passed
        for verdict in step.review_verdicts
    )


def _is_fatal_error(error: str | None) -> bool:
    lowered = str(error or "").lower()
    return any(
        marker in lowered
        for marker in (
            "schema",
            "contract",
            "explicit retry required",
            "explicit reconciliation required",
            "interrupted during running",
        )
    )
