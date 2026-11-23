"""Settings controls preserve saved credentials and recover failed edits."""

import json

import pytest

from tests.test_frontend_scroll_signature_behaviour import run_node


SETUP = """
const {createLLMSettingsFixture}=await import('./tests/js/llm-settings-fixture.mjs');
const savedModel={model_id:'saved',display_name:'Stored <engine>',model_name:'fixture-model',api_base_url:'https://example.invalid/v1',has_api_key:true,enabled:true};
const initial={models:[savedModel],enabled_models:[savedModel],default_model_id:'saved'};
const fill=(elements,key='')=>{
  elements.llmEngineDisplayName.value=' Updated engine ';
  elements.llmEngineModelName.value=' changed-model ';
  elements.llmEngineBaseUrl.value=' https://example.invalid/changed ';
  elements.llmEngineApiKey.value=key;
};
"""


def test_saved_engine_edit_tests_stored_key_and_saves_without_overwriting_it():
    run_node(SETUP + """
const f=createLLMSettingsFixture({settings:initial,blockedTaskId:'original-task'});
await f.controller.loadLLMSettings();
assert.equal(f.controller.loaded,true);
assert.match(f.elements.llmModelProfiles.innerHTML,/Stored &lt;engine&gt;/);
f.profile(0,'edit','Enter');
assert.equal(f.elements.llmEngineEditDialog.open,true);
assert.equal(f.elements.llmEngineApiKey.value,'');
assert.equal(f.elements.llmEngineApiKey.placeholder,'留空保持不变');
assert.equal(f.focused,'llmEngineDisplayName');
fill(f.elements);
await f.click('testLLMEngineConnectionButton');
assert.deepEqual(f.requests.at(-1).body,{api_base_url:'https://example.invalid/changed',model_name:'changed-model',api_key:'',model_id:'saved'});
assert.match(f.elements.llmEngineTestResult.textContent,/连接成功/);
await f.click('saveLLMEngineEditButton');
const saved=f.requests.find(request=>request.method==='PUT').body;
assert.equal(saved.default_model_id,'');
assert.equal(saved.models[0].display_name,'Updated engine');
assert.equal(saved.models[0].has_api_key,true);
assert.equal(Object.hasOwn(saved.models[0],'api_key'),false);
assert.equal(f.controller.settings.models[0].model_name,'changed-model');
assert.equal(f.elements.llmEngineEditDialog.open,false);
assert.deepEqual(f.saved,['original-task']);
""")


@pytest.mark.parametrize("operation", ["add", "edit", "remove"])
def test_failed_profile_changes_restore_the_saved_models(operation):
    run_node(SETUP + """
const operation=__OPERATION__;
const f=createLLMSettingsFixture({settings:initial});await f.controller.loadLLMSettings();
f.setApi(async request=>{assert.equal(request.method,'PUT');throw Error('fixture save failure');});
if(operation==='remove')f.profile(0,'remove');
else {
  if(operation==='add')f.click('addLLMModelButton');else f.profile(0);
  fill(f.elements,operation==='add'?'fixture-only-value':'');
  await f.click('saveLLMEngineEditButton');
}
await f.flush();
assert.deepEqual(f.controller.settings.models,[savedModel]);
assert.match(f.elements.llmModelProfiles.innerHTML,/Stored &lt;engine&gt;/);
assert.equal(f.saved.length,0);
const status=operation==='remove'?f.elements.llmSettingsStatus:f.elements.llmEngineEditStatus;
assert.equal(status.textContent,'fixture save failure');
if(operation!=='remove')assert.equal(f.elements.llmEngineEditDialog.open,true);
""".replace("__OPERATION__", json.dumps(operation)))


def test_failed_silent_load_clears_model_availability_without_replacing_status():
    run_node(SETUP + """
const f=createLLMSettingsFixture({settings:initial});await f.controller.loadLLMSettings();
f.controller.setLLMSettingsStatus('keep existing notice');
f.setApi(async()=>{throw Error('fixture load failure');});
await f.controller.loadLLMSettings({silent:true});
assert.equal(f.controller.loaded,false);
assert.deepEqual(f.controller.settings,{models:[],enabled_models:[],default_model_id:''});
assert.equal(f.elements.llmSettingsStatus.textContent,'keep existing notice');
assert.equal(f.changes.at(-1).loaded,false);
assert.deepEqual(f.changes.at(-1).settings.enabled_models,[]);
assert.match(f.elements.llmModelProfiles.innerHTML,/还没有配置模型/);
await f.controller.loadLLMSettings();
assert.equal(f.elements.llmSettingsStatus.textContent,'fixture load failure');
""")


def test_connection_preflight_rejects_missing_fields_and_reports_service_failure():
    run_node(SETUP + """
const f=createLLMSettingsFixture();f.click('addLLMModelButton');
await f.click('testLLMEngineConnectionButton');
assert.equal(f.requests.length,0);
assert.match(f.elements.llmEngineTestResult.textContent,/API 地址与模型名称/);
fill(f.elements);await f.click('testLLMEngineConnectionButton');
assert.equal(f.requests.length,0);assert.match(f.elements.llmEngineTestResult.textContent,/API 密钥/);
f.elements.llmEngineApiKey.value='fixture-only-value';
f.setApi(async()=>({ok:false,error_detail:'fixture connection refusal'}));
await f.click('testLLMEngineConnectionButton');
assert.equal(f.requests.length,1);
assert.equal(f.elements.llmEngineTestResult.textContent,'fixture connection refusal');
f.setApi(async()=>{throw Error('fixture transport failure');});
await f.click('testLLMEngineConnectionButton');
assert.equal(f.elements.llmEngineTestResult.textContent,'fixture transport failure');
""")


def test_delayed_save_keeps_the_original_blocked_task_for_the_resume_guard():
    run_node(SETUP + """
const f=createLLMSettingsFixture({settings:initial,blockedTaskId:'task-a'});
await f.controller.loadLLMSettings();f.profile(0);fill(f.elements);
let resolveSave;f.setApi(()=>new Promise(resolve=>{resolveSave=resolve;}));
const pending=f.click('saveLLMEngineEditButton');
f.setBlockedTaskId('task-b');resolveSave(initial);await pending;
assert.deepEqual(f.saved,['task-a']);
assert.equal(f.controller.loaded,true);
""")
