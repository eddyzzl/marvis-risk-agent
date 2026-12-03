"""A transient renew failure must not stop the lease heartbeat."""
from datetime import UTC, datetime, timedelta
import sqlite3
import time
from types import SimpleNamespace

from marvis.operations.repository import StaleRunLeaseError
from marvis.operations.scheduler import LocalScheduler


class Store:
    def __init__(self, failures):
        self.failures = list(failures)
        self.calls = 0

    def renew_run_lease(self, claim, *, lease_seconds):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)

    renew_notification_lease = renew_run_lease


def scheduler(store):
    instance = LocalScheduler.__new__(LocalScheduler)
    instance._store = store
    return instance


def run_claim():
    now = datetime.now(UTC)
    return SimpleNamespace(claimed_at=now, lease_expires_at=now + timedelta(seconds=0.3))


def notification_claim():
    now = datetime.now(UTC)
    return SimpleNamespace(notification=SimpleNamespace(updated_at=now), lease_expires_at=now + timedelta(seconds=1))


def test_run_heartbeat_survives_a_busy_database():
    store = Store([sqlite3.OperationalError("database is locked")])
    with scheduler(store)._renewing_lease(run_claim()):
        time.sleep(0.45)
    assert store.calls >= 3


def test_run_heartbeat_stops_once_the_lease_is_really_lost():
    store = Store([StaleRunLeaseError("lost")] * 10)
    with scheduler(store)._renewing_lease(run_claim()):
        time.sleep(0.45)
    assert store.calls == 1


def test_notification_heartbeat_survives_a_busy_database():
    store = Store([sqlite3.OperationalError("database is locked")])
    with scheduler(store)._renewing_notification_lease(notification_claim()):
        time.sleep(1.1)
    assert store.calls >= 2
