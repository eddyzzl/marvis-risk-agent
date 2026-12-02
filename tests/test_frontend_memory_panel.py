"""Exercise the actual memory controller entry points after facade cleanup."""

from pathlib import Path
import subprocess


def test_memory_view_switch_and_list_inspection_use_current_controller():
    subprocess.run(
        ["node", "--input-type=module", "-e", r'''
import assert from "node:assert/strict";
import { createAgentMemoryPanelController } from "./marvis/static/js/agent-memory-panel.js";
function element(value = "") {
  const classes = new Set();
  return {
    value, innerHTML: "", textContent: "", dataset: {}, attributes: {},
    classList: {
      toggle(name, enabled) { enabled ? classes.add(name) : classes.delete(name); },
      contains(name) { return classes.has(name); },
    },
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(name, callback) { this["on" + name] = callback; },
  };
}
const elements = new Map([
  "agentMemoryStatus", "agentMemoryStatusFilter", "agentMemoryList", "agentMemoryDetail",
  "agentMemorySourceTaskFilterRow", "agentMemoryModelFilterRow", "refreshAgentMemoryButton",
].map((id) => [id, element()]));
elements.get("agentMemoryStatusFilter").value = "active";
const tabs = ["raw", "distillation"].map((mode) => {
  const tab = element(); tab.dataset.agentMemoryView = mode; return tab;
});
globalThis.document = { querySelectorAll: () => tabs };
const calls = [];
const pending = [];
const panel = createAgentMemoryPanelController({
  $: (id) => elements.get(id),
  api: async (url) => {
    calls.push(url);
    if (url.includes("?")) return { items: [{ id: "memory/1", title: "样本口径", status: "active" }] };
    return { distillation: { id: "memory/1", title: "已核对的口径", status: "active" }, events: [] };
  },
  runAction: (action) => pending.push(action()),
});
panel.setViewMode("distillation", { reload: false });
assert.equal(panel.viewMode(), "distillation");
assert.equal(tabs[1].attributes["aria-selected"], "true");
assert.equal(tabs[0].attributes["aria-selected"], "false");
assert.ok(elements.get("agentMemorySourceTaskFilterRow").classList.contains("agent-memory-filter-hidden"));
panel.bind(element());
elements.get("refreshAgentMemoryButton").onclick();
await Promise.all(pending);
assert.ok(calls[0].startsWith("api/agent-memory/distillations?"));
assert.ok(panel.hasItems());
assert.match(elements.get("agentMemoryList").innerHTML, /样本口径/);
let prevented = false;
elements.get("agentMemoryList").onclick({
  preventDefault() { prevented = true; },
  target: { closest: () => ({ dataset: { agentMemoryAction: "inspect", agentMemoryId: "memory/1" } }) },
});
await Promise.all(pending);
assert.equal(prevented, true);
assert.equal(calls.at(-1), "api/agent-memory/distillations/memory%2F1");
assert.match(elements.get("agentMemoryDetail").innerHTML, /已核对的口径/);
panel.setViewMode("raw", { reload: false });
assert.equal(panel.hasItems(), false);
assert.equal(elements.get("agentMemoryDetail").innerHTML, "");
assert.equal(tabs[0].attributes["aria-selected"], "true");
assert.equal(elements.get("agentMemorySourceTaskFilterRow").classList.contains("agent-memory-filter-hidden"), false);
'''],
        cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True, text=True,
    )


def test_memory_delete_keeps_the_audit_detail_and_drops_only_that_row():
    """Replaces a source-substring check (F13): delete shows the server's audit
    detail instead of reloading the list, which would blank the detail pane."""
    subprocess.run(
        ["node", "--input-type=module", "-e", r'''
import assert from "node:assert/strict";
import { createAgentMemoryPanelController } from "./marvis/static/js/agent-memory-panel.js";
const element = () => ({ value: "", innerHTML: "", textContent: "", dataset: {},
  classList: { toggle() {} }, setAttribute() {} });
const elements = new Map();
const $ = (id) => { if (!elements.has(id)) elements.set(id, element()); return elements.get(id); };
globalThis.document = { querySelectorAll: () => [] };
const calls = [];
const panel = createAgentMemoryPanelController({
  $,
  api: async (url, options = {}) => {
    calls.push([url, options.method || "GET"]);
    if (options.method === "DELETE") {
      return { memory: { id: "m1", title: "被删除的口径", status: "deleted" },
               events: [{ event_type: "deleted", actor: "qa" }] };
    }
    return { items: [{ id: "m1", title: "被删除的口径", status: "active" },
                     { id: "m2", title: "保留的口径", status: "active" }] };
  },
  runAction: (action) => action(),
  showPlatformConfirm: async () => true,
});
await panel.loadItems();
await panel.remove("m1");
assert.deepEqual(calls.map(([, method]) => method), ["GET", "DELETE"], "no list reload after delete");
assert.ok(!$("agentMemoryList").innerHTML.includes("被删除的口径"));
assert.ok($("agentMemoryList").innerHTML.includes("保留的口径"));
assert.ok($("agentMemoryDetail").innerHTML.includes("被删除的口径"), "the audit detail stays visible");
'''],
        cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True, text=True,
    )


def test_inline_citation_inspection_waits_for_its_list_and_rejects_stale_details():
    subprocess.run(
        ["node", "--input-type=module", "-e", r'''
import assert from "node:assert/strict";
import { createAgentMemoryPanelController } from "./marvis/static/js/agent-memory-panel.js";
const nodes=new Map();
const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',innerHTML:'',textContent:'',dataset:{},classList:{toggle(){}},setAttribute(){}});return nodes.get(id);};
globalThis.document={querySelectorAll:()=>[]};
const requests=[],actions=[],opens=[];
const panel=createAgentMemoryPanelController({$,
  api:url=>new Promise(resolve=>requests.push({url,resolve})),
  runAction:action=>actions.push(action()),
  openMemorySettings:(...args)=>opens.push(args),openMemoryDetails:()=>{},
});
panel.handleInlineInspect({preventDefault(){},target:{closest:()=>({dataset:{agentMemoryInlineInspect:'memory/1',agentMemoryInlineKind:'raw'}})}});
assert.deepEqual(opens,[['memory-policy',{loadMemoryItems:false}]]);
assert.equal(requests.length,1,'only the list is requested before inspection');
requests[0].resolve({items:[{id:'memory/1',title:'列表条目'}]});
await new Promise(resolve=>setImmediate(resolve));
assert.equal(requests.length,2);
assert.equal(requests[1].url,'api/agent-memory/memory%2F1');
requests[1].resolve({memory:{id:'memory/1',title:'引用记忆详情'}});
await Promise.all(actions);
assert.match($('agentMemoryDetail').innerHTML,/引用记忆详情/);

const list=panel.loadItems();
const inspected=panel.inspect('memory/2');
requests[3].resolve({memory:{id:'memory/2',title:'刚选中的记忆'}});
await inspected;
requests[2].resolve({items:[{id:'memory/1',title:'晚到列表'}]});
await list;
assert.match($('agentMemoryDetail').innerHTML,/刚选中的记忆/,'late list cannot clear a newer selection');

const stale=panel.inspect('old-raw');
panel.setViewMode('distillation',{reload:false});
requests[4].resolve({memory:{id:'old-raw',title:'过期原始记忆'}});
await stale;
assert.equal($('agentMemoryDetail').innerHTML,'','mode switch invalidates an older inspection');
'''],
        cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True, text=True,
    )
