"""F13 behavior replacements: drive production functions and observe effects."""

from tests.test_frontend_scroll_signature_behaviour import run_node
from tests.test_frontend_task_session import PLAN_HARNESS
from tests.test_frontend_task_session import run_node as run_session_node


def test_agent_message_cursor_respects_optimistic_streaming_and_report_draft_state():
    run_node(r'''
import {createAgentMessageReader} from './marvis/static/js/agent-message-reader.js';
const req=taskSession.requests,urls=[];
taskSession.selectTask({id:'task-1',task_type:'modeling',run_mode:'agent'});
const set=messages=>taskSession.replaceMessages(req.capture(),messages);
let response={incremental:false,messages:[]},renders=0;
const {loadAgentMessages}=createAgentMessageReader({
  taskSession,taskInitialRerunIds:new Map(),workbenchTaskId:()=>taskSession.taskId,
  isWorkbenchTaskId:id=>id===taskSession.taskId,findTaskInCache:()=>taskSession.task,
  selectedTaskIsAgentMode:()=>true,taskUsesPlanRail:()=>true,
  renderAgentConversation:()=>{renders++;},api:async url=>{urls.push(url);return response;}
});
const stable={id:'message / 1',role:'assistant',metadata:{}};
const full='api/tasks/task-1/agent/messages',incremental=full+'?after_id=message%20%2F%201';
for(const [messages, options] of [
  [[],{}],[[stable],{preserveOptimistic:true}],
  ...['optimistic','streaming'].map(key=>[[{...stable,metadata:{[key]:true}}],{}]),
  [[{...stable,stage:'word_conclusion_draft',metadata:{draft_values:{'TEXT:summary':'待确认'}}}],{}],
]){
  set(messages);await loadAgentMessages('task-1',options);assert.equal(urls.at(-1),full);
}
set([stable]);renders=0;
response={incremental:true,messages:[stable,{id:'second',role:'assistant',metadata:{}}]};
await loadAgentMessages('task-1');
assert.equal(urls.at(-1),incremental);assert.equal(renders,1);
assert.deepEqual(taskSession.messages.map(m=>m.id),['message / 1','second']);
await loadAgentMessages('task-1');assert.equal(renders,1);
set([{...stable,metadata:{streaming:true}}]);
response={incremental:false,messages:[{id:'final',role:'assistant',metadata:{}}]};
await loadAgentMessages('task-1');assert.equal(urls.at(-1),full);
assert.deepEqual(taskSession.messages.map(m=>m.id),['final']);
''')


def test_plan_read_failure_is_visible_and_retry_replaces_it_with_authoritative_empty_state():
    run_session_node(PLAN_HARNESS + r'''
controller.resetFetchThrottle();
const pending=controller.maybeFetchPlan();
calls.at(-1).reject(new Error('network unavailable'));
await pending;
controller.render({force:true,renderSignatures:{}});
const failed=elements.get('workflowStepper').innerHTML;
assert.match(failed,/计划没有加载出来/);
assert.match(failed,/data-plan-rail-retry/);
assert.doesNotMatch(failed,/上次缓存|skeleton/);
controller.resetFetchThrottle();
const recovered=controller.maybeFetchPlan();
calls.at(-1).resolve({plans:[]});await recovered;
controller.render({force:true,renderSignatures:{}});
assert.doesNotMatch(elements.get('workflowStepper').innerHTML,/计划没有加载出来|skeleton/);
assert.equal(session.plan,null);
''')


def test_composer_model_options_keep_existing_nodes_and_focused_choice_during_poll():
    run_node(r"""
const {createComposerPreferencesFixture}=await import('./tests/js/composer-preferences-fixture.mjs');
const {controller,preferences,elements,settings}=createComposerPreferencesFixture(taskSession,{settings:{default_model_id:'a',enabled_models:[{model_id:'a'},{model_id:'b'}]}});
preferences.modelId='b';const select=elements.agentModelSelect,configure=elements.configureAgentModelButton;
controller.renderAgentModelOptions();const original=[...select.options];
assert.equal(select.writes,1);assert.equal(select.value,'b');assert.equal(configure.hidden,true);
controller.renderAgentModelOptions();assert.equal(select.writes,1);assert.equal(select.options[0],original[0]);
document.activeElement=select;select.value='a';controller.renderAgentModelOptions();
assert.equal(select.value,'a','polling cannot replace a selection while it has focus');
document.activeElement=null;controller.renderAgentModelOptions();assert.equal(select.value,'b');
settings.enabled_models=[{model_id:'a'}];controller.renderAgentModelOptions();
assert.equal(select.writes,2);assert.equal(select.value,'a','disabled saved model falls back to an enabled model');
settings.default_model_id='also-disabled';settings.enabled_models=[{model_id:'a'},{model_id:'c'}];controller.renderAgentModelOptions();
assert.equal(select.value,'a','an unavailable default falls back to the first enabled choice');
preferences.modelId='c';controller.renderAgentModelOptions();assert.equal(select.value,'c');
settings.enabled_models=[];controller.renderAgentModelOptions();
assert.equal(select.disabled,true);assert.equal(configure.hidden,false);assert.equal(select.options[0].value,'');
""")

def test_task_labels_and_acceptance_chips_use_current_task_values():
    run_node(r'''
import {formatValidationBatchTaskName} from './marvis/static/js/validation-batch.js';
import {taskDisplayName} from './marvis/static/js/task-labels.js';
assert.equal(taskDisplayName({model_name:' 用户模型 ',model_version:''}),'用户模型');
assert.equal(taskDisplayName({model_name:'用户模型',model_version:'v2'}),'用户模型 · v2');
assert.equal(taskDisplayName({task_type:'validation_batch',created_at:'2026-11-04',item_count:3}),formatValidationBatchTaskName('2026-11-04',3));
const {createComposerPreferencesFixture}=await import('./tests/js/composer-preferences-fixture.mjs');
const {controller,preferences,elements}=createComposerPreferencesFixture(taskSession);
const select=elements.agentAcceptanceModeSelect,chip=select.chip,option=select.querySelector('auto_accept');
preferences.acceptanceMode='auto_accept';
for(const [type,label] of [['data_join','自动拼接'],['feature_analysis','自动分析'],['modeling','自动建模'],['portfolio','自动组合分析'],['validation','自动审查']]) {
  taskSession.selectTask({id:type,task_type:type});controller.renderAgentAcceptanceModePreference();
  assert.equal(option.textContent,label);assert.equal(chip.dataset.acceptanceMode,'auto_accept');
}
const planRailController={planStep:(meta,id)=>{assert.equal(id,'validation');return {phase:'登记阶段',title:'原始步骤'};}};
const {createAgentMessageLabels}=await import('./marvis/static/js/agent-message-labels.js');
const {agentMessageMetaLabel}=createAgentMessageLabels({taskSession,planRailController,getValidatorAliases:()=>({})});
assert.equal(agentMessageMetaLabel({metadata:{step_id:'s',run_seq:2}}),'Agent · 登记阶段 · 原始步骤 · 第 2 轮');
assert.equal(agentMessageMetaLabel({metadata:{phase:'用户阶段',step_title:'用户步骤',run_seq:0}}),'Agent · 用户阶段 · 用户步骤');
''')


def test_batch_count_refresh_preserves_duplicate_sequence_and_shared_task_name():
    run_node(r'''
import {formatValidationBatchTaskName} from './marvis/static/js/validation-batch.js';
import {taskDisplayName} from './marvis/static/js/task-labels.js';
const selectedTaskIsValidationBatch=()=>true;
const renderCurrentTask=()=>{},renderTaskList=()=>{};
taskSession.selectTask({id:'batch',task_type:'validation_batch',created_at:'2026-11-04',
  model_name:'2026-11-04 模型验证批次 (1个模型) · 2',item_count:1});
const {createTaskListCache}=await import('./marvis/static/js/task-list-cache.js');
const {stampValidationBatchItemCount,getTasks}=createTaskListCache({taskSession,taskDisplayName,selectedTaskIsValidationBatch,renderCurrentTask,renderTaskList});
getTasks().push(taskSession.task);
stampValidationBatchItemCount(3);
assert.equal(taskSession.task.model_name,'2026-11-04 模型验证批次 (3个模型) · 2');
assert.equal(getTasks()[0].model_name,taskSession.task.model_name);
assert.equal(taskDisplayName(getTasks()[0]),taskSession.task.model_name);
''')


def test_pet_reaction_expiry_cannot_reset_a_newer_task_reaction():
    run_node(r'''
const {createPetFixture}=await import('./tests/js/pet-controller-fixture.mjs');
const {controller,pet,timers}=await createPetFixture(taskSession);
controller.applyPetPreference('naitang',{persist:false});
taskSession.selectTask({id:'a',status:'succeeded',updated_at:'one'});
controller.renderPetState();assert.equal(pet.dataset.petMood,'success');assert.equal(timers.length,1);assert.equal(timers[0].delay,6500);
controller.renderPetState();assert.equal(pet.dataset.petMood,'success');assert.equal(timers.length,1);
taskSession.refreshTask({id:'a',status:'succeeded',updated_at:'two'});controller.renderPetState();
timers[0].callback();assert.equal(pet.dataset.petMood,'success','an earlier timer cannot clear a newer reaction');
timers[1].callback();assert.equal(pet.dataset.petMood,'idle');
taskSession.refreshTask({id:'a',status:'running'});controller.renderPetState();assert.equal(pet.dataset.petMood,'running');
''')


def test_pet_restore_uses_workspace_offset_and_clamps_stale_coordinates():
    run_node(r'''
const {createPetFixture}=await import('./tests/js/pet-controller-fixture.mjs');
const {controller,state,storage,properties,pet}=await createPetFixture(taskSession);
const key=state.petPositionStorageKey;
storage.set(key,JSON.stringify({left:-999,top:9999,workspaceOffsetLeft:-999}));
controller.restorePetPosition();
assert.deepEqual(JSON.parse(storage.get(key)),{left:234,top:870,workspaceOffsetLeft:14});
assert.equal(properties['--pet-offset-left'],'14px');assert.equal(pet.style.left,'');assert.equal(pet.style.top,'870px');
storage.set(key,JSON.stringify({left:999,top:50,workspaceOffsetLeft:100}));controller.restorePetPosition();
assert.equal(JSON.parse(storage.get(key)).left,320,'saved workspace offset takes precedence over obsolete absolute left');
storage.set(key,'malformed');assert.doesNotThrow(()=>controller.restorePetPosition());
''')


def test_composer_preferences_persist_by_task_and_preserve_sibling_updates():
    run_node(r"""
const {createComposerPreferencesFixture}=await import('./tests/js/composer-preferences-fixture.mjs');
const {agentComposerPreferenceStorageKey:globalKey,agentTaskComposerStorageKey:taskKey}=await import('./marvis/static/js/state.js');
const storage=new Map([[globalKey,JSON.stringify({model_id:'seed',effort:'low',acceptance_mode:'normal'})]]);
const {preferences}=createComposerPreferencesFixture(taskSession,{storage});
const state=()=>[preferences.modelId,preferences.effort,preferences.acceptanceMode];
taskSession.selectTask({id:'a'});preferences.applyAgentTaskComposerPreferences('a');
assert.deepEqual(state(),['seed','low','normal']);
preferences.persistCurrentAgentComposerPreference({model_id:'A',effort:'medium',acceptance_mode:'auto_accept'});
storage.set(taskKey,JSON.stringify({...JSON.parse(storage.get(taskKey)),b:{model_id:'B',effort:'high'}}));
preferences.persistCurrentAgentComposerPreference({effort:'low'});
preferences.applyAgentTaskComposerPreferences('b');assert.deepEqual(state(),['B','high','normal']);
preferences.applyAgentTaskComposerPreferences('a');assert.deepEqual(state(),['A','low','auto_accept']);
preferences.resetAgentComposerToGlobalDefaults();assert.deepEqual(state(),['seed','low','normal']);
assert.equal(JSON.parse(storage.get(globalKey)).model_id,'seed');
storage.set(taskKey,'broken json');storage.set(globalKey,'broken json');
const fresh=createComposerPreferencesFixture(taskSession,{storage}).preferences;
fresh.applyAgentTaskComposerPreferences('a');assert.deepEqual([fresh.modelId,fresh.effort,fresh.acceptanceMode],['','high','normal']);
""")

def test_status_snapshots_keep_stage_detail_and_failures_do_not_clear_success():
    run_node(r'''
const {createActionFeedbackFixture}=await import('./tests/js/action-feedback-fixture.mjs');
const {controller,status,rendered,writes}=await createActionFeedbackFixture(taskSession);
const {taskActionStatusSnapshot}=status;
const {setTaskFailureActionStatus}=controller;
for(const [status,kind,detail] of [['created','info','等待材料识别'],['scanned','success','下一步：PMML打分测试'],['running','busy','PMML解析与全量评分'],['executed','success','下一步：模型效果'],['computing_metrics','busy','模型效果、稳定性与压力测试'],['writing_artifacts','success','下一步：报告输出'],['succeeded','success','已完成：材料识别、PMML打分、模型验证与报告输出'],['review_required','review','等待人工复核']]){
 const snapshot=taskActionStatusSnapshot({status,validation_workflow_version:2});assert.equal(snapshot.kind,kind);assert.ok(snapshot.detail.includes(detail));
}
assert.equal(taskActionStatusSnapshot({status:'writing_artifacts',active_job_kind:'report'}).kind,'busy');
assert.equal(taskActionStatusSnapshot({status:'running',validation_workflow_version:1}).detail,'当前步骤：执行 Notebook 与分数一致性验证。');
assert.equal(setTaskFailureActionStatus({status:'succeeded'}),false);assert.equal(writes.length,0);
setTaskFailureActionStatus({status:'failed',failure_stage:'metrics',status_message:'bad input: 用户字段'});
assert.equal(rendered().detailHtml,'<span>模型效果&amp;稳定性验证失败。</span> · <span>bad input: 用户字段</span>');
assert.equal(rendered().role,'alert');
taskSession.selectTask({id:'task',status:'review_required'});setTaskFailureActionStatus();assert.equal(rendered().tone,'review');
''')


def test_create_flow_routes_manual_scan_agent_composer_and_preserves_typed_goal():
    run_node(r'''
import { createTaskSelection, createTaskStarter } from './marvis/static/js/task-creation.js';
let task={id:'a',task_type:'validation',run_mode:'manual'};
const button={dataset:{}}, input={value:'', focus:()=>calls.push('focus')};
const $=id=>id==='agentComposerInput' ? input : id==='createTaskButton' ? button : null;
const createTaskDialog={activeTaskType:()=>task.task_type, async createTask(){calls.push('create'); return task;}};
const panel={selectTask(){}}, noop=()=>{};
const common={$,createTaskDialog,taskTypeDefinition:()=>({initialGoal:'先分析模型',label:'建模'}),usesAgentValidationWorkbench:()=>false,setCreateStatus:noop};
const createTask=createTaskSelection({...common,homeComposer:{reset:noop},setSelectedTask:value=>taskSession.selectTask(value),
  rememberSelectedTaskId:noop, renderStoredStateSummaries:noop, strategyCandidateLabController:panel,
  strategyHistoryMappingPanel:panel,dataHistoryMappingPanel:panel,refreshTasks:noop,reloadDataWorkspace:noop,
  loadReportFields:noop,closeTaskDialog:noop,autoGrowComposerInput:noop,updateAgentSendDisabled:noop});
const start=createTaskStarter({...common,taskSession,createTask,ensureValidationMaterialSelection:async value=>value,
  setActionStatus:(...args)=>calls.push(['status',...args]),claimBusy:()=>({id:'busy'}),releaseBusy:()=>calls.push('released'),
  scanCurrentTask:async()=>calls.push('scan'),loadTaskEvidence:async id=>calls.push(['evidence',id]),
  loadAgentMessages:async id=>calls.push(['messages',id]),renderAll:()=>calls.push('render'),
  taskUsesPlanRail:value=>value.task_type!=='validation',sendFirstAgentMessage:async()=>false,
  dispatchDriverStart:async id=>calls.push(['driver',id])});
await start();assert.ok(calls.indexOf('create')<calls.indexOf('scan'));assert.ok(calls.indexOf('scan')<calls.findIndex(x=>Array.isArray(x)&&x[0]==='evidence'));assert.equal(button.disabled,false);
calls.length=0;task={id:'b',task_type:'modeling',run_mode:'agent'};
await start();assert.equal(input.value,'先分析模型');
input.value='用户目标';await start();assert.equal(input.value,'用户目标');
assert.ok(calls.includes('focus'));assert.ok(!calls.includes('scan'));assert.ok(!calls.some(x=>Array.isArray(x)&&x[0]==='driver'));
calls.length=0;task={id:'c',task_type:'modeling',run_mode:'manual'};
await start();assert.ok(calls.some(x=>Array.isArray(x)&&x[0]==='driver'&&x[1]==='c'));assert.ok(!calls.includes('scan'));
''')


def test_initialization_reveals_before_hydration_and_awaits_each_context_panel_once():
    run_node(r'''
const uiLanguageReady=Promise.resolve(),brandingReady=Promise.resolve(),taskRequests=taskSession.requests;
const refreshTasks=async()=>{calls.push('refresh');taskSession.selectTask({id:'saved',task_type:'strategy'});};
const reloadDataWorkspace=async id=>calls.push(['workspace',id]);
const validationBatchPanelController={selectTask:async task=>calls.push(['batch',task.id]),focusRequestedItem:()=>calls.push('focus')};
const strategyCandidateLabController={selectTask:async task=>calls.push(['lab',task.id])};
const strategyHistoryMappingPanel={selectTask:async()=>{}};
const renderStoredStateSummaries=()=>calls.push('stored');const loadReportFields=async()=>calls.push('fields');
const loadTaskEvidence=async()=>calls.push('evidence'),loadAgentMessages=async(id,options)=>{assert.equal(options.preserveOptimistic,true);calls.push('messages');};
const renderAll=()=>calls.push('render'),restoreResultScrollPositionAfterRender=async id=>calls.push(['scroll',id]);
const finishAppBoot=()=>calls.push('boot'),maybeResumeAgentValidationBatch=()=>calls.push('resume');
const setActionStatus=()=>{throw new Error('unexpected initialization error');},setCreateStatus=()=>{};
const {initializeApp}=await import('./marvis/static/js/workbench-startup.js');
await initializeApp({uiLanguageReady,brandingReady,taskSession,refreshTasks,renderAll,reloadDataWorkspace,
  validationBatchPanelController,strategyCandidateLabController,strategyHistoryMappingPanel,
  dataHistoryMappingPanel:{selectTask:async()=>{}},renderStoredStateSummaries,loadReportFields,loadTaskEvidence,loadAgentMessages,
  restoreResultScrollPositionAfterRender,finishAppBoot,maybeResumeAgentValidationBatch});
assert.equal(calls[0],'refresh');assert.deepEqual(calls.filter(x=>Array.isArray(x)&&x[0]==='lab'),[['lab','saved']]);
assert.ok(calls.indexOf('render')<calls.indexOf('evidence'));assert.ok(calls.indexOf('boot')<calls.indexOf('evidence'));
assert.ok(calls.indexOf('evidence')<calls.indexOf('messages'));assert.ok(calls.indexOf('messages')<calls.lastIndexOf('render'));assert.equal(calls.at(-1),'resume');
''')


def test_selection_restore_uses_saved_identity_and_same_task_keeps_live_state():
    run_node(r'''
const taskRequests=taskSession.requests;const taskCache=[{id:'a',task_type:'modeling'},{id:'saved',task_type:'modeling'}];
let saved='saved';
globalThis.localStorage={getItem:()=>saved,setItem:(_key,id)=>{saved=id;},removeItem:()=>{saved=null;}};
const {createTaskSelectionCache}=await import('./marvis/static/js/task-selection-cache.js');
const setSelectedTask=task=>taskSession.selectTask(task);const applyAgentTaskComposerPreferences=id=>calls.push(['preferences',id]);
const prepareResultScrollRestoreForTask=id=>calls.push(['restore',id]);
const {rememberSelectedTaskId,syncSelectedTaskFromCache}=createTaskSelectionCache({
  taskSession,getTasks:()=>taskCache,selectedTaskStorageKey:'selected',getDeepLink:()=>({taskId:'',itemId:''}),
  initialTaskDeepLink:{taskId:'',itemId:''},taskHistory:{sync(){}},applyAgentTaskComposerPreferences,prepareResultScrollRestoreForTask,
});
syncSelectedTaskFromCache();assert.equal(taskSession.taskId,'saved');assert.deepEqual(calls,[['preferences','saved'],['restore','saved']]);
const visit=taskRequests.capture();taskSession.panels.metrics.values={ks:0.4};
const rememberResultScrollPosition=()=>{},renderCurrentTask=()=>{},renderTaskList=()=>{};
const validationBatchPanelController={selectTask:()=>calls.push('batch')};
const strategyCandidateLabController={renderAvailability:()=>{},refresh:()=>{}};
const labelingSetupPanel={renderAvailability:()=>{}},portfolioSetupPanel=labelingSetupPanel,workflowInspectors=labelingSetupPanel;
const {createWorkbenchTaskSelection}=await import('./marvis/static/js/workbench-task-selection.js');
const {selectTask}=createWorkbenchTaskSelection({taskSession,rememberResultScrollPosition,rememberSelectedTaskId,
  validationBatchPanelController,strategyCandidateLabController,renderCurrentSelection:()=>calls.push('current')});
selectTask({...taskCache[1],status:'executed'});assert.deepEqual(calls.slice(-2),['batch','current']);
assert.equal(taskRequests.current(visit),true);assert.equal(taskSession.task.status,'executed');assert.deepEqual(taskSession.panels.metrics.values,{ks:0.4});
taskSession.selectTask(null);saved='missing';syncSelectedTaskFromCache();assert.equal(taskSession.taskId,null);assert.equal(saved,null);
taskSession.selectTask(null);saved=null;syncSelectedTaskFromCache();assert.equal(taskSession.taskId,null,'never pick the first unrelated cached task');
''')


def test_result_dataset_download_requires_exact_task_and_complete_provenance():
    run_node(r'''
import {createConversationArtifacts} from './marvis/static/js/conversation-artifacts.js';
const {agentMessageResultDatasetHtml}=createConversationArtifacts({taskSession});
window.location={origin:'http://localhost',href:'http://localhost/'};
taskSession.selectTask({id:'task'});
const make=url=>({metadata:{result_dataset:{dataset_id:'ds',download_url:url,title:'<unsafe>'}}});
const url='/api/tasks/task/datasets/ds/download?plan_id=p&step_id=s&output_ref=o&expected_content_hash=hash';
const html=agentMessageResultDatasetHtml(make(url));assert.ok(html.includes('data-result-dataset-download'));assert.ok(html.includes('&lt;unsafe&gt;'));assert.ok(html.includes('expected_content_hash=hash'));
for(const invalid of [url.replace('task/datasets','other/datasets'),url.replace('ds/download','other/download'),url.replace('expected_content_hash=','missing='),'https://evil.invalid'+url,'javascript:alert(1)']) assert.equal(agentMessageResultDatasetHtml(make(invalid)),'');
''')


def test_execution_environment_reads_saves_and_reverts_failed_optimistic_selection():
    run_node(r'''
await import('./marvis/static/js/pet_catalog.js');
const {createExecutionEnvironmentController}=await import('./marvis/static/js/execution-environment.js');
const {defaultExecutionEnvironment}=await import('./marvis/static/js/state.js');
const classes=new Set();
const list={children:[],classList:{add:value=>classes.add(value),remove:value=>classes.delete(value)},
  appendChild(value){this.children.push(value);},querySelector:()=>null,querySelectorAll:()=>[],
  set innerHTML(value){assert.equal(value,'');this.children=[];}};
const status={},memory={},network={},summary={};
const $=id=>({executionEnvironmentList:list,executionEnvironmentStatus:status,notebookMemoryLimitInput:memory,notebookNetworkModeSelect:network,openGovernanceSettingsButton:summary}[id]||null);
globalThis.document={createElement:()=>({dataset:{},setAttribute(){}}),activeElement:null};
let fail=false;const api=async(url,options)=>{calls.push(['api',url,options]);if(fail)throw new Error('保存失败');return {settings:{execution_mode:'conda_env',kernel_name:'',conda_env_name:'py_313'},options:[{execution_mode:'conda_env',conda_env_name:'py_313',id:'env',label:'py_313'}],validation:{ok:true}};};
const controller=createExecutionEnvironmentController({$,api,onSaved:async()=>calls.push('saved')});
await controller.loadExecutionEnvironmentSettings();assert.equal(calls[0][1],'/api/settings/execution-environment/options');assert.equal(controller.getSettings().conda_env_name,'py_313');
assert.equal(list.children.length,1);assert.match(summary.title,/py_313/);
await controller.saveExecutionEnvironmentSettings({execution_mode:'python_executable',python_executable:'/usr/bin/python3'});
const request=calls.find(x=>Array.isArray(x)&&x[0]==='api'&&x[2]?.method==='PUT');
assert.equal(request[1],'/api/settings/execution-environment');assert.deepEqual(JSON.parse(request[2].body),{...defaultExecutionEnvironment,execution_mode:'python_executable',python_executable:'/usr/bin/python3'});assert.ok(calls.includes('saved'));assert.equal(classes.size,0);
calls.length=0;fail=true;await controller.saveExecutionEnvironmentSettings({execution_mode:'conda_env',conda_env_name:'failed-choice'});
assert.equal(controller.getSettings().conda_env_name,'py_313');assert.equal(list.children.length,1);assert.equal(status.className,'status error');assert.equal(status.textContent,'保存失败');assert.equal(classes.size,0);
controller.mergeSettings({worker_isolation_mode:'isolated'});assert.equal(controller.getSettings().worker_isolation_mode,'isolated');
''')


def test_api_requests_stay_below_mount_and_multipart_keeps_browser_content_type():
    run_node(r'''
globalThis.document={baseURI:'https://marvis.test/proxy/9000/',querySelector:()=>null,documentElement:{lang:'zh'}};
const {api}=await import('./marvis/static/js/api.js');
globalThis.fetch=async(url,options)=>{calls.push({url,options});return {ok:true,status:200,json:async()=>({ok:true})};};
await api('/api/tasks',{method:'POST',body:JSON.stringify({name:'user'})});
assert.equal(calls[0].url,'https://marvis.test/proxy/9000/api/tasks');assert.equal(calls[0].options.headers['Content-Type'],'application/json');
const form=new FormData();form.append('files',new Blob(['x']),'data.csv');await api('api/material-uploads',{method:'POST',body:form});
assert.equal(calls[1].url,'https://marvis.test/proxy/9000/api/material-uploads');assert.equal(calls[1].options.body,form);assert.equal(calls[1].options.headers['Content-Type'],undefined);
await assert.rejects(api('//evil.invalid/api'),/invalid API endpoint/);assert.equal(calls.length,2);
''')


def test_trend_renderer_generates_local_svg_and_escapes_untrusted_labels():
    run_node(r'''
const {renderTrendTable}=await import('./marvis/static/js/metric-tables.js');
const html=renderTrendTable({headers:['月份','KS'],rows:[['<script>x</script>',0.1],['2026-02',0.5]],column_specs:[{kind:'text'},{kind:'number'}]});
assert.ok(html.includes('<svg'));assert.ok(!html.includes('<script>'));assert.ok(html.includes('&lt;script&gt;'));
''')


def test_task_switch_clears_typing_cancels_old_follow_frame_and_loads_new_evidence():
    run_node(r'''
const taskRequests=taskSession.requests;taskSession.selectTask({id:'a'});
const { createScrollFixture } = await import("./tests/js/result-scroll-fixture.mjs");
const view = createScrollFixture(taskSession);
view.controller.requestAgentConversationScrollToLatest();
const {prepareResultScrollRestoreForTask} = view.controller;
const { createAgentTyping } = await import('./marvis/static/js/agent-typing.js');
window.setTimeout=()=>9;
window.clearTimeout=id=>calls.push(['clearTimer',id]);
const typing=createAgentTyping({taskSession,onTick(){}});
const { resetAgentTypingState }=typing;
typing.agentVisibleContent({id:'old',role:'assistant',content:'old reply',metadata:{streaming:true}});
assert.equal(typing.isTyping('old'),true);
const rememberResultScrollPosition=()=>{},rememberSelectedTaskId=()=>{},applyAgentTaskComposerPreferences=()=>{};
const setSelectedTask=value=>taskSession.selectTask(value),invalidateAgentBatchAutoRun=()=>{};
const beginTaskContentLoad=()=>{},ensureActiveTaskProgressPolling=()=>{},renderMetricPreview=()=>{},renderStoredStateSummaries=()=>{};
const validationBatchPanelController={selectTask:async()=>{},focusRequestedItem:()=>{}};
const strategyCandidateLabController={selectTask:async()=>{}};const strategyHistoryMappingPanel={selectTask:async()=>{}};
const pending=[];const runAction=callback=>pending.push(callback());const renderTaskList=()=>{},usesAgentValidationWorkbench=()=>false;
const loadTaskEvidence=async id=>calls.push(['evidence',id]),loadReportFields=async()=>{},loadAgentMessages=async()=>{};
const renderAll=()=>{},restoreResultScrollPositionAfterRender=async()=>{},finishTaskContentLoad=()=>{},maybeResumeAgentValidationBatch=()=>{};
const {createWorkbenchTaskSelection}=await import('./marvis/static/js/workbench-task-selection.js');
const {selectTask}=createWorkbenchTaskSelection({
  taskSession,rememberResultScrollPosition,rememberSelectedTaskId,validationBatchPanelController,
  strategyCandidateLabController,strategyHistoryMappingPanel,dataHistoryMappingPanel:{selectTask(){}},
  resetAgentTypingState,invalidateAgentBatchAutoRun,setSelectedTask,applyAgentTaskComposerPreferences,
  beginTaskContentLoad,prepareResultScrollRestoreForTask,ensureActiveTaskProgressPolling,renderMetricPreview,
  renderStoredStateSummaries,renderTaskList,usesAgentValidationWorkbench,loadTaskEvidence,loadReportFields,
  loadAgentMessages,renderAll,restoreResultScrollPositionAfterRender,finishTaskContentLoad,maybeResumeAgentValidationBatch,runAction,
});
selectTask({id:'b'});await Promise.all(pending);
assert.equal(taskSession.taskId,'b');assert.deepEqual(view.cancelled,[1]);
assert.deepEqual(typing.signature(),[]);assert.equal(taskSession.panels.scroll.pendingRestoreTaskId,'b');
assert.deepEqual(calls,[['clearTimer',9],['evidence','b']]);
''')


def test_manual_history_omits_overview_and_recovery_controls_follow_messages():
    run_node(r'''
const {driverManualAnalysisHtml}=await import('./marvis/static/js/v2/driver_manual_analysis.js');
const html=driverManualAnalysisHtml([{id:'o',role:'assistant',content:'OVER',metadata:{kind:'overview'}},{id:'p',role:'assistant',content:'PLAN',metadata:{kind:'plan_overview'}},{id:'ok',role:'assistant',content:'RESULT',metadata:{}}],{renderAgentMarkdown:value=>`<p>${value}</p>`});
assert.ok(!html.includes('OVER'));assert.ok(!html.includes('PLAN'));assert.ok(html.includes('RESULT'));
const {agentPersistentTimelineElementIds}=await import('./marvis/static/js/agent-evidence-timeline.js');
const order=agentPersistentTimelineElementIds();assert.ok(order.indexOf('agentConversationPanel')<order.indexOf('planRetryPanel'));assert.ok(order.indexOf('planRetryPanel')<order.indexOf('planDriverActions'));
''')


def test_agent_dispatch_requires_task_identity_before_request_or_busy_claim():
    run_node(r'''
const claimBusy=()=>{throw new Error('must not claim without a task');};
const {createAgentValidationConversation}=await import('./marvis/static/js/agent-validation-conversation.js');
const {requireTaskId}=await import('./marvis/static/js/workbench-actions.js');
const {dispatchAgentValidation}=createAgentValidationConversation({taskSession,claimBusy,requireTaskId});
await assert.rejects(dispatchAgentValidation('  '),/Agent 初始化缺少任务 ID/);
assert.equal(requireTaskId(' task '),'task');
''')


def test_agent_wait_keeps_busy_lease_until_job_and_message_stream_settle():
    run_node(r'''
const taskRequests=taskSession.requests;taskSession.selectTask({id:'a'});
const claimBusy=()=>({id:'lease'}),releaseBusy=()=>calls.push('release');
const isWorkbenchTaskId=id=>id==='a',setActionStatus=(...args)=>calls.push(['status',...args]);
let finish;const completion=new Promise(resolve=>{finish=resolve;});
const pollValidationProgress=(statuses,id,options)=>{assert.equal(id,'a');assert.ok(statuses.has('executed'));assert.deepEqual(options,{stopping:true,settleWhenServerIdle:true});return completion;};
const pollAgentMessagesUntilSettled=async(_id,promise)=>{await promise;calls.push('stream');};
const loadAgentMessages=async()=>calls.push('messages'),loadReportFields=async()=>calls.push('fields');
const {createAgentValidationConversation}=await import('./marvis/static/js/agent-validation-conversation.js');
const {waitForAgentValidation}=createAgentValidationConversation({taskSession,taskRequests,claimBusy,releaseBusy,
 isWorkbenchTaskId,setActionStatus,pollValidationProgress,pollAgentMessagesUntilSettled,loadAgentMessages,loadReportFields});
const wait=waitForAgentValidation('a',{stopping:true});await Promise.resolve();assert.ok(!calls.includes('release'));
finish({id:'a',status:'executed',active_job_kind:null});await wait;
assert.equal(calls.at(-1),'release');assert.ok(calls.indexOf('stream')<calls.indexOf('messages'));assert.ok(calls.some(item=>Array.isArray(item)&&item[2]==='stopped'));
''')


def test_scan_and_report_visibility_follow_current_workflow_and_real_evidence():
    run_node(r'''
const classes=new Set(['empty']);const hidden=new Set();const attributes={};
const elements={scanSummary:{textContent:'',classList:{contains:value=>classes.has(value)}},scanSection:{classList:{add:value=>hidden.add(value),remove:value=>hidden.delete(value),toggle:(value,on)=>on?hidden.add(value):hidden.delete(value)}},reportSection:{setAttribute:(name,value)=>attributes[name]=value},agentReportLeadMessages:{children:[]},agentReportMessages:{children:[]}};
const $=id=>elements[id];const workbenchTask=()=>taskSession.task;
const taskUsesPlanRail=task=>task.task_type==='modeling',selectedTaskIsAgentMode=task=>task.run_mode==='agent';
const {createValidationEvidencePresenter}=await import('./marvis/static/js/validation-evidence.js');
const {updateAgentScanSectionVisibility,updateAgentReportSectionVisibility}=
  createValidationEvidencePresenter({$,taskSession,workbenchTask,taskUsesPlanRail,selectedTaskIsAgentMode});
taskSession.selectTask({id:'a',task_type:'validation',run_mode:'agent'});updateAgentScanSectionVisibility();assert.ok(hidden.has('hidden'));
elements.scanSummary.textContent='已识别用户材料';classes.clear();updateAgentScanSectionVisibility();assert.ok(!hidden.has('hidden'));
taskSession.selectTask({id:'b',task_type:'modeling',run_mode:'manual'});updateAgentScanSectionVisibility();assert.ok(hidden.has('hidden'));
taskSession.selectTask({id:'c',task_type:'validation',run_mode:'manual'});updateAgentScanSectionVisibility();assert.ok(!hidden.has('hidden'));
updateAgentReportSectionVisibility();assert.equal(attributes['aria-hidden'],'true');elements.agentReportMessages.children.push({});updateAgentReportSectionVisibility();assert.equal(attributes['aria-hidden'],'false');
''')
