"""The same composer choices flow through home, task and confirmation controls."""

from tests.test_frontend_scroll_signature_behaviour import run_node


SETUP = """
const {createComposerPreferencesFixture}=await import('./tests/js/composer-preferences-fixture.mjs');
"""


def test_home_choices_seed_new_tasks_and_task_changes_keep_the_global_defaults():
    run_node(SETUP + """
const {controller,preferences,elements,storage,globalKey,taskKey}=createComposerPreferencesFixture(taskSession,{settings:{default_model_id:'a',enabled_models:[{model_id:'a'},{model_id:'b'}]}});
controller.renderAgentModelOptions();controller.renderAgentEffortPreference();controller.bind();
elements.homeModelSelect.value='b';elements.homeModelSelect.dispatchEvent({type:'change'});
elements.homeEffortSelect.value='low';elements.homeEffortSelect.dispatchEvent({type:'change'});
assert.deepEqual(JSON.parse(storage.get(globalKey)),{model_id:'b',effort:'low',acceptance_mode:'normal'});
taskSession.selectTask({id:'a',task_type:'modeling'});preferences.applyAgentTaskComposerPreferences('a');
controller.renderAgentModelOptions();assert.equal(elements.agentModelSelect.value,'b');
elements.agentModelSelect.value='a';elements.agentModelSelect.dispatchEvent({type:'change'});
assert.equal(JSON.parse(storage.get(taskKey)).a.model_id,'a');
assert.equal(JSON.parse(storage.get(globalKey)).model_id,'b');
preferences.resetAgentComposerToGlobalDefaults();controller.renderAgentModelOptions();controller.syncHomeComposerChips();
assert.equal(elements.homeModelSelect.value,'b');
""")


def test_auto_mode_confirm_cancel_and_accept_update_both_composers_after_the_decision():
    run_node(SETUP + """
const decisions=[];
const {controller,preferences,elements,storage,globalKey}=createComposerPreferencesFixture(taskSession,{confirm:()=>new Promise(resolve=>decisions.push(resolve))});
controller.renderAgentAcceptanceModePreference();controller.bind();
const select=elements.homeAcceptanceModeSelect;
select.value='auto_accept';select.dispatchEvent({type:'change'});
assert.equal(decisions.length,1);assert.equal(preferences.acceptanceMode,'normal');
assert.equal(select.value,'normal');assert.equal(storage.has(globalKey),false);
decisions.shift()(false);await new Promise(setImmediate);
assert.equal(preferences.acceptanceMode,'normal');assert.equal(select.value,'normal');
select.value='auto_accept';select.dispatchEvent({type:'change'});decisions.shift()(true);await new Promise(setImmediate);
assert.equal(preferences.acceptanceMode,'auto_accept');assert.equal(select.value,'auto_accept');
assert.equal(elements.agentAcceptanceModeSelect.value,'auto_accept');
assert.equal(JSON.parse(storage.get(globalKey)).acceptance_mode,'auto_accept');
""")


def test_batch_auto_default_respects_explicit_task_override_and_storage_failure():
    run_node(SETUP + """
const {preferences}=createComposerPreferencesFixture(taskSession);
taskSession.selectTask({id:'validation',task_type:'validation_batch',run_mode:'agent'});
preferences.applyAgentTaskComposerPreferences('validation');assert.equal(preferences.acceptanceMode,'auto_accept');
preferences.persistCurrentAgentComposerPreference({acceptance_mode:'normal'});
preferences.applyAgentTaskComposerPreferences('validation');assert.equal(preferences.acceptanceMode,'normal');
taskSession.selectTask(null);preferences.modelId='session-only';preferences.effort='medium';
globalThis.localStorage.setItem=()=>{throw Error('quota');};
assert.doesNotThrow(()=>preferences.persistCurrentAgentComposerPreference({model_id:'session-only'}));
preferences.modelId='other';preferences.resetAgentComposerToGlobalDefaults();assert.equal(preferences.modelId,'session-only');
""")
