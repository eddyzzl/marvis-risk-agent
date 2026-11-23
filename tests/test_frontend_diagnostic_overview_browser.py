"""A reviewed plan's structured inputs stay visible in the manual conversation.

The HTTP records are synthetic. This exercises the shipped document, renderers
and folding controls without depending on the diagnostic backend implementation.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.frontend_visual_contracts import visual_page

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium diagnostic review rendering.",
)]


def test_manual_plan_review_displays_bound_inputs_before_start(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    snapshot = {"expected_plan_status": "validated", "expected_plan_revision": 0,
                "expected_plan_fingerprint": "a" * 64}
    plan = {
        "id": "diagnostic-review", "task_id": "visual-task", "source": "template",
        "template_id": "strategy_diagnose_time_leakage", "status": "validated",
        "goal": "特征观测时间诊断", "autonomy_level": 1, "confirmation_snapshot": snapshot,
        "steps": [{"id": "diagnostic-step", "plan_id": "diagnostic-review", "index": 0,
                   "title": "特征观测时间诊断", "status": "pending", "depends_on": [],
                   "tool_ref": {"plugin": "strategy", "tool": "diagnose_time_leakage"},
                   "inputs": {"dataset_id": "synthetic-dataset", "feature_cols": ["score"]}}],
    }
    plain = {"id": "plain-overview", "role": "assistant", "stage": "chat",
             "content": "普通计划摘要留在步骤栏", "created_at": "2026-01-01T00:00:00Z",
             "metadata": {"kind": "plan_overview"}}
    reviewed = {
        "id": "reviewed-overview", "task_id": "visual-task", "role": "assistant", "stage": "chat",
        "content": "请核对诊断输入与声明，确认后执行只读诊断。",
        "created_at": "2026-01-01T00:00:01Z",
        "metadata": {"kind": "plan_overview", "plan_id": plan["id"], "confirmation_snapshot": snapshot,
                     "tables": [
                         {"title": "诊断输入审阅", "columns": ["字段", "值"],
                          "rows": [["数据表", "risk.csv"], ["特征字段", "score"]]},
                         {"title": "诊断口径声明（未核实）", "columns": ["口径", "声明"],
                          "rows": [["窗口口径", "表现期起止日期"]]},
                         {"title": "数据版本绑定", "columns": ["数据表", "内容哈希"],
                          "rows": [["risk.csv", "b" * 64]]},
                     ]},
    }
    task = {"task_type": "strategy", "run_mode": "manual", "status": "created", "model_name": "诊断审阅"}
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        try:
            with visual_page(browser, task=task, task_plan=plan, task_messages=[plain, reviewed],
                             reduced_motion="reduce") as page:
                region = page.locator("#agentMessages")
                region.get_by_text("诊断输入审阅", exact=True).last.wait_for(state="visible")
                assert "risk.csv" in region.inner_text()
                assert "普通计划摘要留在步骤栏" not in region.inner_text()
                for _ in range(6):
                    closed = region.locator("details:not([open]) > summary")
                    visible = next((item for item in closed.all() if item.is_visible()), None)
                    if visible is None:
                        break
                    visible.click()
                page.wait_for_function("() => !document.getAnimations().some(a => a.playState === 'running' && a.effect.getTiming().iterations !== Infinity)")
                assert "表现期起止日期" in region.inner_text()
                full_hash = region.locator('[data-result-copy="' + "b" * 64 + '"]')
                assert full_hash.count() == 1 and full_hash.is_visible()
                assert "数据版本绑定" in region.inner_text() and "内容哈希" in region.inner_text()
                assert region.locator("table").count() >= 2
                start = page.get_by_role("button", name="开始执行", exact=True)
                assert start.count() == 1 and start.is_enabled()
                output = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path))
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / "diagnostic-overview-before-start.png"))
        finally:
            browser.close()
