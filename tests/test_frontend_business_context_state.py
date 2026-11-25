"""Scope resets and asynchronous responses cannot bind a different task."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = r'''
import assert from 'node:assert/strict';
import {createBusinessContextPanel} from './marvis/static/js/v2/business_context_panel.js';
function element(){const events={};return {value:'',checked:false,open:false,children:[],setAttribute(){},
 replaceChildren(...items){this.children=items;this.value=items[0]?.value||'';},reset(){},querySelectorAll(){return [];},addEventListener(k,v){events[k]=v;},events};}
globalThis.document={createElement:()=>element()};
const elements={};const get=id=>elements[id]||(elements[id]=element());const el=n=>get('businessContext'+n);
let task={id:'task-a',task_type:'strategy'},posted=false,latePlans=null,failPlans=false,lateData=null;
const hash='a'.repeat(64),posts=[],delivered=[];
const data=id=>({task_id:id,samples:[{bundle_artifact_id:'source-'+id,bundle_content_hash:hash,sample_design_id:'<img src=x>',partitions:{development:4,validation:0,oot:2}}],label_receipts:[{artifact_id:'receipt-'+id,content_hash:hash,created_at:'2026'}]});
const panel=createBusinessContextPanel({getElementById:get,getSelectedTask:()=>task,
 api:async(path,options)=>{
  if(options){posted=true;posts.push(JSON.parse(options.body));return {status:'needs_confirmation',messages:[]};}
  if(path.endsWith('/business-context-options'))return lateData?lateData():data(task.id);
  if(posted&&failPlans)throw Error('failed');if(posted&&latePlans&&path.includes('task-a'))return latePlans();return {plans:[]};
 },onMessages:(messages,view)=>delivered.push(view)});
async function ready(){
 panel.renderAvailability();await panel.reload();el('Sample').value='source-'+task.id;panel.sourceChanged();
 el('Partition').value='oot';el('BusinessLine').value='credit';el('DecisionNode').value='drawdown';
 el('Population').value='applicants';el('Responsibility').value='owner';el('Origin').value='observed';el('Use').checked=true;
}
'''


def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", BASE + script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_exact_sample_and_explicit_declaration_without_observed_receipt():
    run('''
await ready();assert.equal(await panel.submit(),true);const r=posts[0].strategy_request;
assert.equal(r.workflow,'bind_business_context');assert.equal(r.workflow_inputs.bundle_content_hash,hash);
assert.equal(r.workflow_inputs.bundle_artifact_id,'source-task-a');assert.equal(r.workflow_inputs.declaration.decision_node,'drawdown');
assert.equal('labeling_evidence_ref' in r.workflow_inputs,false);
assert.equal(el('Sample').children[1].textContent,'<img src=x> · '+hash.slice(0,12));
assert.equal(el('Sample').children[1].innerHTML,undefined);
''')


def test_required_fields_and_new_sample_clear_declarations():
    run('''
for(const name of ['Partition','BusinessLine','DecisionNode','Population','Responsibility','Origin']){
 await ready();el(name).value='';assert.equal(await panel.submit(),false,name);
}
await ready();el('Partition').value='validation';assert.equal(await panel.submit(),false);
await ready();el('Use').checked=false;assert.equal(await panel.submit(),false);
await ready();el('Receipt').value='receipt-task-a';el('Origin').value='assumed';assert.equal(await panel.submit(),false);
await ready();panel.sourceChanged();assert.equal(el('Population').value,'');assert.equal(el('Use').checked,false);
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
''')


def test_late_options_and_failed_plan_reads_block_duplicate_or_wrong_task():
    run('''
await ready();let finish,reached;let started=new Promise(resolve=>reached=resolve);
lateData=()=>new Promise(resolve=>{finish=resolve;reached();});const reading=panel.reload();await started;
task={id:'task-b',task_type:'strategy'};lateData=null;await ready();finish(data('task-a'));
assert.equal(await reading,false);assert.equal(el('Sample').value,'source-task-b');assert.equal(el('Submit').disabled,false);
let finishPlans;started=new Promise(resolve=>reached=resolve);task={id:'task-a',task_type:'strategy'};await ready();
latePlans=()=>new Promise(resolve=>{finishPlans=resolve;reached();});const submission=panel.submit();await started;
task={id:'task-b',task_type:'strategy'};await ready();finishPlans({plans:[{id:'old',task_id:'task-a',status:'running'}]});
assert.equal(await submission,false);assert.equal(el('Submit').disabled,false);assert.equal(el('Status').textContent,'');
latePlans=null;failPlans=true;assert.equal(await panel.submit(),true);assert.equal(el('Submit').disabled,true);
assert.equal(await panel.submit(),false);assert.equal(posts.length,2);
''')


def test_receipt_selection_is_explicit_and_origin_change_invalidates_it():
    run('''
await ready();el('Receipt').value='receipt-task-a';assert.equal(await panel.submit(),true);
assert.deepEqual(posts[0].strategy_request.workflow_inputs.labeling_evidence_ref,{artifact_id:'receipt-task-a',content_hash:hash});
el('Origin').value='unknown';el('Origin').events.change();assert.equal(el('Receipt').value,'');assert.equal(el('Use').checked,false);
panel.acceptPlan({id:'p',task_id:task.id,status:'running'});assert.equal(await panel.submit(),false);
''')


def test_correcting_fields_clears_the_old_validation_error():
    run('''
await ready();el('Partition').value='';assert.equal(await panel.submit(),false);assert.ok(el('Status').textContent.includes('请选择'));
el('Partition').value='oot';el('Form').events.change();assert.equal(el('Status').textContent,'');assert.equal(await panel.submit(),true);
''')
