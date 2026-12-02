"""Batch consumers replace wiring/order assertions with observable state changes."""

from tests.test_frontend_t1_behavior import _app, _node
from tests.test_frontend_validation_batch import _read_static, _run_batch_module


def test_batch_delete_blocks_busy_tasks_before_preview_and_describes_cascade():
    _node(r'''
const task={id:'parent',task_type:'validation_batch'},taskDisplayName=()=> '用户批次';
let localBusy='',serverBusy='',previewFails=false;const confirmations=[],statuses=[],reads=[];
const taskBusyAction=()=>localBusy,taskServerBusyAction=()=>serverBusy;
const setActionStatus=(...args)=>statuses.push(args);
const api=async(url,options={})=>{
  reads.push([url,options.method||'GET']);if(previewFails)throw Error('preview unavailable');
  return {task_count:3,child_task_count:2,active_job_count:0,owned_batch_material_tree_count:1,
    purge_summary:{child_tasks:2,owned_batch_material_trees:1}};
};
const showPlatformConfirm=async options=>{confirmations.push(options);return false;};
const {createTaskDeletionController} = await import("./marvis/static/js/task-deletion.js");
const deleteTask = createTaskDeletionController({
  api, taskBusyAction, taskServerBusyAction, taskDisplayName, setActionStatus, showPlatformConfirm,
});
localBusy='agent';await deleteTask(task);
assert.equal(confirmations.length,0);assert.deepEqual(reads,[]);
localBusy='';serverBusy='validation_batch';await deleteTask(task);
assert.equal(confirmations.length,0);assert.deepEqual(reads,[]);
serverBusy='';previewFails=true;await deleteTask(task);
assert.equal(confirmations.length,0);assert.match(statuses.at(-1)[0],/无法读取批次删除范围，已停止删除/);
reads.length=0;previewFails=false;await deleteTask(task);
assert.equal(confirmations.length,1);const confirmation=confirmations[0];
assert.match(confirmation.message,/用户批次/);assert.match(confirmation.message,/将级联删除 2 个子验证任务/);
assert.match(confirmation.message,/平台持有的批次上传材料/);assert.match(confirmation.message,/外部手动材料路径不会删除/);
assert.deepEqual(confirmation.purgeItems.map(item=>[item.key,item.count]),[['child_tasks',2],['owned_batch_material_trees',1]]);
assert.deepEqual(reads,[['api/validation-batches/parent/purge-preview','GET']]);
assert.equal(statuses.at(-1)[0],'已取消删除。');
''')


def test_batch_controller_projects_selected_model_and_only_notifies_changed_count():
    _run_batch_module(r'''
const host=()=>({innerHTML:'',attrs:{},classList:{toggle(){}},setAttribute(key,value){this.attrs[key]=value;},
  toggleAttribute(){},addEventListener(){},querySelectorAll(){return [];}});
const panel=host(),switcher=host(),meta=[],projections=[];let layouts=0;
const task={id:'parent',task_type:'validation_batch',run_mode:'agent'};
let payload={batch:{parent_task_id:'parent',status:'completed',item_count:2},items:[
  {child_task_id:'a',model_name:'模型A',status:'succeeded'},
  {child_task_id:'b',model_name:'模型B',status:'succeeded'},
]};
const controller=batch.createValidationBatchPanelController({
  api:async()=>payload,getElementById:id=>id==='validationBatchSwitcher'?switcher:panel,getSelectedTask:()=>task,
  onBatchMeta:value=>meta.push(value),onLayoutChange:()=>{layouts++;},onProjectedChildChange:value=>projections.push(value),
  schedulePoll:()=>0,cancelPoll(){},
});
await controller.selectTask(task);
assert.equal(panel.attrs['aria-hidden'],'true');assert.equal(switcher.attrs['aria-hidden'],'false');
assert.match(switcher.innerHTML,/模型A/);assert.match(switcher.innerHTML,/模型B/);
assert.equal(panel.innerHTML,'');assert.deepEqual(meta.map(value=>value.itemCount),[2]);assert.ok(layouts>0);
const firstLayouts=layouts;controller.selectChild('b');
assert.equal(projections.at(-1).parentTaskId,'parent');assert.equal(projections.at(-1).childTaskId,'b');
assert.equal(projections.at(-1).force,true);assert.ok(layouts>firstLayouts);assert.equal(meta.length,1);
await controller.selectTask(task,{force:true});assert.equal(meta.length,1);
payload={...payload,batch:{...payload.batch,item_count:3},items:[...payload.items,{child_task_id:'c',status:'succeeded'}]};
await controller.selectTask(task,{force:true});assert.deepEqual(meta.map(value=>value.itemCount),[2,3]);
controller.clear();assert.equal(switcher.attrs['aria-hidden'],'true');
''')


def test_projected_model_switch_resets_scroll_once_and_finishes_only_loaded_child():
    _node(r'''
const taskRequests=taskSession.requests;
const usesAgentValidationWorkbench=task=>task?.task_type==='validation_batch';
const calls=[],scroll={scrollTop:90};
const $=id=>id==='resultScrollContent'?scroll:null;
const resetAgentTypingState=()=>calls.push('typing-reset');
const beginTaskContentLoad=id=>calls.push(['begin',id]),finishTaskContentLoad=id=>calls.push(['finish',id]);
const rememberSelectedTaskId=id=>calls.push(['remember',id]);
const api=async url=>{calls.push(['read',url]);return {id:url.split('/').at(-1),task_type:'validation',status:'succeeded'};};
const loadTaskEvidence=async id=>calls.push(['evidence',id]);
const loadAgentMessages=async id=>calls.push(['messages',id]);
const loadReportFields=async id=>calls.push(['report',id]);
const renderAll=()=>calls.push('render'),nextAnimationFrame=async()=>calls.push('frame');
const setReportDraftExpanded=value=>calls.push(['report-expanded',value]);
const {createWorkbenchTaskView,createProjectedValidationChildLoader}=await import('./marvis/static/js/workbench-task-projection.js');
const {workbenchTask,workbenchTaskId,isWorkbenchTaskId}=createWorkbenchTaskView(taskSession,usesAgentValidationWorkbench);
const applyProjectedValidationChild=createProjectedValidationChildLoader({
  $,api,taskSession,usesAgentValidationWorkbench,isWorkbenchTaskId,resetAgentTypingState,
  beginTaskContentLoad,finishTaskContentLoad,rememberSelectedTaskId,loadTaskEvidence,loadAgentMessages,
  loadReportFields,renderAll,nextAnimationFrame,setReportDraftExpanded,
});
taskSession.selectTask({id:'parent',task_type:'validation_batch',run_mode:'agent'});
assert.equal(await applyProjectedValidationChild('child'),true);
assert.equal(workbenchTaskId(),'child');assert.equal(workbenchTask().id,'child');
assert.equal(scroll.scrollTop,0);assert.deepEqual(calls[0],'typing-reset');assert.deepEqual(calls[1],['begin','child']);
assert.deepEqual(calls.at(-1),['finish','child']);assert.deepEqual(calls.at(-2),['report-expanded',false]);
assert.equal(taskSession.panels.scroll.suppressAutoScrollTaskId,null);
calls.length=0;scroll.scrollTop=48;assert.equal(await applyProjectedValidationChild('child'),true);
assert.deepEqual(calls,[]);assert.equal(scroll.scrollTop,48);
await applyProjectedValidationChild('child',{force:true});
assert.ok(calls.some(value=>Array.isArray(value)&&value[0]==='evidence'));
assert.ok(!calls.includes('typing-reset'));assert.equal(scroll.scrollTop,48);
''')


def test_batch_name_and_count_invalidate_rows_and_child_completion_reveals_evidence():
    result = _app(r'''
const parent={id:'parent',task_type:'validation_batch',run_mode:'agent',created_at:'2026-11-12',
  model_name:'2026-11-12 模型验证批次 (2个模型)',item_count:2,status:'created'};
taskSession.selectTask(parent);getTasks().push(parent);
const first={row:taskListModel.taskRowContentSignature(parent),list:taskListModel.taskListSignature(getTasks(), getTasks().length)};
parent.item_count=3;const count={row:taskListModel.taskRowContentSignature(parent),list:taskListModel.taskListSignature(getTasks(), getTasks().length)};
parent.model_name='2026-11-12 模型验证批次 (3个模型) · 2';
const name={row:taskListModel.taskRowContentSignature(parent),list:taskListModel.taskListSignature(getTasks(), getTasks().length)};
for(const id of ['notebookSection','metricSection','scanSection']) {
  const element=__getOrMakeElement(id);element.classes=new Set(['hidden']);
  element.classList={add:name=>element.classes.add(name),remove:name=>element.classes.delete(name),
    contains:name=>element.classes.has(name),toggle:(name,on)=>on?element.classes.add(name):element.classes.delete(name)};
}
taskSession.selectModel('child');taskSession.projectModel(taskRequests.capture(),{
  id:'child',task_type:'validation',run_mode:'agent',status:'succeeded',validation_workflow_version:2});
__getOrMakeElement('scanSummary').textContent='材料已确认';
renderReproducibilitySectionVisibility();renderMetricSectionVisibility();updateAgentScanSectionVisibility();
process.stdout.write(JSON.stringify({first,count,name,hidden:['notebookSection','metricSection','scanSection'].map(id=>__getOrMakeElement(id).classes.has('hidden'))}));
''')
    assert result['first']['list'] != result['count']['list']
    assert result['first']['row'] != result['count']['row']
    assert result['count']['row'] != result['name']['row']
    assert result['count']['list'] != result['name']['list']
    assert result['hidden'] == [False, False, False]


def test_multimodel_creation_submits_date_and_count_name_with_all_models():
    source = _read_static('js/create-task-dialog.js')
    start = source.index('async function createMultiModelValidationTask(')
    end = source.index('\n  function bindMaterialSourceControls(', start)
    create = source[start:end]
    _run_batch_module(r'''
import {submitValidationBatchDraft,buildValidationBatchUploadFormData}
  from './marvis/static/js/validation-batch-create.js';
const {formatValidationBatchTaskName}=batch;
const requests=[],statuses=[];
const setCreateStatus=(...args)=>statuses.push(args);
const api=async(url,options)=>{
  requests.push({url,method:options.method,body:JSON.parse(options.body)});
  return {parent_task:{id:'parent',task_type:'validation_batch',run_mode:'agent'}};
};
''' + create + r'''
const rows=['首个模型','第二模型','第三模型'].map((modelName,index)=>
  ({id:`row-${index}`,modelName,modelVersion:'v1',sourceDir:`/fixtures/model-${index}`}));
assert.equal(await createMultiModelValidationTask({validator:'Eddy'},rows.slice(0,1),'agent'),null);
assert.equal(requests.length,0);assert.equal(statuses.at(-1)[1],'error');
for(const count of [2,3]) {
  const task=await createMultiModelValidationTask({validator:'Eddy'},rows.slice(0,count),'agent');
  assert.equal(task.id,'parent');const request=requests.at(-1);
  assert.equal(request.url,'/api/validation-batches');assert.equal(request.method,'POST');
  assert.match(request.body.batch_name,new RegExp(`^\\d{4}-\\d{2}-\\d{2} 模型验证批次 \\(${count}个模型\\)$`));
  assert.equal(request.body.validator,'Eddy');
  assert.deepEqual(request.body.items.map(item=>item.model_name),rows.slice(0,count).map(row=>row.modelName));
}
''')


def test_batch_detail_recovery_clears_only_its_own_rendered_transient_error():
    result = _app(r'''
const parent={id:'parent',task_type:'validation_batch',run_mode:'manual',status:'created',
  active_job_kind:'validation_batch',created_at:'2026-11-12',item_count:1};
taskSession.selectTask(parent);getTasks().push(parent);
globalThis.setTimeout=()=>0;globalThis.clearTimeout=()=>{};
let fail=true;
globalThis.fetch=async()=>{
  if(fail)throw Error('temporary detail failure');
  return {ok:true,json:async()=>({batch:{parent_task_id:'parent',status:'running',item_count:1},
    items:[{child_task_id:'child',status:'running'}]})};
};
await validationBatchPanelController.selectTask(parent);
const before=__getOrMakeElement('actionErrorDetail').innerHTML;
fail=false;await validationBatchPanelController.selectTask(parent,{force:true});
const after=__getOrMakeElement('actionErrorDetail').innerHTML;
fail=true;await validationBatchPanelController.selectTask(parent,{force:true});
setActionStatus('报告生成失败。','error','separate report failure');
fail=false;await validationBatchPanelController.selectTask(parent,{force:true});
const unrelated=__getOrMakeElement('actionErrorDetail').innerHTML;
const otherParent=restoreValidationBatchActionStatusAfterRecovery({parentTaskId:'other',message:'temporary detail failure'});
validationBatchPanelController.clear();
process.stdout.write(JSON.stringify({before,after,unrelated,otherParent}));
''')
    assert 'temporary detail failure' in result['before']
    assert 'temporary detail failure' not in result['after']
    assert '批次模型验证进行中。' in result['after']
    assert 'separate report failure' in result['unrelated']
    assert result['otherParent'] is False


def test_batch_gate_poll_refreshes_real_parent_and_stops_after_server_releases_job():
    result = _app(r'''
const parent={id:'parent',task_type:'validation_batch',run_mode:'manual',status:'created',
  active_job_kind:'validation_batch',created_at:'2026-11-12',item_count:1};
taskSession.selectTask(parent);getTasks().push(parent);
// Exercise real parent cache refresh and batch polling. These views normally
// reconcile a mounted task list, which the timer fixture does not render.
const panel=createValidationBatchPanelController({
  api,getElementById:()=>null,getSelectedTask:()=>taskSession.task,
  pollRefresh:id=>pulse.refreshTaskPulse(id),
  refreshParentTask:async()=>{await refreshTasks();return !taskSession.task.active_job_kind;},
});
const pulse=createWorkbenchTaskPulse({
  api,taskSession,pollScheduler,workbenchTaskId,workbenchTask,isWorkbenchTaskId,refreshTasks,
  renderTaskList(){},findTaskInCache,validationBatchPanelController:panel,planRailController,
  loadAgentMessages,loadTaskEvidence,loadReportFields,loadValidationInputContract,
  selectedTaskIsAgentMode,taskUsesPlanRail,renderChangedValidationViews(){},reloadDataWorkspace,
});
const timers=new Map(),reads=[];let handle=0,detailStatus='running',serverBusy=true,clock=0;
Date.now=()=>clock;
globalThis.setTimeout=callback=>{timers.set(++handle,callback);return handle;};
globalThis.clearTimeout=id=>timers.delete(id);
globalThis.fetch=async url=>{
  reads.push(url);
  const payload=String(url).endsWith('/pulse')
    ? {task_id:'parent',resource_task_id:'parent',versions:{task:String(serverBusy),task_list:String(serverBusy),batch:detailStatus}}
    : String(url).endsWith('api/tasks')
    ? [{...parent,active_job_kind:serverBusy?'validation_batch':null}]
    : {batch:{parent_task_id:'parent',status:detailStatus,item_count:1},
       items:[{child_task_id:'child',status:detailStatus,input_contract_status:'pending_confirmation'}]};
  return {ok:true,json:async()=>payload};
};
await panel.selectTask(parent);
// Parent refresh starts from the real batch callback. Let those immediate
// reads settle (and release their API deadlines) before counting poll timers.
const settleReads=()=>new Promise(resolve=>setImmediate(resolve));
await settleReads();
const runningTimers=timers.size;
detailStatus='awaiting_confirmation';
let [id,poll]=timers.entries().next().value;timers.delete(id);await poll();await settleReads();
const waiting={timers:timers.size,active:taskSession.task.active_job_kind};
serverBusy=false;clock+=2000;
if(timers.size){[id,poll]=timers.entries().next().value;timers.delete(id);await poll();await settleReads();}
const settled={timers:timers.size,active:taskSession.task.active_job_kind};
panel.clear();
process.stdout.write(JSON.stringify({runningTimers,waiting,settled,reads}));
''')
    assert result['runningTimers'] == 1
    assert result['waiting'] == {'timers': 1, 'active': 'validation_batch'}
    assert result['settled'] == {'timers': 0, 'active': None}
    assert result['reads'].count('/api/tasks') == 2
