"""Conversation renderer defaults on the actual browser/CSP carrier."""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.static_stylesheets import browser_stylesheet_hrefs
from tests.test_frontend_playwright_smoke import ROOT, _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium conversation HTML boundary checks.",
)]


def _html():
    styles = "\n".join(
        f'<link rel="stylesheet" href="/{urlparse(href).path}">'
        for href in browser_stylesheet_hrefs(ROOT / "marvis/static")
    )
    return r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>MARVIS conversation HTML boundary acceptance</title><link rel="icon" href="data:,">
__STYLES__<style>body{padding:24px;overflow:auto}main{max-width:1200px;margin:auto}
h1{font-size:22px}#manual{margin:24px 0}.report-card{max-height:none}</style>
</head><body data-theme="light"><main id="root"><h1>对话与报告文案</h1>
<div id="manual"></div><div id="draft"></div></main><script type="module">
import {reportDraftCardHtml} from '/marvis/static/js/report-draft-table.js';
import {driverManualAnalysisHtml} from '/marvis/static/js/v2/driver_manual_analysis.js';
const hostile='<img data-f10-injected src=x onerror="window.injected=true">';
const messages=[{id:'history',role:'assistant',content:'**已完成** 用户字段 <原始名称>\n'+hostile,
  metadata:{error:true,plan_id:'plan-user',step_id:'step-user'}}];
document.querySelector('#manual').innerHTML=driverManualAnalysisHtml(messages,{stepStatus:()=> 'historical'});
document.querySelector('#draft').innerHTML=reportDraftCardHtml(
  {'TEXT:final_validation_conclusion':'!!需要复核!! 用户字段 <原始名称>'},
  {title:'用户模型',expanded:'">'+hostile+'<button aria-expanded="'});
window.conversationBoundaryReady=true;
</script></body></html>'''.replace("__STYLES__", styles)


def test_conversation_defaults_keep_untrusted_text_under_workbench_csp(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_F10_CONVERSATION_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    errors, console_errors = [], []
    with _serve_smoke_page(_html()) as address, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
            page.add_init_script("""window.cspViolations=[];
              document.addEventListener('securitypolicyviolation', e=>window.cspViolations.push(e.effectiveDirective));""")
            response = page.goto(address)
            assert response is not None and "script-src 'self' 'nonce-" in response.headers["content-security-policy"]
            assert page.url == address
            expect(page).to_have_title("MARVIS conversation HTML boundary acceptance")
            page.wait_for_function("() => window.conversationBoundaryReady === true")
            expect(page.locator("h1")).to_have_text("对话与报告文案")
            assert page.locator("vite-error-overlay,nextjs-portal").count() == 0
            expect(page.locator("#draft [aria-expanded]")).to_have_count(2)
            assert page.locator("#draft [aria-expanded]").evaluate_all(
                "nodes=>nodes.every(n=>n.getAttribute('aria-expanded')==='true')"
            )
            expect(page.locator("#draft [data-report-card-more]")).to_be_visible()
            expect(page.locator("#draft")).to_contain_text("用户模型 的报告文案")
            detail = page.locator("#manual details")
            assert not detail.evaluate("node=>node.open")
            detail.locator("summary").click()
            assert detail.evaluate("node=>node.open")
            expect(detail.locator("strong")).to_have_text("已完成")
            expect(detail).to_contain_text("用户字段 <原始名称>")
            expect(detail).to_contain_text('<img data-f10-injected src=x onerror="window.injected=true">')
            state = page.evaluate("""() => ({
              injectedElements:document.querySelectorAll('#root img,#root script,#root [data-f10-injected]').length,
              handlers:[...document.querySelectorAll('#root *')].flatMap(n=>[...n.attributes]
                .filter(a=>a.name.startsWith('on')).map(a=>a.name)),
              executed:window.injected===true,cspViolations:window.cspViolations,
            })""")
            assert state == {"injectedElements": 0, "handlers": [], "executed": False, "cspViolations": []}
            assert not errors and not console_errors
            page.screenshot(path=str(artifacts / "conversation-boundaries.png"), animations="disabled")
            (artifacts / "acceptance.json").write_text(json.dumps({
                "url": address, "viewport": {"width": 1440, "height": 1000},
                "carrier": "Shipped renderers under workbench CSP; native historical details opened",
                "browser_path": "Playwright; Browser plugin not available (browser skill absent)",
                "page_errors": errors, "console_errors": console_errors, **state,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            browser.close()
