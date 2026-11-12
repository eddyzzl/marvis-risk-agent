from concurrent.futures import ThreadPoolExecutor
import threading

from fastapi.testclient import TestClient

from marvis.agent_memory.consolidation import (
    CONSOLIDATION_TRIGGERS,
    ConsolidationScheduler,
)
from marvis.agent_memory.distillation import DistillationEngine
from marvis.agent_memory.evolution import EvolutionManager
from marvis.agent_memory.models import MemoryCandidate
from marvis.agent_memory.store import AgentMemoryStore
from marvis.app import create_app
from marvis.db import init_db
from marvis.memory_policy import MemoryPolicySettings, load_memory_policy, save_memory_policy


def test_consolidation_event_distills_and_throttles(tmp_path):
    db_path = tmp_path / "app.sqlite"
    init_db(db_path)
    store = AgentMemoryStore(db_path)
    store.create(
        MemoryCandidate(
            memory_type="field_convention",
            summary="字段口径：目标字段=bad_flag",
            payload={"target_col": "bad_flag"},
        )
    )
    scheduler = ConsolidationScheduler(
        DistillationEngine(store),
        EvolutionManager(store),
        store,
        async_mode=False,
        throttle_seconds=3600,
    )

    scheduler.on_event("memory.after_save", {"memory_type": "field_convention"})
    first = store.get_active_distillation("field_convention:target_col")
    scheduler.on_event("memory.after_save", {"memory_type": "field_convention"})
    second = store.get_active_distillation("field_convention:target_col")

    assert first is not None
    assert second is not None
    assert second.id == first.id
    assert store.last_consolidated_at("field_convention") is not None


def test_consolidation_event_respects_auto_distill_policy(tmp_path):
    db_path = tmp_path / "app.sqlite"
    init_db(db_path)
    save_memory_policy(
        tmp_path,
        MemoryPolicySettings(reference_cross_task=True, auto_distill=False),
    )
    store = AgentMemoryStore(db_path)
    store.create(
        MemoryCandidate(
            memory_type="field_convention",
            summary="字段口径：目标字段=bad_flag",
            payload={"target_col": "bad_flag"},
        )
    )
    scheduler = ConsolidationScheduler(
        DistillationEngine(store),
        EvolutionManager(store),
        store,
        async_mode=False,
        auto_enabled=lambda: load_memory_policy(tmp_path).auto_distill,
    )

    scheduler.on_event("memory.after_save", {"memory_type": "field_convention"})

    assert store.get_active_distillation("field_convention:target_col") is None
    assert store.last_consolidated_at("field_convention") is None
    assert scheduler.consolidate_all(["field_convention"]) == {
        "field_convention": {"count": 1, "errors": 0}
    }
    assert store.get_active_distillation("field_convention:target_col") is not None


def test_consolidate_all_returns_counts_and_failures_do_not_escape(tmp_path):
    db_path = tmp_path / "app.sqlite"
    init_db(db_path)
    store = AgentMemoryStore(db_path)
    scheduler = ConsolidationScheduler(
        _BrokenDistiller(),
        EvolutionManager(store),
        store,
        async_mode=False,
    )

    scheduler.on_event("memory.after_save", {"memory_type": "field_convention"})
    assert scheduler.consolidate_all(["field_convention"]) == {
        "field_convention": {"count": 0, "errors": 1}
    }


def test_app_registers_memory_consolidation_hooks(tmp_path):
    client = TestClient(create_app(tmp_path))

    scheduler = client.app.state.memory_consolidation_scheduler
    dispatcher = client.app.state.hook_dispatcher

    assert isinstance(scheduler, ConsolidationScheduler)
    assert {
        event: dispatcher.listener_count(event)
        for event in CONSOLIDATION_TRIGGERS
    } == {event: 1 for event in CONSOLIDATION_TRIGGERS}


class _BrokenDistiller:
    def distill_category(self, _category):
        raise RuntimeError("boom")


class _BlockingDistiller:
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.finished = threading.Event()
        self.calls = 0
        self.lock = threading.Lock()

    def distill_category(self, _category):
        with self.lock:
            self.calls += 1
            first = self.calls == 1
        if first:
            self.started.set()
            assert self.release.wait(10), "test did not release the distiller"
        self.finished.set()
        return []


def test_concurrent_events_reserve_category_before_starting_worker(tmp_path):
    db_path = tmp_path / "app.sqlite"
    init_db(db_path)
    store = AgentMemoryStore(db_path)
    distiller = _BlockingDistiller()
    schedulers = [
        ConsolidationScheduler(distiller, EvolutionManager(store), store)
        for _ in range(2)
    ]
    try:
        schedulers[0].on_event("memory.after_save", {"category": "field_convention"})
        assert distiller.started.wait(5)
        with ThreadPoolExecutor(max_workers=8) as callers:
            results = list(callers.map(
                lambda i: schedulers[i % 2].on_event(
                    "memory.after_save", {"category": "field_convention"}
                ),
                range(16),
            ))
        assert all(result == {"field_convention": "already_running"} for result in results)
        assert distiller.calls == 1
    finally:
        distiller.release.set()
        assert distiller.finished.wait(5)


def test_manual_consolidation_does_not_race_an_existing_background_job(tmp_path):
    db_path = tmp_path / "app.sqlite"
    init_db(db_path)
    store = AgentMemoryStore(db_path)
    distiller = _BlockingDistiller()
    automatic = ConsolidationScheduler(distiller, EvolutionManager(store), store)
    manual = ConsolidationScheduler(distiller, EvolutionManager(store), store, async_mode=False)
    try:
        automatic.on_event("memory.after_save", {"category": "field_convention"})
        assert distiller.started.wait(5)
        assert manual.consolidate_all(["field_convention"]) == {
            "field_convention": {"count": 0, "errors": 0, "status": "already_running"}
        }
        assert distiller.calls == 1
    finally:
        distiller.release.set()
        assert distiller.finished.wait(5)


def test_failed_consolidation_releases_reservation_for_retry(tmp_path):
    db_path = tmp_path / "app.sqlite"
    init_db(db_path)
    store = AgentMemoryStore(db_path)
    scheduler = ConsolidationScheduler(
        _BrokenDistiller(), EvolutionManager(store), store, async_mode=False,
    )
    assert scheduler.consolidate_all(["field_convention"])["field_convention"]["errors"] == 1
    scheduler._distill = DistillationEngine(store)
    assert scheduler.consolidate_all(["field_convention"]) == {
        "field_convention": {"count": 0, "errors": 0}
    }


def test_worker_submission_failure_does_not_leave_category_reserved(tmp_path, monkeypatch):
    from marvis.agent_memory import consolidation

    db_path = tmp_path / "app.sqlite"
    init_db(db_path)
    store = AgentMemoryStore(db_path)
    scheduler = ConsolidationScheduler(
        DistillationEngine(store), EvolutionManager(store), store, async_mode=False,
    )

    class RejectedExecutor:
        def submit(self, _callback):
            raise RuntimeError("executor unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(consolidation, "_EXECUTOR", RejectedExecutor())
        assert scheduler.consolidate_all(["field_convention"])["field_convention"]["errors"] == 1
    assert scheduler.consolidate_all(["field_convention"]) == {
        "field_convention": {"count": 0, "errors": 0}
    }
