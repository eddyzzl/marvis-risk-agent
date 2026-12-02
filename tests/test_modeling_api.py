"""End-to-end HTTP test of the modeling entry through the generic PlanDriver.

task_type='modeling' is routed to the plan-conversation driver (NOT the retired
ModelingSession prototype): leakage-aware screen -> [confirm features] -> tune +
train -> [confirm model] -> model-development report. Most tests exercise the
no-LLM manual scenario; the governed Agent-mode test installs a non-network gate
client and uses natural-language confirmations through the full multi-file flow.
These tests run real screening/tuning/training, so they are slow.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from marvis.agent.modeling_setup import ModelingSetupError, build_modeling_proposal
from marvis.app import create_app
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.db import DatasetRepository, ModelingRepository, TaskRepository, connect
from marvis.plugins.manifest import ToolRef


def _sample_dir(root: Path, n: int = 4000) -> Path:
    src = root / "modeling_material"
    src.mkdir(parents=True, exist_ok=True)
    rng = np.random.RandomState(11)
    s1, s2, s3 = rng.normal(size=n), rng.normal(size=n), rng.normal(size=n)
    p = 1 / (1 + np.exp(-(0.9 * s1 + 0.7 * s2 - 0.6 * s3 - 1.3)))
    y = (rng.uniform(size=n) < p).astype(float)
    split = np.array(["train"] * n, dtype=object)
    split[int(n * 0.5):int(n * 0.7)] = "test"
    split[int(n * 0.7):] = "oot"
    pd.DataFrame({
        "cust_id": np.arange(n),
        "sig1": s1, "sig2": s2, "sig3": s3,
        "long_y": y, "model_flag": split,
    }).to_parquet(src / "sample.parquet")
    return src


def _multiclass_dir(root: Path, n: int = 900) -> Path:
    """A 3-class (credit grade) sample for the §8.3 multiclass conversational flow."""
    src = root / "multiclass_material"
    src.mkdir(parents=True, exist_ok=True)
    rng = np.random.RandomState(7)
    grade = rng.randint(0, 3, n)
    split = np.array(["train"] * n, dtype=object)
    split[int(n * 0.55):int(n * 0.75)] = "test"
    split[int(n * 0.75):] = "oot"
    pd.DataFrame({
        "f1": grade + rng.uniform(size=n) * 0.5,
        "f2": (2 - grade) + rng.uniform(size=n) * 0.5,
        "grade": grade, "model_flag": split,
    }).to_parquet(src / "sample.parquet")
    return src


def _continuous_dir(root: Path, n: int = 240) -> Path:
    src = root / "continuous_material"
    src.mkdir(parents=True, exist_ok=True)
    rng = np.random.RandomState(17)
    split = np.array(["train"] * n, dtype=object)
    split[int(n * 0.6):int(n * 0.8)] = "test"
    split[int(n * 0.8):] = "oot"
    pd.DataFrame({
        "f1": rng.normal(size=n),
        "f2": rng.normal(size=n),
        "income": 3000 + rng.normal(size=n) * 300,
        "model_flag": split,
    }).to_parquet(src / "sample.parquet")
    return src


def _business_material_dir(root: Path, n: int = 900) -> Path:
    src = root / "business_modeling_material"
    src.mkdir(parents=True, exist_ok=True)
    rng = np.random.RandomState(29)
    sig1 = rng.normal(size=n)
    sig2 = rng.normal(size=n)
    sig3 = rng.normal(size=n)
    score = 0.8 * sig1 - 0.5 * sig2 + 0.4 * sig3
    p = 1 / (1 + np.exp(-(score - 0.8)))
    y = (rng.uniform(size=n) < p).astype(float)
    split = np.array(["train"] * n, dtype=object)
    split[int(n * 0.55):int(n * 0.75)] = "test"
    split[int(n * 0.75):] = "oot"
    months = np.array(["2025-10", "2025-11", "2025-12", "2026-01"], dtype=object)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "sig1": sig1,
        "sig2": sig2,
        "sig3": sig3,
        "long_y": y,
        "model_flag": split,
        "loan_month": months[np.arange(n) % len(months)],
        "rate": 0.08 + rng.uniform(size=n) * 0.12,
        "amount": 5000 + rng.randint(0, 20000, size=n),
        "term": rng.choice([6, 12, 18, 24], size=n),
        "drawdown": 3000 + rng.randint(0, 15000, size=n),
        "limit": 8000 + rng.randint(0, 40000, size=n),
        "mob1": y,
        "mob2": np.where(rng.uniform(size=n) < p * 0.85, 1.0, 0.0),
        "mob3": np.where(rng.uniform(size=n) < p * 0.75, 1.0, 0.0),
    }).to_parquet(src / "sample.parquet")
    pd.DataFrame({
        "特征名": ["sig1", "sig2", "sig3"],
        "含义": ["收入稳定性", "负债压力", "交易活跃度"],
        "产品名称": ["征信评分", "借贷画像", "交易评分"],
        "厂商名称": ["数据厂商A", "数据厂商B", "数据厂商C"],
    }).to_csv(src / "feature_dictionary.csv", index=False, encoding="utf-8-sig")
    return src


def _last_assistant(messages: list[dict]) -> dict:
    return [m for m in messages if m["role"] == "assistant"][-1]


def test_modeling_setup_message_rolls_back_with_plan_creation(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    src = _sample_dir(tmp_path, n=80)
    task_id = client.post(
        "/api/tasks",
        json={
            "model_name": "建模开始消息原子提交",
            "validator": "qa",
            "source_dir": str(src),
            "task_type": "modeling",
            "run_mode": "manual",
            "recipes": ["lr"],
        },
    ).json()["id"]
    original_create_plan = client.app.state.plan_repo.create_plan
    fail_once = True

    def create_plan_with_callback_failure(plan, *, on_connection=None):
        nonlocal fail_once
        if not fail_once:
            return original_create_plan(plan, on_connection=on_connection)
        fail_once = False

        def callback_then_fail(conn):
            assert on_connection is not None
            on_connection(conn)
            raise RuntimeError("injected failure after setup persistence")

        return original_create_plan(plan, on_connection=callback_then_fail)

    monkeypatch.setattr(
        client.app.state.plan_repo,
        "create_plan",
        create_plan_with_callback_failure,
    )

    failed = client.post(f"/api/tasks/{task_id}/agent/start", json={})

    assert failed.status_code == 202, failed.text
    assert client.app.state.plan_repo.list_plans_for_task(task_id) == []
    failed_messages = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    assert not any(
        item["role"] == "assistant"
        and item.get("content", "").startswith("开始建模:样本 `")
        for item in failed_messages
    )

    retried = client.post(f"/api/tasks/{task_id}/agent/start", json={})

    assert retried.status_code == 202, retried.text
    assert len(client.app.state.plan_repo.list_plans_for_task(task_id)) == 1
    retried_messages = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    assert sum(
        item["role"] == "assistant"
        and item.get("content", "").startswith("开始建模:样本 `")
        for item in retried_messages
    ) == 1


_TYPED_GATE_SNAPSHOT_FIELDS = frozenset(
    {
        "expected_plan_status",
        "expected_plan_revision",
        "expected_plan_fingerprint",
        "expected_step_fingerprint",
    }
)


def _typed_gate_action_payload(
    message: dict,
    *,
    action: str,
    content: str = "确认",
    selection: list[str] | None = None,
    adjust_params: dict[str, object] | None = None,
) -> dict[str, object]:
    """Build a browser action from the exact gate snapshot returned by GET."""

    metadata = message.get("metadata") or {}
    snapshot = metadata.get("confirmation_snapshot") or {}
    assert _TYPED_GATE_SNAPSHOT_FIELDS <= set(snapshot), metadata
    assert metadata.get("plan_id") and metadata.get("step_id"), metadata
    payload: dict[str, object] = {
        "content": content,
        "ui_action": action,
        "expected_plan_id": metadata["plan_id"],
        "expected_step_id": metadata["step_id"],
        **snapshot,
        "acceptance_mode": "manual",
    }
    if selection is not None:
        payload["selection"] = selection
    if adjust_params is not None:
        payload["adjust_params"] = adjust_params
    return payload


def _modeling_setup_message(messages: list[dict]) -> dict:
    """The 建模 setup chat message (carries proposal.notes: split/OOT wording),
    which precedes the plan-overview gate."""
    return next(
        m for m in messages
        if m["role"] == "assistant" and (m.get("metadata") or {}).get("intent") == "modeling"
    )


def _gate_confirmation_payload(
    message: dict,
    *,
    content: str = "确认",
) -> dict:
    """Mirror the visible gate action, including explicit champion choice.

    The selection gate must never turn a generic confirmation into a hidden
    platform decision. The UI defaults a traceable recommendation when present,
    otherwise visibly falls back to the first candidate; this helper keeps the
    HTTP E2E tests on that same contract.
    """
    metadata = message.get("metadata") or {}
    if metadata.get("kind") != "gate" or metadata.get("gate_source_tool") != "select_experiment":
        return {"content": content}
    delivery = metadata.get("model_delivery") or {}
    candidates = [
        str(item.get("id") or "")
        for item in (delivery.get("candidates") or [])
        if isinstance(item, dict) and str(item.get("id") or "")
    ]
    assert candidates, metadata
    recommended_id = str(delivery.get("recommended_experiment_id") or "")
    if recommended_id:
        assert recommended_id in candidates
        selected_id = recommended_id
    else:
        # Explicit legacy/evidence-degraded fallback: the browser shows this
        # first-row default and still requires the human to submit it.
        selected_id = candidates[0]
    return {
        "content": "确认",
        "ui_action": "confirm_gate",
        "expected_plan_id": metadata.get("plan_id"),
        "expected_step_id": metadata.get("step_id"),
        **metadata["confirmation_snapshot"],
        "adjust_params": {"selected_experiment_id": selected_id},
    }


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path))


def test_modeling_messages_recover_next_gate_after_raw_plan_retry(
    client: TestClient,
    tmp_path: Path,
):
    src = _sample_dir(tmp_path, n=300)
    task_id = client.post("/api/tasks", json={
        "model_name": "建模恢复确认门",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lr"],
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})

    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    gate = _last_assistant(messages)
    gate_meta = gate["metadata"]
    assert gate_meta["kind"] == "gate"

    with connect(client.app.state.settings.db_path) as conn:
        conn.execute("DELETE FROM agent_messages WHERE id = ?", (gate["id"],))
    plan = client.app.state.plan_repo.load_plan(gate_meta["plan_id"])
    completed_step = next(step for step in plan.steps if step.status.value == "done")
    TaskRepository(client.app.state.settings.db_path).add_agent_message(
        task_id,
        role="assistant",
        stage="chat",
        content="历史建模失败",
        metadata={
            "error": True,
            "kind": "gate",
            "plan_id": plan.id,
            "step_id": completed_step.id,
        },
    )

    recovered = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    current = _last_assistant(recovered)
    assert current["metadata"]["kind"] == "gate"
    assert current["metadata"]["step_id"] == gate_meta["step_id"]
    assert current["metadata"]["recovered_from_plan"] is True


def test_modeling_messages_recover_gate_after_noop_consumption_attempt(
    client: TestClient,
    tmp_path: Path,
):
    """A stale confirm attempt must not leave an awaiting gate read-only."""

    src = _sample_dir(tmp_path, n=300)
    task_id = client.post("/api/tasks", json={
        "model_name": "建模确认恢复入口",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lr"],
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})

    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    gate = _last_assistant(messages)
    gate_meta = gate["metadata"]
    plan = client.app.state.plan_repo.load_plan(gate_meta["plan_id"])
    assert plan.status.value == "awaiting_confirm"

    repo = TaskRepository(client.app.state.settings.db_path)
    repo.add_agent_message(
        task_id,
        role="user",
        stage="chat",
        content="确认建模设置",
        metadata={
            "ui_action": "confirm_gate",
            "expected_step_id": gate_meta["step_id"],
        },
    )
    repo.add_agent_message(
        task_id,
        role="assistant",
        stage="chat",
        content="收到。确认当前结果请回复「确认」继续。",
        metadata={"plan_id": plan.id},
    )

    recovered = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    current = _last_assistant(recovered)
    assert current["id"] != gate["id"]
    assert current["metadata"]["kind"] == "gate"
    assert current["metadata"]["step_id"] == gate_meta["step_id"]
    assert current["metadata"]["recovered_from_plan"] is True


def test_stale_start_plan_and_gate_actions_fail_without_success_audit(
    client: TestClient,
    tmp_path: Path,
):
    """Typed UI actions are optimistic commands, not generic confirmation text.

    A stale overview button must not release a later gate reached in another
    tab, and either stale action must leave no successful-looking user/assistant
    authorization messages behind when the request returns 409.
    """

    src = _sample_dir(tmp_path, n=300)
    task_id = client.post("/api/tasks", json={
        "model_name": "建模旧标签页授权防护",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lr"],
    }).json()["id"]
    started = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert started.status_code == 202, started.text
    messages = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    overview = _last_assistant(messages)
    plan_id = overview["metadata"]["plan_id"]
    overview_snapshot = overview["metadata"]["confirmation_snapshot"]

    missing_plan_token = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "确认", "ui_action": "start_plan"},
    )
    assert missing_plan_token.status_code == 409, missing_plan_token.text
    wrong_plan_token = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "确认",
            "ui_action": "start_plan",
            "expected_plan_id": "stale-plan",
        },
    )
    assert wrong_plan_token.status_code == 409, wrong_plan_token.text
    contradictory_start = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "先别执行",
            "ui_action": "start_plan",
            "expected_plan_id": plan_id,
            **overview_snapshot,
        },
    )
    assert contradictory_start.status_code == 409, contradictory_start.text
    stop_start = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "停止",
            "ui_action": "start_plan",
            "expected_plan_id": plan_id,
            **overview_snapshot,
        },
    )
    assert stop_start.status_code == 409, stop_start.text
    assert client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"] == messages

    first_start = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "确认",
            "ui_action": "start_plan",
            "expected_plan_id": plan_id,
            **overview_snapshot,
        },
    )
    assert first_start.status_code == 202, first_start.text
    messages_at_gate = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    gate = _last_assistant(messages_at_gate)
    assert gate["metadata"]["kind"] == "gate"
    gate_snapshot = gate["metadata"]["confirmation_snapshot"]
    current_plan = client.app.state.plan_repo.load_plan(plan_id)
    assert current_plan.status.value == "awaiting_confirm"

    stale_overview = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "确认",
            "ui_action": "start_plan",
            "expected_plan_id": plan_id,
            **overview_snapshot,
        },
    )
    assert stale_overview.status_code == 409, stale_overview.text

    stale_gate = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "确认",
            "ui_action": "confirm_gate",
            "expected_plan_id": plan_id,
            "expected_step_id": "stale-gate",
            **gate_snapshot,
        },
    )
    assert stale_gate.status_code == 409, stale_gate.text
    contradictory_gate = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "先别执行",
            "ui_action": "confirm_gate",
            "expected_plan_id": plan_id,
            "expected_step_id": gate["metadata"]["step_id"],
            **gate_snapshot,
        },
    )
    assert contradictory_gate.status_code == 409, contradictory_gate.text
    stop_gate = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "停止",
            "ui_action": "confirm_gate",
            "expected_plan_id": plan_id,
            "expected_step_id": gate["metadata"]["step_id"],
            **gate_snapshot,
        },
    )
    assert stop_gate.status_code == 409, stop_gate.text

    after_rejections = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    assert len(after_rejections) == len(messages_at_gate)
    assert sum(
        (message.get("metadata") or {}).get("ui_action") == "start_plan"
        and message["role"] == "user"
        for message in after_rejections
    ) == 1
    assert sum(
        (message.get("metadata") or {}).get("intent") == "ui_action_ack"
        and (message.get("metadata") or {}).get("ui_action") == "start_plan"
        for message in after_rejections
    ) == 1
    assert not any(
        (message.get("metadata") or {}).get("ui_action") == "confirm_gate"
        for message in after_rejections
    )
    unchanged_plan = client.app.state.plan_repo.load_plan(plan_id)
    assert unchanged_plan.status.value == "awaiting_confirm"
    assert next(
        step
        for step in unchanged_plan.steps
        if step.status.value == "awaiting_confirm"
    ).id == gate["metadata"]["step_id"]

    valid_gate = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "确认",
            "ui_action": "confirm_gate",
            "expected_plan_id": plan_id,
            "expected_step_id": gate["metadata"]["step_id"],
            **gate_snapshot,
        },
    )
    assert valid_gate.status_code == 202, valid_gate.text
    messages_after_valid_gate = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    assert sum(
        (message.get("metadata") or {}).get("ui_action") == "confirm_gate"
        and message["role"] == "user"
        for message in messages_after_valid_gate
    ) == 1
    assert sum(
        (message.get("metadata") or {}).get("intent") == "ui_action_ack"
        and (message.get("metadata") or {}).get("ui_action") == "confirm_gate"
        for message in messages_after_valid_gate
    ) == 1


def test_modeling_typed_screen_actions_use_live_get_snapshot_and_fail_closed(
    client: TestClient,
    tmp_path: Path,
):
    """All modeling screen controls are typed, snapshot-bound HTTP commands."""

    src = _sample_dir(tmp_path, n=120)
    task_id = client.post(
        "/api/tasks",
        json={
            "model_name": "建模 typed UI action",
            "validator": "qa",
            "source_dir": str(src),
            "task_type": "modeling",
            "run_mode": "manual",
            "recipes": ["lr"],
        },
    ).json()["id"]
    assert client.post(f"/api/tasks/{task_id}/agent/start", json={}).status_code == 202
    assert client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "开始"},
    ).status_code == 202

    setup_gate = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )
    assert setup_gate["metadata"]["modeling_setup"]["recipes"] == ["lr"]
    before_invalid = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]

    missing_adjust = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=_typed_gate_action_payload(
            setup_gate,
            action="apply_modeling_setup",
            content="调整建模规格",
        ),
    )
    assert missing_adjust.status_code == 422, missing_adjust.text
    unknown_field_payload = _typed_gate_action_payload(
        setup_gate,
        action="apply_modeling_setup",
        content="调整建模规格",
        adjust_params={"recipes": ["lr", "xgb"]},
    )
    unknown_field_payload["unknown_top_level"] = True
    unknown_field = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=unknown_field_payload,
    )
    assert unknown_field.status_code == 422, unknown_field.text
    assert client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"] == before_invalid

    apply_setup_payload = _typed_gate_action_payload(
        setup_gate,
        action="apply_modeling_setup",
        content="调整建模规格",
        adjust_params={"recipes": ["lr", "xgb"]},
    )
    applied_setup = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=apply_setup_payload,
    )
    assert applied_setup.status_code == 202, applied_setup.text
    # 「确认方案，开始执行」 applies the edits AND confirms the setup once: the
    # recomputed setup gate is not rendered again, screening runs straight on.
    after_setup = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    screen_gate = _last_assistant(after_setup)
    assert screen_gate["metadata"]["screen"]["selected"]
    setup_gates = [
        message
        for message in after_setup
        if (message.get("metadata") or {}).get("kind") == "gate"
        and (message.get("metadata") or {}).get("modeling_setup")
        and (message.get("metadata") or {}).get("gate_source_tool") == "screen_features"
    ]
    assert [message["id"] for message in setup_gates] == [setup_gate["id"]]
    plan = client.app.state.plan_repo.load_plan(setup_gate["metadata"]["plan_id"])
    spec_step = next(step for step in plan.steps if step.tool_ref.tool == "choose_modeling_spec")
    assert client.app.state.plan_repo.load_step_output(spec_step.id)["recipes"] == ["lr", "xgb"]

    stale_setup = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=apply_setup_payload,
    )
    assert stale_setup.status_code == 409, stale_setup.text
    assert client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"] == after_setup

    missing_thresholds = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=_typed_gate_action_payload(
            screen_gate,
            action="adjust_screen_thresholds",
            content="调整筛选阈值",
        ),
    )
    assert missing_thresholds.status_code == 422, missing_thresholds.text
    adjusted_thresholds = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=_typed_gate_action_payload(
            screen_gate,
            action="adjust_screen_thresholds",
            content="调整筛选阈值",
            adjust_params={"leakage_ks": 0.5},
        ),
    )
    assert adjusted_thresholds.status_code == 202, adjusted_thresholds.text

    # The re-screen keeps the already-confirmed split/spec: no second setup
    # confirmation, straight back to the feature gate with the new threshold.
    reviewed_features_gate = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )
    assert reviewed_features_gate["metadata"]["step_id"] == screen_gate["metadata"]["step_id"]
    screen = reviewed_features_gate["metadata"]["screen"]
    assert screen["thresholds"]["leakage_ks"] == pytest.approx(0.5)
    assert screen["selected"]

    missing_selection = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=_typed_gate_action_payload(
            reviewed_features_gate,
            action="confirm_features",
            content="确认所选特征",
        ),
    )
    assert missing_selection.status_code == 422, missing_selection.text

    before_rejection = client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"]
    rejected = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=_typed_gate_action_payload(
            reviewed_features_gate,
            action="confirm_features",
            content="先别执行",
            selection=screen["selected"],
        ),
    )
    assert rejected.status_code == 409, rejected.text
    assert client.get(
        f"/api/tasks/{task_id}/agent/messages"
    ).json()["messages"] == before_rejection

    confirmed_features = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=_typed_gate_action_payload(
            reviewed_features_gate,
            action="confirm_features",
            content="确认所选特征",
            selection=screen["selected"],
        ),
    )
    assert confirmed_features.status_code == 202, confirmed_features.text
    next_gate = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )
    assert next_gate["metadata"]["step_id"] != reviewed_features_gate["metadata"][
        "step_id"
    ]


@pytest.mark.slow
def test_modeling_end_to_end(client: TestClient, tmp_path: Path):
    src = _sample_dir(tmp_path)
    resp = client.post("/api/tasks", json={
        "model_name": "建模驱动验证",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
    })
    assert resp.status_code == 200, resp.text
    task_id = resp.json()["id"]

    # turn 0 — start: show the plan overview, pause at the plan-level 开始 gate
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    overview = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    # Batch 3b (2026-10-14 redesign): plan overview copy is mode-neutral; the agent-only hint is structured.
    assert "确认没问题就开始执行。" in overview["content"]
    assert "请回复" not in overview["content"]
    assert overview["metadata"]["reply_hint"] == "要先改哪一步，也可以直接说。"

    # turn 1 — 开始: make the split + G2 spec, pause before feature screening
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert resp.status_code == 202, resp.text
    split_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert split_gate["metadata"].get("kind") == "gate"
    assert "样本切分预览已生成" in split_gate["content"]
    assert "建模规格已生成" in split_gate["content"]

    # turn 2 — confirm the split: screen features, pause at the confirm-features gate
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    gate1 = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert gate1["metadata"].get("kind") == "gate"
    assert "特征筛选完成" in gate1["content"]
    # the screening gate carries the structured §4 payload (the frontend table consumes it)
    screen = gate1["metadata"].get("screen")
    assert screen is not None and screen["selected"], gate1["metadata"]
    assert screen["step_id"] and screen["thresholds"]["leakage_ks"] > 0
    proposed = screen["selected"]
    # edit the selection (drop the last proposed feature) to exercise the override path
    chosen = proposed[:-1] if len(proposed) > 1 else proposed

    stale = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "确认", "selection": chosen, "expected_step_id": "old-gate"},
    )
    assert stale.status_code == 409

    # Confirm features WITH an edited selection. The screen Tool result remains
    # immutable; the reviewed set is bound atomically to the confirmation gate,
    # then drives the FS-1 multivariate-refinement ("精选特征") step.
    resp = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "确认", "selection": chosen, "expected_step_id": gate1["metadata"]["step_id"]},
    )
    assert resp.status_code == 202, resp.text
    assert client.app.state.plan_repo.load_step_output(screen["step_id"])["selected"] == proposed
    refine_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert refine_gate["metadata"].get("kind") == "gate"
    assert "精选特征完成" in refine_gate["content"]
    # the refinement funnel ran on exactly the user's edited screen selection, not the
    # screen tool's original proposal
    refine_tables = refine_gate["metadata"].get("tables", [])
    refined_list_table = next(t for t in refine_tables if t["title"].startswith("最终清单"))
    assert {row[0] for row in refined_list_table["rows"]} <= set(chosen)

    # D-4: this gate is the single 「配置调参」 confirmation (budget editable here);
    # confirming it configures and tunes without a second 「调参」 gate.
    gate_step = next(
        step
        for step in client.app.state.plan_repo.list_plans_for_task(task_id)[0].steps
        if step.id == refine_gate["metadata"]["step_id"]
    )
    assert gate_step.title == "配置调参"

    # confirm tuning config: tune + train + compare, pause at the final-experiment selection gate.
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    gate2 = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert gate2["metadata"].get("kind") == "gate"
    assert "训练完成" in gate2["content"]
    gate2_tables = gate2["metadata"].get("tables", [])
    # the model metrics table is shown at the gate
    assert any(t["title"] == "模型指标" for t in gate2_tables)
    # the trials leaderboard (G4) is shown at the model gate too
    assert any(t["title"].startswith("trials 排行") for t in gate2_tables)

    # confirm selected model, approve report generation, then approve final delivery actions.
    delivery = gate2["metadata"]["model_delivery"]
    plan = client.app.state.plan_repo.list_plans_for_task(task_id)[0]
    train_step = next(step for step in plan.steps if step.title == "训练模型")
    train_output = client.app.state.plan_repo.load_step_output(train_step.id)
    assert delivery["recommended_experiment_id"] == train_output["best_experiment_id"]
    assert [
        item["id"] for item in delivery["candidates"] if item.get("recommended")
    ] == [delivery["recommended_experiment_id"]]
    resp = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=_gate_confirmation_payload(gate2),
    )
    assert resp.status_code == 202, resp.text
    report_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert "已选择最终实验" in report_gate["content"]

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    delivery_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert "报告已生成" in delivery_gate["content"]

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    done = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert "计划已全部完成" in done["content"]


def _refinement_funnel_dir(root: Path, n: int = 6000) -> Path:
    """2 strong signal features (+1 near-duplicate of the first, corr ~0.9996) and 3
    pure-noise features — exercises the FS-1 multivariate refinement funnel: the IV
    floor must drop the noise columns and correlation dedup must drop the duplicate,
    leaving exactly the 2 independent strong signals for training."""
    src = root / "refinement_funnel_material"
    src.mkdir(parents=True, exist_ok=True)
    rng = np.random.RandomState(15)
    s1 = rng.normal(size=n)
    s2 = rng.normal(size=n)
    noise1 = rng.normal(size=n)
    noise2 = rng.normal(size=n)
    noise3 = rng.normal(size=n)
    p = 1 / (1 + np.exp(-(1.1 * s1 + 1.0 * s2 - 1.1)))
    y = (rng.uniform(size=n) < p).astype(float)
    s1_dup = s1 + rng.normal(scale=0.03, size=n)  # corr(s1, s1_dup) ~ 0.9996
    split = np.array(["train"] * n, dtype=object)
    split[int(n * 0.5):int(n * 0.7)] = "test"
    split[int(n * 0.7):] = "oot"
    pd.DataFrame({
        "cust_id": np.arange(n),
        "s1": s1, "s2": s2, "s1_dup": s1_dup,
        "noise1": noise1, "noise2": noise2, "noise3": noise3,
        "long_y": y, "model_flag": split,
    }).to_parquet(src / "sample.parquet")
    return src


@pytest.mark.slow
def test_modeling_refinement_funnel_drops_noise_and_redundant_features(client: TestClient, tmp_path: Path):
    """FS-1 end-to-end: the multivariate refinement step (精选特征) between screen and
    tuning must (a) drop the 3 pure-noise columns via the IV floor, (b) drop the
    near-duplicate column via correlation dedup, and (c) leave exactly the 2
    independent strong signals to actually train on."""
    src = _refinement_funnel_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "精选特征漏斗验证",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lgb"],
    }).json()["id"]

    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    # "开始" runs 切分样本+选择建模规格, pauses at the 特征筛选(screen) gate — screen has
    # NOT run yet (needs_confirmation gates pause BEFORE executing).
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert resp.status_code == 202, resp.text
    # confirming 特征筛选 executes it, then pauses at the 精选特征(select) gate — select
    # has NOT run yet either; the gate shows screen's just-computed output.
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    screen_done_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert screen_done_gate["metadata"].get("kind") == "gate"
    assert "特征筛选完成" in screen_done_gate["content"]
    # sanity screen (missing/constant/pooled-leakage KS<0.4) passes all 6 clean columns through
    screen_selected = set(screen_done_gate["metadata"]["screen"]["selected"])
    assert screen_selected == {"s1", "s2", "s1_dup", "noise1", "noise2", "noise3"}

    # confirming 精选特征 executes it, then pauses at the 配置调参 gate — NOW select has
    # run and its funnel output is readable.
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    tuning_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert tuning_gate["metadata"].get("kind") == "gate"
    assert "精选特征完成" in tuning_gate["content"]

    plan = client.app.state.plan_repo.list_plans_for_task(task_id)[0]
    refine_step = next(step for step in plan.steps if step.title == "精选特征")
    refine_output = client.app.state.plan_repo.load_step_output(refine_step.id)
    selected = set(refine_output["selected"])
    dropped = {feature: reason for feature, reason in refine_output["dropped"]}

    # IV floor drops the 3 pure-noise columns
    for noise_col in ("noise1", "noise2", "noise3"):
        assert noise_col in dropped, refine_output["dropped"]
        assert "low IV" in dropped[noise_col]
    # correlation dedup drops the near-duplicate (lower-IV of the collinear pair)
    assert "s1_dup" in dropped
    assert "collinear" in dropped["s1_dup"]
    # exactly the 2 independent strong signals survive
    assert selected == {"s1", "s2"}

    tune_step = next(step for step in plan.steps if step.title == "调参")
    train_step = next(step for step in plan.steps if step.title == "训练模型")
    assert tune_step.inputs["features"] == f"$ref:{refine_step.id}.output.selected"
    assert train_step.inputs["features"] == f"$ref:{refine_step.id}.output.selected"

    # drive to completion: confirm 配置调参 (D-4: also starts tuning) ->
    # tune/train/compare -> model-selection gate -> report gate -> delivery gate -> done.
    for content in ["确认", "确认", "确认", "确认"]:
        latest = _last_assistant(
            client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
        )
        resp = client.post(
            f"/api/tasks/{task_id}/agent/messages",
            json=_gate_confirmation_payload(latest, content=content),
        )
        assert resp.status_code == 202, resp.text
    done = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert "计划已全部完成" in done["content"]
    assert not done["metadata"].get("error")

    plan = client.app.state.plan_repo.load_plan(plan.id)
    select_step = next(step for step in plan.steps if step.title == "选择实验")
    select_output = client.app.state.plan_repo.load_step_output(select_step.id)
    artifact = ModelingRepository(client.app.state.settings.db_path).get_model_artifact(
        select_output["artifact_id"]
    )
    assert set(artifact.feature_list) == {"s1", "s2"}  # trained on exactly the refined set


@pytest.mark.slow
def test_modeling_refinement_funnel_gate_adjust_loosens_iv_floor(client: TestClient, tmp_path: Path):
    """FS-1 decision #5 (escape hatch): iv_min is adjustable at the gate that depends
    on select_features (配置调参) — loosening it to 0 lets the previously-dropped noise
    columns back in, proving the funnel is not a hard, un-bypassable wall."""
    src = _refinement_funnel_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "精选特征放宽验证",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lgb"],
    }).json()["id"]

    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})  # -> screen gate
    assert resp.status_code == 202, resp.text
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})  # screen -> 精选特征 gate
    assert resp.status_code == 202, resp.text
    refine_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    refine_step_id = refine_gate["metadata"]["step_id"]

    # confirm 精选特征 (runs with the default iv_min=0.02) -> pause at 配置调参 gate
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    tuning_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert tuning_gate["metadata"].get("kind") == "gate"
    baseline = client.app.state.plan_repo.load_step_output(refine_step_id)
    assert set(baseline["selected"]) == {"s1", "s2"}

    # adjust iv_min down to 0 at the 配置调参 gate: resets 精选特征 (needs_confirmation),
    # which re-pauses awaiting a fresh confirm rather than recomputing inline.
    resp = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": "把 IV 底线放宽到 0",
            "adjust_params": {"iv_min": 0.0},
            "expected_step_id": tuning_gate["metadata"]["step_id"],
        },
    )
    assert resp.status_code == 202, resp.text
    reset_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert reset_gate["metadata"].get("step_id") == refine_step_id

    # confirm again: 精选特征 actually re-runs with iv_min=0 this time
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    loosened = client.app.state.plan_repo.load_step_output(refine_step_id)
    # iv_min=0 lets the noise columns back in; corr_max still dedups the duplicate
    assert loosened["selected"] != baseline["selected"]
    assert {"noise1", "noise2", "noise3"} <= set(loosened["selected"])
    assert "s1_dup" not in loosened["selected"]  # correlation dedup still applies


@pytest.mark.slow
def test_modeling_business_materials_flow_into_report_and_delivery(client: TestClient, tmp_path: Path):
    src = _business_material_dir(tmp_path)
    resp = client.post("/api/tasks", json={
        "model_name": "业务材料建模",
        "model_version": "business-smoke",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lr"],
    })
    assert resp.status_code == 200, resp.text
    task_id = resp.json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    opening = next(m for m in messages if m["role"] == "assistant")
    assert "已识别建模报告业务列" in opening["content"]
    assert "已识别特征字典" in opening["content"]

    plan = client.app.state.plan_repo.list_plans_for_task(task_id)[0]
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    report_step = next(step for step in plan.steps if step.tool_ref == ToolRef("modeling", "generate_model_reports"))
    delivery_step = next(step for step in plan.steps if step.tool_ref == ToolRef("modeling", "post_training_action"))
    assert report_step.inputs["business_columns"] == {
        "loan_month_col": "loan_month",
        "interest_rate_col": "rate",
        "loan_amount_col": "amount",
        "term_col": "term",
        "drawdown_amount_col": "drawdown",
        "credit_limit_col": "limit",
        "mob_observe_cols": ["mob1", "mob2", "mob3"],
    }
    assert report_step.inputs["feature_dictionary_id"]
    assert report_step.inputs["project_meta"] == {
        "模型名称": "业务材料建模",
        "模型版本": "business-smoke",
        "验证人": "qa",
    }
    for column in ["loan_month", "rate", "amount", "term", "drawdown", "limit", "mob1", "mob2", "mob3"]:
        assert column in split_step.inputs["passthrough_cols"]

    # 开始 -> split/spec gate; 确认 -> screen gate; 确认 -> FS-1 refine gate; 确认 ->
    # 配置调参 gate (D-4: confirming it also tunes); 确认 -> model-selection gate;
    # 确认 -> report gate; 确认 -> delivery gate -> done.
    for content in ["开始", "确认", "确认", "确认", "确认", "确认", "确认"]:
        latest = _last_assistant(
            client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
        )
        resp = client.post(
            f"/api/tasks/{task_id}/agent/messages",
            json=_gate_confirmation_payload(latest, content=content),
        )
        assert resp.status_code == 202, resp.text
    done = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert "计划已全部完成" in done["content"]
    assert not done["metadata"].get("error")

    report_output = client.app.state.plan_repo.load_step_output(report_step.id)
    statuses = {item["section"]: item for item in report_output["section_status"]}
    assert set(statuses) == {
        "sample_analysis", "vintage", "amount_bin", "low_pricing", "product_list",
        "development_refit_scope",
    }
    assert all(item["available"] for item in statuses.values())
    refit_scope = report_output["development_refit_scope"]
    assert "原 test 已参与拟合" in refit_scope["final_fit_scope"]
    assert refit_scope["parent_selection_experiment_id"] != refit_scope["final_experiment_id"]
    split_rows = {row["split"]: row for row in report_output["dataset_split"]}
    assert split_rows["development_train_plus_test"]["purpose"] == "fit_diagnostic_not_independent_validation"
    assert split_rows["pre_refit_test"]["experiment_id"] == refit_scope["parent_selection_experiment_id"]
    parent = ModelingRepository(client.app.state.settings.db_path).get_experiment(
        refit_scope["parent_selection_experiment_id"]
    )
    assert split_rows["pre_refit_test"]["ks"] == parent.metrics.test_ks
    assert split_rows["pre_refit_test"]["purpose"] == "parent_heldout_selection_before_refit"
    assert split_rows["final_independent_test"]["ks"] is None
    assert split_rows["final_independent_test"]["auc"] is None
    assert split_rows["final_independent_test"]["purpose"] == "unavailable_original_test_consumed_in_fit"
    workbook = load_workbook(report_output["report_path"])
    for sheet_name in ["汇总", "样本分析", "Vintage", "评分分段", "特征重要性", "压力测试"]:
        assert sheet_name in workbook.sheetnames
        assert workbook[sheet_name].max_row > 1
    summary_rows = {
        workbook["汇总"].cell(row=row, column=1).value: workbook["汇总"].cell(row=row, column=2).value
        for row in range(1, workbook["汇总"].max_row + 1)
    }
    assert set(str(summary_rows["五、使用产品清单"]).split("；")) == {
        "征信评分（数据厂商A）",
        "借贷画像（数据厂商B）",
        "交易评分（数据厂商C）",
    }

    delivery_output = client.app.state.plan_repo.load_step_output(delivery_step.id)
    assert Path(delivery_output["approval_package_markdown_path"]).exists()
    assert Path(delivery_output["model_card_markdown_path"]).exists()
    assert delivery_output["model_card"]["delivery"]["validation_handoff_status"] == "succeeded"
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    delivery = next(
        message["metadata"]["model_delivery"]
        for message in reversed(messages)
        if message.get("metadata", {}).get("model_delivery", {}).get("source_tool")
        == "post_training_action"
    )
    readiness = {item["id"]: item for item in delivery["readiness"]}
    assert readiness["native_model"]["status"] == "ready"
    assert readiness["model_card"]["status"] == "ready"
    # Real HTTP delivery can finish while historical timing remains unknown.
    assert readiness["feature_time_evidence"]["status"] == "unknown"
    assert readiness["parameter_time_evidence"]["status"] == "unknown"
    assert readiness["preprocessing_evidence"]["status"] == "unknown"


def test_modeling_business_materials_without_split_survive_auto_split(client: TestClient, tmp_path: Path):
    src = _business_material_dir(tmp_path, n=360)
    sample_path = src / "sample.parquet"
    frame = pd.read_parquet(sample_path).drop(columns=["model_flag"])
    frame.to_parquet(sample_path, index=False)
    resp = client.post("/api/tasks", json={
        "model_name": "业务材料无切分",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lr"],
    })
    assert resp.status_code == 200, resp.text
    task_id = resp.json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    opening = next(m for m in messages if m["role"] == "assistant")
    # loan_month is present (SEL-1 smoke fixture) -> default split time-extrapolates OOT
    # from it instead of a plain random train/test (see test_modeling_without_split_...
    # below for the no-time-column case, which keeps the old "已自动"/no-OOT wording).
    assert "已按" in opening["content"] and "时间外推 OOT" in opening["content"]
    assert "loan_month" in opening["content"]
    assert "已识别建模报告业务列" in opening["content"]

    plan = client.app.state.plan_repo.list_plans_for_task(task_id)[0]
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    report_step = next(step for step in plan.steps if step.tool_ref == ToolRef("modeling", "generate_model_reports"))
    for column in ["loan_month", "rate", "amount", "term", "drawdown", "limit", "mob1", "mob2", "mob3"]:
        assert column in split_step.inputs["passthrough_cols"]
    assert report_step.inputs["business_columns"]["loan_month_col"] == "loan_month"

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert resp.status_code == 202, resp.text
    split_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert split_gate["metadata"].get("kind") == "gate"
    assert not split_gate["metadata"].get("error")
    assert "样本切分预览已生成" in split_gate["content"]
    # SEL-1: OOT is real (time-extrapolated from loan_month), not fabricated/missing —
    # confirmed by counts on the derived split, all sourced from the latest month.
    plan = client.app.state.plan_repo.load_plan(plan.id)
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    split_output = client.app.state.plan_repo.load_step_output(split_step.id)
    counts = (split_output.get("sample_analysis") or {}).get("split_counts") or {}
    assert set(counts) == {"train", "test", "oot"}
    assert counts["oot"] > 0


@pytest.mark.slow
def test_modeling_multiclass_completes_end_to_end(client: TestClient, tmp_path: Path):
    """§8.3 multiclass runs through the WHOLE conversational flow (split → screen → tune →
    train → report). Guards two real bugs fixed together: (1) a non-lgb primary recipe skips
    the lgb random search and returns empty best_params — the 调参 gate must accept that
    (not 'nonempty'); (2) the binary 7-sheet report would crash on a multiclass model — a
    minimal report is written instead so the plan completes with a downloadable artifact."""
    src = _multiclass_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "评级", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "recipes": ["lgb_multiclass"],
    }).json()["id"]

    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    msgs = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    # target_type derived from lgb_multiclass — surfaced in the opening setup message
    assert any("多分类任务" in m["content"] for m in msgs if m["role"] == "assistant")

    # 开始 → split/spec gate, 确认 → screen gate, 确认 → FS-1 refine gate, 确认 →
    # tuning-config gate, 确认 → model-selection gate (tune skipped, model trained)
    for content in ["开始", "确认", "确认", "确认", "确认"]:
        resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": content})
        assert resp.status_code == 202, resp.text
    model_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert model_gate["metadata"].get("kind") == "gate"
    assert "训练完成" in model_gate["content"]  # tune-skip no longer fails the flow

    # 确认 selected experiment → report gate; 确认 report → delivery gate; 确认 delivery → done.
    for content in ["确认", "确认"]:
        latest = _last_assistant(
            client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
        )
        resp = client.post(
            f"/api/tasks/{task_id}/agent/messages",
            json=_gate_confirmation_payload(latest, content=content),
        )
        assert resp.status_code == 202, resp.text
    delivery_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert "报告已生成" in delivery_gate["content"]
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    done = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert "计划已全部完成" in done["content"]
    assert not done["metadata"].get("error")


def test_modeling_persists_explicit_target_type_and_defaults_recipe(client: TestClient, tmp_path: Path):
    src = _continuous_dir(tmp_path)
    resp = client.post("/api/tasks", json={
        "model_name": "收入回归",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "target_type": "continuous",
    })
    assert resp.status_code == 200, resp.text
    task = resp.json()
    assert task["target_type"] == "continuous"
    assert task["recipes"] == []

    task_id = task["id"]
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    opening = next(m for m in messages if m["role"] == "assistant")
    assert "回归任务" in opening["content"]
    assert "LightGBM 回归" in opening["content"]
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans
    spec_step = next(step for step in plans[0].steps if step.title == "选择建模规格")
    train_step = next(step for step in plans[0].steps if step.title == "训练模型")
    screen_step = next(step for step in plans[0].steps if step.title == "特征筛选")
    config_step = next(step for step in plans[0].steps if step.title == "配置调参")
    assert spec_step.inputs["target_type"] == "continuous"
    assert spec_step.inputs["recipes"] == ["lgb_regressor"]
    assert screen_step.inputs["target_type"] == f"$ref:{spec_step.id}.output.target_type"
    assert train_step.inputs["target_type"] == f"$ref:{spec_step.id}.output.target_type"
    assert config_step.inputs["recipes"] == f"$ref:{spec_step.id}.output.recipes"
    assert train_step.inputs["recipes"] == f"$ref:{config_step.id}.output.recipes"


@pytest.mark.parametrize("mode", [None, "sampling"])
def test_modeling_persists_sample_weight_col_and_passes_to_plan(client: TestClient, tmp_path: Path, mode):
    src = _sample_dir(tmp_path, n=300)
    sample_path = src / "sample.parquet"
    frame = pd.read_parquet(sample_path)
    frame["sample_weight"] = np.where(np.arange(len(frame)) % 5 == 0, 2.0, 1.0)
    frame.to_parquet(sample_path, index=False)

    resp = client.post("/api/tasks", json={
        "model_name": "带权重建模",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lgb"],
        "sample_weight_col": "sample_weight",
        **({"woe_weight_mode": mode} if mode else {}),
    })
    assert resp.status_code == 200, resp.text
    task = resp.json()
    assert task["sample_weight_col"] == "sample_weight"
    assert task["woe_weight_mode"] == (mode or "frequency")

    task_id = task["id"]
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    opening = next(m for m in messages if m["role"] == "assistant")
    assert "样本权重列:`sample_weight`" in opening["content"]

    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    split_step = next(step for step in plans[0].steps if step.title == "切分样本")
    spec_step = next(step for step in plans[0].steps if step.title == "选择建模规格")
    config_step = next(step for step in plans[0].steps if step.title == "配置调参")
    tune_step = next(step for step in plans[0].steps if step.title == "调参")
    train_step = next(step for step in plans[0].steps if step.title == "训练模型")
    assert "sample_weight" in split_step.inputs["passthrough_cols"]
    assert spec_step.inputs["sample_weight_col"] == "sample_weight"
    assert config_step.inputs["sample_weight_col"] == f"$ref:{spec_step.id}.output.sample_weight_col"
    assert tune_step.inputs["sample_weight_col"] == f"$ref:{config_step.id}.output.sample_weight_col"
    assert train_step.inputs["sample_weight_col"] == f"$ref:{config_step.id}.output.sample_weight_col"

    assert spec_step.inputs["woe_weight_mode"] == (mode or "frequency")
    for step in plans[0].steps:
        weight_ref = step.inputs.get("sample_weight_col", "")
        if weight_ref.startswith("$ref:"):
            assert step.inputs["woe_weight_mode"] == weight_ref.replace(".output.sample_weight_col", ".output.woe_weight_mode")


def test_modeling_persists_oot_ks_min_and_injects_success_criteria(client: TestClient, tmp_path: Path):
    """AGT-4: an optional per-task oot_ks_min becomes a deterministic
    success_criteria entry on the plan (never hard-coded — absent by default)."""
    src = _sample_dir(tmp_path, n=300)
    resp = client.post("/api/tasks", json={
        "model_name": "带成功标准建模",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lgb"],
        "oot_ks_min": 0.3331,
    })
    assert resp.status_code == 200, resp.text
    task = resp.json()
    assert task["oot_ks_min"] == 0.3331

    task_id = task["id"]
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text

    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans
    assert plans[0].success_criteria == [
        {
            "metric": "oot_ks",
            "min": 0.3331,
            "aggregate": "max",
            "label": "OOT KS",
            "target_type": "binary",
        }
    ]


def test_modeling_setup_form_offers_uploaded_split_and_task_oot_goal(client: TestClient, tmp_path: Path):
    """Eval S4: the sample's own train/test/oot column is a selectable setup
    choice, labelled as coming from the upload, and the task's OOT KS goal is
    carried to the form so it never defaults to "no OOT"."""
    src = _sample_dir(tmp_path, n=300)
    task_id = client.post("/api/tasks", json={
        "model_name": "沿用已有划分",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lr"],
        "oot_ks_min": 0.3,
    }).json()["id"]
    assert client.post(f"/api/tasks/{task_id}/agent/start", json={}).status_code == 202
    assert client.post(
        f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"}
    ).status_code == 202

    setup = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )["metadata"]["modeling_setup"]
    assert setup["oot_requested"] is True
    assert setup["oot_requirement"] == "OOT KS ≥ 0.3"
    summary = setup["split_summary"]
    assert summary["existing_split"] == {"column": "model_flag", "origin": "uploaded"}
    assert summary["split_config"] == {}
    assert summary["has_oot"] is True


def test_modeling_without_oot_ks_min_injects_no_success_criteria(client: TestClient, tmp_path: Path):
    src = _sample_dir(tmp_path, n=300)
    task_id = client.post("/api/tasks", json={
        "model_name": "无成功标准建模",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lgb"],
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})

    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans
    assert plans[0].success_criteria == []


def test_modeling_rejects_out_of_range_oot_ks_min(client: TestClient, tmp_path: Path):
    src = _sample_dir(tmp_path, n=100)
    resp = client.post("/api/tasks", json={
        "model_name": "非法成功标准",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "oot_ks_min": 1.5,
    })
    assert resp.status_code == 422, resp.text


@pytest.mark.slow
def test_modeling_legacy_oot_criterion_stays_unverified_after_execution(client: TestClient, tmp_path: Path):
    """A legacy candidate-max threshold lacks an adopted business contract.

    Real manual execution may finish, but neither candidate metrics nor a
    completed plan can turn that unbound criterion into business acceptance.
    """
    src = _sample_dir(tmp_path, n=300)
    task_id = client.post("/api/tasks", json={
        "model_name": "不可达成功标准",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "recipes": ["lgb"],
        "oot_ks_min": 0.999,
    }).json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    for _ in range(8):
        plans = client.app.state.plan_repo.list_plans_for_task(task_id)
        if plans[0].status.value in {"failed", "done", "review"}:
            break
        latest = _last_assistant(
            client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
        )
        resp = client.post(
            f"/api/tasks/{task_id}/agent/messages",
            json=_gate_confirmation_payload(latest),
        )
        assert resp.status_code == 202, resp.text

    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    final_plan = plans[0]
    assert final_plan.status.value == "done"
    assert final_plan.success_criteria == [{
        "metric": "oot_ks", "min": 0.999, "aggregate": "max",
        "label": "OOT KS", "target_type": "binary",
    }]
    summary = client.app.state.plan_repo.load_plan_summary(
        client.app.state.plan_repo.latest_plan_summary_ref(final_plan.id)
    )
    assert summary["execution_completed"] is True
    assert summary["goal_met"] is False
    business = summary["business_acceptance"]
    assert business["status"] == "insufficient_evidence"
    assert business["objective"] is None
    assert business["target"] is None
    assert summary["open_items"] == business["reasons"]
    assert any("旧成功标准" in item for item in summary["open_items"])


@pytest.mark.slow
def test_modeling_multiple_files_runs_join_then_modeling_setup(client: TestClient, tmp_path: Path):
    src = _sample_dir(tmp_path, n=200)
    pd.DataFrame({
        "cust_id": np.arange(200),
        "extra_score": np.linspace(0, 1, 200),
    }).to_parquet(src / "feature_table.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "多表建模",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
    }).json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    c1 = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert "样本主表" in c1["content"]
    assert c1["metadata"]["join_c1"]["anchor_id"]
    assert not client.app.state.plan_repo.list_plans_for_task(task_id)

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    overview = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    # Batch 3b (2026-10-14 redesign): plan overview copy is mode-neutral; the agent-only hint is structured.
    assert "确认没问题就开始执行。" in overview["content"]
    assert "请回复" not in overview["content"]
    assert overview["metadata"]["reply_hint"] == "要先改哪一步，也可以直接说。"
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans and plans[-1].template_id == "modeling_with_join"
    plan = plans[-1]

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert resp.status_code == 202, resp.text
    join_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert join_gate["metadata"].get("kind") == "gate"
    assert "拼接诊断完成" in join_gate["content"]

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    split_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert split_gate["metadata"].get("kind") == "gate"
    assert "样本切分预览已生成" in split_gate["content"]
    plan = client.app.state.plan_repo.load_plan(plan.id)
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    split_output = client.app.state.plan_repo.load_step_output(split_step.id)
    assert "extra_score" in split_output["feature_cols"]


def test_modeling_c1_semantic_review_rejects_source_drift(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    src = _sample_dir(tmp_path, n=80)
    feature_path = src / "feature_table.parquet"
    pd.DataFrame(
        {
            "cust_id": np.arange(80),
            "extra_score": np.linspace(0.0, 1.0, 80),
        }
    ).to_parquet(feature_path)

    class _SemanticClient:
        def __init__(self):
            self.mutated = False

        def complete(self, *_args, **kwargs):
            if kwargs.get("prompt_name") == "GATE_SEMANTIC_AUTHORIZATION_REVIEW_SYS":
                if not self.mutated:
                    self.mutated = True
                    pd.DataFrame(
                        {
                            "cust_id": np.arange(80),
                            "extra_score": np.linspace(0.0, 1.0, 80),
                            "post_review_drift": np.arange(80) % 3,
                        }
                    ).to_parquet(feature_path)
                instruction = json.loads(kwargs["user_prompt"])["instruction"]
                return json.dumps(
                    {
                        "verdict": "authorize",
                        "evidence_quote": instruction,
                        "reason": "用户明确接受当前展示值。",
                        "confidence": "high",
                        "is_question": False,
                        "is_conditional": False,
                        "requests_change": False,
                        "withholds_authorization": False,
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                {
                    "action": "confirm",
                    "params": {},
                    "constraint": "",
                    "reason": "用户明确接受当前展示值。",
                    "confidence": "high",
                    "explicit_authorization": True,
                },
                ensure_ascii=False,
            )

    semantic_client = _SemanticClient()
    monkeypatch.setattr(
        "marvis.routers.validation_agent.resolve_driver_agent_client",
        lambda _request, _task, _payload: semantic_client,
    )
    monkeypatch.setattr(
        "marvis.agent.validation_app_service.driver_llm_client",
        lambda _request, _task: semantic_client,
    )
    task_id = client.post(
        "/api/tasks",
        json={
            "model_name": "C1 漂移阻断",
            "validator": "qa",
            "source_dir": str(src),
            "task_type": "modeling",
            "run_mode": "agent",
            "recipes": ["lr"],
        },
    ).json()["id"]

    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    before = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )["metadata"]["join_c1"]

    response = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "我确认无误，请按推荐的样本主表和特征表继续。"},
    )

    assert response.status_code == 202, response.text
    assert semantic_client.mutated
    assert client.app.state.plan_repo.list_plans_for_task(task_id) == []
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    assert not any(
        item.get("metadata", {}).get("intent") == "c1_semantic_authorization"
        for item in messages
    )
    refreshed = _last_assistant(messages)["metadata"]["join_c1"]
    assert refreshed != before
    assert any(
        "post_review_drift" in item.get("columns", [])
        for item in refreshed["files"]
    )


def test_modeling_c1_semantic_review_rejects_normalized_dataset_byte_swap(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """C1 authorization binds registered Parquet bytes, not source metadata."""

    src = _sample_dir(tmp_path, n=80)
    pd.DataFrame(
        {
            "cust_id": np.arange(80),
            "extra_score": np.linspace(0.0, 1.0, 80),
        }
    ).to_parquet(src / "feature_table.parquet")

    class _SemanticClient:
        normalized_path: Path | None = None
        mutated = False

        def complete(self, *_args, **kwargs):
            if kwargs.get("prompt_name") == "GATE_SEMANTIC_AUTHORIZATION_REVIEW_SYS":
                assert self.normalized_path is not None
                if not self.mutated:
                    self.mutated = True
                    # Keep the registered schema/row count unchanged so only
                    # byte authentication can detect this post-review swap.
                    pd.DataFrame(
                        {
                            "cust_id": np.arange(80),
                            "extra_score": np.linspace(1.0, 0.0, 80),
                        }
                    ).to_parquet(self.normalized_path)
                instruction = json.loads(kwargs["user_prompt"])["instruction"]
                return json.dumps(
                    {
                        "verdict": "authorize",
                        "evidence_quote": instruction,
                        "reason": "用户明确接受当前展示值。",
                        "confidence": "high",
                        "is_question": False,
                        "is_conditional": False,
                        "requests_change": False,
                        "withholds_authorization": False,
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                {
                    "action": "confirm",
                    "params": {},
                    "constraint": "",
                    "reason": "用户明确接受当前展示值。",
                    "confidence": "high",
                    "explicit_authorization": True,
                },
                ensure_ascii=False,
            )

    semantic_client = _SemanticClient()
    monkeypatch.setattr(
        "marvis.routers.validation_agent.resolve_driver_agent_client",
        lambda _request, _task, _payload: semantic_client,
    )
    monkeypatch.setattr(
        "marvis.agent.validation_app_service.driver_llm_client",
        lambda _request, _task: semantic_client,
    )
    task_id = client.post(
        "/api/tasks",
        json={
            "model_name": "C1 归一化数据漂移阻断",
            "validator": "qa",
            "source_dir": str(src),
            "task_type": "modeling",
            "run_mode": "agent",
            "recipes": ["lr"],
        },
    ).json()["id"]
    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    registered = DatasetRepository(
        client.app.state.settings.db_path
    ).list_datasets(task_id)
    feature = next(
        item for item in registered if "feature_table" in item.source_path
    )
    semantic_client.normalized_path = (
        client.app.state.settings.datasets_dir / feature.source_path
    )

    response = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "我确认无误，请按推荐的样本主表和特征表继续。"},
    )

    assert response.status_code == 202, response.text
    assert semantic_client.mutated
    assert client.app.state.plan_repo.list_plans_for_task(task_id) == []
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    assert not any(
        item.get("metadata", {}).get("intent") == "c1_semantic_authorization"
        for item in messages
    )


@pytest.mark.slow
def test_modeling_agent_natural_language_completes_multi_file_delivery(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Agent mode turns natural-language instructions into the full governed flow.

    The gate client is deliberately local and is not asked to auto-approve any
    business gate. This verifies natural-language confirmations through JOIN,
    FEATURE, training, report, and delivery; the champion gate uses the same
    explicit structured candidate choice as the visible UI, without depending
    on an external model or network service.
    """

    class _NoNetworkGateClient:
        def complete(self, *_args, **_kwargs):
            raise AssertionError("NORMAL mode must not auto-approve governed gates")

    class _SemanticTurnClient:
        """Local two-pass semantic fixture; no external model or network call."""

        def complete(self, *_args, **kwargs):
            if kwargs.get("prompt_name") == "GATE_SEMANTIC_AUTHORIZATION_REVIEW_SYS":
                instruction = json.loads(kwargs["user_prompt"])["instruction"]
                return json.dumps(
                    {
                        "verdict": "authorize",
                        "evidence_quote": instruction,
                        "reason": "用户明确、即时且无条件地授权当前动作。",
                        "confidence": "high",
                        "is_question": False,
                        "is_conditional": False,
                        "requests_change": False,
                        "withholds_authorization": False,
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                {
                    "action": "confirm",
                    "params": {},
                    "constraint": "",
                    "reason": "用户明确接受当前界面展示的方案并要求继续。",
                    "confidence": "high",
                    "explicit_authorization": True,
                },
                ensure_ascii=False,
            )

    semantic_client = _SemanticTurnClient()

    monkeypatch.setattr(
        "marvis.routers.validation_agent.resolve_driver_agent_client",
        lambda _request, _task, _payload: _NoNetworkGateClient(),
    )
    monkeypatch.setattr(
        "marvis.agent.validation_app_service.driver_llm_client",
        lambda _request, _task: semantic_client,
    )

    src = _business_material_dir(tmp_path, n=360)
    pd.DataFrame({
        "cust_id": np.arange(360),
        "extra_score": np.linspace(0.0, 1.0, 360),
    }).to_parquet(src / "feature_table.parquet")
    response = client.post("/api/tasks", json={
        "model_name": "Agent 多表完整建模",
        "model_version": "agent-e2e",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "agent",
        "recipes": ["lr"],
    })
    assert response.status_code == 200, response.text
    task_id = response.json()["id"]

    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    c1 = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )
    assert c1["metadata"]["join_c1"]["anchor_id"]
    assert c1["metadata"]["join_c1"]["feature_ids"]

    response = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "我确认无误，请按推荐的样本主表和特征表继续。"},
    )
    assert response.status_code == 202, response.text
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    semantic_receipts = [
        item["metadata"]["semantic_authorization"]
        for item in messages
        if item.get("metadata", {}).get("intent") == "c1_semantic_authorization"
    ]
    assert len(semantic_receipts) == 1
    assert semantic_receipts[0]["evidence_quote"] == (
        "我确认无误，请按推荐的样本主表和特征表继续。"
    )
    assert len(semantic_receipts[0]["c1_snapshot_sha256"]) == 64
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans and plans[-1].template_id == "modeling_with_join"
    plan_id = plans[-1].id

    response = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "请开始建模吧。"},
    )
    assert response.status_code == 202, response.text

    for _ in range(14):
        plan = client.app.state.plan_repo.load_plan(plan_id)
        if plan.status.value in {"done", "failed", "cancelled", "review"}:
            break
        latest = _last_assistant(
            client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
        )
        assert not latest["metadata"].get("error"), latest["content"]
        response = client.post(
            f"/api/tasks/{task_id}/agent/messages",
            json=_gate_confirmation_payload(
                latest,
                content="我确认当前结果，请继续下一步。",
            ),
        )
        assert response.status_code == 202, response.text

    plan = client.app.state.plan_repo.load_plan(plan_id)
    assert plan.status.value == "done"
    outputs = {
        step.tool_ref.tool: client.app.state.plan_repo.load_step_output(step.id)
        for step in plan.steps
        if step.tool_ref is not None
    }
    for tool_name in (
        "execute_join",
        "screen_features",
        "select_features",
        "train_models",
        "generate_model_reports",
        "post_training_action",
    ):
        assert outputs[tool_name], tool_name

    split_output = outputs["make_split"]
    assert "extra_score" in split_output["feature_cols"]
    report_output = outputs["generate_model_reports"]
    assert Path(report_output["report_path"]).is_file()
    assert report_output["reports"]
    delivery_output = outputs["post_training_action"]
    assert Path(delivery_output["approval_package_markdown_path"]).is_file()
    assert Path(delivery_output["model_card_markdown_path"]).is_file()
    assert (
        delivery_output["model_card"]["delivery"]["validation_handoff_status"]
        == "succeeded"
    )
    done = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )
    assert "计划已全部完成" in done["content"]


def test_modeling_c1_plain_named_excel_is_included_in_three_file_proposal(
    client: TestClient, tmp_path: Path
):
    src = _sample_dir(tmp_path, n=40)
    pd.DataFrame({"cust_id": np.arange(40), "external_score": np.arange(40)}).to_parquet(
        src / "feature_table.parquet"
    )
    pd.DataFrame({"cust_id": np.arange(40), "bureau_score": np.arange(40)}).to_excel(
        src / "vars.xlsx", index=False
    )
    task_id = client.post("/api/tasks", json={
        "model_name": "三文件建模",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
    }).json()["id"]

    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    c1 = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )
    assert len(c1["metadata"]["join_c1"]["files"]) == 3


@pytest.mark.parametrize("confirmation_mode", ["structured", "natural_language"])
def test_modeling_c1_can_ignore_reviewed_file_without_losing_full_snapshot_guard(
    client: TestClient,
    tmp_path: Path,
    confirmation_mode: str,
):
    src = _sample_dir(tmp_path, n=80)
    pd.DataFrame(
        {"cust_id": np.arange(80), "selected_signal": np.arange(80)}
    ).to_parquet(src / "feature_table.parquet")
    pd.DataFrame(
        {"cust_id": np.arange(80), "ignored_signal": np.arange(80)}
    ).to_parquet(src / "ignored_table.parquet")
    task_id = client.post(
        "/api/tasks",
        json={
            "model_name": "三文件选择性建模",
            "validator": "qa",
            "source_dir": str(src),
            "task_type": "modeling",
            "run_mode": "manual",
            "recipes": ["lr"],
        },
    ).json()["id"]
    assert client.post(f"/api/tasks/{task_id}/agent/start", json={}).status_code == 202
    state = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )["metadata"]["join_c1"]
    by_name = {item["name"]: item for item in state["files"]}
    anchor_id = by_name["sample.parquet"]["dataset_id"]
    selected_id = by_name["feature_table.parquet"]["dataset_id"]
    ignored_id = by_name["ignored_table.parquet"]["dataset_id"]

    if confirmation_mode == "structured":
        content = "[C1]" + json.dumps(
            {
                "anchor_id": anchor_id,
                "feature_ids": [selected_id],
                "target_col": "long_y",
            }
        )
        payload = {"content": content, "ui_action": "confirm_roles"}
    else:
        payload = {
            "content": (
                "sample.parquet 作为样本主表，feature_table.parquet 作为特征表，"
                "其他文件全部忽略，目标列 long_y。"
            )
        }

    response = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json=payload,
    )

    assert response.status_code == 202, response.text
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans and plans[-1].template_id == "modeling_with_join"
    join_step = next(
        step
        for step in plans[-1].steps
        if step.tool_ref is not None and step.tool_ref.tool == "propose_join"
    )
    assert join_step.inputs["anchor_id"] == anchor_id
    assert join_step.inputs["feature_ids"] == [selected_id]
    assert ignored_id not in json.dumps(join_step.inputs)
    assert TaskRepository(client.app.state.settings.db_path).get_task(
        task_id
    ).target_col == "long_y"


def test_modeling_single_file_ambiguous_targets_accepts_agent_language_choice(
    client: TestClient, tmp_path: Path
):
    src = tmp_path / "single_ambiguous_target"
    src.mkdir()
    n = 120
    pd.DataFrame(
        {
            "signal": np.linspace(-1, 1, n),
            "label_sqandzy": [0, 1] * (n // 2),
            "label_sqandzy_new": [1, 0] * (n // 2),
            "split_tag": ["train"] * 72 + ["test"] * 24 + ["oot"] * 24,
        }
    ).to_parquet(src / "sample.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "单表多目标确认",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        # The no-LLM test fixture uses manual mode, but the same C1 parser is
        # shared by Agent mode; send the exact natural-language utterance here.
        "run_mode": "manual",
    }).json()["id"]

    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    c1 = _last_assistant(
        client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    )
    state = c1["metadata"]["join_c1"]
    assert state["target_col"] is None
    assert state["files"][0]["target_candidates"] == [
        "label_sqandzy",
        "label_sqandzy_new",
    ]
    assert not client.app.state.plan_repo.list_plans_for_task(task_id)

    response = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "目标列使用 label_sqandzy_new，切分列沿用 split_tag，继续。"},
    )
    assert response.status_code == 202, response.text
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans, response.json()
    split_step = next(step for step in plans[-1].steps if step.title == "切分样本")
    assert split_step.inputs["target_col"] == "label_sqandzy_new"
    assert split_step.inputs["split_col"] == "split_tag"


def test_modeling_single_file_agent_language_binds_multiclass_target_on_first_turn(
    client: TestClient, tmp_path: Path
):
    src = tmp_path / "single_multiclass_agent_language"
    src.mkdir()
    n = 120
    pd.DataFrame(
        {
            "application_id": np.arange(n),
            "signal_a": np.linspace(-1.0, 1.0, n),
            "signal_b": np.sin(np.arange(n) / 9.0),
            "risk_band_target": np.resize(["low", "mid", "high"], n),
        }
    ).to_parquet(src / "MODEL-MULTICLASS-NO-OOT.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "单表多分类自然语言目标",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        # Manual keeps this deterministic test independent of an external LLM;
        # Agent mode reaches the same setup parser with the user's first turn.
        "run_mode": "manual",
    }).json()["id"]

    response = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": (
                "MODEL-MULTICLASS-NO-OOT.parquet 是唯一的样本主表，"
                "risk_band_target 是三分类目标列；没有特征表。"
            )
        },
    )
    assert response.status_code == 202, response.text
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    last = _last_assistant(response.json()["messages"])
    assert plans, last["metadata"].get("error_diagnostic") or last
    plan = plans[-1]
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    spec_step = next(step for step in plan.steps if step.title == "选择建模规格")
    assert split_step.inputs["target_col"] == "risk_band_target"
    assert spec_step.inputs["target_type"] == "multiclass"
    assert spec_step.inputs["recipes"] == ["lgb_multiclass"]


def test_modeling_agent_first_turn_binds_all_llm_decided_multiclass_controls(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """The intake LLM decision must reach the first plan, not only its target."""

    recipes = [
        "lgb_multiclass",
        "xgb_multiclass",
        "lr_multiclass",
        "mlp_multiclass",
    ]
    intake_params = {
        "target_type": "multiclass",
        "recipes": recipes,
        "split_config": {"test_size": 0.25},
        "n_trials": 1,
    }

    class _IntakeLLM:
        def __init__(self):
            self.calls = []

        def complete(self, **kwargs):
            schema_name = kwargs["json_schema"]["name"]
            payload = json.loads(kwargs["user_prompt"])
            self.calls.append((schema_name, payload))
            assert payload["gate_context"]["purpose"] == "create_workflow_plan"
            assert payload["gate_context"]["binding"]["workflow_family"] == "modeling"
            if schema_name == "gate_semantic_authorization_review":
                # Initial configuration extraction is independently reviewed
                # as permission to create a plan, not to execute its Tools.
                assert payload["proposed_params"] == intake_params
                return json.dumps({
                    "verdict": "authorize",
                    "evidence_quote": "请用当前单个 CSV 做三分类建模",
                    "reason": "用户无条件要求创建当前工作流计划并给出初始规格",
                    "confidence": "high",
                    "is_question": False,
                    "is_conditional": False,
                    "requests_change": False,
                    "withholds_authorization": False,
                }, ensure_ascii=False)
            assert schema_name == "gate_instruction_route"
            assert {row["name"] for row in payload["param_schema"]} == {
                "target_type", "recipes", "split_config", "n_trials", "sample_weight_col", "woe_weight_mode",
            }
            return json.dumps(
                {
                    "action": "adjust",
                    "params": intake_params,
                    "constraint": "",
                    "reason": "用户明确指定多分类、四种算法、无 OOT 与单轮调参",
                    "confidence": "high",
                    "explicit_authorization": False,
                },
                ensure_ascii=False,
            )

    intake_llm = _IntakeLLM()
    monkeypatch.setattr(
        "marvis.routers.validation_agent.resolve_driver_agent_client",
        lambda _request, _task, _payload: intake_llm,
    )
    monkeypatch.setattr(
        "marvis.agent.validation_app_service.driver_llm_client",
        lambda _request, _task: intake_llm,
    )

    src = tmp_path / "single_multiclass_agent_controls"
    src.mkdir()
    n = 120
    pd.DataFrame(
        {
            "application_id": np.arange(n),
            "signal_a": np.linspace(-1.0, 1.0, n),
            "signal_b": np.sin(np.arange(n) / 9.0),
            "risk_band_target": np.resize(["low", "mid", "high"], n),
        }
    ).to_parquet(src / "MODEL-MULTICLASS-NO-OOT.parquet")
    task_id = client.post(
        "/api/tasks",
        json={
            "model_name": "Agent 首轮多分类四算法",
            "validator": "qa",
            "source_dir": str(src),
            "task_type": "modeling",
            "run_mode": "agent",
        },
    ).json()["id"]

    response = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={
            "content": (
                "请用当前单个 CSV 做三分类建模，risk_band_target 是 low/mid/high "
                "三分类目标列；没有特征表，不需要 OOT；使用 lgb_multiclass、"
                "xgb_multiclass、lr_multiclass、mlp_multiclass，每个调参 1 轮。"
            ),
            "acceptance_mode": "normal",
        },
    )

    assert response.status_code == 202, response.text
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans, _last_assistant(response.json()["messages"])
    plan = plans[-1]
    assert sum(name == "gate_semantic_authorization_review" for name, _ in intake_llm.calls) == 1
    assert any(name == "gate_instruction_route" for name, _ in intake_llm.calls)
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    spec_step = next(step for step in plan.steps if step.title == "选择建模规格")
    assert split_step.inputs["target_col"] == "risk_band_target"
    assert split_step.inputs["split_config"] == {"test_size": 0.25}
    assert "oot_by_time" not in split_step.inputs["split_config"]
    assert "random_oot" not in split_step.inputs["split_config"]
    assert spec_step.inputs["target_type"] == "multiclass"
    assert spec_step.inputs["recipes"] == recipes
    assert spec_step.inputs["n_trials"] == 1


def test_modeling_proposal_infers_rare_class_beyond_fixed_sample(
    client: TestClient,
    tmp_path: Path,
):
    """A rare third class omitted by the legacy 4,000-row probe remains multiclass."""

    src = tmp_path / "rare_multiclass_target"
    src.mkdir()
    rows = 4001
    sampled_indices = set(
        pd.Series(np.arange(rows)).sample(n=4000, random_state=0).index.tolist()
    )
    rare_index = next(index for index in range(rows) if index not in sampled_indices)
    target = np.arange(rows) % 2
    target[rare_index] = 2
    split = np.resize(["train", "test", "oot"], rows)
    pd.DataFrame(
        {
            "application_id": np.arange(rows),
            "signal": np.linspace(-1.0, 1.0, rows),
            "label_sqandzy": np.arange(rows) % 2,
            "label_sqandzy_new": target,
            "split_tag": split,
        }
    ).to_parquet(src / "rare-multiclass.parquet")
    task_id = client.post(
        "/api/tasks",
        json={
            "model_name": "稀有第三类完整基数识别",
            "validator": "qa",
            "source_dir": str(src),
            "task_type": "modeling",
            "run_mode": "manual",
        },
    ).json()["id"]

    settings = client.app.state.settings
    backend = DataBackend(settings.datasets_dir)
    registry = DatasetRegistry(
        DatasetRepository(settings.db_path),
        backend,
        settings.datasets_dir,
    )
    proposal = build_modeling_proposal(
        registry,
        backend,
        task_id,
        src,
        target_col="label_sqandzy_new",
    )

    assert proposal.target_type == "multiclass"
    assert proposal.recipes == ["lgb_multiclass"]
    assert proposal.template_slots()["target_type"] == "multiclass"
    with pytest.raises(ModelingSetupError, match="1-200"):
        build_modeling_proposal(
            registry,
            backend,
            task_id,
            src,
            target_col="label_sqandzy_new",
            n_trials=201,
        )


def test_modeling_manual_multiclass_recipes_detect_generic_target_suffix(
    client: TestClient, tmp_path: Path
):
    src = tmp_path / "single_multiclass_manual"
    src.mkdir()
    n = 120
    pd.DataFrame(
        {
            "application_id": np.arange(n),
            "signal_a": np.linspace(-1.0, 1.0, n),
            "signal_b": np.cos(np.arange(n) / 7.0),
            "risk_band_target": np.resize(["low", "mid", "high"], n),
        }
    ).to_parquet(src / "sample.parquet")
    recipes = [
        "lgb_multiclass",
        "xgb_multiclass",
        "lr_multiclass",
        "mlp_multiclass",
    ]
    task_id = client.post("/api/tasks", json={
        "model_name": "手动四算法多分类",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "modeling",
        "run_mode": "manual",
        "target_type": "multiclass",
        "recipes": recipes,
    }).json()["id"]

    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    last = _last_assistant(response.json()["messages"])
    assert plans, last["metadata"].get("error_diagnostic") or last
    plan = plans[-1]
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    spec_step = next(step for step in plan.steps if step.title == "选择建模规格")
    assert split_step.inputs["target_col"] == "risk_band_target"
    assert spec_step.inputs["target_type"] == "multiclass"
    assert spec_step.inputs["recipes"] == recipes


@pytest.mark.slow
def test_modeling_multiple_files_without_split_column_auto_splits_after_join(
    client: TestClient, tmp_path: Path
):
    """Join + no split column: the joined frame does not exist at setup time, so the
    plan's make_split step must generate the split (split_col="" + split_config) instead
    of failing template validation with `$.split_col: '' should be non-empty`."""
    src = tmp_path / "join_nosplit"
    src.mkdir()
    n = 200
    rng = np.random.RandomState(7)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "sig1": rng.normal(size=n),
        "sig2": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
    }).to_parquet(src / "sample.parquet")
    pd.DataFrame({
        "cust_id": np.arange(n),
        "extra_score": np.linspace(0, 1, n),
    }).to_parquet(src / "feature_table.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "多表无切分", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual",
    }).json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    c1 = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert c1["metadata"]["join_c1"]["anchor_id"]

    # C1 confirm used to 409 here: plan validation rejected split_col="".
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    overview = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert not (overview.get("metadata") or {}).get("error"), overview["content"]
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans and plans[-1].template_id == "modeling_with_join"
    plan = plans[-1]
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    assert split_step.inputs.get("split_col") == ""
    assert split_step.inputs.get("split_config", {}).get("test_size") == 0.25

    # Drive through join and split to prove make_split really generates the split.
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert resp.status_code == 202, resp.text
    join_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert join_gate["metadata"].get("kind") == "gate"

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    split_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert split_gate["metadata"].get("kind") == "gate", split_gate["content"]
    plan = client.app.state.plan_repo.load_plan(plan.id)
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    split_output = client.app.state.plan_repo.load_step_output(split_step.id)
    assert "extra_score" in split_output["feature_cols"]
    counts = (split_output.get("sample_analysis") or {}).get("split_counts") or {}
    assert set(counts) == {"train", "test"} and all(v > 0 for v in counts.values())


@pytest.mark.slow
def test_modeling_multiple_files_with_time_column_auto_splits_oot_after_join(
    client: TestClient, tmp_path: Path
):
    """SEL-1 (joined path): the anchor carries a loan_month-style business column but no
    split column. Like the single-file case, the auto split_config generated at setup
    time (before the joined frame even exists) must default to time-extrapolated OOT via
    oot_by_time, not a plain random train/test — keeping the joined and single-file
    default-split paths consistent."""
    src = tmp_path / "join_time_nosplit"
    src.mkdir()
    n = 200
    rng = np.random.RandomState(13)
    months = np.array(["2025-10", "2025-11", "2025-12", "2026-01"], dtype=object)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "sig1": rng.normal(size=n),
        "sig2": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
        "loan_month": months[np.arange(n) % len(months)],
    }).to_parquet(src / "sample.parquet")
    pd.DataFrame({
        "cust_id": np.arange(n),
        "extra_score": np.linspace(0, 1, n),
    }).to_parquet(src / "feature_table.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "多表时间列无切分", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual",
    }).json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    c1 = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert c1["metadata"]["join_c1"]["anchor_id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    overview = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert not (overview.get("metadata") or {}).get("error"), overview["content"]
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans and plans[-1].template_id == "modeling_with_join"
    plan = plans[-1]
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    assert split_step.inputs.get("split_col") == ""
    assert split_step.inputs.get("split_config", {}).get("oot_by_time") == "loan_month"

    # Drive through join and split to prove make_split really produces an OOT set.
    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert resp.status_code == 202, resp.text
    join_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert join_gate["metadata"].get("kind") == "gate"

    resp = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    assert resp.status_code == 202, resp.text
    split_gate = _last_assistant(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert split_gate["metadata"].get("kind") == "gate", split_gate["content"]
    plan = client.app.state.plan_repo.load_plan(plan.id)
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    split_output = client.app.state.plan_repo.load_step_output(split_step.id)
    assert "extra_score" in split_output["feature_cols"]
    counts = (split_output.get("sample_analysis") or {}).get("split_counts") or {}
    assert set(counts) == {"train", "test", "oot"} and all(v > 0 for v in counts.values())


def _nonalias_time_dir(root: Path, time_col: str, n: int = 200) -> Path:
    """A single-file modeling sample whose date column is NOT one of the
    _BUSINESS_COLUMN_ALIASES loan_month synonyms — so time-extrapolated OOT can
    ONLY fire when task.time_col is threaded through (D12)."""
    src = root / f"nonalias_{time_col}"
    src.mkdir()
    rng = np.random.RandomState(23)
    months = np.array(["2025-10", "2025-11", "2025-12", "2026-01"], dtype=object)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "f1": rng.normal(size=n),
        "f2": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
        time_col: months[np.arange(n) % len(months)],
    }).to_parquet(src / "s.parquet")
    return src


def test_modeling_single_file_user_time_col_non_alias_triggers_oot(client: TestClient, tmp_path: Path):
    """D12: a user-supplied task.time_col naming a NON-alias date column
    ('stmt_date' is not in _BUSINESS_COLUMN_ALIASES) must drive time-extrapolated
    OOT — previously it silently fell back to a plain random train/test."""
    src = _nonalias_time_dir(tmp_path, "stmt_date")
    task_id = client.post("/api/tasks", json={
        "model_name": "非别名时间列", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "time_col": "stmt_date",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    opening = _modeling_setup_message(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert not (opening.get("metadata") or {}).get("error"), opening["content"]
    assert "时间外推 OOT（" in opening["content"]
    assert "stmt_date" in opening["content"]


def test_modeling_joined_user_time_col_non_alias_sets_oot_by_time(client: TestClient, tmp_path: Path):
    """D12 (joined path): a user time_col naming a non-alias anchor date column
    ('observe_month') must set split_config.oot_by_time on the split step so the
    in-plan make_split time-extrapolates OOT after the join."""
    src = tmp_path / "join_nonalias_time"
    src.mkdir()
    n = 200
    rng = np.random.RandomState(31)
    months = np.array(["2025-10", "2025-11", "2025-12", "2026-01"], dtype=object)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "sig1": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
        "observe_month": months[np.arange(n) % len(months)],
    }).to_parquet(src / "sample.parquet")
    pd.DataFrame({
        "cust_id": np.arange(n),
        "extra_score": np.linspace(0, 1, n),
    }).to_parquet(src / "feature_table.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "多表非别名时间列", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "time_col": "observe_month",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "确认"})
    plan = client.app.state.plan_repo.list_plans_for_task(task_id)[-1]
    assert plan.template_id == "modeling_with_join"
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    assert split_step.inputs.get("split_config", {}).get("oot_by_time") == "observe_month"


def test_modeling_user_time_col_absent_column_does_not_crash(client: TestClient, tmp_path: Path):
    """D12: task.time_col naming a column that does NOT exist (and no alias column
    present) must NOT set oot_by_time — otherwise make_split raises 'missing
    columns'. The plan builds and falls back to random train/test."""
    src = tmp_path / "absent_time"
    src.mkdir()
    n = 200
    rng = np.random.RandomState(5)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "f1": rng.normal(size=n),
        "f2": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
    }).to_parquet(src / "s.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "缺列时间列", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "time_col": "no_such_col",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    opening = _modeling_setup_message(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert not (opening.get("metadata") or {}).get("error"), opening["content"]
    assert "时间外推 OOT（" not in opening["content"]
    assert "已自动" in opening["content"] and "train/test" in opening["content"]


def test_modeling_default_apply_month_inert_when_absent(client: TestClient, tmp_path: Path):
    """D12: the task.time_col default ('apply_month') must be inert when no such
    column exists — the fix MUST NOT fabricate oot_by_time='apply_month' (which
    would crash make_split). Task created WITHOUT setting time_col."""
    src = tmp_path / "default_inert"
    src.mkdir()
    n = 200
    rng = np.random.RandomState(9)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "f1": rng.normal(size=n),
        "f2": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
    }).to_parquet(src / "s.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "默认时间列惰性", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    opening = _modeling_setup_message(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert not (opening.get("metadata") or {}).get("error"), opening["content"]
    assert "apply_month" not in opening["content"]
    assert "时间外推 OOT（" not in opening["content"]


def test_modeling_user_time_col_alias_case_insensitive(client: TestClient, tmp_path: Path):
    """D12: resolution is case-insensitive (mirrors vintage _resolve_named_col) and
    the REAL column name is preserved — time_col='stmtdate' resolves 'StmtDate'."""
    src = _nonalias_time_dir(tmp_path, "StmtDate")
    task_id = client.post("/api/tasks", json={
        "model_name": "时间列大小写", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "time_col": "stmtdate",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    opening = _modeling_setup_message(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert not (opening.get("metadata") or {}).get("error"), opening["content"]
    assert "时间外推 OOT（" in opening["content"]
    assert "StmtDate" in opening["content"]


def test_modeling_user_time_col_conflicts_with_detected_split_col(client: TestClient, tmp_path: Path):
    """D12 conflict policy (patch step 5, option a): when detect_setup auto-detects a
    split column, it wins over an explicit differing time_col (conservative — no
    behavior change for existing-split datasets); an explanatory note records that
    the detected split shadowed the requested time-OOT."""
    src = tmp_path / "conflict_split"
    src.mkdir()
    n = 200
    rng = np.random.RandomState(41)
    months = np.array(["2025-10", "2025-11", "2025-12", "2026-01"], dtype=object)
    split = np.array(["train"] * n, dtype=object)
    split[int(n * 0.6):int(n * 0.8)] = "test"
    split[int(n * 0.8):] = "oot"
    pd.DataFrame({
        "cust_id": np.arange(n),
        "f1": rng.normal(size=n),
        "f2": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
        "model_flag": split,
        "stmt_date": months[np.arange(n) % len(months)],
    }).to_parquet(src / "s.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "切分列冲突", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "time_col": "stmt_date",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    opening = _modeling_setup_message(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert not (opening.get("metadata") or {}).get("error"), opening["content"]
    # Detected split_col wins; the plan uses it, not a fabricated time OOT.
    plan = client.app.state.plan_repo.list_plans_for_task(task_id)[0]
    split_step = next(step for step in plan.steps if step.title == "切分样本")
    assert split_step.inputs.get("split_col") == "model_flag"
    assert split_step.inputs.get("split_config", {}).get("oot_by_time") in (None, "")
    # An explanatory note tells the user the detected split overrode the time-OOT.
    assert "stmt_date" in opening["content"] and "model_flag" in opening["content"]


def test_modeling_user_time_col_equals_target_rejected(client: TestClient, tmp_path: Path):
    """D12: a time_col that names the target/label column is nonsensical (leakage);
    it must NOT be set as oot_by_time — falls back to None (no time OOT)."""
    src = tmp_path / "time_is_target"
    src.mkdir()
    n = 200
    rng = np.random.RandomState(53)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "f1": rng.normal(size=n),
        "f2": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
    }).to_parquet(src / "s.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "时间列即标签", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "time_col": "long_y",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    opening = _modeling_setup_message(client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"])
    assert not (opening.get("metadata") or {}).get("error"), opening["content"]
    assert "时间外推 OOT（" not in opening["content"]


def test_modeling_without_split_auto_generates_grouped_split(client: TestClient, tmp_path: Path):
    """No split column → make_split generates a grouped train/test split (no fabricated
    OOT) and modeling proceeds to the plan-overview gate, instead of erroring."""
    src = tmp_path / "nosplit"
    src.mkdir()
    n = 200
    rng = np.random.RandomState(3)
    pd.DataFrame({
        "cust_id": np.arange(n),
        "f1": rng.normal(size=n),
        "f2": rng.normal(size=n),
        "long_y": (rng.uniform(size=n) < 0.3).astype(float),
    }).to_parquet(src / "s.parquet")
    task_id = client.post("/api/tasks", json={
        "model_name": "无切分", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    msgs = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    assistants = [m for m in msgs if m["role"] == "assistant"]
    # no error; it auto-split and reached the plan-overview gate
    assert not any((m.get("metadata") or {}).get("error") for m in assistants)
    assert any("已自动" in m["content"] and "train/test" in m["content"] for m in assistants)
    assert any((m.get("metadata") or {}).get("kind") == "plan_overview" for m in assistants)


def test_modeling_honors_selected_algorithms(client: TestClient, tmp_path: Path):
    """The user-selected algorithms (manual-mode multi-select → `recipes`) drive the
    modeling recipes instead of the lgb default (G2: 算法多选)."""
    src = _sample_dir(tmp_path, n=600)
    task_id = client.post("/api/tasks", json={
        "model_name": "选算法", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "recipes": ["lr", "lgb"],
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    msgs = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    opening = next(m for m in msgs if m["role"] == "assistant")
    # the chosen algorithms are noted (multi-algorithm compare, not the lgb default only)
    assert "算法" in opening["content"]
    assert "逻辑回归" in opening["content"] and "LightGBM" in opening["content"]
    assert "取最优" in opening["content"]


def test_modeling_honors_per_task_capability_tier(client: TestClient, tmp_path: Path):
    """The per-task capability tier (TIER-IA, spec §5.1) flows into the plan, setting
    its autonomy (replan) budget; absent → the global default (balanced)."""
    src = _sample_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "档位", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "recipes": ["lgb"],
        "capability_tier": "conservative",
    }).json()["id"]
    client.post(f"/api/tasks/{task_id}/agent/start", json={})
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans, "no plan was built"
    assert plans[0].tier == "conservative"

    # an unknown tier is normalized away → the plan falls back to the default
    default_id = client.post("/api/tasks", json={
        "model_name": "默认档", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "recipes": ["lgb"],
        "capability_tier": "not-a-tier",
    }).json()["id"]
    client.post(f"/api/tasks/{default_id}/agent/start", json={})
    default_plans = client.app.state.plan_repo.list_plans_for_task(default_id)
    assert default_plans and default_plans[0].tier == "balanced"


@pytest.mark.parametrize("column", ["split", "cohort"])
def test_modeling_intake_existing_descriptor_reaches_real_split_with_exact_oot_membership(client, tmp_path, monkeypatch, column):
    from tests.test_modeling_existing_split_contract import _frame

    src = tmp_path / "existing_intake"
    src.mkdir()
    source = _frame(column)
    source.to_parquet(src / "sample.parquet", index=False)
    monkeypatch.setattr(
        "marvis.agent.turn_handlers.data_context._modeling_intake_params",
        lambda *_args: {"split_config": {"method": "existing"}},
    )
    task_id = client.post("/api/tasks", json={
        "model_name": "现有划分", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "target_col": "y",
        "split_col": column, "recipes": ["lr"],
    }).json()["id"]
    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans, response.json()
    split_step = next(step for step in plans[-1].steps if step.tool_ref and step.tool_ref.tool == "make_split")
    assert split_step.inputs["split_config"] == {"method": "existing"}
    assert split_step.inputs["split_col"] == column
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert response.status_code == 202, response.text
    output = client.app.state.plan_repo.load_step_output(split_step.id)
    assert output and output["sample_analysis"]["split_counts"] == {"train": 360, "test": 120, "oot": 120}
    backend = DataBackend(client.app.state.settings.datasets_dir)
    registry = DatasetRegistry(DatasetRepository(client.app.state.settings.db_path), backend, client.app.state.settings.datasets_dir)
    derived = backend.read_frame(registry.resolve_path(output["result_dataset_id"]))
    pd.testing.assert_frame_equal(derived[source.columns], source)


@pytest.mark.parametrize("config,source_variant", [
    ({"oot_by_time": True}, "normal"),
    ({"oot_by_time": "True"}, "normal"),
    ({"method": "invented"}, "normal"),
    ({"method": "existing", "test_size": .3}, "normal"),
    ({"method": "existing"}, "missing"),
    ({"method": "existing"}, "unknown"),
])
def test_modeling_invalid_intake_split_clarifies_without_plan_or_native_execution(client, tmp_path, monkeypatch, config, source_variant):
    from tests.test_modeling_existing_split_contract import _frame
    from marvis.db import PluginRepository

    src = tmp_path / "invalid_intake"
    src.mkdir()
    source = _frame()
    if source_variant == "missing":
        source = source.drop(columns="split")
    elif source_variant == "unknown":
        source.loc[0, "split"] = "unclassified"
    source.to_parquet(src / "sample.parquet", index=False)
    monkeypatch.setattr(
        "marvis.agent.turn_handlers.data_context._modeling_intake_params",
        lambda *_args: {"split_config": config},
    )
    task_id = client.post("/api/tasks", json={
        "model_name": "澄清划分", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "target_col": "y", "recipes": ["lr"],
    }).json()["id"]
    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    assert client.app.state.plan_repo.list_plans_for_task(task_id) == []
    assert _last_assistant(response.json()["messages"])["metadata"]["error"] is True
    assert PluginRepository(client.app.state.settings.db_path).list_audit(kind="tool.invoke") == []
    backend = DataBackend(client.app.state.settings.datasets_dir)
    registry = DatasetRegistry(DatasetRepository(client.app.state.settings.db_path), backend, client.app.state.settings.datasets_dir)
    assert not [dataset for dataset in registry.list_for_task(task_id) if dataset.role == "derived"]


def test_modeling_intake_unknown_field_binding_does_not_echo_provider_value(client, tmp_path, monkeypatch):
    from tests.test_modeling_existing_split_contract import _frame

    src = tmp_path / "unknown_provider_binding"
    src.mkdir()
    _frame().to_parquet(src / "sample.parquet", index=False)
    marker = "PROVIDER_UNBOUND_COLUMN_KEEP_PRIVATE"
    monkeypatch.setattr(
        "marvis.agent.turn_handlers.data_context._modeling_intake_params",
        lambda *_args: {"split_config": {"group_cols": [marker], "test_size": .25}},
    )
    task_id = client.post("/api/tasks", json={
        "model_name": "未知字段澄清", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "target_col": "y", "recipes": ["lr"],
    }).json()["id"]
    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202
    assert client.app.state.plan_repo.list_plans_for_task(task_id) == []
    assert marker not in response.text


@pytest.mark.parametrize("source_split", [True, False])
def test_modeling_explicit_missing_partition_binding_cannot_fall_back_to_auto(client, tmp_path, source_split):
    from tests.test_modeling_existing_split_contract import _frame
    from marvis.db import PluginRepository

    src = tmp_path / "configured_missing"
    src.mkdir()
    source = _frame()
    if not source_split:
        source = source.drop(columns="split")
    source.to_parquet(src / "sample.parquet", index=False)
    task_id = client.post("/api/tasks", json={
        "model_name": "明确绑定缺失列", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "target_col": "y",
        "split_col": "missing_cohort", "recipes": ["lr"],
    }).json()["id"]
    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202
    assert client.app.state.plan_repo.list_plans_for_task(task_id) == []
    assert _last_assistant(response.json()["messages"])["metadata"]["error"] is True
    backend = DataBackend(client.app.state.settings.datasets_dir)
    registry = DatasetRegistry(DatasetRepository(client.app.state.settings.db_path), backend, client.app.state.settings.datasets_dir)
    assert not [dataset for dataset in registry.list_for_task(task_id) if dataset.role == "derived"]
    assert PluginRepository(client.app.state.settings.db_path).list_audit(kind="tool.invoke") == []


def test_modeling_omitted_partition_binding_preserves_auto_on_source_without_split(client, tmp_path):
    from tests.test_modeling_existing_split_contract import _frame

    src = tmp_path / "omitted_auto"
    src.mkdir()
    _frame().drop(columns="split").to_parquet(src / "sample.parquet", index=False)
    created = client.post("/api/tasks", json={
        "model_name": "自动划分", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "target_col": "y", "recipes": ["lr"],
    })
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    assert TaskRepository(client.app.state.settings.db_path).get_task(task_id).split_col == ""
    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans, response.json()
    split_step = next(step for step in plans[-1].steps if step.tool_ref and step.tool_ref.tool == "make_split")
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert response.status_code == 202
    output = client.app.state.plan_repo.load_step_output(split_step.id)
    assert output["sample_analysis"]["split_counts"] == {"train": 450, "test": 150}
    assert output["holdout_values"] == []


def test_modeling_omitted_partition_binding_retains_nondefault_string_source_members(client, tmp_path):
    from tests.test_modeling_existing_split_contract import _frame

    src = tmp_path / "omitted_cohort"
    src.mkdir()
    source = _frame("cohort", ("Development", "holdout", "time_oot"))
    source["cohort"] = source["cohort"].astype("str")
    source.to_parquet(src / "sample.parquet", index=False)
    created = client.post("/api/tasks", json={
        "model_name": "保留非默认分区", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "target_col": "y", "recipes": ["lr"],
    })
    task_id = created.json()["id"]
    assert TaskRepository(client.app.state.settings.db_path).get_task(task_id).split_col == ""
    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202, response.text
    plans = client.app.state.plan_repo.list_plans_for_task(task_id)
    assert plans, response.json()
    split_step = next(step for step in plans[-1].steps if step.tool_ref and step.tool_ref.tool == "make_split")
    assert split_step.inputs["split_col"] == "cohort"
    assert split_step.inputs["split_config"] == {}
    response = client.post(f"/api/tasks/{task_id}/agent/messages", json={"content": "开始"})
    assert response.status_code == 202, response.text
    output = client.app.state.plan_repo.load_step_output(split_step.id)
    assert output["sample_analysis"]["split_counts"] == {"Development": 360, "holdout": 120, "time_oot": 120}
    assert output["split_values"] == {"train": "Development", "test": "holdout", "oot": "time_oot"}
    assert output["holdout_values"] == ["time_oot"]
    backend = DataBackend(client.app.state.settings.datasets_dir)
    registry = DatasetRegistry(DatasetRepository(client.app.state.settings.db_path), backend, client.app.state.settings.datasets_dir)
    derived = backend.read_frame(registry.resolve_path(output["result_dataset_id"]))
    pd.testing.assert_frame_equal(derived[source.columns], source)


@pytest.mark.parametrize("variant", ["multiple", "unknown", "null"])
def test_modeling_omitted_suspicious_partition_clarifies_without_native_effect(client, tmp_path, variant):
    from tests.test_modeling_existing_split_contract import _frame
    from marvis.db import PluginRepository

    src = tmp_path / "omitted_ambiguous"
    src.mkdir()
    source = _frame("cohort", ("Development", "holdout", "time_oot"))
    if variant == "multiple":
        source["alternative"] = source.cohort.iloc[::-1].to_numpy()
    else:
        source.loc[599, "cohort"] = None if variant == "null" else "future"
    source.to_parquet(src / "sample.parquet", index=False)
    task_id = client.post("/api/tasks", json={
        "model_name": "澄清非默认分区", "validator": "qa", "source_dir": str(src),
        "task_type": "modeling", "run_mode": "manual", "target_col": "y", "recipes": ["lr"],
    }).json()["id"]
    response = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert response.status_code == 202
    assert client.app.state.plan_repo.list_plans_for_task(task_id) == []
    assert _last_assistant(response.json()["messages"])["metadata"]["error"] is True
    backend = DataBackend(client.app.state.settings.datasets_dir)
    registry = DatasetRegistry(DatasetRepository(client.app.state.settings.db_path), backend, client.app.state.settings.datasets_dir)
    assert not [dataset for dataset in registry.list_for_task(task_id) if dataset.role == "derived"]
    assert PluginRepository(client.app.state.settings.db_path).list_audit(kind="tool.invoke") == []
