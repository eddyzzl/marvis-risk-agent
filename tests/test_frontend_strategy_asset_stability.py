"""Candidate stability keeps exact refs and rejects stale UI responses."""

from pathlib import Path
from html.parser import HTMLParser
import json
import subprocess
import textwrap


ROOT = Path(__file__).parents[1]


def test_asset_stability_selection_and_task_switch_reject_stale_responses():
    script = r"""
    import assert from 'node:assert/strict';
    import { mountStrategyAssetStabilityPanel } from './marvis/static/js/v2/strategy_asset_stability_panel.js';
    const calls = [];
    globalThis.fetch = (url, options = {}) => new Promise(resolve => {
      calls.push({url, options, resolve});
    });
    const flush = async () => { for (let i = 0; i < 5; i++) await Promise.resolve(); };
    const reply = async (call, value) => {
      call.resolve({ok: true, json: async () => value}); await flush();
    };
    const source = {artifact_id:'source-exact', artifact_content_hash:'source-sha', asset_id:'asset-exact', asset_hash:'asset-sha'};
    const sample = {bundle_artifact_id:'bundle-exact', expected_bundle_artifact_content_hash:'bundle-sha', membership_artifact_id:'membership-exact', expected_membership_artifact_content_hash:'membership-sha', expected_bundle_id:'bundle-id', expected_sample_design_id:'sample-id', expected_sample_design_content_hash:'sample-sha'};
    const catalogue = {sources:[{source_kind:'complete_tree',ref:source}], samples:[{ref:sample,counts:{development:6,validation:2,oot:2}}], evidence:[]};
    class Root {
      constructor() { this.listeners = new Map(); this.nodes = new Map(); }
      set innerHTML(value) {
        this.html = value; this.nodes.clear();
        const body = {textContent:''};
        Object.defineProperty(body,'innerHTML',{set: html => {
          body.html = html;
          const selectors = ['source','sample','freeze','measure','report','refresh','existing-freeze','resume','status','results'];
          for (const name of selectors) {
            const key = `[data-asset-${name}]`;
            const node = {value:'', disabled: name === 'measure' || name === 'report', textContent:'', innerHTML:'', hasAttribute: attr => attr === `data-asset-${name}`, closest: () => node, insertAdjacentHTML: (_position,text) => { node.innerHTML += text; }};
            Object.defineProperty(node,'isConnected',{get: () => this.nodes.get(key) === node});
            this.nodes.set(key,node);
          }
        }});
        this.nodes.set('[data-asset-stability-body]',body);
      }
      querySelector(selector) { return this.nodes.get(selector) || null; }
      querySelectorAll() { return [{dataset:{assetPartition:'validation'}},{dataset:{assetPartition:'oot'}}]; }
      addEventListener(type, callback, options) {
        const callbacks = this.listeners.get(type) || new Set(); callbacks.add(callback); this.listeners.set(type,callbacks);
        options.signal.addEventListener('abort',() => callbacks.delete(callback),{once:true});
      }
      async emit(type, event = {}) { for (const callback of this.listeners.get(type) || []) await callback(event); }
    }
    const root = new Root();
    mountStrategyAssetStabilityPanel(root,'first-task');
    await reply(calls[0],catalogue);
    root.querySelector('[data-asset-source]').value = '0';
    root.querySelector('[data-asset-sample]').value = '0';
    const pending = root.emit('click',{target:root.querySelector('[data-asset-freeze]')});
    assert.deepEqual(JSON.parse(calls[1].options.body),{source_ref:source,sample_design_ref:sample,partitions:['validation','oot']});
    await root.emit('change');
    await reply(calls[1],{ref:{stability_id:'stale-freeze'}}); await pending;
    assert.equal(root.querySelector('[data-asset-measure]').disabled,true);
    assert.equal(root.querySelector('[data-asset-report]').disabled,true);
    assert.equal(root.querySelector('[data-asset-results]').innerHTML,'');
    assert.match(root.querySelector('[data-asset-status]').textContent,/选择已变化/);
    const pendingFresh = root.emit('click',{target:root.querySelector('[data-asset-freeze]')});
    const frozen = {artifact_id:'freeze-exact',artifact_content_hash:'freeze-sha',stability_id:'freeze-id',content_hash:'freeze-content'};
    await reply(calls[2],{ref:frozen}); await pendingFresh;
    assert.equal(root.querySelector('[data-asset-measure]').disabled,false);
    const pendingMeasure = root.emit('click',{target:root.querySelector('[data-asset-measure]')});
    assert.deepEqual(JSON.parse(calls[3].options.body),{frozen_ref:frozen});
    mountStrategyAssetStabilityPanel(root,'second-task');
    await reply(calls[4],catalogue);
    await reply(calls[3],{ref:{stability_id:'first-task-measure'},evidence:{}}); await pendingMeasure;
    assert.equal(root.querySelector('[data-asset-results]').innerHTML,'');
    assert.equal(root.querySelector('[data-asset-measure]').disabled,true);
    assert.equal(calls[4].url,'/api/tasks/second-task/strategy-asset-stability');
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", textwrap.dedent(script)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_asset_stability_real_render_encodes_counts_and_filters_downloads():
    script = r"""
    import assert from 'node:assert/strict';
    import { mountStrategyAssetStabilityPanel } from './marvis/static/js/v2/strategy_asset_stability_panel.js';
    const attack = '\"><img src=x onerror="boundary_probe()">';
    const safe = '/api/tasks/task-boundary/task-artifacts/art/download?expected_content_hash=hash&preview=1';
    const rejected = ['javascript:boundary_probe()', '//evil.test/api/tasks/x',
      'https://evil.test/api/tasks/x', '/api/tasks/../../admin',
      '/api/tasks/%2e%2e/%2e%2e/admin', '/api/tasks/x\\..\\..\\admin',
      '/api/tasks/x\n/download'];
    globalThis.document = {baseURI:'https://example.test/proxy/8877/', body:{dataset:{}}};
    const source = {asset_id:'source'};
    const sample = {expected_sample_design_id:'sample'};
    const catalogue = {sources:[{source_kind:'complete_tree',ref:source}],
      samples:[{ref:sample,counts:{development:attack,validation:attack,oot:attack}}],
      evidence:[{kind:'strategy_asset_independent_stability_json',
        ref:{artifact_id:'catalogue-art',artifact_content_hash:'hash',stability_id:'existing'},
        evidence:{freeze:{source_kind:'complete_tree'}}}]};
    class Root {
      constructor() { this.listeners = new Map(); this.nodes = new Map(); }
      set innerHTML(value) {
        this.html = value;
        const body = {textContent:''};
        Object.defineProperty(body,'innerHTML',{set: html => {
          body.html = html;
          for (const name of ['source','sample','freeze','measure','report','refresh','existing-freeze','resume','status','results']) {
            const node = {value:'',isConnected:true,disabled:false,textContent:'',innerHTML:'',
              hasAttribute: attr => attr === `data-asset-${name}`,closest: () => node,
              insertAdjacentHTML: (_position,text) => { node.innerHTML += text; }};
            this.nodes.set(`[data-asset-${name}]`,node);
          }
        }});
        this.nodes.set('[data-asset-stability-body]',body);
      }
      querySelector(selector) { return this.nodes.get(selector) || null; }
      querySelectorAll() { return [{dataset:{assetPartition:'validation'}}]; }
      addEventListener(type, callback) { this.listeners.set(type,callback); }
      async click(name) { await this.listeners.get('click')({target:this.querySelector(`[data-asset-${name}]`)}); }
    }
    const captured = [];
    for (const measuredUrl of [safe, rejected[0]]) {
      const requests = [];
      globalThis.fetch = async (url, options = {}) => {
        requests.push({url,options});
        let payload;
        if (url.endsWith('/freeze')) payload = {ref:{stability_id:'frozen'}};
        else if (url.endsWith('/measure')) payload = {ref:{stability_id:'measured'},
          evidence:{baseline:{sample_count:10},partitions:[{partition:'validation',
            psi_vs_development:0.125,small_sample:false,
            buckets:[{bucket_id:'b1',count:attack,share:0.2,bad_rate:0.04}]}]},
          artifacts:[{url:measuredUrl}]};
        else if (url.endsWith('/report-proposal')) payload = {proposal:'exact'};
        else if (url.endsWith('/report')) payload = {artifacts:[
          {format:'json',download_url:safe},
          ...rejected.map((url,index) => ({format:`blocked-${index}`,url})),
          {format:attack,url:safe}]};
        else payload = catalogue;
        return new Response(JSON.stringify(payload),{status:200,headers:{'content-type':'application/json'}});
      };
      const root = new Root();
      mountStrategyAssetStabilityPanel(root,'task-boundary');
      await new Promise(resolve => setImmediate(resolve));
      captured.push({kind:'catalogue',html:root.querySelector('[data-asset-stability-body]').html});
      root.querySelector('[data-asset-source]').value = '0';
      root.querySelector('[data-asset-sample]').value = '0';
      await root.click('freeze'); await root.click('measure');
      const result = root.querySelector('[data-asset-results]');
      captured.push({kind:measuredUrl === safe ? 'measure-safe' : 'measure-blocked',html:result.innerHTML});
      result.innerHTML = '';
      await root.click('report');
      captured.push({kind:'report',html:result.innerHTML});
      assert.ok(requests.every(request => request.url.startsWith('https://example.test/proxy/8877/api/tasks/')));
      assert.deepEqual(JSON.parse(requests.find(request => request.url.endsWith('/freeze')).options.body),
        {source_ref:source,sample_design_ref:sample,partitions:['validation']});
    }
    console.log(JSON.stringify({captured,attack,safe}));
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", textwrap.dedent(script)],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    output = json.loads(result.stdout)

    class Markup(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = []
            self.text = []

        def handle_starttag(self, tag, attrs):
            assert tag not in {"img", "script", "iframe"}
            assert not any(name.lower().startswith("on") for name, _ in attrs)
            if tag == "a":
                self.links.append(dict(attrs)["href"])

        def handle_data(self, data):
            self.text.append(data)

    for view in output["captured"]:
        parsed = Markup()
        parsed.feed(view["html"])
        assert output["attack"] in "".join(parsed.text)
        assert all(link.startswith("api/tasks/") for link in parsed.links)
        if view["kind"] == "measure-blocked":
            assert not parsed.links
            assert "确切证据不可下载" in "".join(parsed.text)
        elif view["kind"] == "report":
            assert parsed.links == [output["safe"][1:]] * 2
        elif view["kind"] == "measure-safe":
            assert parsed.links == [output["safe"][1:]]
            assert "20.00%" in view["html"] and "0.125000" in view["html"]
