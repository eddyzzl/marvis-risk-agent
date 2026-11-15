"""Batch link validation on the actual HTML parser and workbench CSP carrier."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.static_stylesheets import browser_stylesheet_hrefs
from tests.test_frontend_playwright_smoke import ROOT, _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium validation-batch link boundary checks.",
)]


def _html():
    styles = "\n".join(
        f'<link rel="stylesheet" href="/{urlparse(href).path}">'
        for href in browser_stylesheet_hrefs(ROOT / "marvis/static")
    )
    return r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<base href="/proxy/8877/"><title>MARVIS batch link boundary acceptance</title>
<link rel="icon" href="data:,">__STYLES__
<style>body{padding:24px;overflow:auto}main{max-width:1320px;margin:auto;display:grid;gap:20px}
h1{font-size:22px}section{padding:16px;border:1px solid var(--border);border-radius:12px}
.validation-batch-table-wrap{overflow:auto}.validation-batch-switcher{margin-top:20px}</style>
</head><body data-theme="light"><main id="root"><h1>批次链接边界</h1>
<details id="blocked"><summary>危险链接均无可点击入口</summary></details>
<div id="allowed"></div></main><script type="module">
import * as batch from '/marvis/static/js/validation-batch.js';
const model='用户模型 <原始名称> " & '+String.fromCharCode(39)
  +'<img data-f10-injected src=x onerror="window.__injected=1">';
const raw=url=>({batch:{status:'running',item_count:2,summary_download_url:url},items:[{
  id:'item',child_task_id:'child',status:'running',model_name:model,
  manual_review_url:url,word_report_download_url:url,analysis_download_url:url,
}]});
const forged=url=>{
  const value=batch.normalizeValidationBatchPayload(raw('/api/tasks/child/report/download'));
  value.summaryDownloadUrl=url;
  Object.assign(value.items[0],{manualReviewUrl:url,wordReportDownloadUrl:url,analysisDownloadUrl:url});
  return value;
};
const invalid=[
  'javascript:window.__injected=1','/javascript:window.__injected=1',
  '/JaVaScRiPt:window.__injected=1','/data:text/html,<script>window.__injected=1</'+'script>',
  '/https://evil.invalid/report','/http://evil.invalid/report','//evil.invalid/report',
  '///evil.invalid/report','/\\evil.invalid/report','api/\\evil.invalid/report',
  '/java\nscript:window.__injected=1','/\thttps://evil.invalid/report',
  'https://safe.invalid/\rreport','/api/tasks/child/\u0000report',
  '\t/api/tasks/child/report/download','/api/tasks/child/report/download\n',
  '/ https://evil.invalid/report','/ javascript:window.__injected=1','https://',
];
const renderers=[['overview',batch.renderValidationBatchOverview],['switcher',batch.renderValidationBatchSwitcher]];
const unchanged=[];
const mount=(host,payload,variant,kind)=>{
  const section=document.createElement('section');
  section.dataset.variant=variant;
  section.dataset.kind=kind;
  const before=JSON.stringify(payload);
  for(const [name,render] of renderers){
    const output=document.createElement('div');
    output.dataset.renderer=name;
    output.innerHTML=render(payload);
    section.append(output);
  }
  unchanged.push(JSON.stringify(payload)===before);
  host.append(section);
};
for(const url of invalid){
  mount(document.getElementById('blocked'),raw(url),'raw','rejected');
  mount(document.getElementById('blocked'),forged(url),'forged-normalized','rejected');
}
const allowed=[
  ['query','/?task=parent&item=child%26east'],
  ['api','/api/tasks/child/report/download?view=1&label=%E6%A8%A1%E5%9E%8B'],
];
for(const [kind,url] of allowed){
  mount(document.getElementById('allowed'),raw(url),'raw',kind);
  mount(document.getElementById('allowed'),batch.normalizeValidationBatchPayload(raw(url)),'canonical',kind);
  mount(document.getElementById('allowed'),forged(url),'forged-normalized',kind);
}
window.batchBoundary={ready:true,model,invalidCount:invalid.length,unchanged};
</script></body></html>'''.replace("__STYLES__", styles)


def test_batch_urls_revalidate_raw_and_forged_normalized_payloads_under_csp(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_F10_BATCH_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    errors, console_errors = [], []
    with _serve_smoke_page(_html()) as address, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
            page.add_init_script("""window.cspViolations=[];
              document.addEventListener('securitypolicyviolation', event=>window.cspViolations.push({
                directive:event.effectiveDirective,blocked:event.blockedURI,
              }));""")
            response = page.goto(address)
            assert response is not None
            assert "script-src 'self' 'nonce-" in response.headers["content-security-policy"]
            expect(page).to_have_title("MARVIS batch link boundary acceptance")
            page.wait_for_function("() => window.batchBoundary?.ready === true")
            expect(page.locator("h1")).to_have_text("批次链接边界")
            invalid_count = page.evaluate("window.batchBoundary.invalidCount")
            expect(page.locator("#blocked section")).to_have_count(invalid_count * 2)
            expect(page.locator("#blocked a")).to_have_count(0)
            expect(page.locator("#allowed section")).to_have_count(6)
            origin = address.rsplit("/", 1)[0]
            expected_hrefs = {
                "query": "?task=parent&item=child%26east",
                "api": "api/tasks/child/report/download?view=1&label=%E6%A8%A1%E5%9E%8B",
            }
            links = []
            model = page.evaluate("window.batchBoundary.model")
            for kind, expected in expected_hrefs.items():
                for variant in ("raw", "canonical", "forged-normalized"):
                    section = page.locator(f'#allowed section[data-kind="{kind}"][data-variant="{variant}"]')
                    expect(section.locator('[data-renderer="overview"] a')).to_have_count(4)
                    expect(section.locator('[data-renderer="switcher"] a')).to_have_count(1)
                    expect(section.locator(".validation-batch-table strong")).to_have_text(model)
                    actual = section.locator("a").evaluate_all(
                        "nodes=>nodes.map(node=>({raw:node.getAttribute('href'),resolved:node.href}))"
                    )
                    assert all(link == {"raw": expected, "resolved": origin + "/proxy/8877/" + expected}
                               for link in actual)
                    links.extend({"kind": kind, "variant": variant, **link} for link in actual)
            state = page.evaluate("""() => ({
              injectedElements:document.querySelectorAll('#root img,#root script,#root [data-f10-injected]').length,
              eventAttributes:[...document.querySelectorAll('#root *')].flatMap(node=>[...node.attributes]
                .filter(attr=>attr.name.startsWith('on')).map(attr=>attr.name)),
              untrustedScriptExecuted:window.__injected===1,
              cspViolations:window.cspViolations,
              payloadsUnchanged:window.batchBoundary.unchanged.every(Boolean),
            })""")
            assert state == {
                "injectedElements": 0, "eventAttributes": [], "untrustedScriptExecuted": False,
                "cspViolations": [], "payloadsUnchanged": True,
            }
            assert not errors and not console_errors, {"page": errors, "console": console_errors}
            assert page.url == address
            page.screenshot(path=str(artifacts / "batch-link-boundaries.png"), animations="disabled")
            (artifacts / "acceptance.json").write_text(json.dumps({
                "carrier": "Shipped batch renderers under workbench CSP; browser-parsed proxy-relative links",
                "url": address, "viewport": {"width": 1440, "height": 1000},
                "rejected_url_cases": invalid_count, "rejected_payloads": invalid_count * 2,
                "rejected_renderer_outputs": invalid_count * 4,
                "allowed_links": links, "dangerous_links_clicked": False,
                "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in [
                    "marvis/static/js/validation-batch.js", "marvis/static/js/task-status.js",
                ]},
                "page_errors": errors, "console_errors": console_errors, **state,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            browser.close()
