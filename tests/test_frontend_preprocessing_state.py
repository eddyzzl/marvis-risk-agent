"""Preprocessing controls preserve definitions and isolate stale task responses."""

from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
import assert from 'node:assert/strict';
import {createFeaturePreprocessingPanel} from './marvis/static/js/v2/feature_preprocessing_panel.js';
function element(){const events={};return {value:'',checked:false,open:false,selectedOptions:[],reset(){},querySelectorAll(){return [];},addEventListener(k,v){events[k]=v;},events};}
const elements={};const get=id=>elements[id]||(elements[id]=element());const el=n=>get('preprocessing'+n);
let task={id:'task-a',task_type:'modeling'},posted=false,latePlans=null,failPlans=false,field='x',dirty=false,revision=2,hash='a'.repeat(64),lateData=null;
const posts=[],delivered=[],activated=[];
const panel=createFeaturePreprocessingPanel({getElementById:get,getSelectedTask:()=>task,
 getDataWorkspace:async id=>({task_id:id,revision:2}),
 listDatasets:async id=>lateData ? lateData(id) : ({datasets:[{id:'source-'+id,task_id:id,content_hash:hash,original_name:field,columns:[{name:field},{name:'split'},{name:'y'}]}]}),
 workspaceController:{getState:()=>({dirty,taskId:task.id,serverSnapshot:{revision}}),activateDataset:value=>{activated.push(value);dirty=true;}},
 api:async(path,options)=>{
  if(options){posted=true;posts.push(JSON.parse(options.body));return {status:'needs_confirmation',messages:[]};}
  if(posted&&failPlans)throw Error('failed');if(posted&&latePlans&&path.includes('task-a'))return latePlans();return {plans:[]};
 },onMessages:(messages,view)=>delivered.push(view)
});
async function ready(operation='normalize'){
 panel.renderAvailability();await panel.reload();el('Dataset').value='source-'+task.id;el('Dataset').events.change();
 el('Columns').selectedOptions=[{value:field}];el('Scope').value='training';el('SplitCol').value='split';el('TrainValues').value='train';el('HoldoutValues').value='oot';
 el('Operation').value=operation;el('Operation').events.change();el('Method').value='minmax';el('Method').events.change();
 el('RangeLow').value='0';el('RangeHigh').value='1';el('MaxBins').value='3';el('MinBinPct').value='0.05';
 el('MinCount').value='1';el('Smoothing').value='0.5';el('MaxCategories').value='5';el('Strategy').value='median';
 el('LowerQ').value='0.1';el('UpperQ').value='0.9';el('Target').value='y';el('LabelObserved').checked=true;el('LabelSource').value='explicit observed source';el('MissingLabels').value='reject';
}
'''


def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", HARNESS + script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_six_operations_emit_only_their_own_explicit_definitions():
    run('''
for(const operation of ['woe_encode','woe_encode_categorical','onehot_encode','normalize','impute_missing','cap_outliers']){
 await ready(operation);
 if(operation==='woe_encode')el('Method').value='equal_frequency';
 if(operation==='cap_outliers')el('Method').value='quantile';el('Method').events.change();
 assert.equal(await panel.submit(),true);const body=posts.at(-1).feature_preprocessing_request;
 assert.equal(body.transform.operation,operation);assert.equal(body.workspace_revision,2);assert.deepEqual(body.fit.train_values,['train']);
 assert.deepEqual(body.fit.holdout_values,['oot']);assert.equal(Boolean(body.labels),operation.startsWith('woe_'));
 if(operation==='normalize')assert.deepEqual(body.transform.feature_range,[0,1]);
 if(operation==='impute_missing')assert.equal(body.transform.add_indicators,false);
 if(operation==='cap_outliers')assert.equal(body.transform.upper_q,0.9);
 if(!['woe_encode','normalize','cap_outliers'].includes(operation))assert.equal('method' in body.transform,false);
}
assert.equal(posts.length,6);
''')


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
assert.equal(await panel.submit(),true);assert.deepEqual(posts[0].feature_preprocessing_request.fit,{scope:'exploratory_full',full_fit_acknowledgement:'exploratory_only_not_independent_evaluation'});
await ready();el('HoldoutValues').value='无';assert.equal(await panel.submit(),true);assert.deepEqual(posts[1].feature_preprocessing_request.fit.holdout_values,['无']);
await ready();el('NoHoldout').checked=true;el('NoHoldout').events.change();assert.equal(await panel.submit(),true);
assert.deepEqual(posts[2].feature_preprocessing_request.fit.holdout_values,[]);
''')


def test_labels_sentinels_and_parameter_precision_never_silently_coerce():
    run('''
await ready('woe_encode');el('Method').value='equal_frequency';el('LabelObserved').checked=false;
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
await ready();el('Sentinels').value='9223372036854775807';assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
el('Sentinels').value='-999,-888';assert.equal(await panel.submit(),true);
assert.deepEqual(posts[0].feature_preprocessing_request.sentinel_values,{x:[-999,-888]});
''')


def test_user_names_and_columns_are_escaped_and_not_translated():
    run(r'''
field='名称"><img src=x onerror="probe()">';await ready();
for(const name of ['Dataset','Columns','SplitCol','Target']){
 assert.ok(!el(name).innerHTML.includes('<img'));assert.ok(el(name).innerHTML.includes('&lt;img'));assert.ok(el(name).innerHTML.includes('translate="no"'));
}
assert.equal(await panel.submit(),true);assert.deepEqual(posts[0].feature_preprocessing_request.columns,[field]);
''')


def test_dataset_selection_requires_fresh_source_and_workspace_then_only_stages_draft():
    run("""
await ready();hash='b'.repeat(64);assert.equal(await panel.selectDataset(),false);assert.equal(activated.length,0);
hash='a'.repeat(64);revision=3;assert.equal(await panel.selectDataset(),false);revision=2;
assert.equal(await panel.selectDataset(),true);assert.equal(activated.length,1);assert.equal(posts.length,0);
assert.equal(await panel.selectDataset(),false);assert.equal(activated.length,1);
""")


def test_late_dataset_selection_does_not_change_new_task():
    run("""
await ready();let resolveData;lateData=()=>new Promise(resolve=>resolveData=resolve);
const selecting=panel.selectDataset();task={id:'task-b',task_type:'modeling'};panel.renderAvailability();
resolveData({datasets:[{id:'source-task-a',task_id:'task-a',content_hash:hash}]});
assert.equal(await selecting,false);assert.equal(activated.length,0);
""")


def test_date_recipe_never_inherits_fit_scope_or_reference_defaults():
    run("""
await ready('derive_date_features');
assert.equal(el('Training').hidden,true);assert.equal(el('ColumnsGroup').hidden,true);
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
for(const [name,value] of Object.entries({Kind:'datediff',Column:'x',Output:'elapsed',Format:'%Y-%m-%d',Invalid:'reject',Use:'explicit time use'}))el('Date'+name).value=value;
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
el('DateAnchorKind').value='literal';el('DateLiteral').value='2024-01-31';el('DateUnit').value='days';
assert.equal(await panel.submit(),true);const body=posts[0].feature_preprocessing_request;
assert.equal('fit' in body,false);assert.equal('columns' in body,false);
assert.deepEqual(body.transform,{operation:'derive_date_features',recipe:[{kind:'datediff',col:'x',output_col:'elapsed',date_format:'%Y-%m-%d',invalid_dates:'reject',anchor_kind:'literal',anchor:'2024-01-31',unit:'days'}]});
assert.equal(body.time_use_declaration,'explicit time use');
""")


def test_date_source_change_clears_every_recipe_and_time_declaration():
    run("""
await ready('derive_date_features');el('DateKind').value='month';el('DateColumn').value='x';el('DateOutput').value='new_month';el('DateUse').value='old meaning';
el('Dataset').events.change();
for(const name of ['Kind','Column','Output','Use'])assert.equal(el('Date'+name).value,'');
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
""")
