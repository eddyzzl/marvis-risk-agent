"""U7 Chromium coverage on shipped result widgets and disclosure controller."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.static_stylesheets import browser_stylesheet_hrefs
from tests.test_frontend_playwright_smoke import ROOT, _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium conversation disclosure checks.",
)]


def _html(theme):
    styles = "\n".join(
        f'<link rel="stylesheet" href="/{urlparse(href).path}">'
        for href in browser_stylesheet_hrefs(ROOT / "marvis/static")
    )
    return """<!doctype html><html><head><meta charset="utf-8">
<title>MARVIS result disclosure acceptance</title>__STYLES__
<style>body{padding:24px}#results{height:800px;max-width:1080px;margin:auto;overflow:auto}
.agent-message{margin:20px 0}.agent-message-content{padding:10px 0}</style>
</head><body data-theme="__THEME__"><main id="results"></main><script type="module">
import {createConversationResultFolds} from '/marvis/static/js/conversation-result-folds.js';
import {renderWorkflowDataWidget} from '/marvis/static/js/v2/workflow_widgets.js';
import {renderReportDownloadCard} from '/marvis/static/js/report-download-card.js';
const root=document.querySelector('#results');
const make=(id,step,metadata={})=>({id,role:'assistant',stage:'workflow',content:'Agent 正文 '+id,
 metadata:{plan_id:'p1',step_id:step,tables:[{title:'切分样本 '+id,rows:Array.from({length:35},(_,i)=>[i,'数据']),
 presentation:{summary:[{label:'训练',value:288},{label:'测试',value:105},{label:'OOT',value:87}]}}],...metadata}});
const messages=[make('old','one'),make('plain','plain',{tables:[{title:'旧结果',rows:[[1,2],[3,4]]}]}),
 make('gate','gate',{kind:'gate'}),make('delivery','deliver',{report_download:{download_url:'/api/tasks/task-one/reports/report/download',label:'分析报告'}}),
 make('latest','latest')];
const statuses={old:'done',plain:'done',gate:'review',delivery:'done',latest:'done'};
const controller=createConversationResultFolds();
function mountMessage(m){
 const article=document.createElement('article');article.className='agent-message assistant';
 article.dataset.agentMessageId=m.id;
 const table=m.metadata.tables[0];
 const rows=table.rows.map(row=>'<tr>'+row.map(cell=>'<td>'+cell+'</td>').join('')+'</tr>').join('');
 article.innerHTML='<div class="agent-message-content">'+m.content+'</div>'
 +'<div class="agent-message-tables result-tables-card" data-result-message-id="'+m.id+'">'
 +renderWorkflowDataWidget({title:table.title,rowCount:table.rows.length,tableHtml:'<table><tbody>'+rows+'</tbody></table>'})
 +'<details class="result-table-more" data-fold-key="'+m.id+':nested"><summary>明细</summary>'
 +'<div class="nested-evidence">完整证据 '+m.id+'</div></details></div>'
 +renderReportDownloadCard(m);root.appendChild(article);
}
messages.forEach(mountMessage);
const originalHeight=root.scrollHeight;
function sync(){controller.sync({root,taskId:'task-one',messages,stepStatus:m=>statuses[m.id]||'',isGateActionable:m=>m.id==='gate'});}
sync();
window.__folds={controller,messages,originalHeight,sync,
 add(){const m=make('next','next');messages.push(m);statuses.next='running';mountMessage(m);sync();},
 switchTask(taskId){controller.sync({root,taskId,messages,stepStatus:m=>statuses[m.id]||''});},
 reveal(id){const target=root.querySelector('[data-agent-message-id="'+id+'"]');controller.revealTarget(target);target.scrollIntoView({block:'start'});}};
</script></body></html>""".replace("__STYLES__", styles).replace("__THEME__", theme)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_completed_cards_preserve_prose_and_user_choices_through_refresh(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_U7_FOLDS_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    errors = []
    with _serve_smoke_page(_html(theme)) as address, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            page.goto(address)
            page.wait_for_function('() => (Boolean(window.__folds))')
            expect(page).to_have_title("MARVIS result disclosure acceptance")
            old = page.locator('[data-result-fold-key="old"]')
            plain = page.locator('[data-result-fold-key="plain"]')
            latest = page.locator('[data-result-fold-key="latest"]')
            expect(old.locator(":scope > summary")).to_contain_text("训练 288")
            expect(plain.locator(":scope > summary")).to_contain_text("2 行")
            assert not old.evaluate("e=>e.open")
            assert latest.evaluate("e=>e.open")
            assert page.locator('[data-result-fold-key="gate"]').evaluate("e=>e.open")
            assert not page.locator('[data-result-fold-key="delivery"]').evaluate("e=>e.open")
            expect(page.locator(".report-result-download")).to_be_visible()
            expect(page.locator('[data-agent-message-id="old"] > .agent-message-content')).to_have_text("Agent 正文 old")
            assert page.evaluate("document.querySelector('#results').scrollHeight < window.__folds.originalHeight")
            assert old.bounding_box()["height"] < 65
            assert old.locator(":scope > summary").evaluate("e=>getComputedStyle(e,'::before').display") == "none"
            before = page.evaluate("window.__folds.originalHeight")
            after = page.locator("#results").evaluate("e=>e.scrollHeight")
            page.screenshot(path=str(artifacts / f"folds-{theme}.png"))

            old.locator(":scope > summary").focus()
            page.keyboard.press("Enter")
            assert old.evaluate("e=>e.open")
            page.reload()
            page.wait_for_function('() => (Boolean(window.__folds))')
            assert old.evaluate("e=>e.open")
            # A saved manual open survives the next step, while the former
            # latest card follows its new default and becomes one row.
            page.evaluate("window.__folds.add()")
            assert old.evaluate("e=>e.open")
            assert not latest.evaluate("e=>e.open")
            assert page.locator('[data-result-fold-key="next"]').evaluate("e=>e.open")
            old.locator(":scope > summary").click()
            page.reload()
            page.wait_for_function('() => (Boolean(window.__folds))')
            assert not old.evaluate("e=>e.open")
            page.evaluate("window.__folds.switchTask('task-two')")
            assert not old.evaluate("e=>e.open")
            page.evaluate("window.__folds.switchTask('task-one')")
            page.evaluate("window.__folds.reveal('old')")
            assert old.evaluate("e=>e.open")
            assert old.locator(".result-table-more").evaluate("e=>e.open")
            expect(old.locator(".nested-evidence")).to_be_visible()
            root_box = page.locator("#results").bounding_box()
            card_box = old.bounding_box()
            assert root_box["y"] <= card_box["y"] <= root_box["y"] + 100
            assert page.evaluate("window.__folds.controller.lastDeliveryTarget().classList.contains('report-result-download')")
            page.reload()
            page.wait_for_function('() => (Boolean(window.__folds))')
            assert old.evaluate("e=>e.open")
            assert old.locator(".result-table-more").evaluate("e=>e.open")
            assert not errors, errors
            (artifacts / f"folds-{theme}.json").write_text(json.dumps({
                "fixture_expanded_height": before, "fixture_folded_height": after,
                "prose_unchanged": True, "latest_step_transition": True,
                "refresh_open_and_closed": True, "gate_delivery_visible": True,
                "nested_rail_reveal": True, "console_errors": errors,
            }, indent=2) + "\n")
        finally:
            browser.close()


def test_live_card_moves_and_replacement_remove_empty_rows_without_losing_choices():
    from playwright.sync_api import expect, sync_playwright

    with _serve_smoke_page(_html("light")) as address, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.goto(address)
            page.wait_for_function('() => (Boolean(window.__folds))')
            page.evaluate("""() => {
              const root=document.createElement('main');root.id='cleanup-host';document.body.prepend(root);
              let live=document.createElement('section');live.id='live-validation-card';
              live.innerHTML='<button id="live-control">Confirm</button>';root.appendChild(live);
              window.__controlClicks=0;
              live.querySelector('button').addEventListener('click',()=>window.__controlClicks++);
              const controller=window.__folds.controller;
              window.__cleanup={root,controller,
                sync(taskId='validation-a', key='scan', include=true){controller.sync({root,taskId,
                  cards:include?[{element:live,key,title:'材料识别',completed:true}]:[]});},
                move(){root.appendChild(live);this.sync();},
                replace(){live.remove();live=document.createElement('section');live.id='live-validation-card';
                  live.textContent='Replaced evidence';root.appendChild(live);this.sync();},
              };
              window.__cleanup.sync();
            }""")
            host = page.locator("#cleanup-host")
            fold = host.locator(".conversation-result-fold")
            assert not fold.evaluate("e=>e.open")
            fold.locator(":scope > summary").click()
            assert fold.evaluate("e=>e.open")
            page.evaluate("window.__cleanup.sync('validation-a','scan',false)")
            expect(fold).to_have_count(0)
            expect(host.locator(":scope > #live-validation-card")).to_have_count(1)
            host.locator("#live-control").click()
            assert page.evaluate("window.__controlClicks") == 1
            page.evaluate("window.__cleanup.sync()")
            assert fold.evaluate("e=>e.open")
            page.evaluate("window.__cleanup.move()")
            expect(fold).to_have_count(1)
            assert fold.evaluate("e=>e.open")
            page.evaluate("window.__cleanup.replace()")
            expect(fold).to_have_count(1)
            assert fold.evaluate("e=>e.open")
            expect(fold).to_contain_text("Replaced evidence")
            page.evaluate("window.__cleanup.sync('validation-a','scan-new')")
            assert not fold.evaluate("e=>e.open")
            page.evaluate("window.__cleanup.sync('validation-b','scan')")
            assert not fold.evaluate("e=>e.open")
            page.evaluate("window.__cleanup.sync('validation-a','scan')")
            assert fold.evaluate("e=>e.open")
            page.evaluate("""() => window.__cleanup.controller.sync({root:window.__cleanup.root,
              taskId:'validation-a',cards:[{element:document.createElement('section'),key:'detached',completed:true}]})""")
            expect(fold).to_have_count(0)
            expect(host.locator(":scope > #live-validation-card")).to_have_count(1)
        finally:
            browser.close()
