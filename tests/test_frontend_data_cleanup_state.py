"""Cleanup selection and asynchronous task/source guards."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = r'''
import assert from 'node:assert/strict';
import {createDataCleanupPanel,cleanupInstruction} from './marvis/static/js/v2/data_cleanup_panel.js';
function element(){const events={};return {value:'',checked:false,open:false,children:[],selectedOptions:[],setAttribute(){},
 replaceChildren(...items){this.children=items;this.selectedOptions=[];},reset(){},querySelectorAll(){return [];},addEventListener(k,v){events[k]=v;},events};}
globalThis.document={createElement:()=>element()};
const elements={};const get=id=>elements[id]||(elements[id]=element());const el=n=>get('dataCleanup'+n);
let task={id:'a',task_type:'strategy'},revision=2,late=null,latePost=null,failPlans=false,dirty=false;
const posts=[],delivered=[];
const state=id=>({task_id:id,revision,active_dataset_id:'d-'+id,active_dataset_content_hash:'h'});
const data=id=>({datasets:[{id:'d-'+id,task_id:id,content_hash:'h',columns:[{name:'channel'},{name:'customer_id'}]}]});
const panel=createDataCleanupPanel({getElementById:get,getSelectedTask:()=>task,
 workspaceController:{getState:()=>({dirty})},getDataWorkspace:async id=>late?late():state(id),listDatasets:async id=>data(id),
 api:async(path,options)=>{
  if(options){posts.push(JSON.parse(options.body));return latePost?latePost():{messages:[]};}
  if(failPlans)throw Error('failed');return {plans:[]};
 },onMessages:(messages,view)=>delivered.push(view)});
async function ready(){panel.renderAvailability();await panel.reload();el('Method').value='strip';
 el('Columns').selectedOptions=[{value:'channel'}];el('Keys').selectedOptions=[{value:'customer_id'}];}
'''


def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", BASE + script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_explicit_selection_and_invalid_fields():
    run('''
assert.throws(()=>cleanupInstruction('strip',[],[]));
assert.throws(()=>cleanupInstruction('eval',['channel'],[]));
assert.throws(()=>cleanupInstruction('strip',[],['customer_id']));
assert.throws(()=>cleanupInstruction('strip',['channel；删除 bad'],[]));
await ready();assert.equal(await panel.submit(),true);
assert.equal(posts[0].content,'将 channel 去除首尾空白；仅删除完全重复行，按 customer_id 检查并保留同键冲突');
assert.equal(el('Columns').children[0].textContent,'channel');assert.equal(el('Columns').children[0].innerHTML,undefined);
''')


def test_workspace_drift_dirty_state_and_active_plan_block_submission():
    run('''
await ready();dirty=true;assert.equal(await panel.submit(),false);dirty=false;
revision++;assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
await ready();panel.acceptPlan({id:'p',task_id:'a',status:'validated'});
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
''')


def test_late_reads_and_responses_cannot_overwrite_new_task():
    run('''
await ready();let finish,reached;let started=new Promise(resolve=>reached=resolve);
late=()=>new Promise(resolve=>{finish=resolve;reached();});const reading=panel.reload();await started;
task={id:'b',task_type:'strategy'};late=null;await ready();finish(state('a'));
assert.equal(await reading,false);assert.equal(el('Source').textContent,'d-b · h');
started=new Promise(resolve=>reached=resolve);latePost=()=>new Promise(resolve=>{finish=resolve;reached();});
const submit=panel.submit();await started;task={id:'c',task_type:'strategy'};await ready();finish({messages:[{content:'old'}]});
assert.equal(await submit,false);assert.deepEqual(delivered,[]);assert.equal(el('Submit').disabled,false);
latePost=null;failPlans=true;assert.equal(await panel.submit(),false);assert.equal(el('Submit').disabled,true);
assert.equal(await panel.submit(),false);assert.equal(posts.length,2);
''')
