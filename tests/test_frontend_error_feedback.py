"""User-facing errors preserve structured control data without exposing JSON."""

from tests.test_frontend_v2_api_state import run_node


def test_error_copy_codes_payloads_and_locales_are_independent():
    run_node(r'''
    import assert from 'node:assert/strict';
    import { describeError, errorDiagnostic, ApiError, apiConflictKind, formatErrorDetail } from './marvis/static/js/api.js';
    import { setUiLocale } from './marvis/static/js/i18n.js';
    const rows = [
      {detail:{code:'unknown_code',next_action:'请先绑定当前会话身份。'}},
      {detail:{code:'blind_oot_budget_prevents_task_deletion'}},
      {status:409,detail:{code:'a_future_unknown_code',secret:'do-not-display'}},
      {detail:{unexpected:{api_key:'do-not-display'}}},
      new Error('请求失败'),
    ];
    await setUiLocale('zh-CN');
    for(const row of rows) assert.doesNotMatch(describeError(row),/[{}]|[a-z]+_[a-z_]+|do-not-display/);
    assert.match(describeError(rows[0]),/绑定/);
    assert.match(describeError(rows[1]),/盲测预算/);
    assert.equal(errorDiagnostic(rows[2]),'a_future_unknown_code · HTTP 409');
    assert.equal(errorDiagnostic(rows[3]),'');
    assert.equal(formatErrorDetail({problems:['missing tool']}),'missing tool');
    assert.doesNotMatch(formatErrorDetail('<!DOCTYPE html><html>Error</html>'),/<html|DOCTYPE/);
    await setUiLocale('en');
    for(const row of rows) assert.doesNotMatch(describeError(row),/[{}\u3400-\u9fff]|[a-z]+_[a-z_]+|do-not-display/);
    assert.match(describeError(rows[0]),/identity/);
    assert.match(describeError(rows[1]),/blind evaluation/);
    const stale = new ApiError('arbitrary localized text',{status:409,detail:{code:'confirmation_snapshot_stale'}});
    assert.equal(apiConflictKind(stale),'confirmation_snapshot_stale');
    assert.equal(apiConflictKind(new ApiError('task already has an active stage',{status:409,detail:{code:'different_conflict'}})),'other_conflict');
    assert.equal(apiConflictKind(new ApiError('task already has an active stage',{status:409})),'active_driver_job');
    ''')


def test_api_deadline_cancellation_and_connection_events_never_replay_actions():
    run_node(r'''
    import assert from 'node:assert/strict';
    import { api, apiPost, onApiConnectionResult } from './marvis/static/js/api.js';
    globalThis.document={baseURI:'http://marvis.local/proxy/8123/',body:{dataset:{marvisLocalToken:'synthetic'}}};
    const observations=[], calls=[];
    const stop=onApiConnectionResult(value=>observations.push(value));
    globalThis.fetch=(url,options)=>new Promise((resolve,reject)=>{
      calls.push({url,options});
      options.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')),{once:true});
    });
    await assert.rejects(apiPost('/api/actions',{approved:true},{timeoutMs:10}),e=>e.detail.code==='request_timeout');
    assert.equal(calls.length,1); assert.deepEqual(observations,[false]);
    assert.equal(calls[0].options.timeoutMs,undefined);
    assert.equal(calls[0].options.headers['X-Marvis-Token'],'synthetic');
    const owner=new AbortController();
    const pending=api('/api/actions',{signal:owner.signal,timeoutMs:10000});
    owner.abort(); await assert.rejects(pending,e=>e.name==='AbortError');
    assert.deepEqual(observations,[false]);
    globalThis.fetch=async()=>{throw new TypeError('Failed to fetch');};
    await assert.rejects(api('/api/actions'),e=>e.detail.code==='network_unavailable');
    await assert.rejects(api('https://unrelated.example.test/api'),e=>e.detail.code==='network_unavailable');
    assert.deepEqual(observations,[false,false]);
    globalThis.fetch=async()=>new Response(JSON.stringify({detail:{code:'identity_resource_forbidden'}}),{status:403,headers:{'content-type':'application/json'}});
    await assert.rejects(api('/api/actions'),e=>e.status===403 && e.detail.code==='identity_resource_forbidden');
    assert.deepEqual(observations,[false,false,true]);
    globalThis.fetch=async()=>new Response('<html>broken upstream</html>',{headers:{'content-type':'application/json'}});
    await assert.rejects(api('/api/actions'),e=>e.detail.code==='invalid_response');
    assert.deepEqual(observations,[false,false,true,true]);
    stop();
    ''')


def test_request_deadlines_allow_server_model_budget_and_large_file_transfers():
    run_node(r'''
    import assert from 'node:assert/strict';
    import { api } from './marvis/static/js/api.js';
    import { agentMessageTimeoutMs, sendAgentMessage } from './marvis/static/js/agent-message-submission.js';
    const original=setTimeout, delays=[];
    globalThis.setTimeout=(callback,delay)=>{delays.push(delay);return original(callback,delay);};
    globalThis.fetch=async()=>new Response('{}',{headers:{'content-type':'application/json'}});
    await api('/api/read');await api('/api/write',{method:'POST'});await api('/api/file',{responseType:'blob'});
    assert.deepEqual(delays,[30000,960000,960000]);
    const settings={enabled_models:[{model_id:'slow',turn_max_seconds:1800},{model_id:'default',turn_max_seconds:900}]};
    assert.equal(agentMessageTimeoutMs(settings,{model_id:'slow'}),1860000);
    assert.equal(agentMessageTimeoutMs(settings,{model_id:'default'}),960000);
    assert.equal(agentMessageTimeoutMs(settings),1860000);
    await sendAgentMessage(api,'budgeted',{content:'explain',model_id:'slow'},{timeoutMs:agentMessageTimeoutMs(settings,{model_id:'slow'})});
    assert.equal(delays.at(-1),1860000);
    globalThis.setTimeout=original;
    ''')


def test_material_reasons_use_codes_before_legacy_prose():
    run_node(r'''
    import assert from 'node:assert/strict';
    import { metadataUnavailableReason } from './marvis/static/js/material-binding-dialog.js';
    const result=metadataUnavailableReason({metadata_compatibility:{reason_codes:['missing_importance_column'],blocking_errors:['unrelated text in any language']}});
    assert.match(result,/importance/);assert.match(result,/补充/);assert.doesNotMatch(result,/unrelated/);
    assert.equal(metadataUnavailableReason({metadata_compatibility:{reason_codes:[],blocking_errors:['missing feature column alias']}}),'');
    assert.match(metadataUnavailableReason({metadata_compatibility:{blocking_errors:['missing feature column alias']}}),/feature/);
    assert.doesNotMatch(metadataUnavailableReason({metadata_compatibility:{reason_codes:['future_reason_code']}}),/future_reason_code|undefined/);
    ''')


def test_delivery_tones_follow_structured_status_even_when_labels_disagree():
    run_node(r'''
    import assert from 'node:assert/strict';
    import { renderModelDeliveryPanel } from './marvis/static/js/v2/model_delivery_panel.js';
    const signals = {stability:'稳定',stability_status:'warning',calibration:'需说明',calibration_status:'neutral',delivery:'可移交',delivery_status:'warning'};
    const render = business_signals => renderModelDeliveryPanel({metadata:{model_delivery:{task_id:'t',source_tool:'select_experiment',business_signals}}});
    const tones = html => Object.fromEntries([...html.matchAll(/class="model-delivery-business-card" data-signal-kind="([^"]+)">\s*<span>([^<]+)<\/span>/g)].map(m=>[m[2],m[1]]));
    assert.deepEqual(tones(render(signals)),{'稳定性':'warning','特征数':'neutral','校准':'neutral','交付':'warning'});
    assert.deepEqual(tones(render({stability:'稳定',calibration:'需说明',delivery:'可移交'})),{'稳定性':'ready','特征数':'neutral','校准':'warning','交付':'ready'});
    ''')
