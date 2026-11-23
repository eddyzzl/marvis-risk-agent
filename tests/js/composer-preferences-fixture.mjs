import '../../marvis/static/js/pet_catalog.js';
import { createComposerPreferences } from '../../marvis/static/js/composer-preferences.js';
import { createComposerPreferencesController } from '../../marvis/static/js/composer-preferences-controller.js';
import { agentComposerPreferenceStorageKey, agentTaskComposerStorageKey } from '../../marvis/static/js/state.js';

/** Storage, DOM and confirmation boundaries for the actual preference modules. */
export function createComposerPreferencesFixture(taskSession, {
  settings = { default_model_id: '', enabled_models: [] }, storage = new Map(), tasks = [],
  confirm = async () => true,
} = {}) {
  const calls = [], frames = [], documentListeners = new Map(), windowListeners = new Map();
  globalThis.localStorage = { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) };
  class Element {
    constructor(id = '') { this.id=id;this.dataset={};this.hidden=false;this.attrs={};this.textContent='';this.listeners=new Map(); }
    setAttribute(k,v) { this.attrs[k]=v; }
    focus() { document.activeElement=this; }
    blur() { if(document.activeElement===this)document.activeElement=null; }
    addEventListener(type,fn) { if(!this.listeners.has(type))this.listeners.set(type,[]);this.listeners.get(type).push(fn); }
    dispatchEvent(event) { const value={type:event.type,target:this,currentTarget:this,key:event.key};this['on'+event.type]?.(value);for(const fn of this.listeners.get(event.type)||[])fn(value); }
  }
  globalThis.HTMLElement = Element;
  const option=(textContent='',value='')=>({value,textContent,selected:false});
  globalThis.Option=class { constructor(textContent,value){Object.assign(this,option(textContent,value));} };
  class Select extends Element {
    constructor(id,values=[]) { super(id);this.options=values.map(v=>option(v,v));this.value=values[0]||'';this.disabled=false;this.writes=0;
      this.chip={dataset:{},hidden:false,contains:node=>node===this,classList:{contains:name=>name==='agent-composer-acceptance'&&id.includes('Acceptance')},querySelector:()=>null}; }
    closest() { return this.chip; }
    get innerHTML() { return ''; }
    set innerHTML(_value) { this.writes++;this.options=[];this.value=''; }
    appendChild(item) { this.options.push(item);if(item.selected)this.value=item.value; }
    replaceChildren(...items) { this.options=items;this.value=items.find(o=>o.selected)?.value||items[0]?.value||''; }
    querySelector(selector) { return selector.includes('auto_accept')?this.options.find(o=>o.value==='auto_accept')||null:null; }
  }
  const elements={
    agentModelSelect:new Select('agentModelSelect'),
    agentEffortSelect:new Select('agentEffortSelect',['low','medium','high']),
    agentAcceptanceModeSelect:new Select('agentAcceptanceModeSelect',['normal','auto_accept']),
    configureAgentModelButton:new Element('configureAgentModelButton'),
    agentComposerNotice:new Element('agentComposerNotice'),
  };
  const home = Object.keys(elements).filter(id=>id.endsWith('Select')).map(id=>{
    const value=new Select(id.replace('agent','home'));value.dataset.mirrors=id;elements[value.id]=value;return value;
  });
  globalThis.document={activeElement:null,getElementById:id=>elements[id]||null,createElement:()=>option(),
    querySelectorAll:selector=>selector==='#homeComposer select[data-mirrors]'?home:[],
    addEventListener:(name,fn)=>documentListeners.set(name,fn),
  };
  globalThis.window={addEventListener:(name,fn)=>windowListeners.set(name,fn)};
  globalThis.requestAnimationFrame=callback=>frames.push(callback);
  const preferences=createComposerPreferences({taskSession,findTaskInCache:id=>tasks.find(t=>t.id===id)||null});
  const controller=createComposerPreferencesController({
    $:id=>elements[id]||null,taskSession,preferences,getLLMSettings:()=>settings,
    feedback:{clearActionStatusOverride:()=>calls.push(['clear']),setActionStatusOverride:(...args)=>calls.push(['override',...args])},
    showPlatformConfirm:async options=>{calls.push(['confirm',options]);return confirm(options);},
    onClearance:()=>calls.push(['clearance']),
  });
  return {controller,preferences,elements,home,storage,settings,calls,frames,documentListeners,windowListeners,
    globalKey:agentComposerPreferenceStorageKey,taskKey:agentTaskComposerStorageKey};
}
