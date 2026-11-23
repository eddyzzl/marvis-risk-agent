import { createLLMSettingsController } from '../../marvis/static/js/llm-settings.js';

/** DOM, transport and cross-domain callbacks around the actual settings owner. */
export function createLLMSettingsFixture({ settings = { models: [], enabled_models: [] }, blockedTaskId = '' } = {}) {
  class Element {
    constructor(id) { this.id=id;this.value='';this.textContent='';this.innerHTML='';this.dataset={};this.hidden=false;this.checked=false;this.open=false;this.listeners=new Map(); }
    focus() { focused=this.id; }
    showModal() { this.open=true; }
    close() { this.open=false; }
    addEventListener(type,handler) { this.listeners.set(type,handler); }
  }
  let focused='', currentBlockedTaskId=blockedTaskId;
  const ids=['llmSettingsStatus','llmEngineEditStatus','llmEngineTestResult','openGovernanceSettingsButton',
    'llmModelProfiles','addLLMModelButton','closeLLMEngineEditButton','cancelLLMEngineEditButton',
    'saveLLMEngineEditButton','testLLMEngineConnectionButton','llmEngineEditTitle','llmEngineDisplayName',
    'llmEngineModelName','llmEngineBaseUrl','llmEngineEnableThinking','llmEngineApiKey','llmEngineEditDialog'];
  const elements=Object.fromEntries(ids.map(id=>[id,new Element(id)]));
  const requests=[], changes=[], saved=[], actions=[];
  let server=structuredClone(settings),controller;
  let respond=async request=>{
    if(request.path.endsWith('/test'))return {ok:true,latency_ms:3,model_echo:'fixture-model'};
    if(request.method==='PUT'){
      const models=request.body.models.map((model,index)=>{
        const next={...model,model_id:model.model_id||`saved-${index}`,has_api_key:Boolean(model.api_key||model.has_api_key)};
        delete next.api_key;return next;
      });
      server={models,enabled_models:models.filter(model=>model.enabled),default_model_id:models[0]?.model_id||''};
    }
    return structuredClone(server);
  };
  controller=createLLMSettingsController({
    $:id=>elements[id]||null,
    api:async(path,options={})=>{
      const request={path,method:options.method||'GET',body:options.body?JSON.parse(options.body):null};
      requests.push(request);return respond(request);
    },
    renderEmptyConversationAction:()=>changes.push({kind:'empty',loaded:controller.loaded,settings:structuredClone(controller.settings)}),
    renderAgentModelOptions:()=>changes.push({kind:'composer',loaded:controller.loaded,settings:structuredClone(controller.settings)}),
    getBlockedTaskId:()=>currentBlockedTaskId,
    onSettingsSaved:taskId=>saved.push(taskId),
    runAction:(action,options)=>{const promise=Promise.resolve(action());actions.push({options,promise});return promise;},
  });
  controller.bind();
  return {
    controller,elements,requests,changes,saved,actions,
    click:id=>elements[id].onclick?.({target:elements[id]}),
    profile(index,action='edit',key=null){
      const selector=`[data-llm-${action}]`,target={dataset:{[action==='remove'?'llmRemove':'llmEdit']:String(index)}};
      elements.llmModelProfiles.listeners.get(key?'keydown':'click')({key,target:{closest:value=>value===selector?target:null},preventDefault(){},stopPropagation(){}});
    },
    flush:()=>Promise.all(actions.map(action=>action.promise)),
    setApi:handler=>{respond=handler;},
    setBlockedTaskId:value=>{currentBlockedTaskId=value;},
    get focused(){return focused;},
  };
}
