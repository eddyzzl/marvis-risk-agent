"""Consumer tests for gate feedback and task capability selection."""
import json

import pytest

from tests.test_frontend_screen_table import _run_node


@pytest.mark.parametrize("action", ["screen_confirm", "screen_adjust", "c1", "dedup", "exclude"])
def test_gate_submission_keeps_feedback_live_and_releases_ticker_on_success_and_failure(action):
    _run_node("const action = " + json.dumps(action) + r''';
import assert from 'node:assert/strict';
import {submitScreenSelection, submitScreenThresholdAdjust} from './marvis/static/js/v2/screen_gate_controller.js';
import {submitC1Assignment, submitDedupStrategies, submitDedupExclude} from './marvis/static/js/v2/join_gate_controller.js';
const submit = {screen_confirm:submitScreenSelection, screen_adjust:submitScreenThresholdAdjust,
  c1:submitC1Assignment, dedup:submitDedupStrategies, exclude:submitDedupExclude}[action];
const form = {
  dataset:{screenPlanId:'plan',screenStepId:'gate',dedupPlanId:'plan',dedupGateStepId:'gate',
    expectedPlanStatus:'awaiting_confirm',expectedPlanRevision:'2',
    expectedPlanFingerprint:'a'.repeat(64),expectedStepFingerprint:'b'.repeat(64)},
  querySelectorAll(selector) {
    if(selector==='.screen-threshold-input') return [{value:'0.4',getAttribute:()=> 'leakage_ks'}];
    if(selector==='.screen-pick:checked') return [{value:'age',disabled:false,closest:()=>null}];
    if(selector==='.c1-role') return [{value:'anchor',getAttribute:name=>name==='data-c1-dataset'?'main':null}];
    if(selector==='.dedup-strategy') return [{value:'last',getAttribute:()=> 'feature-table'}];
    return [];
  },
  querySelector:()=>null,
};
for (const failure of [false, true]) {
  let resolve, reject, tick, cleared=false, polls=0, resets=0, rails=0, rendered=0;
  const pending = new Promise((yes,no)=>{resolve=yes;reject=no;});
  const statuses=[], updates=[];
  globalThis.setInterval=callback=>{tick=callback;return 91;};
  globalThis.clearInterval=id=>{assert.equal(id,91);cleared=true;};
  const button={disabled:false,closest:()=>form,getAttribute:()=> 'feature-table'};
  const running=submit(button,{
    selectedTaskId:'task', api:()=>pending,
    setActionStatus:(message,kind)=>statuses.push([message,kind]),
    setAgentMessages:messages=>updates.push(messages),renderAgentConversation:()=>rendered++,
    pollAgentMessagesUntilSettled:(taskId,request,options)=>{
      assert.equal(taskId,'task'); assert.equal(options.preserveOptimistic,true);
      assert.equal(typeof request.then,'function');polls++;return Promise.resolve();
    },
    resetFetchThrottle:taskId=>{assert.equal(taskId,'task');resets++;},
    renderWorkflowStepper:options=>{assert.equal(options.force,true);rails++;},
  });
  assert.equal(button.disabled,true);
  assert.deepEqual(statuses[0],['正在执行下一步…','busy']);
  assert.equal(polls,1);assert.equal(cleared,false);
  assert.equal(typeof tick,'function');tick();
  assert.equal(resets,1);assert.equal(rails,1);
  if(failure) reject(new Error('transport failed')); else resolve({messages:[{id:'next'}]});
  await running;
  assert.equal(cleared,true);assert.equal(resets,2);assert.equal(rails,2);
  assert.equal(button.disabled,!failure);
  if(failure){assert.deepEqual(statuses.at(-1),['transport failed','error']);assert.deepEqual(updates,[]);}
  else {assert.deepEqual(updates,[[{id:'next'}]]);assert.equal(rendered,1);}
}
''')


def test_create_dialog_uses_selected_capability_tier_only_for_agent_driver_tasks():
    _run_node(r'''
import assert from 'node:assert/strict';
import {createCreateTaskDialogController} from './marvis/static/js/create-task-dialog.js';
const elements=new Map();
const $=id=>{
  if(!elements.has(id)) elements.set(id,{value:'',dataset:{},options:[],hidden:false,
    classList:{toggle(){}},querySelector:()=>null,setAttribute(){},removeAttribute(){},
    addEventListener(){},focus(){}});
  return elements.get(id);
};
let mode='agent';
globalThis.document={querySelector:selector=>selector==='input[name="runMode"]:checked'?{value:mode}:null,
  querySelectorAll:selector=>selector==='input[name="modelAlgorithm"]:checked'?[{value:'lgb',dataset:{}}]:[]};
globalThis.localStorage={getItem:()=>null};
const calls=[];
globalThis.fetch=async(url,options)=>{calls.push([url,JSON.parse(options.body)]);
  return new Response(JSON.stringify({id:'created'}),{status:200,headers:{'content-type':'application/json'}});};
const controller=createCreateTaskDialogController({$,getSelectedTier:()=> 'autonomous',
  materialSourceController:{mode:()=> 'path'},hasEnabledAgent:()=>true});
$('createTaskTier').options=['conservative','balanced','autonomous'].map(value=>({value}));
$('createTaskTier').value='balanced';controller.syncCreateTaskTierDefault();
assert.equal($('createTaskTier').value,'autonomous');
$('modelName').value='模型';$('validator').value='owner';$('sourceDir').value='/fixtures/material';
$('taskType').value='modeling';
assert.deepEqual(await controller.createTask(),{id:'created'});
assert.equal(calls.at(-1)[1].capability_tier,'autonomous');
$('createTaskTier').value='conservative';await controller.createTask();
assert.equal(calls.at(-1)[1].capability_tier,'conservative');
mode='manual';await controller.createTask();
assert.equal(calls.at(-1)[1].capability_tier,undefined);
mode='agent';$('taskType').value='validation';await controller.createTask();
assert.equal(calls.at(-1)[1].capability_tier,undefined);
assert.equal(calls.length,4);
''')
