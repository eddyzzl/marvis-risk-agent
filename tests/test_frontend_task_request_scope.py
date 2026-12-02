"""Late responses cross the real request owner and app projection adapters."""

from pathlib import Path
import subprocess

import pytest

from tests.javascript_source import slice_function


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "marvis/static/app.js").read_text()


def run_node(body: str, *functions: str) -> None:
    helpers = "\n".join(slice_function(APP, name) for name in functions)
    script = '''
import assert from "node:assert/strict";
import { createTaskSession } from "./marvis/static/js/task-session.js";
import { agentRerunMessageFingerprint } from "./marvis/static/js/agent-conversation-view.js";
const taskSession = createTaskSession();
const taskInitialRerunIds = new Map();
const taskRequests = taskSession.requests;
const usesAgentValidationWorkbench = task => task?.task_type === "validation_batch";
const {createWorkbenchTaskView,createProjectedValidationChildLoader}=await import('./marvis/static/js/workbench-task-projection.js');
const {workbenchTask,workbenchTaskId,isWorkbenchTaskId}=createWorkbenchTaskView(taskSession,usesAgentValidationWorkbench);
const {createCurrentTaskContext}=await import('./marvis/static/js/current-task-context.js');
const {blindCustodyOnlyTask}=createCurrentTaskContext({taskSession});
const {selectTask:setSelectedTask}=taskSession;
const pending = [];
const painted = [];
function api(path, options = {}) {
  return new Promise((resolve, reject) => pending.push({ path, options, resolve, reject }));
}
''' + helpers + body
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_scope_invalidates_visits_and_only_finishes_its_own_request():
    run_node('''
taskRequests.select("a", "m1");
const parent = taskRequests.capture({ includeModel: false });
const first = taskRequests.begin("messages");
const evidence = taskRequests.begin("evidence");
const second = taskRequests.begin("messages");
assert.equal(first.signal.aborted, true);
assert.equal(taskRequests.accepts(first), false);
taskRequests.finish(first);
assert.equal(taskRequests.accepts(second), true);
assert.equal(taskRequests.accepts(evidence), true);
taskRequests.select("a", "m2");
assert.equal(taskRequests.current(parent), true);
assert.equal(second.signal.aborted, true);
taskRequests.select("b");
taskRequests.select("a", "m1");
assert.equal(taskRequests.current(parent), false);
assert.equal(taskRequests.accepts(first), false);
const third = taskRequests.begin("messages");
taskRequests.select("a", "m1");
assert.equal(taskRequests.accepts(third), true);
taskRequests.finish(third);
assert.equal(taskRequests.accepts(third), false);
''')


@pytest.mark.parametrize("loader", ["loadTaskEvidence", "loadReportFields", "loadAgentMessages"])
def test_projection_rejects_reordered_reads_and_previous_visit(loader):
    app_functions = []
    setup = ""
    if loader == "loadReportFields":
        setup = """
const {createManualValidationActions}=await import('./marvis/static/js/manual-validation-actions.js');
const {loadReportFields}=createManualValidationActions({
  api, taskSession, workbenchTaskId, isWorkbenchTaskId, blindCustodyOnlyTask, usesAgentValidationWorkbench, renderMetricPreview,
});
"""
    elif loader == "loadTaskEvidence":
        setup = """
const {createTaskEvidenceReader}=await import('./marvis/static/js/validation-evidence.js');
const loadTaskEvidence=createTaskEvidenceReader({
  api,taskSession,workbenchTask,workbenchTaskId,isWorkbenchTaskId,blindCustodyOnlyTask,usesAgentValidationWorkbench,
  notebookReproducibilityComplete,renderEvidence,resetEvidenceSummaries,loadValidationInputContract,
});
"""
    run_node(('''
const renderEvidence = value => painted.push(value.value);
const renderMetricPreview = value => painted.push(value.value);
const renderAgentConversation = () => painted.push(taskSession.messages[0]?.value);
const resetEvidenceSummaries = () => painted.push("empty");
const loadValidationInputContract = async () => {};
const notebookReproducibilityComplete = () => true;
const findTaskInCache = () => taskSession.task;
const selectedTaskIsAgentMode = () => true;
const taskUsesPlanRail = () => false;
const {createAgentMessageReader}=await import('./marvis/static/js/agent-message-reader.js');
const {loadAgentMessages}=createAgentMessageReader({
  api,taskSession,taskInitialRerunIds,workbenchTaskId,isWorkbenchTaskId,findTaskInCache,
  selectedTaskIsAgentMode,taskUsesPlanRail,renderAgentConversation
});
const payload = value => ({ value, metric_values: { value }, messages: [{ id: value, value }] });
''' + setup + '''
setSelectedTask({ id: "a" });
const first = LOADER("a");
const second = LOADER("a");
pending[1].resolve(payload("new"));
await second;
pending[0].resolve(payload("old"));
await first;
assert.deepEqual(painted, ["new"]);
assert.equal(pending[0].options.signal.aborted, true);
const previousVisit = LOADER("a");
setSelectedTask({ id: "b" });
setSelectedTask({ id: "a" });
const currentVisit = LOADER("a");
pending[2].resolve(payload("previous-visit"));
await previousVisit;
assert.deepEqual(painted, ["new"]);
pending[3].resolve(payload("current-visit"));
await currentVisit;
assert.deepEqual(painted, ["new", "current-visit"]);
const staleFailure = LOADER("a");
setSelectedTask({ id: "b" });
pending[4].reject(new Error("old failure"));
await staleFailure;
assert.deepEqual(painted, ["new", "current-visit"]);
// Batch 6a: loadReportFields records which model owns the metric sections.
if ("LOADER" === "loadReportFields") assert.equal(taskSession.panels.metrics.sectionsOwnerId, "a");
''').replace("LOADER", loader), *app_functions)


def test_model_projection_never_assigns_late_child_or_finishes_another_visit():
    run_node('''
// Batch 6a: a model switch closes the report layer.
const setReportDraftExpanded = () => {};
const resetAgentTypingState = () => {};
const beginTaskContentLoad = () => {};
const finishTaskContentLoad = id => painted.push(id);
const rememberSelectedTaskId = () => {};
const loadTaskEvidence = async () => {};
const loadAgentMessages = async () => {};
const loadReportFields = async () => {};
const renderAll = () => {};
const nextAnimationFrame = async () => {};
const $ = () => null;
const applyProjectedValidationChild=createProjectedValidationChildLoader({
  $,api,taskSession,usesAgentValidationWorkbench,isWorkbenchTaskId,resetAgentTypingState,
  beginTaskContentLoad,finishTaskContentLoad,rememberSelectedTaskId,loadTaskEvidence,loadAgentMessages,
  loadReportFields,renderAll,nextAnimationFrame,setReportDraftExpanded,
});
setSelectedTask({ id: "batch", task_type: "validation_batch" });
const first = applyProjectedValidationChild("m1");
const second = applyProjectedValidationChild("m2");
pending[1].resolve({ id: "m2", marker: "current" });
assert.equal(await second, true);
pending[0].resolve({ id: "m1", marker: "late" });
assert.equal(await first, false);
assert.equal(taskSession.model.id, "m2");
assert.deepEqual(painted, ["m2"]);
const previous = applyProjectedValidationChild("m1");
setSelectedTask({ id: "other" });
setSelectedTask({ id: "batch", task_type: "validation_batch" });
const current = applyProjectedValidationChild("m1");
pending[2].resolve({ id: "m1", marker: "previous-visit" });
assert.equal(await previous, false);
assert.equal(taskSession.model, null);
pending[3].resolve({ id: "m1", marker: "new-visit" });
assert.equal(await current, true);
assert.equal(taskSession.model.marker, "new-visit");
assert.deepEqual(painted, ["m2", "m1"]);
''')


def test_placeholder_restoration_invalidates_previous_visit():
    run_node('''
let stored = "a";
globalThis.localStorage={getItem:()=>stored};
const {createTaskSelectionCache}=await import('./marvis/static/js/task-selection-cache.js');
const {restoreSelectedTaskPlaceholder}=createTaskSelectionCache({taskSession,selectedTaskStorageKey:'selected'});
restoreSelectedTaskPlaceholder();
assert.equal(taskSession.taskId, "a");
assert.equal(taskSession.task, null);
const old = taskRequests.begin("messages");
setSelectedTask(null);
restoreSelectedTaskPlaceholder();
assert.equal(taskRequests.accepts(old), false);
stored = "b";
restoreSelectedTaskPlaceholder();
assert.equal(taskSession.taskId, "a");
''')


def test_contract_read_cannot_reopen_a_previous_model_visit():
    run_node('''
const usesPmmlScoringWorkflow = () => true;
const renderValidationInputContract = value => painted.push(value.id);
const selectedTaskIsValidationBatch = () => false;
const $ = () => null;
const {createValidationContractActions} = await import('./marvis/static/js/validation-contract-actions.js');
const {loadValidationInputContract} = createValidationContractActions({
  $, api, taskSession, workbenchTaskId, usesPmmlScoringWorkflow, isWorkbenchTaskId,
  selectedTaskIsValidationBatch, renderValidationInputContract,
});
setSelectedTask({ id: "a" });
const previous = loadValidationInputContract("a");
setSelectedTask({ id: "b" });
setSelectedTask({ id: "a" });
pending[0].resolve({ id: "old-contract" });
await previous;
assert.deepEqual(painted, []);
const current = loadValidationInputContract("a");
pending[1].resolve({ id: "current-contract" });
await current;
assert.deepEqual(painted, ["current-contract"]);
assert.equal(taskSession.panels.contract.loadVersion, 2);
''')


def test_action_failure_and_finally_cannot_repaint_a_later_visit():
    run_node('''
const busy = [];
let release;
const claimBusy = (action, _message, taskId) => { busy.push([action, taskId]); return {taskId}; };
const releaseBusy = lease => { if (lease) busy.push([null, lease.taskId]); };
const renderAll = () => painted.push("render");
const setActionStatus = () => painted.push("status");
const setCreateStatus = () => painted.push("create-error");
const renderActionError = () => painted.push("action-error");
const refreshTasks = async () => {};
setSelectedTask({ id: "a" });
const {createWorkbenchActionRunner}=await import('./marvis/static/js/workbench-actions.js');
const runAction=createWorkbenchActionRunner({taskSession,taskRequests,claimBusy,releaseBusy,renderAll,setActionStatus,setCreateStatus,renderActionError,refreshTasks});
const running = runAction(() => new Promise((_resolve, reject) => release = reject), { actionId: "metrics" });
setSelectedTask({ id: "b" });
setSelectedTask({ id: "a" });
release(new Error("previous visit failed"));
await running;
assert.deepEqual(painted, []);
assert.deepEqual(busy, [["metrics", "a"], [null, "a"]]);
await runAction(async () => {});
assert.deepEqual(painted, ["render"]);
''')


def test_task_list_is_global_but_only_latest_response_updates_cache():
    run_node('''
const {createTaskListCache}=await import('./marvis/static/js/task-list-cache.js');
const syncSelectedTaskFromCache=()=>painted.push(getTasks()[0].id);
const reconciled=[];const reconcileDriverGateSubmissions=(id,state)=>reconciled.push([id,state]);
const ensureActiveTaskProgressPolling=()=>{};
const {getTasks,refreshTasks}=createTaskListCache({taskSession,api,syncSelectedTaskFromCache,reconcileDriverGateSubmissions,ensureActiveTaskProgressPolling});
setSelectedTask({id:"a"});
const old=refreshTasks();
setSelectedTask({id:"b"});
assert.equal(pending[0].options.signal.aborted,false);
const fresh=refreshTasks();
pending[1].resolve([{id:"latest"}]); await fresh;
pending[0].resolve([{id:"stale"}]); await old;
assert.deepEqual(getTasks(),[{id:"latest"}]);
assert.deepEqual(reconciled,[["latest",{serverBusy:false}]]);
assert.deepEqual(painted,["latest"]);
''')


@pytest.mark.parametrize("wait_at", ["evidence", "messages", "fields", "frame"])
def test_projected_child_load_stops_between_stages_after_switch(wait_at):
    run_node(f"const waitAt={wait_at!r};" + r'''
taskSession.selectTask({id:'parent',task_type:'validation_batch'});
const calls=[];
let started, resume;
const atBoundary=new Promise(resolve=>{started=resolve;});
const waiting=new Promise(resolve=>{resume=resolve;});
const visit=async stage=>{
  calls.push(stage);
  if (stage===waitAt) {started(); await waiting;}
};
const applyProjectedValidationChild=createProjectedValidationChildLoader({
  $:()=>null,api:async()=>({id:'first'}),taskSession,usesAgentValidationWorkbench,isWorkbenchTaskId,
  resetAgentTypingState(){},beginTaskContentLoad(){},finishTaskContentLoad:id=>calls.push('finish '+id),
  rememberSelectedTaskId(){},loadTaskEvidence:()=>visit('evidence'),loadAgentMessages:()=>visit('messages'),
  loadReportFields:()=>visit('fields'),renderAll:()=>calls.push('render'),nextAnimationFrame:()=>visit('frame'),
  setReportDraftExpanded:()=>calls.push('collapse'),
});
const request=applyProjectedValidationChild('first');
await atBoundary;
taskSession.selectTask({id:'other'});
resume();
assert.equal(await request,false);
assert.equal(taskSession.taskId,'other');
assert.equal(calls.includes('collapse'),false);
assert.equal(calls.includes('finish first'),false);
if(waitAt!=='frame')assert.deepEqual(calls,['evidence','messages','fields'].slice(0,['evidence','messages','fields'].indexOf(waitAt)+1));
else assert.equal(calls.filter(x=>x==='render').length,1);
''')


def test_selected_task_url_prefers_requested_model_then_session_then_current_and_initial_link():
    run_node(r'''
const {createTaskSelectionCache}=await import('./marvis/static/js/task-selection-cache.js');
const writes=[],links=[];
let current={taskId:'parent',itemId:'url'};
globalThis.localStorage={getItem:()=>null,setItem:(key,id)=>writes.push([key,id]),removeItem:key=>writes.push([key,null])};
const {rememberSelectedTaskId}=createTaskSelectionCache({
  taskSession, getTasks:()=>[], selectedTaskStorageKey:'selected', getDeepLink:()=>current,
  initialTaskDeepLink:{taskId:'parent',itemId:'initial'}, taskHistory:{sync:(link,options)=>links.push([link,options.mode])},
});
taskSession.selectTask({id:'parent'});
rememberSelectedTaskId('parent');
taskSession.selectModel('session');
rememberSelectedTaskId('parent');
rememberSelectedTaskId('parent',{historyMode:'push',itemId:''});
taskSession.selectTask({id:'other'});
current={taskId:'other',itemId:'unrelated'};
rememberSelectedTaskId('parent');
rememberSelectedTaskId('unknown');
rememberSelectedTaskId(null);
assert.deepEqual(links,[
  [{taskId:'parent',itemId:'url'},'replace'],[{taskId:'parent',itemId:'session'},'replace'],
  [{taskId:'parent',itemId:''},'push'],[{taskId:'parent',itemId:'initial'},'replace'],
  [{taskId:'unknown',itemId:''},'replace'],[{taskId:'',itemId:''},'replace'],
]);
assert.deepEqual(writes.map(entry=>entry[1]),['parent','parent','parent','parent','unknown',null]);
''')
