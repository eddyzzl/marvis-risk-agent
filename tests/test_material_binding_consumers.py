"""Execute the complete material-dialog module at its DOM and API boundaries."""
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PRELUDE = r'''
import assert from 'node:assert/strict';
import * as m from './marvis/static/js/material-binding-dialog.js';
const base = {selection:{},candidates:{
  notebook:[{relative_path:'model.ipynb',role:'notebook'}],
  sample:[{relative_path:'sample.csv',role:'sample'},{relative_path:'manual.csv',role:'sample'}],
  model_pmml:[{relative_path:'model.pmml',role:'model_pmml'},{relative_path:'new & model.pmml',role:'model_pmml'}],
  data_dictionary:[{relative_path:'dict.csv',role:'data_dictionary',recommended:true,
    metadata_compatibility:{status:'compatible'}}],
}};
const selected={notebook_path:'model.ipynb',sample_path:'sample.csv',pmml_path:'model.pmml',dictionary_path:'dict.csv'};
const task={id:'task',task_type:'validation',run_mode:'agent'};
const nodes=new Map();
const $=id=>{
  if(!nodes.has(id))nodes.set(id,{listeners:{},value:'',disabled:false,open:false,hidden:false,
    addEventListener(type,fn){this.listeners[type]=fn;},showModal(){this.open=true;},close(){this.open=false;}});
  return nodes.get(id);
};
const selects=Object.fromEntries(Object.entries(selected).map(([field,value])=>[field,{value,dataset:{materialBindingField:field}}]));
globalThis.document={querySelectorAll:()=>Object.values(selects),querySelector:()=>selects.dictionary_path};
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const fire=(id,type,event={})=>$(id).listeners[type](event);
'''


def _node(body):
    result = subprocess.run(["node", "--input-type=module"], input=PRELUDE + body,
                            cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr or result.stdout


def test_material_defaults_honor_user_choice_then_unique_recommendation_and_explain_status():
    _node(r'''
const payload=structuredClone(base);
payload.selection={...selected,dictionary_path:'manual-dict.csv'};
payload.candidates.data_dictionary.push({relative_path:'manual-dict.csv',role:'data_dictionary',metadata_compatibility:{status:'compatible'}});
assert.equal(m.autoMaterialSelection(payload).dictionary_path,'manual-dict.csv');
payload.selection.dictionary_path='missing.csv';
assert.equal(m.autoMaterialSelection(payload).dictionary_path,'dict.csv');
payload.candidates.data_dictionary[0].recommended=false;
assert.equal(m.autoMaterialSelection(payload),null);
payload.candidates.data_dictionary=[{relative_path:'bad.csv',role:'data_dictionary',recommended:true,metadata_compatibility:{status:'incompatible'}}];
assert.equal(m.autoMaterialSelection(payload),null);
payload.candidates.data_dictionary=[{relative_path:'checked.csv',role:'data_dictionary',metadata_compatibility:{status:'compatible'}}];
assert.equal(m.autoMaterialSelection(payload),null);
const html=m.renderRoleRow({role:'data_dictionary',field:'dictionary_path'},[
  base.candidates.data_dictionary[0],payload.candidates.data_dictionary[0],
  {relative_path:'large.csv',metadata_compatibility:{status:'not_evaluated'}},
], 'dict.csv');
for(const label of ['dict.csv · 推荐：与 PMML 完整匹配','checked.csv · 与 PMML 匹配','large.csv · 需人工确认'])assert.ok(html.includes(label),label);
''')


def test_material_dialog_autosaves_only_unambiguous_materials_and_opens_with_actionable_errors():
    _node(r'''
let payload=structuredClone(base), failSave=false;
payload.candidates.sample=payload.candidates.sample.slice(0,1);
payload.candidates.model_pmml=payload.candidates.model_pmml.slice(0,1);
const puts=[];
const controller=m.createMaterialBindingDialogController({$,api:async(url,options)=>{
  if(options?.method==='PUT'){puts.push(JSON.parse(options.body));if(failSave)throw new Error('save unavailable');return {task:{...task,saved:true}};}
  return payload;
}});controller.bind();
assert.equal((await controller.ensureMaterialSelection(task)).saved,true);
assert.deepEqual(puts,[selected]);assert.equal($('materialBindingDialog').open,false);
let pending=controller.ensureMaterialSelection(task,{force:true});await tick();
assert.equal($('materialBindingDialog').open,true);assert.equal(puts.length,1);
fire('materialBindingCancelButton','click');assert.equal(await pending,null);
failSave=true;pending=controller.ensureMaterialSelection(task);await tick();
assert.equal($('materialBindingDialog').open,true);
assert.equal($('materialBindingStatus').textContent,'save unavailable');
assert.equal($('materialBindingStatus').className,'status error');
fire('materialBindingCancelButton','click');await pending;
payload={...payload,selection:selected,supplement_upload_supported:false,candidates:{...payload.candidates,
  data_dictionary:[{relative_path:'dict.csv',metadata_compatibility:{status:'incompatible',blocking_errors:['missing importance column alias']}}]}};
pending=controller.ensureMaterialSelection(task);await tick();
assert.equal($('materialBindingDialog').open,true);
assert.match($('materialBindingStatus').textContent,/importance/);
assert.equal($('materialBindingUploadLabel').hidden,true);
await fire('materialBindingConfirmButton','click');assert.equal(puts.length,2);
fire('materialBindingCancelButton','click');await pending;
''')


def test_pmml_changes_clear_dictionary_block_confirm_ignore_stale_results_and_preserve_other_choices():
    _node(r'''
const pendingRequests=[];
const controller=m.createMaterialBindingDialogController({$,api:(url)=>{
  if(!url.includes('?'))return Promise.resolve(base);
  return new Promise(resolve=>pendingRequests.push({url,resolve}));
}});controller.bind();
const opened=controller.ensureMaterialSelection(task,{force:true});await tick();
const change=path=>{selects.pmml_path.value=path;fire('materialBindingRows','change',{target:selects.pmml_path});};
change('old.pmml');change('new & model.pmml');
assert.equal(selects.dictionary_path.value,'');assert.equal($('materialBindingConfirmButton').disabled,true);
assert.equal(pendingRequests[1].url,'/api/tasks/task/materials?pmml_path=new%20%26%20model.pmml');
selects.sample_path.value='manual.csv';
const latest={...structuredClone(base),recommendation:true};
latest.candidates.data_dictionary=[{relative_path:'new-dict.csv',recommended:true,metadata_compatibility:{status:'compatible'}}];
pendingRequests[0].resolve(base);await tick();
assert.equal($('materialBindingConfirmButton').disabled,true);
pendingRequests[1].resolve(latest);await tick();
assert.equal($('materialBindingConfirmButton').disabled,false);
const html=$('materialBindingRows').innerHTML;
for(const choice of ['new &amp; model.pmml','new-dict.csv','manual.csv','model.ipynb'])assert.ok(html.includes(`value="${choice}" selected`),choice);
assert.match($('materialBindingStatus').textContent,/已推荐/);
fire('materialBindingCancelButton','click');await opened;
''')


def test_supplement_upload_posts_files_and_selects_new_dictionary_without_changing_sample():
    _node(r'''
const calls=[];
let uploaded=false;
const payload=structuredClone(base);
payload.candidates.data_dictionary.push({relative_path:'Supp/fixed.csv',role:'data_dictionary',metadata_compatibility:{status:'compatible'}});
const controller=m.createMaterialBindingDialogController({$,api:async(url,options)=>{
  calls.push([url,options]);
  if(options?.method==='POST'){
    assert.deepEqual(options.body.getAll('files').map(file=>file.name),['fixed.csv']);
    uploaded=true;return {files:[{relative_path:'Supp/fixed.csv'}]};
  }
  return uploaded?payload:base;
}});controller.bind();
const opened=controller.ensureMaterialSelection(task,{force:true});await tick();
selects.sample_path.value='manual.csv';
const input={files:[new File(['feature,category,importance\nage,A,1'],'fixed.csv')],value:'chosen'};
await fire('materialBindingFileInput','change',{target:input});
assert.equal(calls[1][0],'/api/tasks/task/materials/files');
assert.equal(calls[2][0],'/api/tasks/task/materials?pmml_path=model.pmml');
assert.ok($('materialBindingRows').innerHTML.includes('value="Supp/fixed.csv" selected'));
assert.ok($('materialBindingRows').innerHTML.includes('value="manual.csv" selected'));
assert.equal(input.value,'');assert.equal($('materialBindingConfirmButton').disabled,false);
assert.match($('materialBindingStatus').textContent,/确认后 Agent 会重新扫描/);
fire('materialBindingCancelButton','click');await opened;
''')
