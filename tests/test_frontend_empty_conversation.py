"""Empty conversation decisions use loaded task facts, never status prose."""
from pathlib import Path
import subprocess


def test_empty_conversation_distinguishes_blockers_from_progress():
    script = r'''
import assert from 'node:assert/strict';
import {emptyConversationAction as action, emptyConversationActionHtml as html} from './marvis/static/js/conversation-action-cards.js';
import {createTaskSession} from './marvis/static/js/task-session.js';
const session=createTaskSession();
session.selectTask({id:'one'});const old=session.requests.capture();
assert.equal(session.messagesLoaded,false);
assert.equal(session.replaceMessages(old,[]),true);assert.equal(session.messagesLoaded,true);
session.selectTask({id:'two'});assert.equal(session.messagesLoaded,false);
assert.equal(session.replaceMessages(old,[]),false);assert.equal(session.messagesLoaded,false);
const task={id:'t',task_type:'validation',run_mode:'agent',status:'created',notebook_path:'n',sample_path:'s',pmml_path:'p',dictionary_path:'d'};
const ready={task,loaded:true,modelSettingsLoaded:true,hasModel:true};
assert.equal(action(ready),'instruction');
assert.equal(action({...ready,hasModel:false}),'configure');
assert.equal(action({...ready,task:{...task,dictionary_path:null}}),'materials');
const parent={...task,task_type:'validation_batch'};
const queue={...ready,parent,batch:{items:[{status:'queued'}]}};
assert.equal(action(queue),'queue');
assert.equal(action({...queue,batchStarting:true}),'');
assert.equal(action({...queue,batch:{items:[{status:'running'}]}}),'');
assert.equal(action({...ready,task:{...task,status:'running'},hasModel:false}),'');
for (const change of [{loaded:false},{modelSettingsLoaded:false},{busy:true},{messages:[{content:'hello'}]},
 {task:{...task,active_job_kind:'agent'}},{task:{...task,status:'succeeded'}},{parent:{...task,run_mode:'manual'}}]) {
 assert.equal(action({...ready,...change}),'',JSON.stringify(change));
}
assert.equal(html('unknown'),'');
for(const value of ['configure','materials','queue','instruction']) {
 assert.equal((html(value).match(/<button /g)||[]).length,1);
 assert.match(html(value),/conversation-action-card/);
}
'''
    subprocess.run(['node', '--input-type=module', '-e', script], cwd=Path(__file__).parents[1], check=True)
