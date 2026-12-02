"""Polling must not flash the page (2026-10-20 user feedback).

A batch task polls about once a second. Each poll rendered the field
confirmation panel twice: first from the scan result's copy of the contract
(still 待确认 · revision 1), then from the contract endpoint (已就绪 ·
revision 2), so the panel swapped form <-> text every second. Forced renders
also rebuilt identical step rails, task title glyphs and scan summaries.
"""

import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "marvis" / "static"


def test_scan_copy_of_the_contract_never_replaces_the_endpoint_record():
    script = """
import assert from 'node:assert/strict';
import {createTaskSession} from './marvis/static/js/task-session.js';
import {createValidationContractPanel} from './marvis/static/js/validation-contract-panel.js';
const taskSession = createTaskSession();
taskSession.selectTask({id:'a'});
let writes = 0, html = '', hidden = true;
const panel = {
  dataset:{}, classList:{contains:()=>hidden, add:()=>{hidden=true;}, remove:()=>{hidden=false;}},
  get innerHTML(){return html;}, set innerHTML(value){writes++;html=value;},
};
globalThis.document={querySelector:()=>null};
const {renderValidationInputContract:render}=createValidationContractPanel({
  $:()=>panel,taskSession,workbenchTaskId:()=>taskSession.taskId,
  isWorkbenchTaskId:id=>id===taskSession.taskId,usesPmmlScoringWorkflow:()=>true,
  renderWorkflowStepper(){},
});
const ready={status:'ready',revision:2}, pending={status:'pending_confirmation',revision:1};
render(ready);
assert.equal(writes,1);
assert.match(html,/验证字段已确认/);
render(pending,{source:'scan'});
assert.equal(writes,1);
assert.equal(taskSession.panels.contract.value,ready);
render(ready);
assert.equal(writes,1);
taskSession.selectTask({id:'b'});
render(pending,{source:'scan'});
assert.equal(writes,2);
assert.equal(taskSession.panels.contract.value,pending);
assert.match(html,/validationContractForm/);
"""
    subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True)


def test_unchanged_markup_is_not_written_again():
    module = (STATIC / "js" / "ui-utils.js").as_uri()
    script = "\n".join([
        f"const m = await import({json.dumps(module)});",
        "let writes = 0;",
        "const fakeDocument = { createElement: () => ({ innerHTML: '' }) };",
        "const el = { ownerDocument: fakeDocument, _html: '', textContent: 'a',",
        "  get innerHTML() { return this._html; }, set innerHTML(v) { writes += 1; this._html = v; } };",
        "const first = m.setHtmlIfChanged(el, '<b>x</b>');",
        "const same = m.setHtmlIfChanged(el, '<b>x</b>');",
        "const changed = m.setHtmlIfChanged(el, '<b>y</b>');",
        "const textSame = m.setTextIfChanged(el, 'a');",
        "const textChanged = m.setTextIfChanged(el, 'b');",
        "process.stdout.write(JSON.stringify({ first, same, changed, writes, textSame, textChanged, text: el.textContent }));",
    ])
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == {
        "first": True, "same": False, "changed": True, "writes": 2,
        "textSame": False, "textChanged": True, "text": "b",
    }


def test_forced_renders_keep_identical_task_titles_and_summaries():
    script = """
import assert from 'node:assert/strict';
import {createCurrentTaskRenderer} from './marvis/static/js/current-task-context.js';
const task={id:'a',name:'Task A',source_dir:'/tmp/a'};
const writes={title:0,glyph:0,snapshot:0};
function carrier(key) {
  let html='',text='';
  return {
    ownerDocument:{createElement:()=>({innerHTML:''})},
    get innerHTML(){return html;}, set innerHTML(value){html=value;writes[key]++;},
    get textContent(){return text;}, set textContent(value){text=value;writes[key]++;},
    setAttribute(){},
  };
}
const elements={currentTaskTitle:carrier('title'),currentTaskGlyph:carrier('glyph'),taskSnapshot:carrier('snapshot')};
const {renderCurrentTask}=createCurrentTaskRenderer({
  $:id=>elements[id],taskSession:{task,taskId:task.id},workbenchTask:()=>task,renderSignatures:{},
  taskStopped:()=>false,taskStatusLabel:()=>'',taskStatusTone:()=>'',
  refreshBlindOot(){},refreshNotebookTrust:async()=>{},getStatusOverride:()=>null,
  taskDisplayName:t=>t.name,taskKindIconHtml:t=>'<i>'+t.id+'</i>',
});
renderCurrentTask({force:true});
assert.deepEqual(writes,{title:1,glyph:1,snapshot:1});
renderCurrentTask({force:true});
assert.deepEqual(writes,{title:1,glyph:1,snapshot:1});
Object.assign(task,{id:'b',name:'Task B',source_dir:'/tmp/b'});
renderCurrentTask({force:true});
assert.deepEqual(writes,{title:2,glyph:2,snapshot:2});
assert.equal(elements.currentTaskTitle.textContent,'Task B');
assert.equal(elements.currentTaskGlyph.innerHTML,'<i>b</i>');
assert.ok(elements.taskSnapshot.innerHTML.includes('/tmp/b'));
"""
    subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True)


def test_identical_scan_preserves_the_material_rows_and_refreshes_field_status():
    script = """
import assert from 'node:assert/strict';
await import('./marvis/static/js/pet_catalog.js');
const {createValidationScanEvidence}=await import('./marvis/static/js/validation-scan-evidence.js');
const section={dataset:{}};
let writes=0,markup='',syncs=0;
const summary={className:'empty',get innerHTML(){return markup;},set innerHTML(value){writes++;markup=value;}};
globalThis.document={
  getElementById:id=>id==='scanSection'?section:summary,
  createElement:()=>({innerHTML:''}),
};
const {renderScanResult}=createValidationScanEvidence({
  taskSession:{panels:{notebook:{steps:[]}}},workbenchTaskId:()=>'t',renderValidationInputContract(){},
  scanCheckMessage:check=>check.message,syncScanContractCheck:()=>{syncs++;},
  updateAgentScanSectionVisibility(){},mergePendingSystemSteps:s=>s,
  renderReproducibilitySectionVisibility(){},renderMetricSectionVisibility(){},renderWorkflowStepper(){},
});
const payload={artifacts:[{role:'notebook'}],checks:[{id:'字段',status:'warning',message:'<待确认>'}]};
renderScanResult(payload);renderScanResult(payload);
assert.equal(writes,1);assert.equal(syncs,2);assert.equal(section.dataset.materialCount,'1');
assert.match(markup,/&lt;待确认&gt;/);
renderScanResult({...payload,artifacts:[...payload.artifacts,{role:'sample'}]});
assert.equal(writes,2);assert.equal(section.dataset.materialCount,'2');
"""
    subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True)


def test_batch_polls_slowly_while_every_model_waits_on_the_user():
    # Eval S5: ~49 requests per 10 s while the batch only waited on the user.
    from tests.test_frontend_validation_batch import _run_batch_module

    _run_batch_module(
        """
const panel = {
  innerHTML: "", classList: { toggle() {} }, setAttribute() {},
  addEventListener() {}, querySelectorAll() { return []; },
};
let itemStatus = "awaiting_confirmation";
let task = { id: "parent-1", task_type: "validation_batch", run_mode: "agent" };
const delays = [];
const controller = batch.createValidationBatchPanelController({
  api: async () => ({
    batch: { parent_task_id: "parent-1", status: "running", item_count: 1 },
    items: [{ child_task_id: "m1", status: itemStatus }],
  }),
  getElementById: () => panel,
  getSelectedTask: () => task,
  schedulePoll: (_callback, delay) => { delays.push(delay); return delays.length; },
  cancelPoll: () => {},
});
await controller.selectTask(task);
assert.equal(delays.at(-1), 5000, "every model waits on the user: slow poll");
itemStatus = "running";
await controller.selectTask(task, { force: true });
assert.equal(delays.at(-1), 1500, "a running model polls at the normal rate");
// The manual batch view keeps the normal rate even while models wait.
itemStatus = "awaiting_confirmation";
task = { ...task, run_mode: "manual" };
await controller.selectTask(task, { force: true });
assert.equal(delays.at(-1), 1500);
"""
    )
