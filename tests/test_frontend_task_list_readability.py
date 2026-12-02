"""U4: actual app DOM/CSS proves names, hover geometry and selected-row restoration."""
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page, _smoke_html

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable real Chromium UI checks.")]


def test_sidebar_middle_ellipsis_stable_hover_and_selected_row_after_reload():
    playwright = pytest.importorskip("playwright.sync_api")
    base = _real_modeling_task()
    tasks = [{**base, "id": f"task-{i}", "model_name": f"UIE2E-20261112-信用风险验证-{i}-METHODS-B",
              "model_version": "", "created_at": f"2026-06-{30-i//3:02d}T00:{i%60:02d}:00Z"} for i in range(60)]
    for i, count in enumerate((2, 1)):
        tasks[i].update(task_type="validation_batch", item_count=count,
                        model_name=f"2026-06-30 模型验证批次 ({count}个模型)")
    tasks[2].update(task_type="validation_batch", item_count=2,
                    model_name="2026-06-30 模型验证批次 (2个模型) · 2")
    errors = []
    with _serve_smoke_page(_smoke_html(), tasks=tasks) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            known = {"/api/branding", "/api/tasks", "/api/settings/execution-environment/options",
                     "/api/settings/llm", "/api/settings/memory-policy"}
            def route(request):
                path = urlparse(request.request.url).path
                if path in known or path.endswith(("/agent/messages", "/plans", "/evidence", "/report-fields")):
                    request.continue_()
                else:
                    request.fulfill(json={})
            page.route("**/api/**", route)
            page.add_init_script("localStorage.setItem('marvis_ui_locale','zh');")
            page.goto(address.rsplit("/", 1)[0] + "/?task=task-55")
            page.wait_for_selector("body:not(.app-booting)", timeout=25000)
            selected = page.locator('.task-row[aria-current="true"]')
            assert selected.count() == 1
            def visible_in_list():
                return selected.evaluate("e=>{const r=e.getBoundingClientRect(),l=document.getElementById('taskList').getBoundingClientRect();return r.top>=l.top-1&&r.bottom<=l.bottom+1}")
            assert visible_in_list()
            page.reload()
            page.wait_for_selector("body:not(.app-booting)", timeout=25000)
            assert visible_in_list()
            row = page.locator('[data-task-id="task-0"] .task-row')
            row.scroll_into_view_if_needed()
            name = row.locator('.task-row-name')
            assert name.text_content() == tasks[0]["model_name"]
            assert page.locator('[data-task-id="task-1"] .task-row-name-tail').text_content() == '(1个模型)'
            assert page.locator('[data-task-id="task-2"] .task-row-name').text_content() == tasks[2]["model_name"]
            before = name.bounding_box()
            row.hover()
            after = name.bounding_box()
            assert before == after
            assert row.locator('.task-row-status').evaluate("e=>getComputedStyle(e).visibility") == "hidden"
            delete = page.locator('[data-task-id="task-0"] .delete-task-button')
            assert delete.evaluate("e=>getComputedStyle(e).opacity") == '1'
            head = row.locator('.task-row-name-head')
            assert head.evaluate("e=>getComputedStyle(e).textOverflow") == 'ellipsis'
            assert name.evaluate("e=>getComputedStyle(e).whiteSpace") == 'nowrap'
            # Count characters that fit before the ellipsis, plus the preserved tail.
            visible_chars = head.evaluate("e=>{const c=document.createElement('canvas').getContext('2d');c.font=getComputedStyle(e).font;let n=0;for(let i=1;i<=e.textContent.length;i++){if(c.measureText(e.textContent.slice(0,i)+'…').width<=e.clientWidth)n=i;}return n}")
            assert visible_chars + 6 >= 14
            out = Path(os.environ.get('MARVIS_UI_ARTIFACT_DIR', '/tmp/marvis-u4-ui'))
            out.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(out / 'sidebar-default.png'))
            # Resize through the keyboard-accessible separator up to its desktop maximum.
            for _ in range(5):
                page.locator("#leftResizeHandle").press("Shift+ArrowRight")
            playwright.expect(page.locator(".app-shell")).to_have_css("grid-template-columns", re.compile(r"^380px "))
            assert head.evaluate("e=>e.scrollWidth<=e.clientWidth")
            page.screenshot(path=str(out / 'sidebar-wide.png'))
            assert errors == []
        finally:
            browser.close()
