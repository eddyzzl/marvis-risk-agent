"""U7 disclosure policy uses workflow state and backend display summaries."""
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def _run(source):
    script = """
import assert from 'node:assert/strict';
import { conversationResultFoldModels, createConversationResultFolds, removeUnselectedResultFolds }
  from './marvis/static/js/conversation-result-folds.js';
const message = (id, step, metadata = {}) => ({ id, role:'assistant', stage:'workflow',
  content:'Agent 原文保持不变', metadata:{plan_id:'p1',step_id:step,
  tables:[{title:'样本切分',columns:['项','值'],rows:[['原始指标',0.123456789]],
  presentation:{summary:[{label:'训练',value:288},{label:'测试',value:105},{label:'OOT',value:87}]}}],
  ...metadata}});
""" + source
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, text=True, capture_output=True, check=True,
    )
    return json.loads(result.stdout or "null")


def test_old_completed_cards_fold_but_latest_step_and_unknown_status_stay_open():
    _run("""
const messages = [message('old','one'),message('unknown','unknown'),
  message('latest1','two'),message('latest2','two')];
const original = JSON.stringify(messages);
const models = conversationResultFoldModels(messages, {
  stepStatus: m => m.id === 'unknown' ? '' : 'done',
});
assert.equal(models.get('old').keepOpen, false);
assert.equal(models.get('unknown').keepOpen, true);
assert.equal(models.get('latest1').keepOpen, true);
assert.equal(models.get('latest2').keepOpen, true);
assert.equal(JSON.stringify(messages), original);
assert.deepEqual(models.get('old').summary,
  [{label:'训练',value:'288'},{label:'测试',value:'105'},{label:'OOT',value:'87'}]);
""")


def test_active_gates_and_drafts_stay_open_without_protecting_unrelated_delivery_tables():
    _run("""
const messages = [message('closedGate','one',{kind:'gate'}),
  message('busyGate','two',{kind:'gate'}),
  message('activeGate','three',{kind:'gate'}),
  message('delivery','four',{model_delivery:{}}),
  {...message('draft','five'),stage:'word_conclusion_draft'},
  message('downloads','six',{report_downloads:[{download_url:'/api/report'}]}),
  message('last','seven')];
const models = conversationResultFoldModels(messages, {
  stepStatus: m => m.id === 'busyGate' ? 'awaiting_confirmation' : 'done',
  isGateActionable: m => m.id === 'activeGate',
});
assert.equal(models.get('closedGate').keepOpen, false);
for (const id of ['busyGate','activeGate','draft','last'])
  assert.equal(models.get(id).keepOpen, true, id);
for (const id of ['delivery','downloads']) assert.equal(models.get(id).keepOpen,false,id);
""")


def test_latest_running_step_without_table_closes_previous_completed_result():
    _run("""
const messages = [message('old','one'),{id:'running',role:'assistant',stage:'workflow',
  metadata:{plan_id:'p1',step_id:'two'}}];
const models = conversationResultFoldModels(messages, {
  stepStatus: m => m.id === 'running' ? 'running' : 'succeeded',
});
assert.equal(models.get('old').keepOpen, false);
""")


def test_summary_is_backend_only_scalar_and_capped_with_row_count_fallback():
    _run("""
const m = message('a','one',{tables:[{title:'复杂卡',rows:[[{secret_metric:999}]],
  presentation:{summary:[{label:'第一',value:0},{label:'非法',value:{x:1}},
    {label:'第二',value:'1.234567890123'},{label:'第三',value:3},{label:'第四',value:4}]}}]});
const plain = message('plain','plain',{tables:[{title:'旧卡',rows:[['x',999],['y',888]]}]});
const models = conversationResultFoldModels([m,plain],{stepStatus:()=> 'done'});
assert.deepEqual(models.get('a').summary,
  [{label:'第一',value:'0'},{label:'第二',value:'1.2346'},{label:'第三',value:'3'}]);
assert.deepEqual(models.get('plain').summary,[]);
assert.equal(models.get('plain').rowCount,2);
""")


def test_storage_damage_and_unavailability_do_not_break_controller_creation():
    _run("""
for (const storage of [null,{getItem(){return '{broken';}},
  {getItem(){throw new Error('blocked');}}]) {
  const folds=createConversationResultFolds({storage});
  assert.equal(folds.lastDeliveryTarget(),null);
  assert.equal(folds.revealTarget(null),false);
  folds.destroy();
}
""")


def test_cleanup_preserves_existing_card_carriers_and_removes_empty_timeline_rows():
    _run("""
const selectedCard = {tagName:'SECTION', id:'selected'};
const deselectedCard = {tagName:'SECTION', id:'live-controls', listener:()=>true};
const extraContent = {tagName:'DIV', id:'preserve-extra'};
const summary = {tagName:'SUMMARY'};
const calls = [];
const fold = (name,children) => ({children,
  remove(){calls.push({name,remove:true});},
  replaceWith(...nodes){calls.push({name,nodes});}});
const selected = fold('selected',[summary,selectedCard]);
const deselected = fold('deselected',[summary,deselectedCard,extraContent]);
const moved = fold('moved',[summary]);
const root = {querySelectorAll(){return [selected,deselected,moved];}};
removeUnselectedResultFolds(root,[selectedCard]);
assert.equal(calls.length,2);
assert.equal(calls[0].nodes[0],deselectedCard);
assert.equal(calls[0].nodes[0].listener(),true);
assert.equal(calls[0].nodes[1],extraContent);
assert.deepEqual(calls[1],{name:'moved',remove:true});
""")
