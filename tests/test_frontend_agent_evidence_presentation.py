"""U2/U8: rerun identity and conservative, audit-preserving display grouping."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_node(script):
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or result.stdout


def test_adjacent_chat_duplicates_group_without_mutating_audit_messages():
    run_node(r"""
import assert from 'node:assert/strict';
import {createAgentMessageDisplay} from './marvis/static/js/agent-message-display.js';
const display=createAgentMessageDisplay();
const make=(id, extra={})=>Object.freeze({id,role:'assistant',stage:'chat',content:'收到，继续核对。',metadata:{audit_context:'same',memory_references:[{id:'mem-1',source_task_id:'task-source',confidence:0.9}]},...extra});
const a=make('a'),b=make('b'),c=make('c');
const source=Object.freeze([a,b,c]);
const before=JSON.stringify(source);
const projected=display.project(source);
assert.equal(projected.length,1);assert.equal(projected[0],a);
assert.equal(display.repeatCount(a),3);assert.equal(JSON.stringify(source),before);
// Rendering immutable history again never serializes large audit metadata.
const stringify=JSON.stringify;JSON.stringify=()=>{throw Error('serialized old history')};
assert.equal(display.project(source).length,1);JSON.stringify=stringify;
// Different audit context and a user turn are hard boundaries.
const different=make('different',{metadata:{audit_context:'changed'}});
assert.equal(display.project([a,b,different,c]).length,3);
assert.equal(display.project([a,{id:'u',role:'user',stage:'chat',content:'收到，继续核对。'},b]).length,3);
assert.equal(display.repeatCount(a),1);
// A later middle edit can split an existing group without deleting records.
assert.equal(display.project([a,make('b',{content:'改为重新核对。'}),c]).length,3);
""")


def test_streams_gates_results_and_stage_outputs_keep_individual_carriers():
    run_node(r"""
import assert from 'node:assert/strict';
import {createAgentMessageDisplay} from './marvis/static/js/agent-message-display.js';
const display=createAgentMessageDisplay();
for(const extra of [{metadata:{streaming:true}},{metadata:{kind:'gate'}},{metadata:{join_c1:{}}},
 {metadata:{tool_call:{name:'scan'}}},{metadata:{tables:[]}},{metadata:{confirmation_snapshot:{}}},
 {metadata:{reply_hint:'确认'}},{metadata:{kind:'result'}},{stage:'scan'},{stage:'metrics'},
 {stage:'word_conclusion_draft'},{role:'user'}]){
 const a={id:'a',role:'assistant',stage:'chat',content:'相同文字',metadata:{},...extra};
 const b={...a,id:'b'};
 assert.equal(display.project([a,b]).length,2,JSON.stringify(extra));
}
const message={id:'a',role:'assistant',stage:'chat',content:'诊断',metadata:{}};
assert.equal(display.project([message,{...message,id:'b'}],{isExcluded:()=>true}).length,2);
""")


def test_rerun_fingerprint_only_reanchors_optimistic_replacement():
    run_node(r"""
import assert from 'node:assert/strict';
import {agentFrozenSnapshotsByTriggerId} from './marvis/static/js/agent-conversation-view.js';
const rerun=id=>({id,role:'user',content:'重跑指标',metadata:{intent:'rerun_stage',target_stage:'metrics'}});
const fingerprint='rerun_stage|metrics|重跑指标';
const first={triggerMessageId:'first',triggerFingerprint:fingerprint,contentHtml:'old one'};
const next={triggerMessageId:'optimistic-2',triggerOptimistic:true,previousMessageId:'first',triggerFingerprint:fingerprint,contentHtml:'old two',expanded:true};
const stored=new Map([['task',[first,next]]]);
const resolve=messages=>agentFrozenSnapshotsByTriggerId({selectedTaskId:'task',taskFrozenSectionSnapshots:stored,agentMessages:messages});
let result=resolve([rerun('first'),rerun('second')]);
assert.equal(result.size,2);assert.equal(result.get('first'),first);assert.equal(result.get('second'),next);
assert.equal(next.triggerMessageId,'second');assert.equal(next.expanded,true);
// Once real, an absent historical id must not jump to another identical run.
result=resolve([rerun('third')]);assert.equal(result.size,0);
""")


def test_pulse_observes_rerun_before_overwriting_live_evidence():
    from tests.test_frontend_task_pulse import _run
    _run(r"""
const taskSession=createTaskSession(),taskRequests=taskSession.requests,calls=[];
taskSession.selectTask({id:'task',run_mode:'agent'});
const workbenchTaskId=()=>taskSession.taskId,workbenchTask=()=>taskSession.task;
const context={selected:true,taskId:'task',resourceId:'task',view:taskRequests.capture({operation:'agent'})};
const pollScheduler={hidden:()=>false};
const selectedTaskIsAgentMode=()=>true,taskUsesPlanRail=()=>false,usesAgentValidationWorkbench=()=>false;
const loadAgentMessages=async()=>calls.push('freeze-previous-evidence');
const loadTaskEvidence=async()=>calls.push('replace-evidence');
const loadReportFields=async()=>calls.push('replace-metrics');
const renderChangedValidationViews=()=>calls.push('render');
const pulse=createWorkbenchTaskPulse({taskSession,workbenchTaskId,workbenchTask,isWorkbenchTaskId:()=>true,
 pollScheduler,selectedTaskIsAgentMode,taskUsesPlanRail,loadAgentMessages,loadTaskEvidence,loadReportFields,
 renderChangedValidationViews,findTaskInCache:()=>taskSession.task, api:async()=>({
   task_id:'task',resource_task_id:'task',versions:{messages:'v',evidence:'v',report_fields:'v'}})});
await pulse.refreshTaskPulse('task');
assert.deepEqual(calls,['freeze-previous-evidence','replace-evidence','replace-metrics','render']);
""")
