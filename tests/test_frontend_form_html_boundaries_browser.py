"""Actual form modules preserve data and authored controls under workbench CSP."""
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
    reason="Enable Chromium form HTML boundary checks.",
)]


def _html():
    styles = "\n".join(
        f'<link rel="stylesheet" href="/{urlparse(href).path}">'
        for href in browser_stylesheet_hrefs(ROOT / "marvis/static")
    )
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>MARVIS form HTML boundary acceptance</title><link rel="icon" href="data:,">__STYLES__
<style>body{padding:24px;overflow:auto}main{max-width:1320px;margin:auto;display:grid;gap:20px}
h1{font-size:22px}.boundary-grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}
.boundary-card{background:var(--surface);border:1px solid var(--border);padding:16px;border-radius:12px;min-width:0}
.boundary-card h2{font-size:16px;margin:0 0 14px}.boundary-card label{display:grid;gap:6px;margin-bottom:12px}
.boundary-card input,.boundary-card select{min-width:0;max-width:100%;width:100%}
.boundary-card p,.boundary-card pre{overflow-wrap:anywhere;white-space:pre-wrap}
.boundary-card .production-grid,.boundary-card .history-grid,.boundary-card .ops-grid{grid-template-columns:1fr 1fr}
</style></head><body data-theme="light"><main id="root"><h1>表单数据与操作</h1>
<div class="boundary-grid"><section id="attributes" class="boundary-card"><h2>原样字段与属性</h2><div data-controls></div></section>
<section id="intake" class="boundary-card"><h2>已登记案件选择</h2><div data-controls></div></section>
<section id="versions" class="boundary-card"><h2>冻结方案与版本</h2><div data-controls></div></section>
<section id="operations" class="boundary-card"><h2>监控配置</h2><div data-controls></div></section></div>
<section id="history" class="boundary-card"><h2>历史回放可选表单</h2><div data-controller></div></section>
</main><script type="module">
import * as collection from '/marvis/static/js/collection-workspace-view.js';
import * as production from '/marvis/static/js/production-governance-view.js';
import * as history from '/marvis/static/js/historical-replay-form.js';
import {operationsFormHtml} from '/marvis/static/js/operations-form.js';
import {intakeHtml} from '/marvis/static/js/collection-intake-form.js';
import {createHistoricalReplayController} from '/marvis/static/js/historical-replay-controller.js';
const payload='name" data-f10-injected="yes" onfocus="window.__injected=1"><img src=x onerror="window.__injected=1"> &';
const version='<img data-f10-injected src=x onerror="window.__injected=1">';
const extra='required maxlength="4000" data-contract="preserved"';
const cases=[{case_id:payload,opening_balance_minor:123,unit:{currency:'CNY',minor_unit_exponent:2}}];
const request={id:'p',strategy_id:'s',strategy_version:version,deployment_slot:'shadow',
  status:'pending_checker',maker_principal_id:'maker',approvals:[],reason:'人工复核',expires_at:'待核对'};
const record={manifest:{configuration:{strategy_id:'s',strategy_version:version}}};
const initial=JSON.stringify({cases,request,record});
document.querySelector('#attributes [data-controls]').innerHTML=
  '<div data-field="collection">'+collection.field(payload,'业务字段 <原样>','text',extra,payload)+'</div>'
  +'<div data-field="history">'+history.field(payload,'历史字段类型',payload,extra,payload)+'</div>'
  +'<div data-field="disabled">'+production.input(payload,'冻结字段','text','disabled data-contract="preserved"',payload)+'</div>'
  +'<div data-action="collection">'+collection.button(payload,'查看动作参数',payload)+'</div>'
  +'<div data-action="production">'+production.button(payload,'冻结动作',payload,'disabled data-contract="preserved"')+'</div>';
document.querySelector('#intake [data-controls]').innerHTML=intakeHtml('schedule',cases);
document.querySelector('#versions [data-controls]').innerHTML='<div data-version="list">'+production.requestsHtml([request])
  +'</div><div data-version="package">'+production.packageHtml(record,'maker')
  +'</div><div data-version="request">'+production.requestHtml(request,{id:'checker',role:'checker'})+'</div>';
document.querySelector('#operations [data-controls]').innerHTML=operationsFormHtml({
  tasks:[{id:payload,name:'任务 <原样>'}],refs:['modeling.monitor_run'],record:{contract:{
    schedule_id:payload,revision:1,monitoring_ref:'modeling.monitor_run',
    monitoring_binding:{task_id:payload,timezone:payload},enabled:true}}});
const panel=document.querySelector('#history [data-controller]');
const controller=createHistoricalReplayController({getElement:()=>panel,
  getTask:()=>({id:'boundary',task_type:'modeling',run_mode:'manual'}),getPlan:()=>null,
  captureView:()=>1,isCurrentView:()=>true});
controller.render();
panel.querySelector('[data-history-panel]').open=true;
panel.querySelector('[data-history-editor]').innerHTML=history.replayFormHtml(
  [{id:payload,source_name:'数据 <原样>',row_count:2}],[]);
for(const event of ['input','change','click'])panel.addEventListener(event,e=>controller.handle(e));
window.formBoundaryAcceptance={payload,version,inputsUnchanged:initial===JSON.stringify({cases,request,record})};
</script></body></html>""".replace("__STYLES__", styles)


def test_form_values_and_options_remain_data_with_real_controller_and_csp(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_F10_FORM_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    errors, console_errors = [], []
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
            expect(page).to_have_title("MARVIS form HTML boundary acceptance")
            page.wait_for_function("() => Boolean(window.formBoundaryAcceptance)")
            expect(page.locator("h1")).to_have_text("表单数据与操作")
            assert page.locator("vite-error-overlay,nextjs-portal").count() == 0
            payload = page.evaluate("window.formBoundaryAcceptance.payload")
            version = page.evaluate("window.formBoundaryAcceptance.version")
            editable = page.locator('#attributes [data-field="collection"] input')
            expect(editable).to_have_attribute("name", payload)
            expect(editable).to_have_value(payload)
            expect(editable).to_have_attribute("data-contract", "preserved")
            expect(editable).to_have_attribute("required", "")
            editable.fill("已编辑 " + payload)
            expect(editable).to_have_value("已编辑 " + payload)
            historical = page.locator('#attributes [data-field="history"] input')
            expect(historical).to_have_attribute("name", payload)
            expect(historical).to_have_attribute("type", payload)
            expect(historical).to_have_value(payload)
            frozen = page.locator('#attributes [data-field="disabled"] input')
            expect(frozen).to_be_disabled()
            expect(frozen).to_have_value(payload)
            expect(frozen).to_have_attribute("data-contract", "preserved")
            for module in ["collection", "production"]:
                action = page.locator(f'#attributes [data-action="{module}"] button')
                expect(action).to_have_attribute(f"data-{module}-action", payload)
                expect(action).to_have_attribute(f"data-{module}-id", payload)
            expect(page.locator('#attributes [data-action="production"] button')).to_be_disabled()
            case = page.locator('#intake select[name="case_id"]')
            case.select_option(payload)
            expect(case).to_have_value(payload)
            assert case.locator("option").nth(1).get_attribute("value") == payload
            assert payload in case.locator("option").nth(1).text_content()
            expect(page.locator('#operations input[name="schedule_id"]')).to_have_value(payload)
            expect(page.locator('#operations input[name="timezone"]')).to_have_value(payload)
            expect(page.locator('#operations select[name="task_id"]')).to_have_value(payload)
            for section in ["list", "package", "request"]:
                expect(page.locator(f'#versions [data-version="{section}"]')).to_contain_text("v" + version)
            expect(page.locator('#versions [data-production-form="promotion"]')).to_have_count(1)
            expect(page.locator('#versions [data-production-form="approve"]')).to_have_count(1)
            page.screenshot(path=str(artifacts / "form-boundaries.png"), animations="disabled")

            # Use the actual replay controller to open and enable the authored
            # optional body. Encoding a surrounding ordinary value must not turn
            # the fieldset into text or erase required/disabled behavior.
            economics = page.locator('#history [data-history-enable="economics"]')
            fields = page.locator('#history [data-history-fields="economics"]')
            rate = fields.locator('input[name="annual_rate"]')
            expect(fields).to_have_attribute("disabled", "")
            expect(rate).to_be_disabled()
            economics.check()
            expect(fields).not_to_have_attribute("disabled", "")
            expect(rate).to_be_enabled()
            expect(fields).to_be_visible()
            expect(rate).to_have_attribute("required", "")
            rate.fill("0.03")
            expect(rate).to_have_value("0.03")
            page.screenshot(path=str(artifacts / "form-boundaries-optional.png"), animations="disabled")
            economics.uncheck()
            expect(fields).to_have_attribute("disabled", "")
            expect(rate).to_be_disabled()
            expect(rate).to_have_value("0.03")
            assert not economics.evaluate("node=>node.closest('details').open")
            state = page.evaluate("""() => {
              const root=document.querySelector('#root');
              return {
                inputsUnchanged:window.formBoundaryAcceptance.inputsUnchanged,
                injectedElements:root.querySelectorAll('img,svg,script,[data-f10-injected]').length,
                eventAttributes:[...root.querySelectorAll('*')].flatMap(node=>[...node.attributes]
                  .filter(attr=>attr.name.startsWith('on')).map(attr=>attr.name)),
                untrustedScriptExecuted:window.__injected===1,
                cspViolations:window.cspViolations,
                optionalFieldCount:root.querySelectorAll('[data-history-fields="economics"] input').length,
              };
            }""")
            assert state == {
                "inputsUnchanged": True, "injectedElements": 0, "eventAttributes": [],
                "untrustedScriptExecuted": False, "cspViolations": [], "optionalFieldCount": 13,
            }
            assert not errors and not console_errors, {"page": errors, "console": console_errors}
            source_hashes = {
                name: hashlib.sha256((ROOT / "marvis/static/js" / name).read_bytes()).hexdigest()
                for name in ["collection-workspace-view.js", "production-governance-view.js",
                             "historical-replay-form.js", "operations-form.js", "collection-intake-form.js",
                             "collection-rules-form.js", "historical-replay-controller.js"]
            }
            (artifacts / "acceptance.json").write_text(json.dumps({
                "url": address, "viewport": {"width": 1440, "height": 1000},
                "browser_path": "Playwright; Browser plugin not available (browser skill absent)",
                "carrier": "Actual form renderers and replay controller under the workbench CSP",
                "interaction": "Edit a field, choose a case, enable/edit/disable the replay economics body",
                "source_sha256": source_hashes, "page_errors": errors, "console_errors": console_errors, **state,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            browser.close()
