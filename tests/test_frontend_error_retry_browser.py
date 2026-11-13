"""A late schema failure updates its notice without replacing editable fields."""

import os

import pytest

from tests.test_frontend_playwright_smoke import _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium retry notice acceptance.",
)]


def test_schema_failure_keeps_focused_retry_input_and_discloses_fallback():
    from playwright.sync_api import expect, sync_playwright

    html = '<html><body><div id="progressRail"></div><div id="workflowStepper"></div><div id="planRetryPanel"></div></body></html>'
    with _serve_smoke_page(html) as url, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.goto(url)
            page.evaluate("""async () => {
              const {createPlanRailController} = await import('./static/js/v2/plan_rail_controller.js');
              const step={id:'s',index:0,title:'失败步骤',status:'failed',tool_ref:{plugin:'data_ops',tool:'propose_join'},depends_on:[],inputs:{dataset_id:'original'},
                failure_envelope:{editable_input_schema:{type:'object',properties:{dataset_id:{type:'string'}}},downstream_reset_steps:[]}};
              let controller;
              window.schemaCalls=0;
              controller=createPlanRailController({$:id=>document.getElementById(id),getSelectedTask:()=>({id:'t',task_type:'data_join'}),getSelectedTaskId:()=> 't',
                getAgentMessages:()=>[],isAgentMode:()=>false,setActionStatus:()=>{},
                apiClient:async()=>({plans:[{id:'p',task_id:'t',status:'failed',steps:[step]}]}),
                listPluginToolsClient:()=>{window.schemaCalls++;return new Promise((resolve,reject)=>{window.failSchema=reject;});},
                renderAll:()=>controller.render({force:true,renderSignatures:{}}),
                renderWorkflowStepper:()=>controller.render({force:true,renderSignatures:{}})});
              window.retryController=controller;
              controller.render({force:true,renderSignatures:{}});
            }""")
            field = page.locator('[data-plan-retry-input-key="dataset_id"]')
            field.fill("unsubmitted-user-value")
            field.focus()
            page.evaluate("window.keptRetryField=document.activeElement;window.failSchema(new Error('offline'))")
            expect(page.locator("[data-plan-retry-schema-notice]")).to_be_visible()
            expect(page.locator("[data-plan-retry-schema-notice]")).to_contain_text("当前按失败记录展示")
            expect(field).to_have_value("unsubmitted-user-value")
            assert page.evaluate("document.activeElement===window.keptRetryField")
            page.evaluate("window.retryController.render({force:true,renderSignatures:{}})")
            assert page.evaluate("window.schemaCalls") == 1
        finally:
            browser.close()
