"""Receipt revisions and real timeline append consumers for long conversations."""
from pathlib import Path
import subprocess

from tests.test_frontend_t1_behavior import _app

ROOT = Path(__file__).resolve().parents[1]


def _node(body):
    result = subprocess.run(
        ["node", "--input-type=module", "-e", 'import assert from "node:assert/strict";\n' + body],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_receipt_revisions_cover_middle_content_all_metadata_and_session_boundaries():
    _node(r'''
import {createTaskSession} from './marvis/static/js/task-session.js';
const session=createTaskSession();session.selectTask({id:'a'});
const message={id:'m',role:'assistant',content:'head-AAA-'+ 'tail'.repeat(30),metadata:{memory_references:[{id:'mem',kind:'raw',source_memory_ids:['one']}],confirmation_snapshot:{expected_plan_revision:1}}};
const receive=()=>session.replaceMessages(session.requests.capture(),[message]);
receive();const original=session.messages[0], first=session.messageRevision(original), initial=session.messagesRevision;
receive();assert.equal(session.messages[0],original);assert.equal(session.messagesRevision,initial);
message.content=message.content.replace('AAA','BBB');receive();
const revised=session.messageRevision(session.messages[0]);
assert.notEqual(revised.content,first.content);assert.equal(revised.presentation,first.presentation);
message.metadata.memory_references[0].source_memory_ids=['two'];receive();
const cited=session.messageRevision(session.messages[0]);assert.notEqual(cited.presentation,revised.presentation);
message.metadata.confirmation_snapshot.expected_plan_revision=2;receive();
assert.notEqual(session.messageRevision(session.messages[0]).presentation,cited.presentation);
const old=session.messages[0];session.appendMessages(session.requests.capture(),[{id:'tail',content:'new',metadata:{}}]);
assert.equal(session.messages[0],old);assert.throws(()=>session.messages[0].content='mutate',TypeError);
const stale=session.requests.capture(), version=session.messagesRevision;
session.selectModel('child');assert.equal(session.messages.length,0);assert.ok(session.messagesRevision>version);
assert.equal(session.replaceMessages(stale,[message]),false);assert.equal(session.messages.length,0);
session.replaceMessages(session.requests.capture(),[message]);assert.notEqual(session.messages[0],old);
session.removeMessage(session.requests.capture(),'m');assert.equal(session.messages.length,0);
''')


def test_retained_calibration_chart_handles_each_pointer_event_only_once():
    _node(r'''
import {attachCalibrationInteractions} from './marvis/static/js/metric-tables.js';
let writes=0,shown='';
const readout={set textContent(value){writes++;shown=value;}};
function chart(){
 const handlers={};
 return {handlers,viewBox:{baseVal:{width:100}},
  getBoundingClientRect:()=>({left:0,width:100}),querySelector:()=>null,
  getAttribute:name=>({'data-cal-x':'[0.25,0.75]','data-cal-y':'[0.2,0.8]','data-roc-plot-x':'0','data-roc-plot-w':'100'}[name]),
  addEventListener:(name,fn)=>(handlers[name]??=[]).push(fn)};
}
let svg=chart();const card={querySelector:selector=>selector==='.calibration-svg'?svg:readout};
const root={querySelectorAll:()=>[card]};
for(let append=0;append<10;append++)attachCalibrationInteractions(root);
for(const handler of svg.handlers.mousemove)handler({clientX:25});
assert.equal(writes,1);assert.match(shown,/预测 25.0%.*实际 20.0%/);
svg=chart();attachCalibrationInteractions(root);
for(const handler of svg.handlers.mousemove)handler({clientX:75});
assert.equal(writes,2);assert.match(shown,/预测 75.0%.*实际 80.0%/);
''')


def test_200_message_append_keeps_nodes_and_context_without_rebuilding_or_moving():
    _node(r'''
import {appendAgentTimeline} from './marvis/static/js/agent-conversation-mount.js';
const previous=Array.from({length:200},(_,i)=>Object.freeze({id:'m'+i,role:'assistant',stage:'chat',content:'history'}));
const articles=previous.map(message=>({id:message.id}));const oldNodes=[...articles];let htmlCalls=0,expectedHideMeta=true;
const container={get lastElementChild(){return articles.at(-1);},insertAdjacentHTML(where,html){
 assert.equal(where,'beforeend');for(const match of html.matchAll(/data-agent-message-id="([^"]+)"/g)){articles.push({id:match[1],parentElement:container});}
}};
articles.forEach(article=>article.parentElement=container);
const deps={scrollContent:{querySelector:selector=>articles.find(article=>selector.includes('"'+article.id+'"'))},
 visibleStages:[],agentStageLabel:()=> 'Agent',agentMessageHtml:(message,_stage,options)=>{
 htmlCalls++;assert.equal(options.hideMeta,expectedHideMeta);return `<article data-agent-message-id="${message.id}"></article>`;
}};
const next=[...previous,{id:'new',role:'assistant',stage:'chat'}];
assert.equal(appendAgentTimeline(next,previous,deps),true);assert.equal(htmlCalls,1);
assert.equal(articles.length,201);assert.ok(oldNodes.every((node,index)=>articles[index]===node));
articles.length=200;
// Middle edits, missing/duplicate ids, reruns and moved stage sections must
// return without touching the carrier so the caller can use its full fallback.
const edited=[...next];edited[100]={...edited[100],content:'edited'};
assert.equal(appendAgentTimeline(edited,previous,deps),false);
assert.equal(appendAgentTimeline([...previous,{id:'m0'}],previous,deps),false);
assert.equal(appendAgentTimeline([...previous,{role:'assistant'}],previous,deps),false);
assert.equal(appendAgentTimeline([...previous,{id:'rerun',metadata:{intent:'rerun_stage'}}],previous,deps),false);
assert.equal(appendAgentTimeline([...previous,{id:'metric',stage:'metrics'}],previous,{...deps,visibleStages:['metrics']}),false);
assert.equal(htmlCalls,1);
// A still-visible stage after the message bucket does not prevent a safe
// append in that bucket, and neither the stage nor old messages are moved.
assert.equal(appendAgentTimeline(next,previous,{...deps,visibleStages:['metrics']}),true);
assert.equal(htmlCalls,2);articles.length=200;
const afterUser=[...previous.slice(0,-1),{...previous.at(-1),role:'user'}];
expectedHideMeta=false;
assert.equal(appendAgentTimeline([...afterUser,{id:'after-user',role:'assistant',stage:'chat'}],afterUser,deps),true);
assert.equal(htmlCalls,3);
''')


def test_app_keys_read_cached_metadata_and_rebuild_structured_content():
    result = _app(r'''
taskSession.selectTask({id:'a',task_type:'validation',run_mode:'agent'});
const message={id:'card',role:'assistant',content:'修复结果甲',metadata:{repair_report:{summary:'修复'}}};
const receive=()=>taskSession.replaceMessages(taskRequests.capture(),[message]);receive();
const first=conversationMessageLayout.structuralSignature(taskSession.messages);
message.content='修复结果乙';receive();const second=conversationMessageLayout.structuralSignature(taskSession.messages);
const stringify=JSON.stringify;JSON.stringify=(value,...args)=>{
 if(Array.isArray(value)&&value.some(item=>item?.metadata))throw Error('full history serialized');
 if(value?.messages||value?.metadata||value?.skeleton?.some(row=>row.metadata))throw Error('raw messages serialized');
 return stringify(value,...args);
};
for(let i=0;i<200;i++)conversationMessageLayout.structuralSignature(taskSession.messages);
JSON.stringify=stringify;
process.stdout.write(JSON.stringify({changed:first!==second}));
''')
    assert result == {"changed": True}


def test_cached_key_tracks_gate_actionability_without_a_new_message():
    result = _app(r'''
taskSession.selectTask({id:'a',task_type:'modeling',run_mode:'agent'});
taskSession.replaceMessages(taskRequests.capture(),[{id:'gate',role:'assistant',content:'确认',metadata:{kind:'gate'}}]);
let actionable=false;
const gateLayout=createConversationMessageLayout({
  taskSession, agentMessageDisplay, agentVisibleContent, agentStageLabel,
  driverGateMessageInteractionState:()=>({actionable,stepStatus:'awaiting_confirm',pendingClaim:''}), driverManualMessageStepStatus,
});
const before=gateLayout.structuralSignature(taskSession.messages);
actionable=true;const after=gateLayout.structuralSignature(taskSession.messages);
process.stdout.write(JSON.stringify({changed:before!==after}));
''')
    assert result == {"changed": True}
