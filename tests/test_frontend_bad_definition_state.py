"""Source selection, late responses and duplicate submission protection."""

import subprocess

from tests.test_frontend_preprocessing_state import HARNESS, ROOT


BASE = HARNESS.replace('createFeaturePreprocessingPanel', 'createBadDefinitionPanel').replace('feature_preprocessing_panel.js', 'bad_definition_panel.js').replace("'preprocessing'+n", "'badDefinition'+n")
BASE = BASE.replace("if(posted&&failPlans)", "if(path.includes('/step-outputs/'))return lateOutput?lateOutput():{assumptions:{dataset_id:'source-'+task.id},source_evidence:{dataset_content_hash:hash},states:['good',field]};if(posted&&failPlans)")
BASE = BASE.replace("return {plans:[]};", "return {plans:[{id:'plan-'+task.id,task_id:task.id,status:'done',goal:field,steps:[{id:'step-'+task.id,title:field,status:'done',output_ref:'metrics:step-'+task.id+':v1',tool_ref:{plugin:'strategy',tool:'roll_rate_matrix'}}]}]};")
BASE = BASE[:BASE.index('async function ready(')] + r'''
let lateOutput=null;
async function ready(){
 panel.renderAvailability();await panel.reload();el('Source').value='step-'+task.id;await panel.sourceChanged();
 el('Mob').value=field;el('AtMob').value='6';el('Threshold').value='0.1';el('MinTransitions').value='20';
 el('MobSource').value='explicit MOB source';el('Semantics').checked=true;el('Use').checked=true;
}
'''


def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", BASE + script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_source_version_and_explicit_candidate_scope_only():
    run('''
await ready();assert.equal(await panel.submit(),true);const body=posts[0].bad_definition_request;
assert.equal(body.source_plan_id,'plan-task-a');assert.equal(body.source_step_id,'step-task-a');
assert.equal(body.source_output_ref,'metrics:step-task-a:v1');assert.equal(body.workspace_revision,2);
assert.equal(body.at_mob,6);assert.equal(body.roll_back_threshold,.1);assert.equal(body.min_transitions,20);
assert.equal(body.use_acknowledgement,'candidate_only_adoption_requires_confirmation');assert.equal('matrix' in body,false);
assert.equal(activated.length,0);
''')


def test_required_fields_and_source_change_clear_old_assumptions():
    run('''
for(const name of ['Mob','AtMob','Threshold','MinTransitions','MobSource']){await ready();el(name).value='';assert.equal(await panel.submit(),false,name);}
for(const name of ['Semantics','Use']){await ready();el(name).checked=false;assert.equal(await panel.submit(),false,name);}
await ready();el('AtMob').value='1.2';assert.equal(await panel.submit(),false);
await ready();el('Threshold').value='1.1';assert.equal(await panel.submit(),false);
await ready();await panel.sourceChanged();assert.equal(el('MobSource').value,'');assert.equal(el('Use').checked,false);
assert.equal(await panel.submit(),false);assert.equal(posts.length,0);
''')


def test_late_sources_and_plan_reads_do_not_overwrite_new_task():
    run('''
await ready();let finish,reached;let started=new Promise(resolve=>reached=resolve);
lateOutput=()=>new Promise(resolve=>{finish=resolve;reached();});const selection=panel.sourceChanged();await started;
task={id:'task-b',task_type:'data_join'};lateOutput=null;await ready();finish({states:['old'],assumptions:{dataset_id:'source-task-a'}});
assert.equal(await selection,false);assert.equal(el('States').textContent,'good → x');
assert.equal(el('Submit').disabled,false);
let finishPlans;started=new Promise(resolve=>reached=resolve);task={id:'task-a',task_type:'data_join'};await ready();
latePlans=()=>new Promise(resolve=>{finishPlans=resolve;reached();});const submission=panel.submit();await started;
task={id:'task-b',task_type:'data_join'};await ready();finishPlans({plans:[{id:'old',task_id:'task-a',status:'running'}]});
assert.equal(await submission,false);assert.equal(el('Submit').disabled,false);assert.equal(el('Status').textContent,'');
latePlans=null;failPlans=true;assert.equal(await panel.submit(),true);assert.equal(el('Submit').disabled,true);
assert.equal(await panel.submit(),false);assert.equal(posts.length,2);
''')


def test_source_names_and_columns_are_escaped():
    run('''
field='<img src=x onerror=alert(1)>';await ready();assert.ok(el('Source').innerHTML.includes('&lt;img'));
assert.ok(!el('Source').innerHTML.includes('<img'));assert.ok(!el('Mob').innerHTML.includes('<img'));
assert.equal(el('States').textContent,'good → '+field);
''')
