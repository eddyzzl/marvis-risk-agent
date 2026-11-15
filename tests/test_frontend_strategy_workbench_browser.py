"""Strategy workbench recovery and bounded plan loading on actual DOM/fetch."""

import json
import os
from pathlib import Path

import pytest

from tests.frontend_visual_contracts import visual_page
from tests.test_frontend_playwright_smoke import _serve_smoke_page

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium strategy workbench acceptance.",
)]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_strategy_read_error_is_single_coded_card_and_retry_recovers(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_U11_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, theme=theme, reduced_motion="reduce",
                             task={"task_type": "strategy", "run_mode": "manual"}) as page:
                requests = []
                failed = True
                payload = {"task_id": "visual-task", "can_start": True, "blocked_reason": None,
                           "candidates": {}, "pools": {}, "strategies": {}, "workflow": {"stages": []}}

                def candidate_lab(route):
                    requests.append(route.request.method)
                    if failed:
                        route.fulfill(status=409, json={"detail": {
                            "code": "strategy_candidate_evidence_invalid",
                            "message": "strategy candidate lab evidence verification failed /private/secret.json"}})
                    else:
                        route.fulfill(json=payload)

                page.route("**/api/tasks/visual-task/strategy-candidate-lab", candidate_lab)
                page.reload()
                card = page.locator("#strategyCandidateLabResults .workflow-error-card")
                expect(card).to_be_visible()
                expect(card).to_have_count(1)
                expect(card.locator(".workflow-error-card__summary")).to_have_text(
                    "策略候选证据校验未通过，请重新读取并核对来源。")
                expect(page.locator("#strategyCandidateLabStatus")).to_be_hidden()
                expect(page.locator("#strategyCandidateLabSummary")).to_have_text("")
                assert "secret.json" not in page.locator("#strategyCandidateLabPanel").text_content()
                assert card.evaluate("node => getComputedStyle(node).borderStyle") != "dashed"
                assert not card.locator("details").evaluate("node => node.open")
                card.locator("summary").click()
                expect(card).to_contain_text("strategy_candidate_evidence_invalid")
                page.screenshot(path=str(artifacts / f"strategy-error-{theme}.png"))
                failed = False
                page.locator("#strategyCandidateLabResults [data-candidate-lab-retry]").click()
                expect(card).to_have_count(0)
                page.locator("#strategyCandidateLabToggle").click()
                fields = ['[data-candidate-lab-field="field_display_mode"]', 'select[data-strategy-tool-stage]']
                for selector in fields:
                    control = page.locator(selector)
                    expect(control).to_be_visible()
                    style = control.evaluate("""node => ({appearance:getComputedStyle(node).appearance,
                      arrow:getComputedStyle(node).backgroundImage, gutter:parseFloat(getComputedStyle(node).paddingRight),
                      radius:parseFloat(getComputedStyle(node).borderRadius),width:node.getBoundingClientRect().width})""")
                    assert style["appearance"] == "none" and style["radius"] >= 15 and style["width"] < 300, style
                    assert style["arrow"] != "none" and style["gutter"] >= 30, style
                assert page.locator(".driver-analysis-section").first.evaluate(
                    "node => getComputedStyle(node).fontSize") == "14.5px"
                page.locator(fields[0]).select_option("business")
                page.locator(fields[1]).select_option("all")
                expect(page.locator(fields[0])).to_have_value("business")
                expect(page.locator(fields[1])).to_have_value("all")
                assert "策略候选分析：从项目背景开始" not in page.locator(".candidate-lab-head").inner_text()
                assert "Strategy Pool" not in page.locator("#strategyCandidateLabPanel").inner_text()
                page.evaluate("""async () => {
                  const {setUiLocale} = await import('/static/js/i18n.js'); await setUiLocale('en');
                }""")
                # Retry errors created in English must restore when returning to Chinese.
                failed = True
                page.locator(".candidate-lab-head [data-candidate-lab-retry]").click()
                expect(card).to_be_visible()
                expect(card.locator(".workflow-error-card__summary")).to_have_text(
                    "Strategy candidate evidence failed verification. Reload it and check its source.")
                page.evaluate("""async () => {
                  const {setUiLocale} = await import('/static/js/i18n.js'); await setUiLocale('zh');
                }""")
                expect(card.locator(".workflow-error-card__summary")).to_have_text(
                    "策略候选证据校验未通过，请重新读取并核对来源。")
                assert all(method == "GET" for method in requests)
        finally:
            browser.close()


def test_plan_first_read_times_out_at_ten_seconds_and_manual_retry_recovers(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    html = '<html><body><div id="progressRail"></div><div id="workflowStepper"></div></body></html>'
    with _serve_smoke_page(html) as url, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            pending = []
            page.route("**/api/tasks/*/plans", lambda route: pending.append(route))
            page.goto(url)
            page.evaluate("""async () => {
              const {createPlanRailController} = await import('./static/js/v2/plan_rail_controller.js');
              let controller;
              controller=createPlanRailController({$:id=>document.getElementById(id),
                getSelectedTask:()=>({id:'waiting',task_type:'strategy',run_mode:'manual'}),
                getSelectedTaskId:()=> 'waiting', getAgentMessages:()=>[],isAgentMode:()=>false,
                externallyRefreshed:true,
                renderAll:()=>controller.render({force:true,renderSignatures:{}}),
                renderWorkflowStepper:()=>controller.render({force:true,renderSignatures:{}})});
              window.startedAt=performance.now();window.rail=controller;
              document.addEventListener('click',event=>controller.handleClick(event));
              controller.render({force:true,renderSignatures:{}});
            }""")
            expect(page.locator("[data-skeleton=plan-rail]")).to_have_count(1)
            retry = page.locator("[data-plan-rail-retry]")
            expect(retry).to_be_visible(timeout=13000)
            elapsed = page.evaluate("performance.now()-window.startedAt")
            assert 9500 <= elapsed < 13000, elapsed
            assert len(pending) == 1
            expect(page.locator("[data-skeleton=plan-rail]")).to_have_count(0)
            retry.click()
            expect(page.locator("[data-skeleton=plan-rail]")).to_have_count(1)
            page.wait_for_function('() => (true)')
            # Waiting for the outgoing retry drains the browser event queue.
            with page.expect_response("**/api/tasks/waiting/plans"):
                assert len(pending) == 2
                pending[-1].fulfill(json={"plans": []})
            expect(retry).to_have_count(0)
            expect(page.locator("[data-skeleton=plan-rail]")).to_have_count(0)
            assert len(pending) == 2
            (tmp_path / "plan-timeout.json").write_text(json.dumps({"elapsed_ms": elapsed, "requests": len(pending)})+"\n")
        finally:
            browser.close()
