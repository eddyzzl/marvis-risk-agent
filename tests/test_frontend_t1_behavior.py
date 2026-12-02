"""Execute the consumers that replaced the remaining JS source assertions.

DOM and service boundaries are explicit doubles; imported modules and sliced
application functions are the shipped implementation, not fixture algorithms.
"""
from pathlib import Path
import subprocess

from tests.javascript_source import slice_function
from tests.test_frontend_static_v2 import (
    _BROWSER_STUBS,
    _prepare_app_module_for_node,
    _run_node_capture_json,
)

ROOT = Path(__file__).resolve().parents[1]


def _node(body, *signatures):
    app = (ROOT / "marvis/static/app.js").read_text(encoding="utf-8")
    script = "\n".join([
        'import assert from "node:assert/strict";',
        'import { escapeHtml, signatureFromParts } from "./marvis/static/js/ui-utils.js";',
        'import { createTaskSession } from "./marvis/static/js/task-session.js";',
        'const taskSession = createTaskSession();',
        *(slice_function(app, signature) for signature in signatures),
        body,
    ])
    result = subprocess.run(["node", "--input-type=module"], input=script, cwd=ROOT,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr or result.stdout


def _app(body):
    app = (ROOT / "marvis/static/app.js").read_text(encoding="utf-8")
    # Stop before browser event installation, retaining the real controllers,
    # imports, renderers and session state used by those events.
    marker = 'composerPreferenceController.bind();'
    return _run_node_capture_json(
        _BROWSER_STUBS + "\n" + _prepare_app_module_for_node(app[:app.index(marker)]) + "\n" + body
    )


def test_create_dialog_reopen_and_home_prefill_reset_prior_task_values():
    _node(r'''
import { createCreateTaskDialogController } from './marvis/static/js/create-task-dialog.js';
const element = () => ({value:'',dataset:{},classList:{toggle(){}},options:[],
  hidden:false,disabled:false,checked:false,innerHTML:'',textContent:'',
  setAttribute(){},removeAttribute(){},addEventListener(){},focus(){},showModal(){this.open=true;},close(){this.open=false;}});
const nodes = new Map();
const $ = id => {
  if(id==='notebookExecutionNotice') return null;
  if(!nodes.has(id)) nodes.set(id,element());
  return nodes.get(id);
};
const cards = [element(),element()];
const modes = ['manual','agent'].map((value,i)=>({...element(),value,closest:()=>cards[i]}));
const algorithms = ['lgb','xgb'].map(value=>({...element(),value}));
const metrics = ['psi','missing'].map(value=>({...element(),value,defaultChecked:true}));
const reports = ['report_title','drafter','revision_author','model_overview'].map(key=>
  ({...element(),dataset:{createReportKey:'TEXT:'+key}}));
globalThis.document = {
  querySelectorAll(selector) {
    if(selector==='input[name="runMode"]') return modes;
    if(selector==='input[name="modelAlgorithm"]') return algorithms;
    if(selector==='input[name="modelAlgorithm"]:checked') return algorithms.filter(x=>x.checked);
    if(selector==='input[name="featureMetric"]') return metrics;
    if(selector==='[data-create-report-key]') return reports;
    if(selector==='.run-mode-card') return cards;
    return [];
  },
  querySelector(selector) {
    if(selector==='input[name="runMode"]:checked') return modes.find(x=>x.checked);
    const mode=selector.match(/^input\[name="runMode"\]\[value="(.*?)"\]$/)?.[1];
    return modes.find(x=>x.value===mode)||null;
  },
};
const material={files:[],reset(){this.files=[];this.currentMode='path';},setMode(mode){this.currentMode=mode;},
  captureFileItems(items){this.files=items;},mode(){return this.currentMode;},selectedFiles(){return this.files;}};
let enabled=false;
const controller=createCreateTaskDialogController({$,materialSourceController:material,
  hasEnabledAgent:()=>enabled,getSelectedTier:()=>''});
const dirty = () => {
  for(const id of ['modelName','validator','sourceDir','modelOotKsMin','materialUploadInput']) $(id).value='previous';
  reports.forEach(x=>x.value='previous');algorithms.forEach(x=>x.checked=true);
  material.files=[{file:{name:'old.csv'}}];material.currentMode='upload';
};
dirty();controller.openTaskDialog('modeling');
assert.equal($('taskDialog').open,true);
assert.deepEqual(modes.map(x=>x.checked),[true,false]);
assert.ok(algorithms.every(x=>!x.checked));
for(const id of ['modelName','validator','sourceDir','modelOotKsMin','materialUploadInput']) assert.equal($(id).value,'');
assert.deepEqual(material.files,[]);assert.equal(material.mode(),'path');
assert.equal(reports[0].value,'本模型验证文档');assert.equal(reports[3].value,'');
controller.closeTaskDialog();dirty();enabled=true;
controller.prefillTaskDialog({taskType:'validation',name:'用户模型',validator:'新负责人',
  files:[{name:'new.csv'}]}, {show:true});
assert.deepEqual(modes.map(x=>x.checked),[false,true]);
assert.equal($('modelName').value,'用户模型');assert.equal($('validator').value,'新负责人');
assert.equal($('sourceDir').value,'');assert.equal($('modelOotKsMin').value,'');
assert.equal(reports[0].value,'用户模型验证文档');assert.equal(reports[1].value,'新负责人');
assert.equal(reports[3].value,'');assert.deepEqual(material.files.map(x=>x.file.name),['new.csv']);
assert.equal(material.mode(),'upload');
''')


CONVERSATION_BOUNDARIES = r'''
import {createAgentMessageDisplay} from './marvis/static/js/agent-message-display.js';
import {syncAgentEvidenceCards as syncEvidenceCards} from './marvis/static/js/agent-evidence-presentation.js';
import {createConversationResultFolds} from './marvis/static/js/conversation-result-folds.js';
const agentMessageDisplay=createAgentMessageDisplay();
const conversationResultFolds=createConversationResultFolds({storage:null});
// The fold controller has no result-scroll carrier in this timeline fixture.
const syncConversationResultFolds=()=>conversationResultFolds.sync({
  root:$("resultScrollContent"),taskId:taskSession.taskId,messages:taskSession.messages,
});
import {latestSuggestedReply} from './marvis/static/js/composer-suggestion.js';
const {createAgentEvidenceTimeline}=await import('./marvis/static/js/agent-evidence-timeline.js');
const agentEvidenceTimeline=createAgentEvidenceTimeline({});
const taskBusyAction=()=>'';
const workbenchTaskId=()=>taskSession.modelId||taskSession.taskId;
// This fixture owns only composer/timeline carriers; evidence DOM is absent.
const syncAgentEvidenceCards=options=>syncEvidenceCards({...options,document:{getElementById:$}});
const agentMessageHasStructuredContent=()=>false,agentMessageIsResult=()=>false;
const node = () => ({attrs:{},dataset:{},classes:new Set(),
  classList:{toggle(name,on){on?this.owner.classes.add(name):this.owner.classes.delete(name);},
    remove(name){this.owner.classes.delete(name);}},
  setAttribute(key,value){this.attrs[key]=value;}});
const elements=Object.fromEntries(['agentConversationPanel','agentComposer','resultWorkspace','agentComposerInput']
  .map(id=>{const value=node();value.classList.owner=value;return [id,value];}));
const $=id=>elements[id]||null;
const taskRequests=taskSession.requests;
const workbenchTask=()=>taskSession.task;
const selectedTaskIsAgentMode=()=>taskSession.task?.run_mode==='agent';
const taskUsesPlanRail=()=>true;
const renderReportDraftWorkspace=()=>{},renderEmptyConversationAction=()=>{},strategyCandidateLabController={renderAvailability(){}};
const syncRiskMaterialUploadControl=()=>{},renderAgentAcceptanceModePreference=()=>{};
const renderAgentModelOptions=()=>{},renderAgentEffortPreference=()=>{},renderAgentQuickReplies=()=>{};
const workbenchChrome={setThreadFilterAvailable(){}};
const requestAnimationFrame=()=>{},syncAgentComposerClearance=()=>{};
const renderDriverManualAnalysis=()=>{},renderWorkflowStepper=()=>{rails++;};
let rails=0,lastDriverManualAnalysisSignature=null,lastAgentRenderSignature=null,lastAgentStructuralSignature=null;
let lastAgentTimelineMessages=[];const agentTyping={signature:()=>[]};
const appendAgentTimeline=()=>false;
const changedAgentMessageContents=messages=>messages;
let stepStatus='failed';const rendered=[];
const planRailController={resetFetchThrottle(){},planId:()=> 'plan-1'};
const agentTimelineVisibleStages=()=>[],agentReportMessagesForDisplay=messages=>messages;
const hideSupersededTuningThinking=messages=>messages;
const driverManualMessageStepStatus=()=>stepStatus;
const driverGateMessageInteractionState=()=>({actionable:false});
const agentStructuralSignature=messages=>JSON.stringify(messages.map(m=>m.id));
const updateAgentMessageContentsInPlace=()=>false;
const freezeAgentSectionSnapshotsForReruns=()=>{},clearAgentStageMessages=()=>{};
const parkReportDraftCard=()=>{},placeReportDraftCard=()=>{};
const renderAgentTimeline=messages=>rendered.push(messages.map(m=>m.id));
const actionFeedback={syncFaces:()=>{}},attachCalibrationInteractions=()=>{};
const requestAgentConversationScrollToLatest=()=>{};
'''


def test_manual_risk_intake_composer_is_visible_until_materials_are_ready():
    _node(CONVERSATION_BOUNDARIES + r'''
taskSession.selectTask({id:'risk',task_type:'vintage',run_mode:'manual'});
for(const phase of ['ask_goal','request_materials','ready']) {
  taskSession.replaceMessages(taskRequests.capture(),[{role:'assistant',metadata:{risk_analysis_intake:{phase}}}]);
  renderAgentConversation();
  const needed=phase!=='ready';
  assert.equal(elements.agentComposer.classes.has('hidden'),!needed);
  assert.equal(elements.agentComposer.classes.has('manual-risk-intake'),needed);
  assert.equal(elements.agentComposer.attrs['aria-hidden'],needed?'false':'true');
  assert.equal(elements.resultWorkspace.classes.has('agent-composer-active'),needed);
}
''', 'function renderAgentConversation(', 'function latestRiskAnalysisIntakePhase(',
          'function selectedTaskNeedsManualRiskIntake(')


def test_recovered_step_status_rebuilds_timeline_without_stale_failure():
    _node(CONVERSATION_BOUNDARIES + r'''
import {filterRecoveredWorkflowFailures} from './marvis/static/js/v2/driver_manual_analysis.js';
const selectedTaskNeedsManualRiskIntake=()=>false;
taskSession.selectTask({id:'model',task_type:'modeling',run_mode:'agent'});
const failure={id:'failure',role:'assistant',metadata:{error:true,step_id:'step-1'}};
taskSession.replaceMessages(taskRequests.capture(),[failure,{id:'done',role:'assistant',content:'结果'}]);
renderAgentConversation();assert.deepEqual(rendered,[['failure','done']]);assert.equal(rails,1);
renderAgentConversation();assert.equal(rendered.length,1);assert.equal(rails,1);
stepStatus='done';renderAgentConversation();
assert.deepEqual(rendered,[['failure','done'],['done']]);assert.equal(rails,2);
stepStatus='failed';renderAgentConversation();
assert.deepEqual(rendered.at(-1),['failure','done']);assert.equal(rails,3);
''', 'function renderAgentConversation(', 'function completedReportReadyForDownloads(')


def test_error_status_updates_accessibility_and_clears_prior_content():
    _node(r"""
const {createActionFeedbackFixture}=await import('./tests/js/action-feedback-fixture.mjs');
const {controller,detail}=await createActionFeedbackFixture(taskSession);
controller.setActionStatus('输入错误','error');
assert.equal(detail.innerHTML,'<span>输入错误</span>');assert.equal(detail.className,'action-error-detail error');
assert.deepEqual(detail.attrs,{role:'alert','aria-live':'assertive'});
controller.setActionStatus('任务失败','error','<input>第一行\n不应出现在顶栏');
assert.equal(detail.innerHTML,'<span>任务失败</span> · <span>&lt;input&gt;第一行</span>');
assert.deepEqual(detail.attrs,{role:'alert','aria-live':'assertive'});
controller.setActionStatus('已恢复','info');
assert.equal(detail.innerHTML,'<span>已恢复</span>');assert.equal(detail.className,'action-error-detail');
assert.deepEqual(detail.attrs,{role:'status','aria-live':'polite'});
controller.setActionStatus('');assert.equal(detail.innerHTML,'');
""")

def test_agent_wait_executes_idle_termination_and_releases_busy_state():
    _node(r'''
taskSession.selectTask({id:'task-1',status:'created',active_job_kind:null});
const taskRequests=taskSession.requests,progressPolls=new Map(),taskCache=[taskSession.task];
const isWorkbenchTaskId=id=>id===taskSession.taskId,workbenchTask=()=>taskSession.task;
const usesAgentValidationWorkbench=()=>false;let refreshed=0,released=0;
const claimBusy=()=>({id:'lease'}),releaseBusy=()=>{released++;};
const statuses=[];const setActionStatus=(message,kind)=>statuses.push([message,kind]);
const claimProgressPoll=(registry,id)=>{const pollState={cancelled:false};registry.set(id,pollState);return {claimed:true,pollState};};
const releaseProgressPoll=(registry,id)=>registry.delete(id);
const sleep=async()=>{},refreshTasks=async()=>{refreshed++;if(refreshed>2)throw Error('idle task kept polling');};
const findTaskInCache=()=>taskSession.task,loadTaskEvidence=async()=>{},loadReportFields=async()=>{};
const metricOverviewComplete=()=>false,currentMetricPreviewHasValues=()=>false,selectedTaskIsAgentMode=()=>true;
const loadAgentMessages=async()=>{},renderChangedValidationViews=()=>{},renderTaskList=()=>{};
const taskServerBusyAction=task=>task.active_job_kind;
const setTaskFailureActionStatus=()=>{throw Error('created task is not a failed task');};
const pollAgentMessagesUntilSettled=async(_id,pending)=>await pending;
const agentValidationStopped=()=>false,agentValidationPaused=()=>false;
const pollScheduler={wait:async()=>{}},pulseDelayForTask=()=>1000;
const refreshTaskPulse=async()=>{await refreshTasks();return taskSession.task;};
const {createAgentValidationConversation}=await import('./marvis/static/js/agent-validation-conversation.js');
const {createValidationProgress}=await import('./marvis/static/js/validation-progress.js');
const {pollValidationProgress}=createValidationProgress({taskSession,progressPolls,terminalTaskStatuses:new Set(['succeeded','failed']),taskServerBusyAction,isWorkbenchTaskId,pollScheduler,pulseDelayForTask,refreshTaskPulse,setActionStatus,setTaskFailureActionStatus});
const {waitForAgentValidation}=createAgentValidationConversation({taskSession,taskRequests,claimBusy,releaseBusy,
 workbenchTask,isWorkbenchTaskId,setActionStatus,pollValidationProgress,pollAgentMessagesUntilSettled,loadAgentMessages,
 loadReportFields,setTaskFailureActionStatus});
const result=await waitForAgentValidation('task-1');
assert.equal(result.status,'created');assert.equal(refreshed,1);assert.equal(released,1);
assert.equal(progressPolls.size,0);assert.equal(statuses.at(-1)[1],'success');
''')


def test_memory_reference_changes_refresh_signature_and_render_audit_fields():
    result = _app(r'''
const message={id:'memory-message',role:'assistant',content:'参考历史口径',metadata:{memory_references:[{
  id:'mem-1',memory_type:'field_profile',source_task_id:'source-task',confidence:0.86,use_reason:'workflow_insight',
  display:{source_available:true,source_task_name:'历史模型',source_task_created_at:'2026-06-01T00:00:00Z'},
}]}};
taskSession.selectTask({id:'task-1',task_type:'modeling',run_mode:'agent'});
taskSession.replaceMessages(taskRequests.capture(),[message]);
const before=agentStructuralSignature(taskSession.messages);
const html=agentMessageHtml(message);
message.metadata.memory_references[0].confidence=0.91;
taskSession.replaceMessages(taskRequests.capture(),[message]);
const changed=agentStructuralSignature(taskSession.messages);
message.content='仅改变正文';
taskSession.replaceMessages(taskRequests.capture(),[message]);
const contentOnly=agentStructuralSignature(taskSession.messages);
process.stdout.write(JSON.stringify({html,before,changed,contentOnly}));
''')
    assert result['before'] != result['changed']
    assert result['changed'] == result['contentOnly']
    assert all(value in result['html'] for value in
               ['agent-memory-references', 'mem-1', '字段口径', '历史模型', '2026-06-01', '86%', '辅助任务解读'])
    assert 'source-task' not in result['html'] and 'field_profile' not in result['html']


def test_strategy_clarification_mounts_shared_form_for_agent_and_manual_history():
    result = _app(r'''
const messages=['old','new'].map(id=>({id,role:'assistant',content:'补充业务口径',metadata:{kind:'clarification',
  clarification:{code:'strategy_business_inputs_required',missing_fields:['objective']}}}));
taskSession.selectTask({id:'strategy',task_type:'strategy',run_mode:'agent'});
taskSession.replaceMessages(taskRequests.capture(),messages);
// The real Agent timeline selects conversationOnly, retaining evidence while
// the manual workspace keeps the latest form actionable.
const agent=messages.map(message=>agentMessageHtml(message,undefined,{conversationOnly:true}));
const manual=driverManualAnalysisHtml(messages,{
  renderAgentMarkdown:value=>value,renderStrategyClarification:agentMessageStrategyClarificationHtml,
});
process.stdout.write(JSON.stringify({agent,manual}));
''')
    assert all('strategy-clarification-card' in html for html in result['agent'])
    assert 'data-strategy-clarification-readonly="false"' in result['manual']
    assert all('data-strategy-clarification-readonly="true"' in html for html in result['agent'])
    assert all('disabled' in html for html in result['agent'])
    assert all('data-strategy-clarification-submit' not in html for html in result['agent'])
    assert 'data-strategy-clarification-submit' in result['manual']


def test_pet_state_and_restore_read_the_loaded_catalog_at_runtime():
    _node(r'''
globalThis.MarvisPetCatalog={noneId:'no-pet',storageKeys:{preference:'pick-key',explicitNone:'none-key',position:'position-key'},
  definitions:{'custom-pet':{name:'Custom',label:'Custom pet',kind:'image',asset:'fixture.png'}},normalizePreference:value=>value,
  resolveStoredPreference:(stored,explicit)=>explicit?'no-pet':stored||'no-pet'};
const state=await import('./marvis/static/js/state.js');
assert.equal(state.defaultPetPreference,'no-pet');
assert.deepEqual([state.petPreferenceStorageKey,state.explicitPetNoneStorageKey,state.petPositionStorageKey],
  ['pick-key','none-key','position-key']);
const {createPetFixture}=await import('./tests/js/pet-controller-fixture.mjs');
const {controller,storage,reads,writes,pet}=await createPetFixture(taskSession);
storage.set('pick-key','custom-pet');
controller.restorePetPreference();assert.deepEqual(reads,['pick-key','none-key']);
assert.equal(controller.getPreference(),'custom-pet');assert.equal(pet.dataset.petId,'custom-pet');assert.deepEqual(writes,[]);
storage.set('none-key','1');controller.restorePetPreference();
assert.equal(controller.getPreference(),'no-pet');assert.equal(pet.classList.contains('hidden'),true);
assert.deepEqual(writes,[['pick-key','no-pet']]);
''')
