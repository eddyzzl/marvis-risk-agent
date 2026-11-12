"""Completed rail stages in the real app, using controlled service responses."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import (
    _real_modeling_task,
    _serve_smoke_page,
    _smoke_html,
)
from tests.test_frontend_ui_language_browser import _set_locale

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
        reason="Set MARVIS_RUN_PLAYWRIGHT_SMOKE=1 for rendered step rails.",
    ),
]


@pytest.mark.parametrize("task_type", ["validation", "modeling", "strategy"])
def test_completed_stages_fold_to_one_row_and_keep_manual_expansion(task_type):
    playwright = pytest.importorskip("playwright.sync_api")
    task = {
        **_real_modeling_task(), "id": f"rail-{task_type}", "task_type": task_type,
        "model_name": f"步骤栏检查 · {task_type}", "run_mode": "agent",
        "status": "succeeded", "validation_workflow_version": 1,
    }
    long_title = "划分 train、test、OOT 并核对所有样本范围与分组字段"
    notebook_steps = [
        {"id": "sample-split", "title": long_title, "status": "succeeded", "cell_count": 5,
         "started_at": "2026-11-12T00:00:00Z", "ended_at": "2026-11-12T00:00:04Z"},
        {"id": "system-metrics-score", "title": "RMC_SCORE_FN 全量打分", "status": "succeeded", "cell_count": 1,
         "started_at": "2026-11-12T00:00:04Z", "ended_at": "2026-11-12T00:01:27Z"},
    ]
    plan = {
        "id": f"plan-{task_type}", "task_id": task["id"], "status": "done",
        "steps": [
            {"id": "prepare", "index": 0, "phase": "样本准备", "title": long_title, "status": "done",
             "tool_ref": {"plugin": "data_ops", "tool": "prepare"}},
            {"id": "optional", "index": 1, "phase": "样本准备", "title": "可选样本检查", "status": "skipped",
             "tool_ref": {"plugin": "data_ops", "tool": "check"}},
            {"id": "finish", "index": 2, "phase": "建模" if task_type == "modeling" else "策略评估",
             "title": "完成候选结果比较与最终产物生成", "status": "done",
             "tool_ref": {"plugin": task_type, "tool": "finish"}},
        ],
    }
    with _serve_smoke_page(_smoke_html(), tasks=[task], plans_by_task={task["id"]: [plan]}) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
            def route_service(route):
                path = urlparse(route.request.url).path
                if path in {"/api/branding", "/api/tasks", "/api/settings/llm", "/api/settings/memory-policy",
                            "/api/settings/execution-environment/options", "/api/capability-tiers"} or path.endswith(("/plans", "/agent/messages", "/report-fields")):
                    route.continue_()
                elif path.endswith("/strategy/history-mapping"):
                    route.fulfill(json={"head": {"revision": 0}, "mapping": {"bindings": []}})
                elif path.endswith("/strategy/history-mapping/sources"):
                    route.fulfill(json={"sources": []})
                else:
                    route.fulfill(json={"task_id": task["id"], "items": []})
            page.route("**/api/**", route_service)
            page.route("**/evidence", lambda route: route.fulfill(json={"notebook_steps": notebook_steps}))
            page.route("**/artifacts**", lambda route: route.fulfill(json={"artifacts": []}))
            page.add_init_script("localStorage.clear();localStorage.setItem('marvis_ui_locale','zh');"
                                 f"localStorage.setItem('marvis_selected_task_id',{json.dumps(task['id'])});")
            page.goto(address.rsplit("/", 1)[0] + "/")
            page.wait_for_selector("body:not(.app-booting)")
            stages = page.locator("#workflowStepper > details.step")
            stages.first.wait_for()
            page.wait_for_function("() => [...document.querySelectorAll('#workflowStepper > details.step')].every(e => !e.open)")
            assert stages.count() == 2
            assert stages.evaluate_all("items => items.every(e => e.getBoundingClientRect().height < 58)")
            assert page.locator("#workflowStepper .step-hint, #workflowStepper h4").count() == 0
            assert "完成" not in " ".join(stages.locator("summary").all_text_contents())
            stages.first.locator("summary").click()
            assert stages.first.evaluate("e => e.open")
            child = stages.first.locator(".notebook-step").first
            child.wait_for(state="visible")
            assert child.locator("strong").get_attribute("title") == long_title
            child_style = child.locator("strong").evaluate("""e => {
              const s = getComputedStyle(e), r = e.getBoundingClientRect();
              return {decoration:s.textDecorationLine, weight:s.fontWeight,
                overflow:s.textOverflow, whiteSpace:s.whiteSpace,
                clipped:e.scrollWidth > e.clientWidth, height:r.height, lineHeight:parseFloat(s.lineHeight)};
            }""")
            assert child_style["decoration"] == "none"
            assert child_style["weight"] == "400"
            assert child_style["overflow"] == "ellipsis"
            assert child_style["whiteSpace"] == "nowrap"
            assert child_style["clipped"]
            assert child_style["height"] <= child_style["lineHeight"] + 1
            if task_type == "validation":
                assert child.locator(".step-cells").inner_text() == "5 格"
                elapsed = child.locator(".step-elapsed")
                assert elapsed.inner_text() == "4s"
                geometry = elapsed.evaluate("""e => ({align:getComputedStyle(e).textAlign,
                    right:e.getBoundingClientRect().right, parentRight:e.closest('.notebook-step').getBoundingClientRect().right})""")
                assert geometry["align"] == "right"
                assert abs(geometry["right"] - geometry["parentRight"]) < 1
            else:
                skipped = stages.first.locator(".notebook-step.skipped strong")
                assert skipped.evaluate("e => getComputedStyle(e).textDecorationLine") == "none"
                assert skipped.evaluate("e => getComputedStyle(e).fontWeight") == "400"
            # Locale changes force structural reconciliation; the explicit open
            # choice survives it, while the untouched finished phase stays shut.
            _set_locale(page, "en")
            assert stages.first.evaluate("e => e.open")
            assert not stages.nth(1).evaluate("e => e.open")
            if task_type == "validation":
                assert child.locator(".step-cells").inner_text() == "5 cells"
            _set_locale(page, "zh")
            assert stages.first.evaluate("e => e.open")
            screenshot_dir = os.environ.get("MARVIS_RAIL_SCREENSHOT_DIR")
            if screenshot_dir:
                destination = Path(screenshot_dir)
                destination.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(destination / f"u3-{task_type}.png"))
                page.locator("#progressRail").screenshot(path=str(destination / f"u3-{task_type}-rail.png"))
            assert errors == []
        finally:
            browser.close()
