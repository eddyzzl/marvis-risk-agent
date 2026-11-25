"""Factory panel races, explicit workspace selection and escaped result metadata."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
import assert from 'node:assert/strict';
import {createFeatureFactoryPanel} from './marvis/static/js/v2/feature_factory_panel.js';
import {renderFeatureFactoryCard} from './marvis/static/js/feature-factory-card.js';
function element(){const events={};return {value:'',open:false,selectedOptions:[],reset(){},querySelectorAll(){return [];},addEventListener(k,v){events[k]=v;},events};}
const elements={};const get=id=>elements[id]||(elements[id]=element());const el=n=>get('featureFactory'+n);
let task={id:'task-a',task_type:'modeling'},posted=false,latePlans=null,lateResult=null,failPlans=false;
let field='名称',state={taskId:task.id,dirty:false,serverSnapshot:{revision:2}};
const posts=[],activated=[],delivered=[];
const panel=createFeatureFactoryPanel({getElementById:get,getSelectedTask:()=>task,eventRoot:element(),
 getDataWorkspace:async()=>({revision:2}),
 listDatasets:async id=>({datasets:['obs','details'].map(kind=>({id:kind+'-'+id,task_id:id,content_hash:'a'.repeat(64),original_name:field,columns:[{name:field}]}))}),
 workspaceController:{getState:()=>state,activateDataset:data=>activated.push(data)},
 api:async(path,options)=>{
  if(options){posted=true;posts.push(JSON.parse(options.body));return {status:'needs_confirmation',messages:[]};}
  if(path.endsWith('/plans')){if(posted&&failPlans)throw Error('failed');if(posted&&latePlans&&path.includes('task-a'))return latePlans();return {plans:[]};}
  if(lateResult)return lateResult();return {status:'completed',dataset_id:'result',content_hash:'b'.repeat(64)};
 },onMessages:(messages,view)=>delivered.push(view),onError:error=>delivered.push(error.message)
});
async function ready(){
 panel.renderAvailability();await panel.reload();
 el('Observations').value='obs-'+task.id;el('Details').value='details-'+task.id;
 el('Observations').events.change();el('Details').events.change();
 for(const name of ['ObservationId','ObservationEntity','ObservationTime','EventId','DetailEntity','EventTime','KnownAt','Amount','Distinct'])el(name).value=field;
 for(const name of ['Namespace','Timezone','Unit','CoverageStart','CoverageEnd','CoverageBasis','KnownBasis','Prefix'])el(name).value='explicit';
 el('Scale').value='2';el('Windows').selectedOptions=[{value:'7'}];
}
'''


def run(script):
    result = subprocess.run(["node", "--input-type=module", "-e", HARNESS + script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_late_plan_read_cannot_change_the_new_task():
    run('''
await ready();let resolvePlans,reached;const read=new Promise(resolve=>reached=resolve);
latePlans=()=>new Promise(resolve=>{resolvePlans=resolve;reached();});
const submission=panel.submit();await read;task={id:'task-b',task_type:'modeling'};await ready();
resolvePlans({plans:[{id:'old',task_id:'task-a',status:'running'}]});
assert.equal(await submission,false);assert.equal(el('Submit').disabled,false);assert.equal(el('Status').textContent,'');assert.equal(posts.length,1);
''')


def test_lost_plan_refresh_blocks_duplicate_creation():
    run('''
await ready();failPlans=true;assert.equal(await panel.submit(),true);
assert.match(el('Status').textContent,/请求已处理/);assert.equal(el('Submit').disabled,true);
assert.equal(await panel.submit(),false);assert.equal(posts.length,1);
assert.equal(posts[0].feature_factory_request.workspace_revision,2);
''')


def test_select_result_only_prepares_workspace_and_rejects_dirty_or_late_views():
    run('''
await ready();assert.equal(await panel.selectResult('request','hash'),true);assert.equal(activated.length,1);
state.dirty=true;assert.equal(await panel.selectResult('request','hash'),false);assert.equal(activated.length,1);
state.dirty=false;let resolveResult;lateResult=()=>new Promise(resolve=>resolveResult=resolve);
const selected=panel.selectResult('request','hash');await Promise.resolve();task={id:'task-b',task_type:'modeling'};await ready();
resolveResult({status:'completed',dataset_id:'wrong',content_hash:'c'.repeat(64)});
assert.equal(await selected,false);assert.equal(activated.length,1);
''')


def test_user_labels_and_result_metadata_cannot_inject_markup_or_remote_links():
    run(r'''
field='名称"><img src=x onerror="probe()">';await ready();
for(const name of ['Observations','Details','ObservationId','Amount']){
 assert.ok(!el(name).innerHTML.includes('<img'));assert.ok(el(name).innerHTML.includes('&lt;img'));assert.ok(el(name).innerHTML.includes('translate="no"'));
}
const metadata={feature_factory_result:{request_id:field,proposal_hash:field,downloads:[{label:field,download_url:'/api/tasks/a/table'},{label:field,download_url:'/api/tasks/a/evidence'}]}};
const html=renderFeatureFactoryCard({metadata});assert.ok(!html.includes('<img'));assert.ok(html.includes('&lt;img'));
metadata.feature_factory_result.downloads[0].download_url='javascript:alert(1)';assert.equal(renderFeatureFactoryCard({metadata}),'');
metadata.feature_factory_result.downloads[0].download_url='https://evil.example/api/tasks/a';assert.equal(renderFeatureFactoryCard({metadata}),'');
''')
