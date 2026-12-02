"""Task navigation history preserves accepted views and unsaved-work guards."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def _history(script):
    harness = r'''
import assert from 'node:assert/strict';
import {createTaskHistoryController} from './marvis/static/js/task-history.js';
const entries=[{url:'/work?locale=zh#chat',state:{external:'retained'}}];
let position=0,listener,applied=[],allow=true;
const location={};
const update=()=>Object.assign(location,new URL(entries[position].url,'https://example.test'));
function updateLocation(){const url=new URL(entries[position].url,'https://example.test');
  Object.assign(location,{pathname:url.pathname,search:url.search,hash:url.hash});}
updateLocation();
const history={get state(){return entries[position].state;},
  replaceState(state,_,url){entries[position]={state,url};updateLocation();},
  pushState(state,_,url){entries.splice(position+1);entries.push({state,url});position++;updateLocation();},
  go(delta){position+=delta;updateLocation();return listener();}};
const windowLike={history,location,addEventListener:(kind,callback)=>{assert.equal(kind,'popstate');listener=callback;}};
const controller=createTaskHistoryController({windowLike,navigate:async selection=>{
  if(!allow)return false;applied.push(selection);return true;
}});
controller.start();
'''
    result = subprocess.run(["node", "--input-type=module"], input=harness + script,
                            cwd=ROOT, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr or result.stdout


def test_explicit_task_and_home_navigation_push_but_refresh_and_model_selection_replace():
    _history(r'''
controller.sync({taskId:'a'},{mode:'push'});
controller.sync({taskId:'a'},{mode:'push'});
assert.equal(entries.length,2);
controller.sync({taskId:'a',itemId:'model-2'});
assert.equal(entries.length,2);assert.match(location.search,/item=model-2/);
controller.sync({taskId:'b'},{mode:'push'});
assert.equal(entries.length,3);
await history.go(-1);
assert.deepEqual(applied.at(-1),{taskId:'a',itemId:'model-2'});
await history.go(-1);assert.deepEqual(applied.at(-1),{taskId:'',itemId:''});
await history.go(1);assert.deepEqual(applied.at(-1),{taskId:'a',itemId:'model-2'});
controller.sync({taskId:''},{mode:'push'});
assert.equal(entries.length,3);assert.equal(location.search,'?locale=zh');
assert.equal(location.hash,'#chat');assert.equal(history.state.external,'retained');
''')


def test_cancelled_back_preserves_current_url_and_prior_entry_for_retry():
    _history(r'''
controller.sync({taskId:'a'},{mode:'push'});
controller.sync({taskId:'b'},{mode:'push'});
allow=false;await history.go(-1);
assert.equal(position,2);assert.match(location.search,/task=b/);
assert.equal(entries.length,3);assert.match(entries[1].url,/task=a/);
allow=true;await history.go(-1);
assert.equal(position,1);assert.deepEqual(applied.at(-1),{taskId:'a',itemId:''});
await history.go(1);assert.deepEqual(applied.at(-1),{taskId:'b',itemId:''});
''')


def test_poll_during_popstate_guard_does_not_replace_destination_url():
    _history(r'''
controller.sync({taskId:'a'},{mode:'push'});
controller.sync({taskId:'b'},{mode:'push'});
let resolve;const delayed=createTaskHistoryController({windowLike,navigate:()=>new Promise(r=>{resolve=r;})});
delayed.start();
const moving=history.go(-1);
delayed.sync({taskId:'b'});
assert.match(location.search,/task=a/);
resolve(true);await moving;
assert.match(location.search,/task=a/);assert.equal(entries.length,3);
''')


def test_unavailable_task_restores_view_without_destroying_browser_history():
    _history(r'''
controller.sync({taskId:'removed'},{mode:'push'});
controller.sync({taskId:'b'},{mode:'push'});
allow=false;await history.go(-1);
assert.equal(position,2);assert.match(location.search,/task=b/);
assert.match(entries[1].url,/task=removed/);
''')


def test_superseded_history_selection_cannot_apply_after_workspace_navigation_resumes():
    _history(r"""
import {createTaskNavigation} from './marvis/static/js/task-navigation.js';
const settled=[];
let approve;
const nav=createTaskNavigation({
  $:()=>null, taskSession:{taskId:'active',task:{id:'active'}},
  dataWorkspacePanel:{requestNavigation:callback=>new Promise(resolve=>{
    approve=async()=>{await callback();resolve();};
  }),clear(){}}, blindCustodyOnlyTask:()=>false, findTaskInCache:id=>id==='a'?{id}:null,
  selectTask:(task,options)=>settled.push([task.id,options]),
  deselectCurrentTask:options=>settled.push(['home',options]), setActionStatus(){},
});
for(const taskId of ['a','']){
  let isCurrent=true;
  const moving=nav.navigateHistorySelection({taskId,itemId:'model-2'},{isCurrent:()=>isCurrent});
  isCurrent=false;await approve();assert.equal(await moving,false);
}
assert.deepEqual(settled,[]);
assert.equal(await nav.navigateHistorySelection({taskId:'removed',itemId:''},{isCurrent:()=>true}),false);
const moving=nav.navigateHistorySelection({taskId:'a',itemId:'model-2'},{isCurrent:()=>true});
await approve();assert.equal(await moving,true);
assert.deepEqual(settled,[['a',{historyMode:'replace',itemId:'model-2'}]]);
""")
