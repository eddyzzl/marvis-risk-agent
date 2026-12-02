"""Real app/browser journeys for task Back/Forward and draft protection."""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page, _smoke_html


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable real Chromium UI checks.")]


@pytest.fixture
def navigation_page(request):
    playwright = pytest.importorskip("playwright.sync_api")
    base = _real_modeling_task()
    tasks = [{**base, "id": key, "model_name": f"导航任务 {key}", "task_type": kind}
             for key, kind in [("a", "modeling"), ("b", "modeling"), ("v", "validation")]]
    tasks[1]["updated_at"] = "2026-07-02T00:00:00Z"
    tasks.append({**base, "id": "batch", "model_name": "模型验证批次 (2个模型)",
                  "task_type": "validation_batch", "run_mode": "agent", "item_count": 2})
    errors = []
    writes = []
    with _serve_smoke_page(_smoke_html(), tasks=tasks) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            known = {"/api/branding", "/api/tasks", "/api/settings/execution-environment/options",
                     "/api/settings/llm", "/api/settings/memory-policy"}

            def route(request):
                path = urlparse(request.request.url).path
                if request.request.method != "GET":
                    writes.append((path, request.request.method))
                if path.endswith("/data-workspace"):
                    request.fulfill(json={
                        "schema_version": "data-workspace.v1", "task_id": path.split("/")[3],
                        "revision": 1, "analysis_generation": 0, "active_dataset_id": "fixture-dataset",
                        "active_dataset_content_hash": "a" * 64, "page": "semantics",
                        "semantic_mapping": {"target_col": "bad_flag",
                                             "field_roles": {"bad_flag": "target", "loan_amount": "amount"},
                                             "business_names": {}},
                    })
                elif path.endswith("/preview"):
                    request.fulfill(json={"columns": ["bad_flag", "loan_amount"], "rows": []})
                elif path == "/api/validation-batches/batch":
                    request.fulfill(json={"batch": {"parent_task_id": "batch", "status": "completed", "item_count": 2},
                                          "items": [{"child_task_id": child, "model_name": child, "status": "succeeded"}
                                                    for child in ["model-1", "model-2"]]})
                elif path in {"/api/tasks/model-1", "/api/tasks/model-2"}:
                    request.fulfill(json={**base, "id": path.split("/")[-1], "task_type": "validation",
                                          "run_mode": "agent", "status": "succeeded", "report_available": True})
                elif path in known or path.endswith(("/agent/messages", "/plans", "/evidence", "/report-fields")):
                    request.continue_()
                else:
                    request.fulfill(json={})

            page.route("**/api/**", route)
            page.add_init_script("localStorage.setItem('marvis_ui_locale','zh');")
            page.goto(address.rsplit("/", 1)[0] + "/")
            page.wait_for_selector("body:not(.app-booting)", timeout=25000)
            assert "MARVIS" in page.title()
            assert page.locator("#createTaskOpenButton").is_visible()
            yield page, errors, writes
        finally:
            artifacts = Path(os.environ.get("MARVIS_UI_ARTIFACT_DIR", "/tmp/marvis-f5-ui"))
            artifacts.mkdir(parents=True, exist_ok=True)
            page.mouse.move(1400, 950)
            page.screenshot(path=str(artifacts / f"{request.node.name}.png"))
            browser.close()


def _select(page, task_id):
    page.locator(f'[data-task-id="{task_id}"] .task-row').click()
    _selected(page, task_id)


def _selected(page, task_id):
    page.wait_for_url(lambda url: parse_qs(urlparse(url).query).get("task") == [task_id])
    page.locator(f'[data-task-id="{task_id}"] .task-row[aria-current="true"]').wait_for()
    page.locator("#validationWorkspace:not(.is-task-content-loading):not(.is-task-content-settling)").wait_for()
    expected_title = "模型验证批次" if task_id == "batch" else f"导航任务 {task_id}"
    page.locator("#currentTaskTitle").filter(has_text=expected_title).wait_for()


def _cancel_draft_navigation(page):
    page.get_by_role("button", name="其他选项", exact=True).click()
    page.get_by_role("button", name="留在当前任务", exact=True).click()
    page.locator("#platformConfirmDialog").wait_for(state="hidden")


def test_real_app_home_tasks_back_forward_and_reload(navigation_page):
    page, errors, _ = navigation_page
    original_length = page.evaluate("history.length")
    recent = page.locator("#homeContinueList [data-home-open-task]")
    recent.first.wait_for()
    assert recent.first.get_attribute("data-home-open-task") == "b"
    page.locator('[data-home-open-task="a"]').click()
    _selected(page, "a")
    _select(page, "a")
    assert page.evaluate("history.length") == original_length + 1
    _select(page, "b")
    assert page.evaluate("history.length") == original_length + 2
    page.go_back()
    _selected(page, "a")
    page.go_back()
    page.wait_for_url(lambda url: "task" not in parse_qs(urlparse(url).query))
    assert page.locator("#validationWorkspace").evaluate("e=>e.classList.contains('is-empty')")
    page.go_forward()
    _selected(page, "a")
    page.reload()
    page.wait_for_selector("body:not(.app-booting)")
    _selected(page, "a")
    page.locator("#createTaskOpenButton").click()
    page.wait_for_url(lambda url: "task" not in parse_qs(urlparse(url).query))
    page.go_back()
    _selected(page, "a")
    assert errors == []


def test_real_app_dirty_cancel_preserves_url_draft_and_back_destination(navigation_page):
    page, errors, writes = navigation_page
    _select(page, "a")
    _select(page, "b")
    page.locator("#taskInspectorToggle").click()
    page.locator("#dataWorkspaceTarget").select_option("loan_amount")
    assert page.locator("#dataWorkspaceState").text_content() == "未保存"
    page.go_back()
    _cancel_draft_navigation(page)
    _selected(page, "b")
    assert page.locator("#dataWorkspaceTarget").input_value() == "loan_amount"
    # Home and non-data tasks must use the same unsaved-work guard.
    page.locator("#createTaskOpenButton").click()
    _cancel_draft_navigation(page)
    _selected(page, "b")
    page.locator('[data-task-id="v"] .task-row').click()
    _cancel_draft_navigation(page)
    _selected(page, "b")
    page.go_back()
    page.get_by_role("button", name="其他选项", exact=True).click()
    page.get_by_role("button", name="放弃并切换", exact=True).click()
    _selected(page, "a")
    page.go_forward()
    _selected(page, "b")
    assert page.locator("#dataWorkspaceTarget").input_value() == "bad_flag"
    assert writes == []
    assert errors == []


def test_real_app_batch_model_switch_replaces_entry_and_back_restores_item(navigation_page):
    page, errors, _ = navigation_page
    _select(page, "batch")
    page.wait_for_url(lambda url: parse_qs(urlparse(url).query).get("item") == ["model-1"])
    length = page.evaluate("history.length")
    page.locator('#validationBatchSwitcher [data-batch-switch-child="model-2"]').click()
    page.wait_for_url(lambda url: parse_qs(urlparse(url).query).get("item") == ["model-2"])
    assert page.evaluate("history.length") == length
    _select(page, "a")
    page.go_back()
    _selected(page, "batch")
    page.wait_for_url(lambda url: parse_qs(urlparse(url).query).get("item") == ["model-2"])
    page.locator('#validationBatchSwitcher [data-batch-switch-child="model-2"][aria-checked="true"]').wait_for()
    assert page.evaluate("history.length") == length + 1
    page.reload()
    page.wait_for_selector("body:not(.app-booting)")
    _selected(page, "batch")
    page.locator('#validationBatchSwitcher [data-batch-switch-child="model-2"][aria-checked="true"]').wait_for()
    assert errors == []


def test_sidebar_delete_previews_scope_and_drops_selected_task_after_confirmation(navigation_page):
    page, errors, _ = navigation_page
    _select(page, "a")
    _selected(page, "a")
    row = page.locator('.task-row-shell[data-task-id="a"]')
    remaining = [{**_real_modeling_task(), "id": "b"}]
    previews = []
    deleted = []

    def preview(route):
        previews.append(route.request.method)
        route.fulfill(json={"purge_summary": {"datasets": 1}, "purge_names": {"datasets": ["sample.csv"]}})

    def delete(route):
        if route.request.method != "DELETE":
            return route.fallback()
        deleted.append("a")
        route.fulfill(json={"deleted": True})

    page.route("**/api/tasks/a/purge-preview", preview)
    page.route("**/api/tasks/a", delete)
    row.hover()
    row.locator(".delete-task-button").click()
    dialog = page.locator("#platformConfirmDialog[open]")
    assert "导航任务 a" in dialog.inner_text()
    assert "sample.csv" in dialog.inner_text()
    dialog.locator("#platformConfirmCancelButton").click()
    assert deleted == []
    assert row.count() == 1

    row.hover()
    row.locator(".delete-task-button").click()
    page.route("**/api/tasks", lambda route: route.fulfill(json=remaining))
    dialog.locator("#platformConfirmConfirmButton").click()
    row.wait_for(state="detached")
    page.wait_for_url(lambda url: "task" not in parse_qs(urlparse(url).query))
    assert previews == ["GET", "GET"]
    assert deleted == ["a"]
    assert not errors
