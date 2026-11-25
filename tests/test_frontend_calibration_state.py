"""Review-only calibration controls and task-scoped asynchronous state."""

import subprocess

from tests.test_frontend_preprocessing_state import HARNESS, ROOT


BASE = HARNESS.replace('createFeaturePreprocessingPanel', 'createCalibrationPanel').replace('feature_preprocessing_panel.js', 'calibration_panel.js').replace("'preprocessing'+n", "'calibration'+n")
BASE = BASE.replace("if(posted&&failPlans)", "if(path.endsWith('/experiments'))return {experiments:[{id:'experiment-'+task.id,task_id:task.id,artifact_id:'model',recipe_id:field,config:{dataset_id:'source-'+task.id}}]};if(posted&&failPlans)")
BASE = BASE[:BASE.index('async function ready(')] + r'''
async function ready(method='sigmoid',mode='separate') {
 panel.renderAvailability();await panel.reload();el('Model').value='experiment-'+task.id;el('Model').events.change();
 el('Dataset').value='source-'+task.id;el('Dataset').events.change();
 el('Target').value='y';el('LabelSource').value='observed outcome';el('LabelObserved').checked=true;
 el('Source').value='observed sample';el('InputSpace').value='model_features';el('MissingPolicy').value='reject';
 el('SplitCol').value='split';el('FitValues').value='test';el('EvalValues').value='oot';
 el('EvaluationMode').value=mode;el('EvaluationMode').events.change();el('Method').value=method;
 el('MinSamples').value='20';el('Bins').value='10';
 el('Probability').checked=true;el('Independence').checked=true;el('Mutation').checked=true;
}
'''


def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", BASE + script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_methods_and_scope_are_explicit_and_only_create_review():
    run('''
for (const method of ['sigmoid','isotonic']) for(const mode of ['separate','fit_sample']) {
 await ready(method,mode);assert.equal(await panel.submit(),true);
 const body=posts.at(-1).calibration_request;assert.equal(body.method,method);
 assert.equal(body.evaluation_mode,mode);assert.deepEqual(body.evaluation_values,mode==='separate'?['oot']:[]);
 assert.equal(body.workspace_revision,2);assert.equal(body.label_origin,'observed');
 assert.equal(body.mutation_acknowledgement,'update_existing_model_pmml_unchanged');
 assert.equal(body.independence_acknowledgement,'calibration_does_not_establish_model_independence');
 assert.equal(body.score_semantics,'model_probability_1_bad');
 assert.deepEqual(body.fit_values,['test']);assert.equal(el('EvalValues').disabled,mode!=='separate');
}
assert.equal(posts.length,4);
''')


def test_missing_declarations_overlap_and_invalid_numeric_values_never_submit():
    run('''
for(const name of ['Model','Target','FitValues','EvalValues','MinSamples','Bins','Source','LabelSource','InputSpace','MissingPolicy','EvaluationMode']){
 await ready();el(name).value='';assert.equal(await panel.submit(),false,name);
}
for(const name of ['LabelObserved','Probability','Independence','Mutation']){
 await ready();el(name).checked=false;assert.equal(await panel.submit(),false,name);
}
await ready();el('Target').value='split';assert.equal(await panel.submit(),false);
await ready();el('FitValues').value='oot';assert.equal(await panel.submit(),false);
await ready();el('FitValues').value='test,test';assert.equal(await panel.submit(),false);
await ready();el('MinSamples').value='1';assert.equal(await panel.submit(),false);
await ready();el('Bins').value='2.5';assert.equal(await panel.submit(),false);
assert.equal(posts.length,0);
''')


def test_late_responses_cannot_mutate_new_task_and_lost_refresh_blocks_duplicate():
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
for(const name of ['Model','Dataset','SplitCol','Target']){
 assert.ok(!el(name).innerHTML.includes('<img'));assert.ok(el(name).innerHTML.includes('&lt;img'));assert.ok(el(name).innerHTML.includes('translate="no"'));
}
dirty=true;assert.equal(await panel.submit(),false);assert.equal(posts.length,0);dirty=false;
task={id:'feature-task',task_type:'feature_analysis'};panel.renderAvailability();assert.equal(el('Panel').hidden,true);
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
''')
