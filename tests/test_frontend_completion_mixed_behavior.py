"""Business interactions previously mixed into HTML/CSS source-contract tests."""

from tests.test_frontend_completion_behavior import _run


def test_quick_reply_click_uses_composer_send_and_structured_metadata_marks_results():
    _run(r'''
import {agentMessageIsResult} from './marvis/static/js/agent-message-labels.js';
const {taskComposerFixture}=await import('./tests/js/task-composer-fixture.mjs');
taskSession.selectTask({id:'task'});let stop=false;
const startAgentValidation=()=>{};
const {input,click}=taskComposerFixture({taskSession, taskBusyAction:()=>stop?'agent':'',workbenchTaskId:()=> 'child',
  startAgentValidation,runAction:(action,options)=>calls.push([action,options])});
click({agentQuickReply:'  继续验证  '});assert.equal(input.value,'继续验证');
assert.equal(calls[0][0],startAgentValidation);assert.equal(calls[0][1].taskId,'child');
stop=true;input.value='用户输入';click({agentQuickReply:'继续验证'});assert.equal(calls.length,1);assert.equal(input.value,'用户输入');
const hasReportDraftValues=value=>Boolean(value&&Object.keys(value).length);
assert.equal(agentMessageIsResult({role:'assistant',content:'报告已生成',metadata:{}}),false);
assert.equal(agentMessageIsResult({role:'assistant',metadata:{tables:[{}]}}),true);
assert.equal(agentMessageIsResult({role:'user',metadata:{tables:[{}]}}),false);
assert.equal(agentMessageIsResult({role:'assistant',stage:'word_conclusion_draft',metadata:{draft_values:{x:'y'}}}),true);
''')


def test_both_app_render_paths_refresh_labeling_portfolio_and_candidate_visibility():
    _run(r'''
const {createWorkbenchRenderer}=await import('./marvis/static/js/workbench-render.js');
const record=name=>()=>calls.push(name);
const force=name=>options=>calls.push([name,options?.force??false]);
const available=name=>({renderAvailability:record(name)}), panel=name=>({render:record(name)});
const {renderAll,renderChangedValidationViews}=createWorkbenchRenderer({
  taskSession,renderCurrentTask:force('header'),validationBatchPanelController:{renderVisibility:record('batch')},
  renderReproducibilitySectionVisibility:record('repro'),renderMetricSectionVisibility:record('metric'),
  renderWorkflowStepper:force('steps'),renderTaskList:record('list'),renderSettingsState:record('settings'),
  renderAgentConversation:record('conversation'),strategyCandidateLabController:available('candidate'),
  labelingSetupPanel:available('labeling'),portfolioSetupPanel:available('portfolio'),workflowInspectors:available('inspectors'),
  historicalReplayController:panel('replay'),riskContextPanel:panel('risk'),institutionAdapterPanel:panel('institution'),
  operationsExtensionsPanel:panel('operations'),collectionWorkspaceController:panel('collection'),renderPetState:record('pet'),
  updateAgentSendDisabled:record('composer'),
});
const expected=forced=>[['header',forced],'batch','repro','metric',['steps',forced],'list','settings','conversation',
  'candidate','labeling','portfolio','inspectors','replay','risk','institution','operations','collection','pet','composer'];
renderAll();assert.deepEqual(calls,expected(true));calls.length=0;
renderChangedValidationViews();assert.deepEqual(calls,expected(false));
''')


def test_welcome_actions_deselect_current_task_or_fill_composer_without_opening_dialog():
    _run(r'''
const $=()=>({open:false});const closeTaskDialog=()=>{throw Error('unexpected dialog');};
const validationBatchCreateController={close(){throw Error('unexpected batch dialog');}};
const deselectCurrentTask=()=>calls.push('deselect'),rememberSelectedTaskId=id=>calls.push(['remember',id]);
const setActionStatus=()=>{},renderCurrentTask=()=>calls.push('render'),renderTaskList=()=>{};
const dataWorkspacePanel={requestNavigation:async navigate=>navigate()};
const {createTaskNavigation}=await import('./marvis/static/js/task-navigation.js');
const {openTaskTypeWelcome}=createTaskNavigation({
  $,taskSession,closeTaskDialog,deselectCurrentTask,rememberSelectedTaskId,setActionStatus,
  renderCurrentTask,renderTaskList,dataWorkspacePanel,
});
taskSession.selectTask({id:'current'});await openTaskTypeWelcome();assert.deepEqual(calls,['deselect']);
taskSession.selectTask(null);await openTaskTypeWelcome();assert.deepEqual(calls.slice(1),[['remember',null],'render']);
const {createHomeComposer}=await import('./marvis/static/js/home-composer.js');
const {createCreateTaskDialogController}=await import('./marvis/static/js/create-task-dialog.js');
const {taskTypeDefinitions,taskTypeDisplayOrder}=await import('./marvis/static/js/task-types.js');
const input={value:'',focus(){calls.push('focus');}};
const {allowTaskType}=createCreateTaskDialogController({$:()=>null,
  showComingSoonToast:message=>calls.push(['toast',message]),setActionStatus:(...args)=>calls.push(['status',...args])});
taskTypeDefinitions.portfolio.available=false;
const home=createHomeComposer({$:id=>id==='homeComposerInput'?input:null,taskTypeDefinitions,taskTypeDisplayOrder,
  allowTaskType});
const event={target:{closest:()=>({dataset:{taskKind:'portfolio'}})}};
home.pickTaskType(event);assert.equal(input.value,'');
assert.deepEqual(calls.slice(-2),[['toast','新功能开发中，敬请期待'],['status','新功能开发中，敬请期待','info','这个入口会继续展示在任务启动页，但当前不会打开创建弹窗。']]);
delete taskTypeDefinitions.portfolio.available;home.pickTaskType(event);assert.ok(input.value.trim());assert.equal(calls.at(-1),'focus');
''')


def test_greeting_app_delegation_observes_all_hour_boundaries():
    _run(r'''
const {createCurrentTaskRenderer}=await import('./marvis/static/js/current-task-context.js');
const node={textContent:''};const $=()=>node;
const {updateWorkspaceGreeting}=createCurrentTaskRenderer({$});
for(const [hour,expected]of [[4,'晚上好'],[5,'早上好'],[8,'早上好'],[9,'上午好'],[11,'上午好'],[12,'下午好'],[17,'下午好'],[18,'晚上好']]){
 updateWorkspaceGreeting(new Date(2026,10,4,hour));assert.equal(node.textContent,expected);
}
''')


def test_report_draft_confirmation_posts_current_payload_and_ignores_wrong_task():
    _run(r'''
import { createReportDraftConfirmation } from './marvis/static/js/report-draft-confirmation.js';
taskSession.selectTask({id:'current'});const workbenchTaskId=()=> 'current';
const table={dataset:{reportDraftTaskId:'other'}};const button={closest:()=>table,disabled:false,textContent:'确认'};
let confirming=false;const payload={message_id:'draft',revision:3,text_values:{'TEXT:final_validation_conclusion':'approved'}};
const reportDraftState={isConfirming:()=>confirming,setConfirming:(_ids,value)=>{confirming=value;},
 save:async id=>calls.push(['save',id]),payload:()=>payload,discard:id=>calls.push(['discard',id])};
const claimBusy=()=>({}),releaseBusy=()=>calls.push(['released']);
const api=async(url,options)=>{calls.push(['post',url,JSON.parse(options.body)]);return {messages:[]};};
const renderAgentConversation=()=>{},pollAgentMessagesUntilSettled=async()=>{},refreshTasks=async()=>{};
const setActionStatus=()=>{};
const {submitVisibleReportDraft}=createReportDraftConfirmation({taskSession,reportDraftState,workbenchTaskId,api,claimBusy,releaseBusy,setActionStatus,renderAgentConversation,pollAgentMessagesUntilSettled,refreshTasks});
await submitVisibleReportDraft(button);assert.equal(calls.length,0);
table.dataset.reportDraftTaskId='current';await submitVisibleReportDraft(button);
assert.deepEqual(calls[0],['save','current']);
assert.deepEqual(calls[1],['post','api/tasks/current/agent/report-draft/confirm',payload]);
assert.deepEqual(calls[2],['discard','current']);assert.equal(confirming,false);assert.deepEqual(calls.at(-1),['released']);
''')


def test_report_workspace_renders_editable_native_draft_and_hides_when_absent():
    _run(r'''
import {createReportDraftWorkspace} from './marvis/static/js/report-draft-workspace.js';
taskSession.selectTask({id:'task',task_type:'validation',model_name:'用户模型'});
const panel={hidden:false,innerHTML:'',querySelector:()=>null,querySelectorAll:()=>[]};
const {renderReportDraftWorkspace}=createReportDraftWorkspace({
  taskSession,workbenchTask:()=>taskSession.task,workbenchTaskId:()=>taskSession.taskId,
  selectedTaskIsAgentMode:()=>true,$:()=>panel,api:async()=>{throw Error('no save expected');},
});
renderReportDraftWorkspace();assert.equal(panel.hidden,true);
taskSession.replaceMessages(taskSession.requests.capture(),[{id:'draft',role:'assistant',stage:'word_conclusion_draft',metadata:{
 report_revision:0,draft_edit_revision:0,draft_values:{'TEXT:final_validation_conclusion':'确认文本'}}}]);
renderReportDraftWorkspace();assert.equal(panel.hidden,false);assert.match(panel.innerHTML,/确认文本/);
assert.match(panel.innerHTML,/data-report-draft-task-id="task"/);assert.match(panel.innerHTML,/data-report-draft-confirm/);
''')


def test_batch_upload_file_roles_and_bounds_and_single_file_roles():
    _run(r'''
import {MIN_VALIDATION_BATCH_ROWS,MAX_VALIDATION_BATCH_ROWS,VALIDATION_BATCH_FILE_RULES,validationFileRole} from './marvis/static/js/validation-batch-create.js';
assert.equal(MIN_VALIDATION_BATCH_ROWS,2);assert.equal(MAX_VALIDATION_BATCH_ROWS,10);
assert.deepEqual(Object.keys(VALIDATION_BATCH_FILE_RULES),['notebook','sample','pmml','dictionary']);
assert.equal(VALIDATION_BATCH_FILE_RULES.notebook.accept,'.ipynb');
assert.equal(VALIDATION_BATCH_FILE_RULES.pmml.accept,'.pmml');
assert.match(VALIDATION_BATCH_FILE_RULES.sample.accept,/\.parquet/);
assert.match(VALIDATION_BATCH_FILE_RULES.dictionary.accept,/\.xlsx/);
assert.equal(validationFileRole({name:'a.ipynb'}),'notebook');
assert.equal(validationFileRole({name:'a.PMML'}),'pmml');
assert.equal(validationFileRole({name:'数据字典.xlsx'}),'dictionary');
assert.equal(validationFileRole({name:'train.csv'}),'sample');
assert.equal(validationFileRole({name:'notes.txt'}),'');
''')


def test_input_contract_failure_loads_single_task_diagnostic_and_batch_success_keeps_child_binding():
    _run(r'''
taskSession.selectTask({id:'parent',task_type:'validation_batch'});
const taskId='child';taskSession.panels.contract.taskId=taskId;
taskSession.panels.contract.value={status:'pending_confirmation',revision:7,contract:{}};
taskSession.panels.contract.context={item:{modelName:'用户模型'}};
const button={disabled:false},status={textContent:''};
const form={dataset:{validationContractTaskId:'child',validationContractParentTaskId:'parent'},
 querySelector:s=>s.includes('submit')?button:status,
 elements:Object.fromEntries(['positive_label','negative_label','split_train','split_test','split_oot','time_granularity'].map(key=>[key,{value:'month'}]))};
const choices = {target_col:'bad', split_col:'split', time_col:'date', pmml_output_field:'p',
  model_params:{}, feature_metadata_selection:{feature_col:'feature'}};
taskSession.panels.contract.value.contract.candidates = Object.fromEntries(
  Object.entries(choices).map(([field, value]) => [field, [{value}]]),
);
form.elements.namedItem = field => field in choices ? {value:'0'} : null;

const workbenchTaskId=()=> 'child',isWorkbenchTaskId=id=>id==='child';
const selectedTaskIsValidationBatch=()=>true,selectedTaskIsAgentMode=()=>true;
let fail=false;const api=async(url,options)=>{calls.push(['put',url,JSON.parse(options.body)]);if(fail)throw Error('invalid choice');return {status:'ready'};};
const validationBatchPanelController={selectTask:async task=>calls.push(['parent',task.id]),markContractConfirmed:id=>{calls.push(['confirmed',id]);return 0;}};
const renderValidationInputContract=()=>{},setActionStatus=()=>{};
const continueAgentValidationBatch=async options=>calls.push(['continue',options]);
const startAgentValidation=()=>{throw Error('must not send parent conversation');};
const loadAgentMessages=async id=>calls.push(['diagnostic',id]);
const {createValidationContractActions} = await import('./marvis/static/js/validation-contract-actions.js');
const {submitValidationInputContract} = createValidationContractActions({
  api, taskSession, workbenchTaskId, isWorkbenchTaskId, selectedTaskIsAgentMode,
  renderValidationInputContract, setActionStatus,
  selectedTaskIsValidationBatch, validationBatchPanelController, continueAgentValidationBatch,
  startAgentValidation, loadAgentMessages,
});
await submitValidationInputContract(form);
assert.equal(calls[0][1],'/api/tasks/child/validation-input-contract');
assert.deepEqual(calls.slice(1),[['parent','parent'],['confirmed','child'],['continue',{resumeChildId:'child'}]]);
calls.length=0;form.dataset.validationContractParentTaskId='';fail=true;

await assert.rejects(submitValidationInputContract(form),/invalid choice/);
assert.deepEqual(calls.at(-1),['diagnostic','child']);assert.equal(button.disabled,false);assert.equal(status.textContent,'invalid choice');
''')


def test_batch_and_single_validation_share_icon_and_rows_preserve_raw_name():
    _run(r'''
const {createTaskListFixture}=await import('./tests/js/task-list-fixture.mjs');
const task={id:'single',task_type:'validation',model_name:'<用户原始名称>',status:'scanned'};
const {controller,list}=await createTaskListFixture(taskSession,{tasks:[task]});
const {taskKindIconHtml}=controller;
assert.equal(taskKindIconHtml('validation_batch'),taskKindIconHtml('validation'));
const hostileClass = taskKindIconHtml('validation', '\"><image href="x" onerror="evil()"/>');
assert.doesNotMatch(hostileClass, /<image|class="task-kind-icon ">/);
assert.match(hostileClass, /&quot;&gt;&lt;image/);
controller.renderTaskList();
const row=list.querySelector('.task-row').sourceHtml;
const name=row.match(/<strong[^>]*translate="no"[^>]*>(.*?)<\/strong>/)[1].replace(/<[^>]*>/g,'');
assert.equal(name,'&lt;用户原始名称&gt;');
assert.doesNotMatch(row,/task-row-meta|task-row-date/);assert.match(row,/data-kind="validation"/);
''')


def test_metric_preview_consumer_keeps_original_detail_table_inside_native_summary_card():
    _run(r'''
import {createValidationMetricPreview} from './marvis/static/js/validation-metric-preview.js';
taskSession.selectTask({id:'t',model_name:'原始模型'});
const panel={innerHTML:'',querySelectorAll:()=>[]};
globalThis.document={getElementById:id=>id==='metricPreview'?panel:null};
const {renderMetricPreview}=createValidationMetricPreview({
  taskSession,workbenchTask:()=>taskSession.task,workbenchTaskId:()=>taskSession.taskId,
  renderSignatures:{},renderMetricSectionVisibility(){},taskFailureStage:()=>'',usesPmmlScoringWorkflow:()=>true,
});
renderMetricPreview({},null,[{title:'样本情况',tables:[{title:'用户明细',layout:'table',headers:['字段','值'],rows:[['user_field','123']]}]}]);
assert.match(panel.innerHTML,/原始模型/);assert.match(panel.innerHTML,/样本情况/);assert.match(panel.innerHTML,/user_field/);assert.match(panel.innerHTML,/123/);
assert.match(panel.innerHTML,/result-card/);
''')


def test_batch_switcher_tooltip_and_visible_progress_describe_the_same_child():
    _run(r'''
import {renderValidationBatchSwitcher} from './marvis/static/js/validation-batch.js';
const html=renderValidationBatchSwitcher({batch:{parent_task_id:'p',status:'running',item_count:1},items:[{
 child_task_id:'child',model_name:'用户名称',model_version:'v1',ordinal:1,status:'succeeded',stage:'completed'}]});
const progress=html.match(/validation-batch-switcher-progress">([^<]+)</)[1];
assert.ok(progress);assert.match(html,new RegExp('title="用户名称 · v1：'+progress+'"'));
''')


def test_app_portfolio_route_delegates_current_task_and_messages_to_real_gate_classifier():
    _run(r'''
const {createCurrentTaskContext}=await import('./marvis/static/js/current-task-context.js');
const {selectedTaskNeedsDeterministicPortfolioTurn}=createCurrentTaskContext({taskSession});
for(const mode of ['manual','agent']){
 const task={id:'portfolio',task_type:'portfolio',run_mode:mode};
 for(const [messages,expected]of [[[],false],[[{role:'assistant',metadata:{kind:'portfolio_setup_required'}}],true],[[{role:'assistant',metadata:{kind:'gate'}}],true],[[{role:'assistant',metadata:{kind:'result'}}],false]]){
  assert.equal(selectedTaskNeedsDeterministicPortfolioTurn(task,messages),expected);
 }
}
assert.equal(selectedTaskNeedsDeterministicPortfolioTurn({task_type:'modeling'},[]),false);
''')


def test_real_api_attaches_current_ui_language_to_json_and_multipart_requests():
    _run(r'''
globalThis.document={baseURI:'http://localhost/',querySelector:()=>null,documentElement:{lang:'zh-CN'}};
const {api}=await import('./marvis/static/js/api.js');
const {__setI18nStateForTests}=await import('./marvis/static/js/i18n.js');
globalThis.fetch=async(url,options)=>{calls.push(options);return {ok:true,json:async()=>({})};};
__setI18nStateForTests({locale:'en'});await api('api/test',{method:'POST',body:JSON.stringify({content:'hello'})});
assert.equal(calls[0].headers['X-MARVIS-UI-Locale'],'en');
__setI18nStateForTests({locale:'zh'});const form=new FormData();await api('api/test',{method:'POST',body:form});
assert.equal(calls[1].headers['X-MARVIS-UI-Locale'],'zh');assert.equal(calls[1].headers['Content-Type'],undefined);
''')
