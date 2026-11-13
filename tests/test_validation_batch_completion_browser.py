"""U5: actual app renders read-only batch projections from synthetic HTTP APIs."""

import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from marvis.domain import TaskStatus
from tests.test_frontend_playwright_smoke import _serve_smoke_page, _smoke_html
from tests.test_validation_batch_completion import _delivered_batch


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable actual Chromium UI checks.")]

RISK_CONCLUSION = "合成模型风险结论：manual_review（需人工复核）；执行完成不代表模型获得业务通过。"


def _store_snapshot(tasks, batches, batch):
    items = batches.list_items(batch.parent_task_id)
    return (tasks.get_task(batch.parent_task_id), batches.get_batch(batch.parent_task_id), items,
            [tasks.get_task(item.child_task_id) for item in items],
            [tasks.list_agent_messages(item.child_task_id) for item in items])


def _api_fixtures(tmp_path):
    parents, details, children, messages, cases, stores = [], {}, {}, {}, {}, []
    for state in ("delivered", "pending_confirmation", "missing_report", "failed"):
        settings, tasks, batches, batch, client = _delivered_batch(
            tmp_path / state, legacy_generated=state != "missing_report",
        )
        first, second = batches.list_items(batch.parent_task_id)
        if state == "pending_confirmation":
            tasks.add_agent_message(first.child_task_id, role="assistant", stage="word_conclusion_draft",
                                    content="合成报告尚待确认", metadata={"awaiting_confirmation": True})
            batches.update_item(first.id, status="awaiting_confirmation", stage="report")
            batches.update_batch(batch.parent_task_id, status="awaiting_confirmation")
        elif state == "missing_report":
            # A historical succeeded flag must not override missing delivery
            # evidence. This specifically exercises delivery_complete=False.
            batches.update_item(first.id, status="succeeded", stage="completed")
            (settings.tasks_dir / first.child_task_id / "outputs/validation_report.docx").unlink()
        elif state == "failed":
            batches.update_item(first.id, status="failed", stage="report", outcome="failed")
            batches.update_batch(batch.parent_task_id, status="partial_failure")
        for item in (first, second):
            tasks.add_agent_message(item.child_task_id, role="assistant", stage="validation_findings",
                                    content=RISK_CONCLUSION, metadata={"kind": "result", "outcome": "manual_review"})
        before = _store_snapshot(tasks, batches, batch)
        detail_response = client.get(f"/api/validation-batches/{batch.parent_task_id}")
        detail_response.raise_for_status()
        detail = detail_response.json()
        listed = client.get("/api/tasks")
        listed.raise_for_status()
        parent = next(row for row in listed.json() if row["id"] == batch.parent_task_id)
        assert parent["delivery_complete"] is (state == "delivered")
        assert (parent["status"] == "succeeded") is (state == "delivered")
        if state == "delivered":
            assert all(item["outcome"] == "manual_review" for item in detail["items"])
            assert tasks.get_task(batch.parent_task_id).status is TaskStatus.REVIEW_REQUIRED
        assert before == _store_snapshot(tasks, batches, batch)
        parents.append(parent)
        details[batch.parent_task_id] = detail
        cases[state] = {"parent_id": batch.parent_task_id, "child_id": first.child_task_id}
        for item in (first, second):
            response = client.get(f"/api/tasks/{item.child_task_id}")
            response.raise_for_status()
            children[item.child_task_id] = response.json()
            messages[item.child_task_id] = tasks.list_agent_messages(item.child_task_id)
        stores.append((tasks, batches, batch, before))
        client.close()
    return parents, details, children, messages, cases, stores


def _group_for(page, task_id):
    return page.locator(f'.task-row-shell[data-task-id="{task_id}"]').evaluate("""element => {
        for (let node = element.previousElementSibling; node; node = node.previousElementSibling) {
            if (node.classList.contains('task-group-title')) return node.dataset.groupKey;
        }
        return null;
    }""")


def _select(page, task_id):
    page.locator(f'.task-row-shell[data-task-id="{task_id}"] .task-row').click()
    page.wait_for_function("id => new URL(location.href).searchParams.get('task') === id", arg=task_id)
    page.locator("#validationWorkspace:not(.is-task-content-loading):not(.is-task-content-settling)").wait_for()


def test_delivered_batch_leaves_todo_surfaces_but_keeps_risk_conclusion(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    parents, details, children, messages, cases, stores = _api_fixtures(tmp_path)
    errors, writes = [], []
    artifacts = Path(os.environ.get("MARVIS_UI_ARTIFACT_DIR", "/tmp/marvis-u5-ui"))
    artifacts.mkdir(parents=True, exist_ok=True)
    with _serve_smoke_page(_smoke_html(), tasks=parents, messages_by_task=messages) as address, playwright.sync_playwright() as pw:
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
                    request.fulfill(status=409, json={"detail": "Synthetic browser fixture is read-only"})
                elif path.startswith("/api/validation-batches/") and path.rsplit("/", 1)[-1] in details:
                    request.fulfill(json=details[path.rsplit("/", 1)[-1]])
                elif path.startswith("/api/tasks/") and path.rsplit("/", 1)[-1] in children:
                    request.fulfill(json=children[path.rsplit("/", 1)[-1]])
                elif path in known or path.endswith(("/agent/messages", "/plans", "/evidence", "/report-fields")):
                    request.continue_()
                else:
                    request.fulfill(json={})

            page.route("**/api/**", route)
            page.add_init_script("localStorage.setItem('marvis_ui_locale','zh');")
            page.goto(address.rsplit("/", 1)[0] + "/")
            page.wait_for_selector("body:not(.app-booting)", timeout=25000)
            assert "MARVIS" in page.title()
            assert page.locator("#homeContinue").is_visible()
            delivered = cases["delivered"]["parent_id"]
            assert _group_for(page, delivered) == "attention:recent"
            assert page.locator(f'[data-home-open-task="{delivered}"]').count() == 0
            for state in ("pending_confirmation", "missing_report", "failed"):
                task_id = cases[state]["parent_id"]
                assert _group_for(page, task_id) == "attention:needs_you"
                assert page.locator(f'[data-home-open-task="{task_id}"]').is_visible()
            page.screenshot(path=str(artifacts / "home-projection.png"))

            _select(page, delivered)
            assert page.locator("#actionStatus").text_content() == "已完成"
            assert page.locator('#validationBatchSwitcher [data-batch-switch-child][data-tone="ok"]').count() == 2
            page.get_by_text(RISK_CONCLUSION, exact=True).wait_for()
            page.mouse.move(1400, 950)
            page.screenshot(path=str(artifacts / "delivered-risk-retained.png"))

            expected = {"pending_confirmation": "待确认", "missing_report": "需复核", "failed": "部分失败"}
            for state, label in expected.items():
                _select(page, cases[state]["parent_id"])
                assert page.locator("#actionStatus").text_content() == label
                chip = page.locator(f'#validationBatchSwitcher [data-batch-switch-child="{cases[state]["child_id"]}"]')
                assert chip.get_attribute("data-tone") != "ok"
                assert "已完成" not in chip.text_content()
            _select(page, cases["missing_report"]["parent_id"])
            page.mouse.move(1400, 950)
            page.screenshot(path=str(artifacts / "missing-report-remains-incomplete.png"))
            assert errors == []
            assert writes == []
            for tasks, batches, batch, before in stores:
                assert before == _store_snapshot(tasks, batches, batch)
            (artifacts / "evidence.json").write_text(json.dumps({
                "source_kind": "synthetic", "viewport": {"width": 1440, "height": 1000},
                "api_payloads_from": "real FastAPI task and batch GET routes against temporary synthetic workspaces",
                "browser_carrier": "actual index.html, app.js and CSS; unrelated APIs stubbed",
                "cases": cases, "console_errors": errors, "write_requests": writes,
                "store_records_unchanged": True, "risk_outcome_retained": "manual_review",
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            browser.close()
