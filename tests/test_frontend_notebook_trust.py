"""Explicit click/checkbox wire; no automatic consent on render or AUTO mode."""
import subprocess

from test_frontend_governed_capabilities import HARNESS, ROOT


def test_notebook_trust_requires_check_and_click_binds_digest_and_ignores_stale_task():
    script = HARNESS.replace(
        "import {createGovernedCapabilitiesPanel} from './marvis/static/js/governed_capabilities_panel.js';",
        "import {createNotebookTrustController,refreshNotebookCapabilityNotice} from './marvis/static/js/notebook-trust.js';",
    ).replace("dataset.capabilityField", "dataset.notebookTrustField").replace("dataset.capabilityAction", "dataset.notebookTrustAction").replace("dataset.capabilityStatus", "dataset.notebookTrustStatus")
    script += r"""
const wire=[];let confirmed=false;let resumed=0;const visibility=[];
globalThis.fetch=async(url,options={})=>{
  wire.push({url,options});
  if(url.endsWith('/api/health'))return reply({notebook_execution:{warning:'当前平台不隔离 Notebook',limitations:'不隔离文件系统'}});
  if(options.method==='POST'){
    assert.deepEqual(JSON.parse(options.body),{confirmed:true,notebook_sha256:'a'.repeat(64)});
    confirmed=true;return reply({required:true,confirmed:true});
  }
  return reply({required:true,confirmed,notebook_sha256:'a'.repeat(64),message:'请人工确认；自动审查不能代为确认。'});
};
let selected='task-one';const starts=[],statuses=[];
const panel=createNotebookTrustController({
  container:root, onVisibilityChange:()=>visibility.push(root.hidden),isWorkbenchTaskId:id=>id===selected,
  runAction:async action=>{resumed++;await action();},
  startAgentValidation:async()=>starts.push('agent'),validateCurrentTask:async()=>starts.push('manual'),
  setActionStatus:(...args)=>statuses.push(args),
});
const task={id:'task-one',task_type:'validation',validation_workflow_version:1,status:'scanned'};
await panel.refresh(task);
assert.equal(wire.filter(call=>call.options.method==='POST').length,0);
assert.equal(action('confirm').disabled,true);
assert.equal(visibility.at(-1),false);
await action('confirm').emit('click');assert.equal(confirmed,false);
field('approved').checked=true;await field('approved').emit('change');assert.equal(action('confirm').disabled,false);
await action('confirm').emit('click');assert.equal(confirmed,true);assert.equal(resumed,1);
assert.equal(root.hidden,true);
assert.equal(visibility.at(-1),true);
assert.deepEqual(starts,['manual']);
async function trustAgain(overrides) {
  confirmed=false;await panel.refresh({...task,...overrides},{force:true});
  field('approved').checked=true;await field('approved').emit('change');await action('confirm').emit('click');
}
await trustAgain({run_mode:'agent'});assert.deepEqual(starts,['manual','agent']);
await trustAgain({status:'created'});assert.deepEqual(statuses,[['Notebook 信任已确认。','success']]);
selected='different-task';await trustAgain({run_mode:'agent'});
assert.deepEqual(starts,['manual','agent']);assert.equal(resumed,2);
await panel.refresh({...task,id:'static-task',validation_workflow_version:2});assert.equal(root.hidden,true);
await refreshNotebookCapabilityNotice(root,true);assert.match(root.textContent,/当前平台不隔离 Notebook/);
assert.match(root.textContent,/不隔离文件系统/);
await refreshNotebookCapabilityNotice(root,false);assert.equal(root.hidden,true);
"""
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
