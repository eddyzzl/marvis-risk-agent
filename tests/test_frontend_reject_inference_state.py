"""Explicit inference hypotheses and isolation of task-scoped asynchronous state."""

import subprocess

from tests.test_frontend_preprocessing_state import HARNESS, ROOT


BASE = HARNESS.replace('createFeaturePreprocessingPanel', 'createRejectInferencePanel').replace('feature_preprocessing_panel.js', 'reject_inference_panel.js').replace("'preprocessing'+n", "'rejectInference'+n")
BASE = BASE[:BASE.index('async function ready(')] + r'''
async function ready(method='parceling') {
 panel.renderAvailability();await panel.reload();el('Dataset').value='source-'+task.id;el('Dataset').events.change();
 el('Target').value='y';el('Decision').value='decision';el('Accepted').value='A';el('Rejected').value='R';
 el('DecisionSource').value='observed application log';el('LabelSource').value='observed outcome';el('LabelObserved').checked=true;
 el('SplitCol').value='split';el('TrainValues').value='train';el('HoldoutValues').value='test,oot';
 el('Method').value=method;el('Method').events.change();el('Rate').value='0.4';el('Weight').value='0.5';
 el('ScoreMode').value='none';el('ScoreMode').events.change();el('UnscoredPolicy').value=method==='parceling'?'source_order_parceling':'uniform_fuzzy';
 el('ExcludeHoldout').checked=true;el('TrainingOnly').checked=true;
}
'''


def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", BASE + script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_two_methods_require_distinct_explicit_unscored_policies_and_score_direction():
    run('''
for (const method of ['parceling','fuzzy_augmentation']) {
 await ready(method);assert.equal(await panel.submit(),true);
 const body=posts.at(-1).reject_inference_request;assert.equal(body.method,method);
 assert.equal(body.score_mode,'none');assert.equal('score_col' in body,false);
 assert.equal(body.unscored_policy,method==='parceling'?'source_order_parceling':'uniform_fuzzy');
 assert.equal(body.workspace_revision,2);assert.equal(body.label_origin,'observed');
 assert.deepEqual(body.fit.holdout_values,['test','oot']);
}
await ready();el('ScoreMode').value='column';el('ScoreMode').events.change();
assert.equal(el('Scored').hidden,false);assert.equal(el('Unscored').hidden,true);
assert.equal(await panel.submit(),false);el('ScoreCol').value='score';el('ScoreDirection').value='higher_is_better';
assert.equal(await panel.submit(),true);const body=posts.at(-1).reject_inference_request;
assert.equal(body.score_direction,'higher_is_better');assert.equal('unscored_policy' in body,false);
''')


def test_missing_assumptions_acknowledgements_and_colliding_roles_never_submit():
    run('''
for(const name of ['Rate','Weight','Accepted','Rejected','DecisionSource','LabelSource','UnscoredPolicy']){
 await ready();el(name).value='';assert.equal(await panel.submit(),false,name);
}
for(const name of ['LabelObserved','ExcludeHoldout','TrainingOnly']){
 await ready();el(name).checked=false;assert.equal(await panel.submit(),false,name);
}
await ready();el('Target').value='decision';assert.equal(await panel.submit(),false);
await ready();el('Accepted').value='R';assert.equal(await panel.submit(),false);
await ready();el('Rate').value='1.1';assert.equal(await panel.submit(),false);
await ready();el('Weight').value='0';assert.equal(await panel.submit(),false);
assert.equal(posts.length,0);
await ready();el('NoHoldout').checked=true;el('NoHoldout').events.change();assert.equal(await panel.submit(),true);
assert.deepEqual(posts[0].reject_inference_request.fit.holdout_values,[]);
''')


def test_late_responses_cannot_mutate_new_task_and_failed_refresh_blocks_duplicate():
    run('''
await ready();let resolvePlans,reached;const read=new Promise(resolve=>reached=resolve);
latePlans=()=>new Promise(resolve=>{resolvePlans=resolve;reached();});const submission=panel.submit();await read;
task={id:'task-b',task_type:'modeling'};await ready();resolvePlans({plans:[{id:'old',task_id:'task-a',status:'running'}]});
assert.equal(await submission,false);assert.equal(el('Submit').disabled,false);assert.equal(el('Status').textContent,'');
latePlans=null;failPlans=true;assert.equal(await panel.submit(),true);assert.equal(el('Submit').disabled,true);
assert.equal(await panel.submit(),false);assert.equal(posts.length,2);
''')


def test_names_escaped_and_dirty_workspace_or_wrong_task_blocked():
    run('''
field='名称><img src=x>';await ready();
for(const name of ['Dataset','SplitCol','Target','Decision','ScoreCol']){
 assert.ok(!el(name).innerHTML.includes('<img'));assert.ok(el(name).innerHTML.includes('&lt;img'));assert.ok(el(name).innerHTML.includes('translate="no"'));
}
dirty=true;assert.equal(await panel.submit(),false);assert.equal(posts.length,0);dirty=false;
task={id:'feature-task',task_type:'feature_analysis'};panel.renderAvailability();assert.equal(el('Panel').hidden,true);
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
''')
