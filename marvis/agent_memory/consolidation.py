from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import logging
from pathlib import Path
import threading

from marvis.agent_memory.models import MEMORY_TYPES, normalize_memory_type


logger = logging.getLogger(__name__)


CONSOLIDATION_TRIGGERS = {"validation.completed", "report.after_generate", "memory.after_save"}

# Shared by hook and HTTP schedulers, which may be separate instances for the
# same workspace. Reserve before submitting so queued work is deduplicated too.
_SCHEDULE_LOCK = threading.Lock()
_PENDING: set[tuple[str, str]] = set()
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="marvis-memory")


class ConsolidationScheduler:
    def __init__(
        self,
        distillation_engine,
        evolution_manager,
        store,
        *,
        throttle_seconds: int = 300,
        async_mode: bool = True,
        auto_enabled: Callable[[], bool] | None = None,
    ):
        self._distill = distillation_engine
        self._evolve = evolution_manager
        self._store = store
        self._throttle_seconds = int(throttle_seconds)
        self._async_mode = async_mode
        self._auto_enabled = auto_enabled or (lambda: True)
        self._workspace_key = str(Path(store.db_path).resolve())

    def on_event(self, event: str, payload: dict) -> dict[str, str]:
        if event not in CONSOLIDATION_TRIGGERS:
            return {}
        if not self._auto_enabled():
            return {}
        result = {}
        categories = _categories_for_event(event, payload)
        for category in categories:
            status = self._reserve(category, throttle=True)
            if status is not None:
                result[category] = status
                continue
            try:
                future = self._submit(category)
                if not self._async_mode:
                    future.result()
                result[category] = "scheduled" if self._async_mode else "completed"
            except Exception:
                logger.warning("consolidation scheduling failed for category %s", category, exc_info=True)
                result[category] = "failed"
        return result

    def consolidate_all(self, categories: list[str] | None = None) -> dict:
        result = {}
        selected = categories or [item for item in MEMORY_TYPES if item != "skill_experience_reserved"]
        for category in selected:
            normalized = normalize_memory_type(category)
            status = self._reserve(normalized, throttle=False)
            if status is not None:
                result[normalized] = {"count": 0, "errors": 0, "status": status}
                continue
            try:
                count, errors = self._submit(normalized).result()
            except Exception:
                logger.warning("consolidation failed for category %s", normalized, exc_info=True)
                result[normalized] = {"count": 0, "errors": 1}
                continue
            result[normalized] = {"count": count, "errors": errors}
        return result

    def _reserve(self, category: str, *, throttle: bool) -> str | None:
        key = (self._workspace_key, category)
        with _SCHEDULE_LOCK:
            if key in _PENDING:
                return "already_running"
            if throttle and self._recently_consolidated(category):
                return "throttled"
            _PENDING.add(key)
        return None

    def _release(self, category: str) -> None:
        with _SCHEDULE_LOCK:
            _PENDING.discard((self._workspace_key, category))

    def _submit(self, category: str):
        def run_reserved():
            try:
                return self._consolidate(category)
            except Exception:
                logger.warning("consolidation failed for category %s", category, exc_info=True)
                raise
            finally:
                self._release(category)

        try:
            return _EXECUTOR.submit(run_reserved)
        except Exception:
            self._release(category)
            raise

    def _consolidate(self, category: str) -> tuple[int, int]:
        count = 0
        candidates = self._distill.distill_category(category)
        for candidate in candidates:
            self._evolve.upsert_with_evolution(candidate)
            count += 1
        errors = getattr(self._distill, "last_error_count", 0)
        self._store.mark_consolidated(category, at=_now_iso())
        return count, errors

    def _recently_consolidated(self, category: str) -> bool:
        last = self._store.last_consolidated_at(category)
        if not last:
            return False
        try:
            last_at = datetime.fromisoformat(last)
        except ValueError:
            return False
        return (_now() - last_at).total_seconds() < self._throttle_seconds

def _categories_for_event(event: str, payload: dict) -> list[str]:
    if event == "validation.completed":
        return ["model_experience", "validation_pitfall", "field_convention", "task_experience"]
    if event == "report.after_generate":
        return ["task_experience"]
    category = payload.get("memory_type") or payload.get("category")
    if category:
        return [normalize_memory_type(str(category))]
    return [item for item in MEMORY_TYPES if item != "skill_experience_reserved"]


def _now() -> datetime:
    return datetime.now(UTC)


def _now_iso() -> str:
    return _now().isoformat()


__all__ = ["CONSOLIDATION_TRIGGERS", "ConsolidationScheduler"]
