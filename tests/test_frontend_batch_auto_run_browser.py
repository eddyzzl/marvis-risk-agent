"""Actual workbench, synthetic task responses and no external model."""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from tests.test_frontend_playwright_smoke import _serve_smoke_page, _smoke_html


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable desktop Chromium checks."
)]


@pytest.mark.parametrize("ambiguous", [False, True], ids=["complete", "input-confirmation"])
def test_open_batch_automatically_reviews_models_in_order(tmp_path, ambiguous):
    playwright = pytest.importorskip("playwright.sync_api")
    parent = {"id": "batch", "task_type": "validation_batch", "run_mode": "agent", "status": "created",
              "name": "合成验证批次", "model_name": "合成验证批次", "validation_batch_item_count": 3}
    children = {
        key: {**parent, "task_type": "validation", "id": key, "model_name": name}
        for key, name in [("first", "甲模型"), ("second", "乙模型"), ("third", "丙模型")]
    }
    starts, errors = [], []
    model = {"model_id": "local", "display_name": "合成模型", "enabled": True, "model_name": "local"}

    def route(request):
        url = urlparse(request.request.url)
        path = url.path
        if path.endswith("/agent/start") and request.request.method == "POST":
            child = path.split("/")[3]
            starts.append((child, request.request.post_data_json["acceptance_mode"]))
            pause = ambiguous and child == "second"
            children[child]["status"] = "scanned" if pause else "succeeded"
            if child == "third" and not pause:
                parent["status"] = "succeeded"
            request.fulfill(json={"status": "awaiting_confirmation" if pause else "accepted", "messages": []})
        elif request.request.method != "GET":
            errors.append(f"Unexpected {request.request.method} {path}")
            request.fulfill(status=405, json={})
        elif path == "/api/tasks":
            request.fulfill(json=[parent])
        elif path == "/api/settings/llm":
            request.fulfill(json={"default_model_id": "local", "models": [model], "enabled_models": [model]})
        elif path == "/api/validation-batches/batch":
            items = [{"id": child, "child_task_id": child, "model_name": record["model_name"],
                      "ordinal": index, "status": record["status"]} for index, (child, record) in enumerate(children.items(), 1)]
            status = "completed" if parent["status"] == "succeeded" else "created"
            request.fulfill(json={"batch": {"id": "batch", "parent_task_id": "batch",
                                           "status": status, "item_count": 3}, "items": items})
        elif path.endswith("/pulse"):
            child = parse_qs(url.query).get("child_task_id", ["batch"])[0]
            request.fulfill(json={"task_id": "batch", "resource_task_id": child,
                                  "versions": {"model_task": children.get(child, parent)["status"]}})
        elif path.startswith("/api/tasks/") and path.rsplit("/", 1)[-1] in children:
            request.fulfill(json=children[path.rsplit("/", 1)[-1]])
        elif path in {"/api/branding", "/api/tasks", "/api/settings/execution-environment/options",
                      "/api/settings/memory-policy"} or path.endswith(("/agent/messages", "/plans", "/evidence", "/report-fields")):
            request.continue_()
        else:
            request.fulfill(json={})

    artifacts = Path(os.environ.get("MARVIS_UI_ARTIFACT_DIR", tmp_path))
    artifacts.mkdir(parents=True, exist_ok=True)
    with _serve_smoke_page(_smoke_html(), tasks=[parent]) as url, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.route("**/api/**", route)
            page.add_init_script("localStorage.setItem('marvis_ui_locale', 'zh');")
            page.goto(url.rsplit("/", 1)[0] + "/")
            page.wait_for_selector("body:not(.app-booting)")
            assert "MARVIS" in page.title()
            page.evaluate("""() => {
                window.observedReviewDetails = [];
                const detail = document.querySelector('#actionErrorDetail');
                new MutationObserver(() => window.observedReviewDetails.push(detail.textContent)).observe(
                    detail, {childList: true, subtree: true, characterData: true});
            }""")
            page.locator('.task-row-shell[data-task-id="batch"] .task-row').click()
            expected = "乙模型字段有歧义，请确认后再继续自动审查。" if ambiguous else "自动审查已完成全部模型。"
            try:
                page.wait_for_function("text => window.observedReviewDetails.some(detail => detail.includes(text))",
                                       arg=expected, timeout=25000)
            except playwright.TimeoutError:
                pytest.fail(f"Expected {expected!r}, observed {page.evaluate('window.observedReviewDetails')!r}, "
                            f"starts={starts!r}, errors={errors!r}")
            selected = "second" if ambiguous else "third"
            chip = page.locator(f'#validationBatchSwitcher [data-batch-switch-child="{selected}"]')
            playwright.expect(chip).to_be_visible()
            playwright.expect(chip).to_have_attribute("aria-checked", "true")
            assert starts == [(key, "auto_accept") for key in (["first", "second"] if ambiguous else children)]
            assert errors == []
            page.screenshot(path=str(artifacts / ("input-confirmation.png" if ambiguous else "complete.png")))
        finally:
            browser.close()
