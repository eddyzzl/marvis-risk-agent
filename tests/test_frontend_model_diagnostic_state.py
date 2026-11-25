"""Exercise the real diagnostic controller's async and HTML boundaries."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
import assert from 'node:assert/strict';
import {createModelDiagnosticPanel} from './marvis/static/js/v2/model_diagnostic_panel.js';
function element() {
  const events = {};
  return {value:'',hidden:false,disabled:false,open:false,checked:false,children:[],dataset:{},selectedOptions:[],
    set innerHTML(value){this.html=value;this.children=[];},get innerHTML(){return this.html||'';},
    append(row){this.children.push(row);},addEventListener(name,fn){events[name]=fn;},events,
    querySelectorAll(){return [];}};
}
globalThis.document={createElement:element};
const names=['Panel','Form','Operation','Model','CsiFields','SegmentFields','InputMode','Dataset','Single','Multiple','Months','AddMonth','MonthCol','Features','Source','Warn','Fail','Segment','Split','MinRows','MaxSegments','MissingSegment','LabelSource','LabelEncoding','Refresh','Submit','Status'];
const elements=Object.fromEntries(names.map(name=>['modelDiagnostic'+name,element()]));
const el=name=>elements['modelDiagnostic'+name];
let task={id:'task-a',task_type:'modeling'},posted=false,latePlans=null,failPlans=false;
const delivered=[],posts=[];
let field='名称',recipe='lr',dataName='用户的样本.csv';
const panel=createModelDiagnosticPanel({
 getElementById:id=>elements[id],getSelectedTask:()=>task,
 getDataWorkspace:async()=>({revision:2,analysis_generation:3}),
 listDatasets:async id=>({datasets:[{id:'data-'+id,task_id:id,content_hash:'a'.repeat(64),original_name:dataName,row_count:2,columns:[{name:field}]}]}),
 api:async(path,options)=>{
  if(options){posted=true;posts.push(JSON.parse(options.body));return {status:'needs_confirmation',messages:[]};}
  if(path.endsWith('/plans')){
   if(posted && failPlans)throw new Error('read failed');
   if(posted && latePlans && path.includes('task-a'))return latePlans();
   return {plans:[]};
  }
  const id=path.includes('task-a')?'task-a':'task-b';
  return {experiments:[{id:'exp-'+id,task_id:id,artifact_id:'model',recipe_id:recipe,config:{dataset_id:'data-'+id,features:[field],target_type:'binary'}}]};
 },onMessages:(messages,view)=>delivered.push({messages,view})
});
async function ready(){
 panel.renderAvailability();await panel.reload();
 el('Operation').value='segment_value_evaluation';el('Model').value='exp-'+task.id;
 el('Segment').value=field;el('Split').value='test';el('MinRows').value='2';el('MaxSegments').value='50';
 el('MissingSegment').value='separate';el('LabelSource').value='观察结果';el('LabelEncoding').checked=true;
}
'''


def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", HARNESS + script],
                            cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_late_post_submission_plan_read_cannot_replace_the_new_tasks_state():
    run('''
await ready();
let resolvePlans, reachedRead;
const reached=new Promise(resolve=>{reachedRead=resolve;});
latePlans=()=>new Promise(resolve=>{resolvePlans=resolve;reachedRead();});
const submission=panel.submit();await reached;
task={id:'task-b',task_type:'modeling'};await ready();
assert.equal(el('Submit').disabled,false);
resolvePlans({plans:[{id:'old',task_id:'task-a',status:'running'}]});
assert.equal(await submission,false);
assert.equal(el('Submit').disabled,false);
assert.equal(el('Status').textContent,'');
assert.equal(posts.length,1);
''')


def test_post_creation_read_failure_keeps_request_result_and_blocks_duplicate_submission():
    run('''
await ready();failPlans=true;
assert.equal(await panel.submit(),true);
assert.match(el('Status').textContent,/请求已处理/);
assert.equal(el('Submit').disabled,true);
assert.equal(await panel.submit(),false);
assert.equal(posts.length,1);
assert.equal(posts[0].model_diagnostic_request.experiment_id,'exp-task-a');
''')


def test_user_names_are_encoded_and_raw_column_labels_are_nontranslatable():
    run(r'''
field='名称"><img src=x onerror="probe()">';recipe=field;dataName=field;
await ready();el('Model').events.change();
for(const name of ['Model','Dataset','Segment','Features']){
 assert.ok(!el(name).innerHTML.includes('<img'),name);
 assert.ok(el(name).innerHTML.includes('&lt;img'),name);
}
assert.ok(el('Segment').innerHTML.includes('translate="no"'));
assert.ok(el('Features').innerHTML.includes('translate="no"'));
''')
