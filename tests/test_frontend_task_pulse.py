"""Resource refresh, visibility and shared polling contracts (actual JS consumers)."""

import subprocess
from pathlib import Path

import pytest

from tests.javascript_source import slice_function

ROOT = Path(__file__).resolve().parents[1]


def _run(body, *functions):
    source = (ROOT / 'marvis/static/app.js').read_text()
    script = '\n'.join([
        "import assert from 'node:assert/strict';",
        "import {createVisiblePollScheduler,createTaskPulseController} from './marvis/static/js/polling.js';",
        "import {createWorkbenchTaskPulse} from './marvis/static/js/workbench-task-pulse.js';",
        "import {createTaskSession} from './marvis/static/js/task-session.js';",
        *(slice_function(source, name) for name in functions), body,
    ])
    result = subprocess.run(['node', '--input-type=module'], input=script, cwd=ROOT,
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr or result.stdout


def test_hidden_wait_cancels_timer_resumes_immediately_and_cleans_listeners():
    _run(r'''
const listeners=new Set(),timers=new Map();let next=0;
const documentObj={hidden:false,addEventListener:(_,fn)=>listeners.add(fn),removeEventListener:(_,fn)=>listeners.delete(fn)};
const scheduler=createVisiblePollScheduler({documentObj,
  schedule:(fn,delay)=>{timers.set(++next,{fn,delay});return next;},cancel:id=>timers.delete(id)});
const pending=scheduler.wait(1500);
assert.equal(timers.size,1);
documentObj.hidden=true;for(const fn of [...listeners])fn();
assert.equal(timers.size,0,'hidden pages have no polling timer');
let resolved=false;pending.then(()=>{resolved=true;});
await Promise.resolve();assert.equal(resolved,false);
const second=scheduler.wait(1500);assert.equal(timers.size,0);
documentObj.hidden=false;for(const fn of [...listeners])fn();
assert.deepEqual(await Promise.all([pending,second]),['visible','visible']);
assert.equal(timers.size,0);assert.equal(listeners.size,0);
''')


def test_concurrent_pollers_share_one_read_and_failed_consumers_retry_the_version():
    _run(r'''
let clock=0, reads=0,applies=0,fail=true,release;
const context={taskId:'parent',resourceId:'child'},versions={messages:'1',task:'1'};
const controller=createTaskPulseController({now:()=>clock,
 read:async()=>{reads++;await new Promise(resolve=>{release=resolve;});return {task_id:'parent',resource_task_id:'child',versions};},
 apply:async(_context,changed)=>{applies++;if(applies<=2)assert.ok(changed.has('messages'));else assert.equal(changed.size,0);if(fail)throw Error('temporary resource failure');}
});
const first=controller.refresh(context),second=controller.refresh(context);assert.equal(reads,1);
release();assert.equal((await Promise.allSettled([first,second])).filter(x=>x.status==='rejected').length,2);
fail=false;const retry=controller.refresh(context);release();await retry;
assert.equal(reads,2);assert.equal(applies,2);
await controller.refresh(context);assert.equal(reads,2,'one second read budget is shared');
clock=1001;const same=controller.refresh(context);release();
await same;assert.equal(reads,3);assert.equal(applies,3);
''')


def test_unchanged_pulses_do_not_reload_resources_and_resume_invalidates_cache():
    _run(r'''
let clock=0,reads=0,loads=0,revision=1;
const context={taskId:'a',resourceId:'a'};
const controller=createTaskPulseController({now:()=>clock,
 read:async()=>{reads++;return {task_id:'a',resource_task_id:'a',versions:{messages:String(revision)}};},
 apply:async(_context,changed)=>{loads+=changed.has('messages')?1:0;}});
for(let i=0;i<40;i++){await controller.refresh(context);clock+=controller.delay(context);}
assert.equal(reads,40);assert.equal(loads,1);assert.equal(controller.delay(context),1500);
revision=2;await controller.refresh(context);assert.equal(loads,2);assert.equal(controller.delay(context),1000);
controller.invalidate();await controller.refresh(context);assert.equal(loads,3,'visible resume reloads fresh versions immediately');
''')


@pytest.mark.parametrize('resource,expected', [
    ('task_list', ['tasks', 'render']), ('task', ['tasks', 'render']),
    ('model_task', ['child', 'render']), ('batch', ['batch', 'render']),
    ('messages', ['messages', 'render']), ('evidence', ['evidence', 'render']),
    ('report_fields', ['report', 'render']), ('contract', ['contract', 'render']),
    ('plans', ['plan-invalidate', 'plans', 'render']),
])
def test_each_version_refreshes_only_its_resource(resource, expected):
    import json
    _run(r'''
const taskSession=createTaskSession(),taskRequests=taskSession.requests,calls=[];
taskSession.selectTask({id:'parent',task_type:'validation_batch',run_mode:'agent'});
taskSession.selectModel('child');
const isWorkbenchTaskId=id=>id==='parent'||id==='child';
const workbenchTaskId=()=>taskSession.modelId,workbenchTask=()=>taskSession.model;
const pollScheduler={hidden:()=>false};
const refreshTasks=async()=>calls.push('tasks'),renderTaskList=()=>calls.push('list');
const resource=RESOURCE;
const api=async url=>{
 if(url==='/api/tasks/parent/pulse?child_task_id=child')return {task_id:'parent',resource_task_id:'child',versions:{[resource]:'1'}};
 assert.equal(url,'/api/tasks/child');calls.push('child');return {id:'child'};
};
const isValidationBatchTask=()=>true;
const validationBatchPanelController={selectTask:async(task,options)=>{
 assert.equal(task.id,'parent');assert.equal(options.refreshProjectedChild,false);calls.push('batch');return {};}};
const loadTaskEvidence=async(id,options)=>{assert.equal(id,'child');assert.equal(options.loadContract,false);assert.equal(options.throwOnError,true);calls.push('evidence');};
const loadValidationInputContract=async(id,options)=>{assert.equal(id,'child');assert.equal(options.throwOnError,true);calls.push('contract');};
const loadReportFields=async id=>{assert.equal(id,'child');calls.push('report');};
const loadAgentMessages=async(id,options)=>{assert.equal(id,'child');assert.equal(options.preserveOptimistic,true);calls.push('messages');};
const selectedTaskIsAgentMode=()=>true,usesAgentValidationWorkbench=()=>true,taskUsesPlanRail=()=>true;
const planRailController={resetFetchThrottle:(id)=>{assert.equal(id,'parent');calls.push('plan-invalidate');},
 maybeFetchPlan:async(id,options)=>{assert.equal(id,'parent');assert.equal(options.throwOnError,true);calls.push('plans');}};
const renderChangedValidationViews=()=>calls.push('render');
const pulse=createWorkbenchTaskPulse({
  api,taskSession,pollScheduler,isWorkbenchTaskId,workbenchTaskId,workbenchTask,refreshTasks,renderTaskList,
  validationBatchPanelController,loadTaskEvidence,loadValidationInputContract,loadReportFields,loadAgentMessages,
  selectedTaskIsAgentMode,taskUsesPlanRail,planRailController,renderChangedValidationViews
});
await pulse.refreshTaskPulse('child');const first=[...calls];
await pulse.refreshTaskPulse('child');assert.deepEqual(calls,first);
'''.replace("RESOURCE", json.dumps(resource)) + f"assert.deepEqual(calls,{json.dumps(expected)});")


def test_navigation_during_resource_fetch_cannot_project_or_fetch_next_resource():
    _run(r'''
const taskSession=createTaskSession(),taskRequests=taskSession.requests,calls=[];
taskSession.selectTask({id:'parent'});taskSession.selectModel('child');
const pulse=createWorkbenchTaskPulse({taskSession,workbenchTaskId:()=>taskSession.modelId,
 isWorkbenchTaskId:id=>id===taskSession.modelId,pollScheduler:{hidden:()=>false},
 api:async url=>{
   if(url.includes('/pulse'))return {task_id:'parent',resource_task_id:'child',versions:{model_task:'v',messages:'v',report_fields:'v'}};
   taskSession.selectTask({id:'other'});return {id:'child'};
 }});
assert.equal(await pulse.refreshTaskPulse('child'),null);
assert.equal(taskSession.taskId,'other');assert.equal(taskSession.modelId,'');
''')


def test_registered_operations_inbox_pauses_and_resumes_with_page_visibility():
    _run(r'''
const {createOperationsController}=await import('./marvis/static/js/operations-controller.js');
const listeners=new Set(),intervals=new Map(),requests=[];let next=0;
const documentObj={hidden:false,addEventListener:(_,fn)=>listeners.add(fn),removeEventListener:(_,fn)=>listeners.delete(fn)};
const root={open:false,addEventListener(){}},openButton={addEventListener(){},querySelector:()=>({})};
const controller=createOperationsController({root,openButton,documentObj,
 setIntervalFn:fn=>{intervals.set(++next,fn);return next;},clearIntervalFn:id=>intervals.delete(id),
 apiClient:async url=>{requests.push(url);return url.endsWith('/session')?{principal:{id:'maker',role:'maker'},can_auto_bind:false}:{notifications:[]};}});
controller.bind();await new Promise(setImmediate);
assert.equal(intervals.size,1);assert.equal(requests.length,2);
const oldPoll=[...intervals.values()][0];
documentObj.hidden=true;for(const listener of listeners)listener();
assert.equal(intervals.size,0);await oldPoll();assert.equal(requests.length,2);
documentObj.hidden=false;for(const listener of listeners)listener();await new Promise(setImmediate);
assert.equal(requests.length,3);assert.equal(requests.at(-1),'/api/operations/inbox?limit=100');
assert.equal(intervals.size,1);controller.destroy();assert.equal(intervals.size,0);assert.equal(listeners.size,0);
''')


def test_batch_retries_terminal_pulse_until_last_messages_and_report_refresh_succeed():
    _run(r'''
const {createValidationBatchPanelController}=await import('./marvis/static/js/validation-batch.js');
let task={id:'p',task_type:'validation_batch',run_mode:'manual',active_job_kind:'validation_batch'};
const panel={classList:{toggle(){}},setAttribute(){},addEventListener(){},querySelectorAll:()=>[],innerHTML:''};
const timers=new Map();let next=0,reads=0,final=false;
let controller;
controller=createValidationBatchPanelController({
 getElementById:()=>panel,getSelectedTask:()=>task,
 api:async()=>({batch:{parent_task_id:'p',status:final?'completed':'running',item_count:1},
 items:[{child_task_id:'c',status:final?'succeeded':'running'}]}),
 schedulePoll:fn=>{timers.set(++next,fn);return next;},cancelPoll:id=>timers.delete(id),
 pollRefresh:async()=>{
   reads++;task={...task,active_job_kind:null};final=true;
   await controller.selectTask(task,{force:true,refreshProjectedChild:false});
   if(reads===1)throw Error('final report temporarily unavailable');
   return task;
 }});
await controller.selectTask(task);
let [id,run]=timers.entries().next().value;timers.delete(id);await run();
assert.equal(timers.size,1,'a terminal task still retries an unacknowledged resource');
[id,run]=timers.entries().next().value;timers.delete(id);await run();
assert.equal(reads,2);assert.equal(timers.size,0,'stop only after final resources succeed');
''')


@pytest.mark.parametrize('status', [403, 404, 503])
def test_revoked_or_removed_task_refreshes_the_authorized_list(status):
    _run(r'''
let refreshed=0;
const taskSession=createTaskSession();taskSession.selectTask({id:'a'});
const {refreshTaskPulse}=createWorkbenchTaskPulse({taskSession,workbenchTaskId:()=>'a',isWorkbenchTaskId:()=>true,
 pollScheduler:{hidden:()=>false},refreshTasks:async()=>{refreshed++;},
 api:async()=>{throw Object.assign(Error('unavailable'),{status:STATUS});}});
''' .replace('STATUS', str(status)) + (
        "assert.equal(await refreshTaskPulse('a'),null);assert.equal(refreshed,1);"
        if status in (403, 404) else
        "await assert.rejects(refreshTaskPulse('a'),{status:503});assert.equal(refreshed,0);"
    ))
