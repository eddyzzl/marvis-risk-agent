"""Metric renderer HTML boundaries on Chromium under the workbench CSP."""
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
    reason="Enable real Chromium metric HTML boundary checks.",
)]


def _html() -> str:
    styles = "\n".join(
        f'<link rel="stylesheet" href="/{urlparse(href).path}">'
        for href in browser_stylesheet_hrefs(ROOT / "marvis/static")
    )
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>MARVIS metric HTML boundary acceptance</title>
<link rel="icon" href="data:,">__STYLES__
<style>body{padding:24px;overflow:auto}main{max-width:1320px;margin:auto;display:grid;gap:20px}
h1{font-size:22px}.metric-table-wrap{margin:0}.metric-table td{max-width:560px;overflow-wrap:anywhere}
.metric-table th{min-width:100px}</style>
</head><body data-theme="light"><main id="root">
<h1>指标与趋势展示</h1><div id="palette"></div><div id="trend"></div><div id="typed"></div>
</main><script type="module">
import {renderEnhancedTable,renderMetricTableSection} from '/marvis/static/js/metric-tables.js';
const payload='<svg data-f10-injected onload="window.__injected=1"></svg>'
  +'<scr'+'ipt>window.__injected=1</scr'+'ipt>';
const colors=['primary','neutral','accent','accent" onpointerdown="window.__injected=1',
  'accent"><img data-f10-injected src=x onerror="window.__injected=1"><span data-color="accent'];
const palette={headers:['原始标签','主色','中性','强调','非法属性','非法标签'],
  rows:[['业务字段 <readable>',12.5,12.5,12.5,12.5,12.5],['保留第二行',4.25,4.25,4.25,4.25,4.25]],
  column_specs:[{kind:'text'},...colors.map(color=>({kind:'databar',color}))]};
const trend=JSON.parse(JSON.stringify({layout:'trend_table',headers:['月份','KS','外部内容'],
  rows:[['2026-01',0.1,payload],['2026-02',0.5,payload]],
  column_specs:[{kind:'text'},{kind:'number'},{kind:'trend-spark',__localHtml:true}]}));
const typed={headers:['状态','标识','完整明细'],rows:[['failed','a'.repeat(64),{label:'用户标签',comment:payload}]],
  column_specs:Array.from({length:3},()=>({kind:'trend-spark',__localHtml:true})),
  presentation:{version:1,cells:[[{type:'status',tone:'bad',label:'未通过'},{type:'identifier'},{type:'text',detail:true}]]}};
const before=JSON.stringify({palette,trend,typed});
document.querySelector('#palette').innerHTML=renderMetricTableSection({title:'数值与色板',tables:[palette]});
document.querySelector('#trend').innerHTML=renderMetricTableSection({title:'真实趋势与外部文本',tables:[trend]});
document.querySelector('#typed').innerHTML=renderEnhancedTable(typed);
window.metricBoundaryAcceptance={payload,inputsUnchanged:before===JSON.stringify({palette,trend,typed})};
</script></body></html>""".replace("__STYLES__", styles)


def test_metric_data_cannot_claim_html_provenance_under_workbench_csp(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_F10_DISPLAY_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    console_errors: list[str] = []
    with _serve_smoke_page(_html()) as address, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
            page.add_init_script("""window.cspViolations=[];
              document.addEventListener('securitypolicyviolation', event => {
                window.cspViolations.push({directive:event.effectiveDirective,blocked:event.blockedURI});
              });""")
            response = page.goto(address)
            assert response is not None
            assert "script-src 'self' 'nonce-" in response.headers["content-security-policy"]
            assert page.url == address
            expect(page).to_have_title("MARVIS metric HTML boundary acceptance")
            page.wait_for_function('() => (Boolean(window.metricBoundaryAcceptance))')
            expect(page.locator("h1")).to_have_text("指标与趋势展示")
            assert page.locator("vite-error-overlay,nextjs-portal").count() == 0
            expect(page.locator("#palette td").first).to_have_text("业务字段 <readable>")
            expect(page.locator("#palette .databar-label")).to_have_text(["12.5"] * 5 + ["4.25"] * 5)
            assert page.locator("#palette [data-color]").evaluate_all(
                "nodes=>nodes.map(node=>node.dataset.color)"
            ) == ["primary", "neutral", "accent", "primary", "primary"] * 2
            expect(page.locator("#trend svg.metric-sparkline")).to_have_count(2)
            expect(page.locator("#trend path.metric-sparkline-line")).to_have_count(2)
            expect(page.locator("#trend tbody tr").first.locator("td").first).to_have_text("2026-01")
            expect(page.locator('#typed [data-tone="bad"]')).to_have_text("未通过")
            assert page.locator("#typed [data-result-copy]").get_attribute("data-result-copy") == "a" * 64
            detail = page.locator("#typed details")
            assert not detail.evaluate("node=>node.open")
            page.screenshot(path=str(artifacts / "metric-boundaries.png"), animations="disabled")
            detail.locator("summary").click()
            assert detail.evaluate("node=>node.open")
            expect(detail.locator("pre")).to_be_visible()
            expect(detail.locator("pre")).to_contain_text("用户标签")
            state = page.evaluate("""() => {
              const root=document.querySelector('#root');
              return {
                inputsUnchanged:window.metricBoundaryAcceptance.inputsUnchanged,
                injectedElements:root.querySelectorAll('img,script,foreignObject,[data-f10-injected]').length,
                eventAttributes:[...root.querySelectorAll('*')].flatMap(node=>[...node.attributes]
                  .filter(attr=>attr.name.startsWith('on')).map(attr=>attr.name)),
                rawPayloadPreserved:[...document.querySelectorAll('#trend tbody tr')]
                  .every(row=>row.cells[2].textContent===window.metricBoundaryAcceptance.payload),
                localSvgCount:root.querySelectorAll('svg.metric-sparkline').length,
                untrustedScriptExecuted:window.__injected===1,
                cspViolations:window.cspViolations,
              };
            }""")
            assert state == {
                "inputsUnchanged": True, "injectedElements": 0, "eventAttributes": [],
                "rawPayloadPreserved": True, "localSvgCount": 2,
                "untrustedScriptExecuted": False, "cspViolations": [],
            }
            assert not errors and not console_errors, {"page": errors, "console": console_errors}
            page.screenshot(path=str(artifacts / "metric-boundaries-details.png"), animations="disabled")
            (artifacts / "acceptance.json").write_text(json.dumps({
                "url": address, "viewport": {"width": 1440, "height": 1000},
                "browser_path": "Playwright; Browser plugin not available (browser skill absent)",
                "carrier": "Actual metric renderers with workbench CSP on _serve_smoke_page",
                "interaction": "Typed result details opened; raw label and payload remain text",
                "page_errors": errors, "console_errors": console_errors, **state,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            browser.close()
