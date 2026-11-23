"""Application assembly for the local operations scheduler.

The runtime deliberately receives already-bound deterministic executors from
server code.  A schedule can select only an exact reference present when the
runtime was constructed; references are never interpreted as imports, module
paths, or user-supplied callables.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Callable, Mapping
import uuid
import secrets
import threading

from marvis.operations.contracts import ScheduleContract
from marvis.operations.notifications import NotificationAdapter, NotificationRedactor
from marvis.operations.repository import (
    NotificationRecord,
    OperationsStore,
    PeriodRecord,
    ScheduleRecord,
)
from marvis.operations.scheduler import (
    LocalScheduler,
    MonitoringExecutor,
    ScheduledRunRequest,
    TickReport,
)
from marvis.settings import Settings
from marvis.operations.monitoring import BUILTIN_MONITORS, BuiltinMonitoringExecutor
from marvis.operations.local_inbox import LocalInboxAdapter
from marvis.operations.delivery import DurableFanoutAdapter
from marvis.operations.outbound import load_notification_outlets
from marvis.operations.lifecycle import OperationsLoop
from marvis.operations.portfolio import BuiltinPortfolioExecutor, PORTFOLIO_REF
from marvis.operations.decision_feedback import (
    BuiltinDecisionFeedbackExecutor,
    FEEDBACK_REF,
)


class UnknownMonitoringReference(ValueError):
    """A schedule named an executor not bound by trusted server assembly."""


@dataclass(frozen=True)
class RecoveryReport:
    """Result of an explicit, side-effect-free lease recovery pass."""

    period_leases_recovered: int
    notification_leases_recovered: int
    period_keys: tuple[str, ...]
    notification_ids: tuple[str, ...]


class OperationsRuntime:
    """Workspace-scoped operations store and synchronous scheduler."""

    def __init__(
        self,
        settings: Settings,
        *,
        executor_allowlist: Mapping[str, MonitoringExecutor],
        owner_id: str | None = None,
        clock: Callable[[], datetime] | None = None,
        notification_adapter: NotificationAdapter | None = None,
        notification_redactor: NotificationRedactor | None = None,
        builtin_tool_runner=None,
    ) -> None:
        if not isinstance(settings, Settings):
            raise ValueError("settings must be a Settings instance")
        if not isinstance(executor_allowlist, Mapping):
            raise ValueError("executor_allowlist must be a mapping")
        bound: dict[str, MonitoringExecutor] = {}
        for raw_ref, executor in executor_allowlist.items():
            ref = _monitoring_ref(raw_ref)
            if not callable(executor):
                raise ValueError(f"executor for {ref!r} must be callable")
            bound[ref] = executor
        resolved_owner = owner_id or f"marvis-operations-{uuid.uuid4().hex}"
        if not isinstance(resolved_owner, str) or not resolved_owner.strip():
            raise ValueError("owner_id must be non-empty text")

        self.settings = settings
        self.store = OperationsStore(settings.db_path, clock=clock)
        self.stop_event = threading.Event()
        self.builtin_executor = None
        if builtin_tool_runner is not None:
            self.builtin_executor = BuiltinMonitoringExecutor(
                settings,
                self.store,
                builtin_tool_runner,
                clock=clock,
                stop_event=self.stop_event,
            )
            bound.update({ref: self.builtin_executor for ref in BUILTIN_MONITORS})
            for ref, kind in (
                (PORTFOLIO_REF, BuiltinPortfolioExecutor),
                (FEEDBACK_REF, BuiltinDecisionFeedbackExecutor),
            ):
                bound[ref] = kind(
                    settings,
                    self.store,
                    builtin_tool_runner,
                    clock=clock,
                    stop_event=self.stop_event,
                )
        self._executors = MappingProxyType(bound)
        self.local_inbox = None
        self.external_delivery_store = None
        self.notification_channels = ()
        self.loop = None
        self._scheduler = LocalScheduler(
            self.store,
            executor=self._execute,
            owner_id=resolved_owner,
            clock=clock,
            notification_adapter=notification_adapter,
            notification_redactor=notification_redactor,
            stop_requested=self.stop_event.is_set,
        )

    @property
    def allowed_monitoring_refs(self) -> tuple[str, ...]:
        return tuple(sorted(self._executors))

    def publish_schedule(
        self,
        contract: ScheduleContract,
        *,
        expected_revision: int,
    ) -> ScheduleRecord:
        if not isinstance(contract, ScheduleContract):
            raise ValueError("contract must be a ScheduleContract")
        self.validate_schedule(contract)
        return self.store.publish_schedule(
            contract,
            expected_revision=expected_revision,
        )

    def validate_schedule(self, contract):
        executor = self._require_executor(contract.monitoring_ref)
        validator = getattr(executor, "validate", None)
        if callable(validator):
            validator(contract)

    def tick(
        self,
        *,
        catch_up_budget: int,
        notification_budget: int = 0,
    ) -> TickReport:
        return self._scheduler.tick(
            catch_up_budget=catch_up_budget,
            notification_budget=notification_budget,
        )

    def recover(self) -> RecoveryReport:
        periods: tuple[PeriodRecord, ...] = self.store.recover_expired_leases()
        notifications: tuple[NotificationRecord, ...] = (
            self.store.recover_expired_notification_leases()
        )
        return RecoveryReport(
            period_leases_recovered=len(periods),
            notification_leases_recovered=len(notifications),
            period_keys=tuple(period.period.key for period in periods),
            notification_ids=tuple(
                notification.notification_id for notification in notifications
            ),
        )

    def _execute(self, request: ScheduledRunRequest):
        executor = self._require_executor(request.monitoring_ref)
        from marvis.institution.policy import actor_context
        from marvis.operations.schedule_proposals import binding_identity, schedule_task
        from marvis.operations.monitoring import MonitoringExecutionError

        record = self.store.get_schedule(
            request.schedule_id, revision=request.schedule_revision
        )
        contract = record.contract
        with actor_context(
            self.settings.db_path,
            contract.execution_actor_id,
            schedule_task(contract)
            if any(
                (
                    contract.monitoring_binding,
                    contract.portfolio_binding,
                    contract.feedback_binding,
                )
            )
            else None,
        ):
            if (
                contract.runtime_binding_hash
                and binding_identity(self, contract) != contract.runtime_binding_hash
            ):
                raise MonitoringExecutionError("scheduled_binding_changed")
            return executor(request)

    def _require_executor(self, monitoring_ref: str) -> MonitoringExecutor:
        ref = _monitoring_ref(monitoring_ref)
        try:
            return self._executors[ref]
        except KeyError as exc:
            raise UnknownMonitoringReference(
                f"monitoring_ref is not in the server allowlist: {ref}"
            ) from exc


def build_operations_runtime(
    settings: Settings,
    *,
    executor_allowlist: Mapping[str, MonitoringExecutor] | None = None,
    clock: Callable[[], datetime] | None = None,
    tool_runner=None,
    notification_secret: bytes | None = None,
) -> OperationsRuntime:
    """Bind trusted built-ins and actual local inbox delivery at app assembly.

    Explicit custom allowlists remain available for host integrations; they do
    not resolve user-controlled imports and are not enabled by schedule data.
    """
    outlets = load_notification_outlets(settings.workspace)
    if notification_secret is None and outlets.channels:
        from marvis.routers.plugins import ensure_plugin_admin_token
        notification_secret = ensure_plugin_admin_token(settings.plugin_admin_token_path).encode()
    secret = notification_secret or secrets.token_bytes(32)
    inbox = LocalInboxAdapter(settings.db_path, clock=clock)
    fanout = DurableFanoutAdapter(inbox, outlets, secret=secret, clock=clock)
    runtime = OperationsRuntime(
        settings,
        executor_allowlist=executor_allowlist or {},
        clock=clock,
        builtin_tool_runner=tool_runner if executor_allowlist is None else None,
        notification_adapter=fanout,
        notification_redactor=NotificationRedactor(secret),
    )
    runtime.local_inbox = inbox
    runtime.external_delivery_store = fanout.store
    runtime.notification_channels = tuple({"id": channel.id, "kind": channel.kind} for channel in outlets.channels)
    runtime.loop = OperationsLoop(runtime)
    return runtime


def _monitoring_ref(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 200:
        raise ValueError("monitoring_ref must be non-empty text up to 200 characters")
    return value.strip()
