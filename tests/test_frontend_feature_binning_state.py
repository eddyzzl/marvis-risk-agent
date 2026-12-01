"""Strict binning form parameters and isolation of late task responses."""
from pathlib import Path
import subprocess
ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
import assert from 'node:assert/strict';
import {createFeatureDiagnosticPanel} from './marvis/static/js/v2/feature_diagnostic_panel.js';
function element(){const events={};return {children:[],replaceChildren(){this.children=[];this.value='';},append(v){this.children.push(v);},setAttribute(k,v){this[k]=v;},value:'',checked:false,open:false,selectedOptions:[],reset(){},querySelectorAll(){return [];},addEventListener(k,v){events[k]=v;},events};}
globalThis.document={createElement:()=>element()};
const elements={};const get=id=>elements[id]||(elements[id]=element());const el=n=>get('featureDiagnostic'+n);
let task={id:'task-a',task_type:'modeling'},posted=false,latePlans=null,failPlans=false,field='x',dirty=false,revision=2,hash='a'.repeat(64),lateData=null;
const posts=[],delivered=[],activated=[];
const panel=createFeatureDiagnosticPanel({getElementById:get,getSelectedTask:()=>task,
 getDataWorkspace:async id=>({task_id:id,revision:2}),
 listDatasets:async id=>lateData ? lateData(id) : ({datasets:[{id:'source-'+id,task_id:id,content_hash:hash,original_name:field,columns:[{name:field},{name:'split'},{name:'y'}]}]}),
 workspaceController:{getState:()=>({dirty,taskId:task.id,serverSnapshot:{revision}}),activateDataset:value=>{activated.push(value);dirty=true;}},
 api:async(path,options)=>{
  if(options){posted=true;posts.push(JSON.parse(options.body));return {status:'needs_confirmation',messages:[]};}
  if(posted&&failPlans)throw Error('failed');if(posted&&latePlans&&path.includes('task-a'))return latePlans();return {plans:[]};
 },onMessages:(messages,view)=>delivered.push(view)
});
async function ready(){
 panel.renderAvailability();await panel.reload();el('Dataset').value='source-'+task.id;el('Dataset').events.change();
 el('Feature').value=field;el('Scope').value='training';el('SplitCol').value='split';el('TrainValues').value='train';el('HoldoutValues').value='oot';
 el('Method').value='manual';el('Monotonic').value='none';el('Breakpoints').value='2.5';el('Method').events.change();
 el('Target').value='y';el('LabelObserved').checked=true;el('LabelSource').value='explicit observed source';el('MissingLabels').value='reject';
}
'''

def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", HARNESS + script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr



def test_late_plan_refresh_cannot_write_the_new_task():
    run('''
await ready();let resolvePlans,reached;const read=new Promise(resolve=>reached=resolve);
latePlans=()=>new Promise(resolve=>{resolvePlans=resolve;reached();});const submission=panel.submit();await read;
task={id:'task-b',task_type:'modeling'};await ready();resolvePlans({plans:[{id:'old',task_id:'task-a',status:'running'}]});
assert.equal(await submission,false);assert.equal(el('Submit').disabled,false);assert.equal(el('Status').textContent,'');assert.equal(posts.length,1);
''')


def test_lost_refresh_blocks_duplicate_request_and_dirty_workspace_blocks_submission():
    run('''
await ready();dirty=true;assert.equal(await panel.submit(),false);assert.equal(posts.length,0);dirty=false;
failPlans=true;assert.equal(await panel.submit(),true);assert.match(el('Status').textContent,/请求已处理/);
assert.equal(el('Submit').disabled,true);assert.equal(await panel.submit(),false);assert.equal(posts.length,1);
''')


def test_exploration_and_no_holdout_are_explicit_choices():
    run('''
await ready();el('Scope').value='exploratory_full';el('Scope').events.change();
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);el('ExplorationAck').checked=true;
assert.equal(await panel.submit(),true);assert.deepEqual(posts[0].feature_diagnostic_request.fit,{scope:'exploratory_full',full_fit_acknowledgement:'exploratory_only_not_independent_evaluation'});
await ready();el('HoldoutValues').value='无';assert.equal(await panel.submit(),true);assert.deepEqual(posts[1].feature_diagnostic_request.fit.holdout_values,['无']);
await ready();el('NoHoldout').checked=true;el('NoHoldout').events.change();assert.equal(await panel.submit(),true);
assert.deepEqual(posts[2].feature_diagnostic_request.fit.holdout_values,[]);
''')



def test_methods_never_inherit_inapplicable_parameters():
    run("""
for(const method of ['manual','equal_width','equal_frequency','chimerge','tree']){
 await ready();el('Method').value=method;el('MaxBins').value='4';el('MinBinPct').value='0.05';el('Seed').value='7';
 assert.equal(await panel.submit(),true);const definition=posts.at(-1).feature_diagnostic_request.binning;
 assert.equal('breakpoints' in definition,method==='manual');assert.equal('max_bins' in definition,method!=='manual');
 assert.equal('seed' in definition,method==='tree');assert.equal('min_bin_pct' in definition,['equal_frequency','chimerge'].includes(method));
}
""")

def test_user_fields_are_text_nodes_and_source_change_clears_declarations():
    run("""
field='<img src=x onerror=probe()>';await ready();
assert.equal(el('Feature').children[1].textContent,field);assert.equal(el('Feature').children[1].translate,'no');
el('Dataset').events.change();assert.equal(el('LabelSource').value,'');assert.equal(el('LabelObserved').checked,false);
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
""")
