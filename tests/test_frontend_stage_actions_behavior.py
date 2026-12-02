"""Execute actual validation actions and polling; recorded doubles are effects."""

import json

import pytest

from tests.test_frontend_scroll_signature_behaviour import run_node


@pytest.mark.parametrize("stage,action,final_status", [
    ("scan", "scanCurrentTask", "scanned"),
    ("notebook", "validateCurrentTask", "executed"),
    ("metrics", "generateMetrics", "writing_artifacts"),
    ("report", "generateReport", "succeeded"),
])
@pytest.mark.parametrize("outcome", ["success", "failed", "switch"])
def test_stage_actions_bind_task_prime_progress_and_settle_before_revealing_results(stage, action, final_status, outcome):
    action_owner = "scan." if stage == "scan" else "manual."
    run_node(f"const stage={json.dumps(stage)}, finalStatus={json.dumps(final_status)}, outcome={json.dumps(outcome)};" + r'''
taskSession.selectTask({id:'a',status:'created'});
const terminalTaskStatuses=new Set(['failed','succeeded']);
const record=(name,...args)=>calls.push([name,...args]);
const selectedTaskIsAgentMode=()=>false;
const renderScanResult=result=>record('scan-result',result);
const renderValidationResult=result=>record('notebook-result',result);
const resetReproducibilityRenderSignatures=()=>record('reset-signature');
const appendPendingSystemSteps=()=>record('prime',stage);
const elements=new Map();const $=id=>{if(!elements.has(id))elements.set(id,{});return elements.get(id);};
const setActionStatus=(message,tone)=>record('status',tone);
const setTaskFailureActionStatus=task=>record('failure',task.id);
const scrollToManualWorkflowSection=value=>record('scroll',value);
const loadTaskEvidence=async id=>record('evidence',id);
const finish=()=>{if(outcome!=='switch')taskSession.refreshTask({id:'a',status:outcome==='failed'?'failed':finalStatus});};
const refreshTasks=async()=>{record('refresh');finish();};
const pollValidationProgress=async (_states,id)=>{record('poll',id);finish();return taskSession.task;};
const api=async (url,options)=>{
  if(url.endsWith('/report-fields')) {
    record('fields',taskSession.taskId);
    return {};
  }
  record('post',url,options.method);
  if(outcome==='switch')taskSession.selectTask({id:'b',status:'created'});
  return {ok:true};
};
const {createValidationMaterialScan}=await import('./marvis/static/js/validation-material-scan.js');
const scan=createValidationMaterialScan({api,taskSession,refreshTasks,
  materialBindingDialog:{ensureMaterialSelection:async task=>task},
  rememberSelectedTaskId(){},renderCurrentTask(){},renderTaskList(){},
  setActionStatus,renderScanResult,setTaskFailureActionStatus,selectedTaskIsAgentMode,
  scrollToScan:()=>scrollToManualWorkflowSection('scan'),
});
const {createManualValidationActions}=await import('./marvis/static/js/manual-validation-actions.js');
const manual=createManualValidationActions({
  $, api, taskSession, terminalTaskStatuses, pollValidationProgress, resetReproducibilityRenderSignatures,
  renderValidationResult, appendPendingSystemSteps, loadTaskEvidence,
  setTaskFailureActionStatus, setActionStatus, scrollToManualWorkflowSection,
  workbenchTaskId:()=>taskSession.taskId, isWorkbenchTaskId:id=>id===taskSession.taskId,
  blindCustodyOnlyTask:()=>false, usesAgentValidationWorkbench:()=>false, renderMetricPreview:()=>{},
});
''' + f"await {action_owner}{action}();" + r'''
assert.deepEqual(calls.find(c=>c[0]==='post'),['post',`api/tasks/a/${stage}`, 'POST']);
if(stage!=='scan')assert.deepEqual(calls.find(c=>c[0]==='poll'),['poll','a']);
if(outcome==='switch') {
  assert.equal(taskSession.taskId,'b');
  assert.equal(calls.some(c=>['status','failure','fields','evidence','scroll'].includes(c[0])),false);
} else if(outcome==='failed') {
  assert.deepEqual(calls.find(c=>c[0]==='failure'),['failure','a']);
  assert.equal(calls.some(c=>c[0]==='status'||c[0]==='scroll'),false);
} else {
  assert.deepEqual(calls.at(-1),['scroll',stage]);
  assert.ok(calls.some(c=>c[0]==='status'&&c[1]==='success'));
  if(stage==='notebook'||stage==='metrics') {
    const prime=calls.findIndex(c=>c[0]==='prime' && c[1]===stage);
    assert.ok(prime>=0 && prime<calls.findIndex(c=>c[0]==='poll'));
    assert.ok(calls.findIndex(c=>c[0]==='evidence')>calls.findIndex(c=>c[0]==='poll'));
  }
}
''')


def test_manual_cancel_commands_use_each_stages_terminal_states_and_preserve_current_task():
    run_node(r'''
const {createManualValidationActions}=await import('./marvis/static/js/manual-validation-actions.js');
const stages = [
  {action:'cancelCurrentNotebook', route:'notebook', settled:['scanned','failed'], stopped:'scanned'},
  {action:'cancelCurrentMetrics', route:'metrics', settled:['executed','writing_artifacts','failed'],
    stopped:'executed', completed:'writing_artifacts'},
  {action:'cancelCurrentReport', route:'report', settled:['writing_artifacts','succeeded','review_required','failed'],
    stopped:'writing_artifacts', completed:'succeeded'},
];
for(const stage of stages) {
  const outcomes = ['stopped','failed','switch'];
  if(stage.completed) outcomes.push('completed');
  for(const outcome of outcomes) {
    const events=[];
    taskSession.selectTask({id:'a',status:'running'});
    const actions=createManualValidationActions({
      taskSession,
      api:async (url, opts)=>events.push([url,opts.method]),
      pollValidationProgress:async (states,id)=>{
        assert.equal(id,'a');
        assert.deepEqual([...states],stage.settled);
        const final={id,status:outcome==='completed'?stage.completed:outcome==='failed'?'failed':stage.stopped,
          report_available:outcome==='completed' && stage.route==='report'};
        if(outcome==='switch') taskSession.selectTask({id:'b',status:'running'});
        return final;
      },
      loadTaskEvidence:async id=>events.push(['evidence',id]),
      setActionStatus:(_message,tone)=>events.push(['status',tone]),
      setTaskFailureActionStatus:task=>events.push(['failure',task.id]),
    });
    await actions[stage.action]();
    const expected=[[`api/tasks/a/${stage.route}/cancel`,'POST'],['status','busy']];
    if(outcome!=='switch') {
      expected.push(['evidence','a']);
      expected.push(outcome==='failed'?['failure','a']:['status',outcome==='completed'?'success':'stopped']);
    }
    assert.deepEqual(events,expected);
  }
}
''')


def test_scan_waits_for_materials_and_discards_a_previous_visit_to_the_same_task():
    run_node(r'''
const {createValidationMaterialScan}=await import('./marvis/static/js/validation-material-scan.js');
taskSession.selectTask({id:'a',task_type:'validation'});
let settleSelection;
const scan=createValidationMaterialScan({
  taskSession, materialBindingDialog:{ensureMaterialSelection:()=>new Promise(resolve=>{settleSelection=resolve;})},
  api:async()=>calls.push('post'), setActionStatus:(_message,tone)=>calls.push(tone),
  refreshTasks:async()=>calls.push('refresh'), requestTaskSelection:async task=>calls.push(task.id),
  rememberSelectedTaskId:()=>calls.push('remember'), renderCurrentTask:()=>calls.push('render'), renderTaskList(){},
});
const cancelled=scan.scanCurrentTask();settleSelection(null);await cancelled;
assert.deepEqual(calls,['refresh','a','info']);
calls.length=0;
const stale=scan.scanCurrentTask();
taskSession.selectTask({id:'b'});taskSession.selectTask({id:'a',model_name:'returned'});
settleSelection({id:'a',model_name:'old'});await stale;
assert.deepEqual(calls,[]);assert.equal(taskSession.task.model_name,'returned');
''')


@pytest.mark.parametrize("stopping,background", [(False, False), (True, False), (True, True)])
def test_validation_poller_observes_job_liveness_after_pulse_refresh(stopping, background):
    run_node(f"const stop={json.dumps(stopping)}, background={json.dumps(background)};" + r'''
import {createProgressPollRegistry,claimProgressPoll,releaseProgressPoll} from './marvis/static/js/polling.js';
const progressPolls=createProgressPollRegistry(),taskRequests=taskSession.requests;
const terminalTaskStatuses=new Set(['succeeded','failed']);
taskSession.selectTask({id:'a',status:'running'});
const snapshots=[{status:'running',active_job_kind:'agent'},
  {status:'succeeded',active_job_kind:'agent'},
  {status:stop?'running':'succeeded',active_job_kind:null}];
let current,reads=0;const refreshTasks=async()=>{current={id:'a',...snapshots[reads++]};taskSession.refreshTask(current);};
const findTaskInCache=()=>current;
const isWorkbenchTaskId=id=>id===taskSession.taskId;
const sleep=async()=>{};
const loadTaskEvidence=async()=>calls.push('evidence');
const loadReportFields=async()=>calls.push('fields');
const metricOverviewComplete=()=>true,currentMetricPreviewHasValues=()=>false;
const selectedTaskIsAgentMode=()=>true,usesAgentValidationWorkbench=()=>false;
const loadAgentMessages=async()=>calls.push('messages');
const renderChangedValidationViews=()=>calls.push('render');
const renderTaskList=()=>calls.push('list');
const renderAll=()=>{throw Error('poll must not rebuild unrelated views');};
const taskServerBusyAction=task=>task.active_job_kind;
const setActionStatus=(_message,tone)=>calls.push(tone);
const setTaskFailureActionStatus=()=>calls.push('failed');
const pollScheduler={wait:async()=>{}},pulseDelayForTask=()=>1000;
const refreshTaskPulse=async()=>{await refreshTasks();return current;};
const {createValidationProgress}=await import('./marvis/static/js/validation-progress.js');
const {pollValidationProgress}=createValidationProgress({taskSession,progressPolls,terminalTaskStatuses,taskServerBusyAction,isWorkbenchTaskId,pollScheduler,pulseDelayForTask,refreshTaskPulse,setActionStatus,setTaskFailureActionStatus});
const result=await pollValidationProgress(terminalTaskStatuses,'a',{stopping:stop,background});
assert.equal(reads,3,'a terminal status alone does not settle a live job');
assert.equal(result.active_job_kind,null);assert.equal(progressPolls.size,0);

assert.equal(calls.filter(c=>['success','stopped'].includes(c)).length,background?0:1);
if(!background)assert.equal(calls.at(-1),stop?'stopped':'success');
''')


@pytest.mark.parametrize("completed", [False, True])
def test_evidence_read_failure_preserves_only_completed_reproducibility(completed):
    run_node(f"const completed={json.dumps(completed)};" + r'''
const taskRequests=taskSession.requests;taskSession.selectTask({id:'a'});
const workbenchTaskId=()=>taskSession.taskId,workbenchTask=()=>taskSession.task;
const isWorkbenchTaskId=id=>id===taskSession.taskId;
const blindCustodyOnlyTask=()=>false,usesAgentValidationWorkbench=()=>false;
const notebookReproducibilityComplete=()=>completed;
const resetEvidenceSummaries=()=>calls.push('reset');
let fail=true;const api=async()=>{if(fail)throw Error('offline');return {scan:{status:'recorded'}};};
const renderEvidence=value=>calls.push(value);
const loadValidationInputContract=async id=>calls.push(['contract',id]);
const {createTaskEvidenceReader}=await import('./marvis/static/js/validation-evidence.js');
const loadTaskEvidence=createTaskEvidenceReader({api,taskSession,workbenchTaskId,workbenchTask,isWorkbenchTaskId,
  blindCustodyOnlyTask,usesAgentValidationWorkbench,notebookReproducibilityComplete,resetEvidenceSummaries,
  renderEvidence,loadValidationInputContract});
await loadTaskEvidence('a');assert.deepEqual(calls,completed?[]:['reset']);
calls.length=0;fail=false;await loadTaskEvidence('a');
assert.deepEqual(calls,[{scan:{status:'recorded'}},['contract','a']]);
''')


def test_action_buttons_follow_completed_stages_busy_ownership_and_cancel_semantics():
    run_node(r'''
import {escapeHtml} from './marvis/static/js/ui-utils.js';
const taskActivities=taskSession.activities;
const workbenchTask=()=>taskSession.task;
const {createWorkbenchStatusFixture}=await import('./tests/js/workbench-status-fixture.mjs');
const {taskBusyAction,taskServerBusyAction,selectedTaskIsBusy,recommendedAction,canRunStepAction}=await createWorkbenchStatusFixture(taskSession);
let agent=false;const selectedTaskIsAgentMode=()=>agent;
import {createValidationStepActions} from './marvis/static/js/validation-step-actions.js';
const {stepActionButtonHtml}=createValidationStepActions({
  taskSession,workbenchTask,workbenchTaskId:()=>taskSession.taskId,taskBusyAction,taskServerBusyAction,
  selectedTaskIsBusy,selectedTaskIsAgentMode,recommendedAction,canRunStepAction,usesPmmlScoringWorkflow:()=>false,
});
const actions=['scan','notebook','metrics','report'];
for(const [status,expected,next] of [
  ['created',[true,false,false,false],'scan'],['scanned',[true,true,false,false],'notebook'],
  ['executed',[true,true,true,false],'metrics'],['writing_artifacts',[true,true,false,true],'report']]) {
  taskSession.selectTask({id:'a',status});
  assert.deepEqual(actions.map(canRunStepAction),expected);assert.equal(recommendedAction(),next);
  for(const [index,action] of actions.entries())assert.equal(stepActionButtonHtml({action}).includes(' disabled'),!expected[index]);
}
for(const stage of actions) {
  taskSession.selectTask({id:'a',status:'failed',failure_stage:stage,status_message:'misleading report failure'});
  assert.equal(recommendedAction(),stage);assert.equal(canRunStepAction(stage),true);
}
taskSession.selectTask({id:'a',status:'created'});
const lease=taskActivities.claim('a','notebook','start');assert.equal(selectedTaskIsBusy(),true);
taskSession.selectTask({id:'b',status:'created'});assert.equal(selectedTaskIsBusy(),false);
taskActivities.release(lease);
for(const [status,action,job,cancel] of [['running','notebook','notebook','cancelNotebook'],['computing_metrics','metrics','metrics','cancelMetrics'],['writing_artifacts','report','report','cancelReport']]) {
  taskSession.selectTask({id:'a',status,active_job_kind:job});
  const html=stepActionButtonHtml({action});assert.ok(html.includes(`data-step-action="${cancel}"`));
  assert.equal(html.includes(' disabled'),false);assert.ok(html.includes('停止'));
}
agent=true;assert.equal(stepActionButtonHtml({action:'notebook'}),'');
''')


def test_evidence_renderer_dispatches_retained_scan_or_notebook_and_pmml_by_workflow():
    run_node(r'''
let pmml=true,agent=true,lastAgentRenderSignature='old';
const record=(name,...values)=>calls.push([name,...values]);
const $=()=>({classList:{toggle:()=>record('visibility')}});
const renderScanResult=(...args)=>record('scan',...args),renderNotebookSteps=(...args)=>record('steps',...args);
const usesPmmlScoringWorkflow=()=>pmml,selectedTaskIsAgentMode=()=>agent;
const renderPmmlScoringEvidence=value=>record('pmml',value),renderReproducibilityEvidence=value=>record('notebook',value);
const renderAgentConversation=()=>record('conversation');
const {createValidationEvidencePresenter}=await import('./marvis/static/js/validation-evidence.js');
const {renderEvidence}=createValidationEvidencePresenter({$,taskSession,taskUsesPlanRail:()=>false,
  workbenchTaskId:()=>'a',workbenchTask:()=>taskSession.task,notebookReproducibilityComplete:()=>false,
  syncScoringSectionCopy:()=>{},renderScanResult,renderNotebookSteps,usesPmmlScoringWorkflow,
  selectedTaskIsAgentMode,renderPmmlScoringEvidence,renderReproducibilityEvidence,
  onEvidenceChanged:()=>{lastAgentRenderSignature=null;renderAgentConversation();}});
renderEvidence({scan:{files:['user.csv']},notebook_cells:[{id:1}],pmml_scoring:{rows:3}});
assert.deepEqual(calls,[['visibility'],['scan',{files:['user.csv']},[{id:1}]],['pmml',{rows:3}],['conversation']]);
assert.equal(lastAgentRenderSignature,null);calls.length=0;pmml=false;agent=false;
renderEvidence({notebook_steps:[{id:'s'}],reproducibility:{pass:true}});
assert.deepEqual(calls,[['visibility'],['steps',[{id:'s'}],[]],['notebook',{pass:true}]]);
''')


def test_active_task_polling_starts_once_and_does_not_start_for_idle_tasks():
    run_node(r'''
const {createValidationProgress}=await import('./marvis/static/js/validation-progress.js');
const progressPolls=new Map(),terminalTaskStatuses=new Set(['succeeded']);
const {ensureActiveTaskProgressPolling}=createValidationProgress({
  taskSession,progressPolls,terminalTaskStatuses,taskServerBusyAction:task=>task?.active_job_kind,
  isWorkbenchTaskId:id=>taskSession.taskId===id,pulseDelayForTask:()=>250,
  pollScheduler:{wait:ms=>{calls.push(ms);return new Promise(()=>{});}},
});
taskSession.selectTask({id:'a',active_job_kind:'notebook'});
ensureActiveTaskProgressPolling();ensureActiveTaskProgressPolling();
assert.deepEqual(calls,[250]);assert.ok(progressPolls.get('a').background);
taskSession.selectTask({id:'b'});ensureActiveTaskProgressPolling();assert.equal(calls.length,1);
''')
