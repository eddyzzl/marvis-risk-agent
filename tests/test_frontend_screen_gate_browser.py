"""Exercise screen-gate consumers through the shipped application and Chromium.

HTTP responses are deterministic fixtures; renderers, delegated handlers, session
state and conflict refreshes are the real frontend implementation.
"""
import copy
import os
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium UI checks.",
)]


def _gate(kind="screen", revision=1):
    snapshot = {
        "expected_plan_status": "awaiting_confirm", "expected_plan_revision": revision,
        "expected_plan_fingerprint": str(revision) * 64,
        "expected_step_fingerprint": "b" * 64,
    }
    tool = {"screen": "select_features", "modeling": "screen_features", "driver": "execute_join"}[kind]
    metadata = {
        "kind": "gate", "plan_id": "plan-1", "step_id": "gate-1",
        "gate_source_tool": tool, "confirmation_snapshot": snapshot,
    }
    if kind == "screen":
        names = [f"feature_{i:02d}" for i in range(60)]
        metadata["screen"] = {
            "selected": names, "leakage": [], "suspected": [], "unusable": [],
            "scores": {name: {"ks": i / 100, "iv": i / 200} for i, name in enumerate(names)},
            "n_screened": len(names), "thresholds": {"leakage_ks": 0.9, "max_missing_rate": 0.95},
        }
    elif kind == "modeling":
        metadata["modeling_setup"] = {
            "target_type": "binary", "recipe": "lgb", "recipes": ["lgb"],
            "eligible_algorithms": ["lgb"], "n_trials": 12, "feature_count": 60,
            "sample_weight_candidates": ["sample_w"],
            "split_summary": {"split_col": "split", "split_counts": {"train": 80, "test": 20}},
        }
    message = {
        "id": f"gate-message-{revision}", "task_id": "task-modeling-smoke", "role": "assistant",
        "content": f"待确认版本 {revision}", "created_at": "2026-11-13T00:00:00Z", "metadata": metadata,
    }
    plan = {
        "id": "plan-1", "task_id": "task-modeling-smoke", "status": "awaiting_confirm",
        "goal": "检查筛选结果", "tier": "guarded", "revision": revision,
        "steps": [{"id": "gate-1", "index": 0, "title": "确认当前方案", "status": "awaiting_confirm",
                   "tool_ref": {"plugin": "modeling", "tool": tool}, "confirmation_snapshot": snapshot}],
    }
    return message, plan


@pytest.fixture
def gate_page():
    playwright = pytest.importorskip("playwright.sync_api")
    task = _real_modeling_task()
    state = {"kind": "screen", "revision": 1, "posts": [], "message_reads": 0, "plan_reads": 0}
    errors = []
    with _serve_smoke_page("", tasks=[task]) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(8000)
            page.on("pageerror", lambda error: errors.append(str(error)))

            def api(route):
                path = urlparse(route.request.url).path
                if path.endswith("/agent/messages"):
                    if route.request.method == "POST":
                        state["posts"].append(route.request.post_data_json)
                        state["revision"] += 1
                        route.fulfill(status=409, json={"detail": "确认快照已变化"})
                    else:
                        state["message_reads"] += 1
                        message, _ = _gate(state["kind"], state["revision"])
                        route.fulfill(json={"messages": [message], "incremental": False})
                elif path.endswith("/plans"):
                    state["plan_reads"] += 1
                    _, plan = _gate(state["kind"], state["revision"])
                    route.fulfill(json={"plans": [plan]})
                elif path in {"/api/branding", "/api/tasks", "/api/settings/llm",
                              "/api/settings/execution-environment/options", "/api/settings/memory-policy"}:
                    route.continue_()
                elif path.endswith("/report-fields"):
                    route.fulfill(json={"metric_values": {}, "metric_table_sections": []})
                else:
                    route.fulfill(json={})

            page.route("**/api/**", api)
            page.add_init_script("localStorage.setItem('marvis_ui_locale','zh');")

            def open_gate(kind="screen"):
                state["kind"] = kind
                page.goto(address.rsplit("/", 1)[0] + "/?task=" + task["id"])
                page.wait_for_selector("body:not(.app-booting)")
                page.get_by_text("待确认版本 1", exact=True).wait_for()

            yield page, state, errors, open_gate
        finally:
            browser.close()


def test_app_screen_events_filter_sort_paginate_and_preserve_cross_page_selection(gate_page):
    page, state, errors, open_gate = gate_page
    open_gate()
    table = page.locator('[data-screen-form="gate-message-1"]')
    rows = table.locator("tbody tr")
    assert rows.count() == 50
    table.locator('[data-screen-page-next]').click()
    assert rows.count() == 10
    table.locator('[data-screen-bulk="clear_visible"]').click()
    assert table.locator('.screen-pick:checked').count() == 0
    table.locator('[data-screen-bulk="invert_visible"]').click()
    assert table.locator('.screen-pick:checked').count() == 10
    table.locator('.screen-pick[value="feature_59"]').uncheck()
    table.locator('[data-screen-page-prev]').click()
    assert table.locator('.screen-pick:checked').count() == 50
    table.locator('[data-screen-search]').fill('feature_59')
    assert rows.count() == 1
    assert table.locator('.screen-pick:checked').count() == 0
    table.locator('[data-screen-search]').fill('')
    table.locator('[data-screen-range="ks_min"]').press('End')
    assert table.locator('.screen-pick').count() == 0
    table.locator('[data-screen-range="ks_min"]').press('Home')
    assert table.locator('.screen-pick').count() == 50
    table.locator('[data-screen-sort="ks"]').click()
    assert rows.first.locator('.screen-pick').input_value() == 'feature_59'
    table.locator('[data-screen-chip="selected"]').click()
    assert table.locator('.screen-pick[value="feature_59"]').count() == 0
    table.locator('[data-screen-chip="all"]').click()
    table.locator('[data-screen-agent-recommend]').click()
    table.locator('[data-screen-search]').fill('feature_59')
    assert table.locator('.screen-pick:checked').count() == 1
    before = copy.deepcopy(state)
    table.locator('[data-screen-confirm]').click()
    page.locator('[data-screen-form="gate-message-2"] [data-screen-confirm]:enabled').wait_for()
    assert state['posts'][0]['selection'] == [f'feature_{i:02d}' for i in range(60)]
    assert state['posts'][0]['expected_plan_revision'] == 1
    assert state['message_reads'] > before['message_reads']
    assert state['plan_reads'] > before['plan_reads']
    assert errors == []


@pytest.mark.parametrize("kind", ["screen", "modeling", "driver"])
def test_app_gate_conflict_loads_new_message_and_plan_before_reenabling_actions(gate_page, kind):
    page, state, errors, open_gate = gate_page
    open_gate(kind)
    if kind == "screen":
        page.locator('[data-screen-threshold="leakage_ks"]').fill('0.33')
        button = page.locator('[data-screen-adjust]')
    elif kind == "modeling":
        page.locator('[data-modeling-step-jump="review"]').click()
        button = page.locator('[data-modeling-weight-adjust]')
    else:
        button = page.locator('[data-driver-confirm]').first
    button.wait_for()
    before = copy.deepcopy(state)
    button.click()
    page.get_by_text("待确认版本 2", exact=True).wait_for()
    assert state['posts'][0]['expected_step_id'] == 'gate-1'
    assert state['posts'][0]['expected_plan_revision'] == 1
    if kind == 'screen':
        assert state['posts'][0]['adjust_params'] == {'leakage_ks': 0.33, 'max_missing_rate': 0.95}
    assert state['message_reads'] > before['message_reads']
    page.wait_for_function("document.querySelector('[data-expected-plan-revision=\"2\"]') !== null")
    selector = {
        'screen': '[data-screen-form][data-expected-plan-revision="2"] [data-screen-adjust]:enabled',
        'modeling': '[data-modeling-weight-form][data-expected-plan-revision="2"] [data-modeling-step-jump="review"]:enabled',
        'driver': '[data-driver-confirm][data-expected-plan-revision="2"]:enabled',
    }[kind]
    page.locator(selector).first.wait_for()
    assert state['plan_reads'] > before['plan_reads']
    assert errors == []

def test_modeling_gate_posts_sampling_mode_with_its_weight_column(gate_page):
    page, state, errors, open_gate = gate_page
    open_gate("modeling")
    page.locator('[data-modeling-step-jump="tuning"]').click()
    mode = page.locator(".modeling-woe-weight-mode")
    assert mode.is_disabled() and mode.input_value() == "frequency"
    page.locator('.modeling-weight-pick[value="sample_w"]').check()
    mode.select_option("sampling")
    page.locator('[data-modeling-step-jump="review"]').click()
    page.locator("[data-modeling-weight-adjust]").click()
    page.get_by_text("待确认版本 2", exact=True).wait_for()
    assert state["posts"][0]["adjust_params"] == {"sample_weight_col": "sample_w", "woe_weight_mode": "sampling"}
    assert errors == []
