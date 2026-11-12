"""Bound one Agent turn, including planners and lazily created model clients."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import copy
from dataclasses import replace
import math
import time

from marvis.llm_client import LLMBudgetStop, OpenAICompatibleLLMClient, current_llm_budget


DEFAULT_TURN_MAX_CALLS = 10
DEFAULT_TURN_MAX_SECONDS = 900.0


class TurnBudgetExceeded(LLMBudgetStop):
    """Internal stop signal caught only by the outer Agent turn boundary.

    Model interpreters intentionally catch Exception to produce fallbacks. A
    budget stop must unwind past all of them without authorizing more work.
    """

    def __init__(self, budget: TurnBudget, reason: str):
        super().__init__(reason)
        self.budget = budget
        self.reason = reason


class TurnBudget:
    def __init__(
        self,
        *,
        max_calls: int = DEFAULT_TURN_MAX_CALLS,
        max_seconds: float = DEFAULT_TURN_MAX_SECONDS,
        clock: Callable[[], float] | None = None,
        deadline: float | None = None,
        scope: str = "turn",
    ):
        self.max_calls = max(1, int(max_calls))
        self.max_seconds = float(max_seconds)
        self._clock = clock or time.monotonic
        self.deadline = self._clock() + self.max_seconds
        if deadline is not None:
            self.deadline = min(self.deadline, deadline)
        self.scope = scope
        self.calls_used = 0
        self._sections: dict[str, TurnBudget] = {}

    def section(self, key: str, *, max_calls: int) -> TurnBudget:
        self.check_time()
        if key not in self._sections:
            self._sections[key] = TurnBudget(
                max_calls=max_calls, max_seconds=self.max_seconds,
                clock=self._clock, deadline=self.deadline, scope="review",
            )
        return self._sections[key]

    @classmethod
    def from_client(cls, client) -> TurnBudget:
        profile = getattr(client, "profile", None)
        profile = profile if isinstance(profile, Mapping) else {}
        return cls(
            max_calls=int(_positive_limit(profile.get("turn_max_calls"), DEFAULT_TURN_MAX_CALLS)),
            max_seconds=_positive_limit(profile.get("turn_max_seconds"), DEFAULT_TURN_MAX_SECONDS),
        )

    def check_time(self) -> None:
        if self._clock() >= self.deadline:
            raise TurnBudgetExceeded(self, "deadline")

    def begin_call(self) -> None:
        self.check_time()
        if self.calls_used >= self.max_calls:
            raise TurnBudgetExceeded(self, "max_calls")
        self.calls_used += 1

    def wrap(self, client):
        if isinstance(client, _BudgetedClient):
            client = client._client
        if client is None or isinstance(client, OpenAICompatibleLLMClient):
            # Native clients consult the ContextVar themselves. This also covers
            # new clients created inside recovery responders and tool factories.
            return client
        return _BudgetedClient(client, self)


class _BudgetedClient:
    def __init__(self, client, budget: TurnBudget):
        self._client = client
        self._budget = budget

    def __getattr__(self, name):
        return getattr(self._client, name)

    def complete(self, *args, **kwargs):
        budget = current_llm_budget() or self._budget
        budget.begin_call()
        try:
            result = self._client.complete(*args, **kwargs)
        except Exception:
            budget.check_time()
            raise
        budget.check_time()
        return result


def bind_turn_budget(runtime, budget: TurnBudget):
    """Copy request dependencies without mutating the shared application planner."""
    planner = runtime.planner
    factory = getattr(planner, "_llm_factory", None)
    if callable(factory):
        planner = copy(planner)

        def scoped_factory(*args, **kwargs):
            return budget.wrap(factory(*args, **kwargs))

        planner._llm_factory = scoped_factory
    return replace(runtime, llm_client=budget.wrap(runtime.llm_client), planner=planner, llm_budget=budget)


def budget_stop_response(repo, task_id: str, error: TurnBudgetExceeded) -> dict:
    budget = error.budget
    limit = (
        f"模型调用次数上限（{budget.max_calls} 次）"
        if error.reason == "max_calls" else "处理时限"
    )
    subject = "本轮自动审查" if budget.scope == "auto" else "本轮"
    repo.add_agent_message(
        task_id,
        role="assistant",
        stage="chat",
        content=(
            f"{subject}已达到{limit}，已停止后续操作。"
            "此前已完成的步骤和产物保持不变。请查看最新结果，缩小请求范围或发起下一轮。"
        ),
        metadata={
            "intent": "agent_budget_exhausted",
            "kind": "llm_turn_budget",
            "code": "llm_turn_budget_exhausted",
            "reason": error.reason,
            "budget_scope": budget.scope,
            "calls_used": budget.calls_used,
            "max_calls": budget.max_calls,
            "max_seconds": budget.max_seconds,
        },
    )
    return {
        "task_id": task_id,
        "status": "clarification_required",
        "code": "llm_turn_budget_exhausted",
        "messages": repo.list_agent_messages(task_id),
    }


def _positive_limit(value, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) and number >= 1 else default
