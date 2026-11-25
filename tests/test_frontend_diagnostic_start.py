"""Diagnostic review buttons keep the conversation path and exact CAS binding."""
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _node(script):
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("template,task_type,status,conversation", [
    ("dataset_transform", "strategy", "validated", True),
    ("dataset_transform", "data_join", "validated", True),
    ("dataset_transform", "feature_analysis", "validated", True),
    ("dataset_transform", "modeling", "validated", True),
    ("dataset_transform", "portfolio", "validated", False),
    ("dataset_transform", "strategy", "confirmed", False),
    ("strategy_diagnose_time_leakage", "strategy", "validated", True),
    ("strategy_diagnose_selection_bias", "strategy", "validated", True),
    ("strategy_segment_disparity_evidence", "strategy", "validated", True),
    ("strategy_basic", "strategy", "validated", False),
    ("strategy_diagnose_time_leakage_extra", "strategy", "validated", False),
    ("strategy_diagnose_time_leakage", "modeling", "validated", False),
    ("strategy_diagnose_time_leakage", "strategy", "confirmed", False),
    ("model_diagnostic_feature_csi_trend", "modeling", "validated", True),
    ("model_diagnostic_segment_value_evaluation", "modeling", "validated", True),
    ("model_diagnostic_feature_csi_trend", "strategy", "validated", False),
    ("model_diagnostic_feature_csi_trend", "modeling", "confirmed", False),
    ("model_diagnostic_feature_csi_trend_extra", "modeling", "validated", False),
])
def test_only_reviewed_diagnostic_start_uses_conversation(template, task_type, status, conversation):
    _node('''
import assert from 'node:assert/strict';
import {createPlanRailController} from './marvis/static/js/v2/plan_rail_controller.js';
const node = () => ({innerHTML:'',dataset:{},classList:{add(){},remove(){}},setAttribute(){}});
const panel=node(),elements={planDriverActions:panel,workflowStepper:node(),progressRail:node()};
globalThis.document={querySelector:()=>null};
''' + f'''
const plan={{id:'p',template_id:{template!r},status:{status!r},steps:[],confirmation_snapshot:{{
 expected_plan_status:{status!r},expected_plan_revision:3,expected_plan_fingerprint:'a'.repeat(64)}}}};
globalThis.fetch=async()=>({{ok:true,json:async()=>({{plans:[plan]}})}});
const controller=createPlanRailController({{$:id=>elements[id]||null,
 getSelectedTask:()=>({{task_type:{task_type!r},run_mode:'manual'}}),getSelectedTaskId:()=> 't',
 getAgentMessages:()=>[],isAgentMode:()=>false,renderWorkflowStepper:()=>{{}},setActionStatus:()=>{{}}}});
controller.render(); await new Promise(resolve=>setTimeout(resolve,20)); controller.render();
assert.equal(panel.innerHTML.includes('data-driver-conversation-start="1"'),{str(conversation).lower()});
assert.match(panel.innerHTML,/data-expected-plan-revision="3"/);
assert.match(panel.innerHTML,/开始执行/);
''')


@pytest.mark.parametrize("conflict", [False, True])
def test_manual_diagnostic_button_posts_bound_start_and_renders_or_refreshes(conflict):
    _node('''
import assert from 'node:assert/strict';
import {submitDriverConfirm} from './marvis/static/js/v2/driver_gate_confirm.js';
const calls=[],messages=[],busy=[],refresh=[],states=[];
const snapshot={expected_plan_status:'validated',expected_plan_revision:3,expected_plan_fingerprint:'a'.repeat(64)};
const attrs={'data-expected-plan-id':'p','data-driver-conversation-start':'1',
 'data-expected-plan-status':snapshot.expected_plan_status,
 'data-expected-plan-revision':String(snapshot.expected_plan_revision),
 'data-expected-plan-fingerprint':snapshot.expected_plan_fingerprint};
const button={disabled:false,getAttribute:name=>attrs[name]||''};
let rendered=0;
''' + f'''
await submitDriverConfirm(button,{{getSelectedTaskId:()=> 't',getSelectedTask:()=>({{run_mode:'manual'}}),
 api:async(url,options)=>{{calls.push({{url,body:JSON.parse(options.body)}});
  if({str(conflict).lower()}) throw Object.assign(new Error('确认快照已变化'),{{status:409}});
  return {{messages:[{{id:'result',content:'确定性诊断证据'}}]}};}},
 setAgentMessages:value=>messages.push(...value),renderAgentConversation:()=>rendered++,
 setDriverExecutionBusy:value=>busy.push(value),refreshAgentMessages:async task=>refresh.push(task),
 setActionStatus:(text,kind)=>states.push({{text,kind}})}});
assert.equal(calls.length,1);assert.equal(calls[0].url,'/api/tasks/t/agent/messages');
const {{client_message_id,...body}}=calls[0].body;
assert.ok(client_message_id);assert.deepEqual(body,{{content:'确认',ui_action:'start_plan',expected_plan_id:'p',...snapshot}});
assert.deepEqual(busy,[true,false]);assert.equal(button.disabled,true);
assert.equal(rendered,{0 if conflict else 1});assert.equal(messages.length,{0 if conflict else 1});
assert.deepEqual(refresh,{"['t']" if conflict else "[]"});
''')
