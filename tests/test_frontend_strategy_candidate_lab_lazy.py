"""Deferred strategy controls mount before form resets and server draft binding."""

from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("entry", ["selectTask(current)", "refresh(current.id)"])
def test_strategy_body_mounts_once_before_reset_and_keeps_server_drafts(entry):
    script = r'''
import assert from "node:assert/strict";
import {createStrategyCandidateLabController} from "./marvis/static/js/v2/strategy_candidate_lab_controller.js";
const events = [], requests = [], store = new Map();
let mounted = false, mountCount = 0, boundClicks = 0, current = null;
const fragment = {};
const launcher = {open: false, hidden: false, scrollIntoView() {}};
const field = {type: "text", tagName: "INPUT", value: "default", dataset: {candidateLabField: "note"}};
const form = {
  dataset: {candidateLabWorkflow: "lazy_fixture"},
  querySelector: () => null,
  querySelectorAll: () => [field],
  closest: () => launcher,
  reset() { assert.equal(mounted, true); events.push("reset"); field.value = "default"; },
};
const panel = {
  dataset: {}, classList: {toggle() {}}, setAttribute() {},
  querySelector: selector => mounted && selector.includes('data-candidate-lab-workflow="lazy_fixture"') ? form : null,
  querySelectorAll: selector => mounted && selector === "[data-candidate-lab-form]" ? [form] : [],
};
const slot = {innerHTML: "", addEventListener(type) { if (type === "click") boundClicks += 1; }};
const ids = {
  strategyCandidateLabPanel: panel,
  strategyCandidateLabBody: {hidden: true},
  strategyCandidateLabToggle: {setAttribute() {}},
  strategyCandidateLabSummary: {innerHTML: ""},
  strategyCandidateLabStatus: {dataset: {}},
  strategyCandidateLabTemplate: {
    content: fragment,
    replaceWith(content) {
      assert.equal(content, fragment);
      mountCount += 1; mounted = true; events.push("mount");
      ids.strategyWorkbenchState = slot;
      ids.strategyCandidateLabResults = {innerHTML: ""};
      delete ids.strategyCandidateLabTemplate;
    },
  },
};
const binding = {
  head_revision: 3, history: [], evidence_hash: "a".repeat(64), invalidated_selections: [],
  draft: {schema_version: "strategy.workbench-draft.v1", fields: [
    {workflow: "lazy_fixture", field: "note", kind: "narrative", values: ["server intent"]},
  ], open_workflows: ["lazy_fixture"], scroll_top: 0},
};
// Disable only synthetic timers; the real controller still uses its API wire.
globalThis.setTimeout = () => 1;
globalThis.clearTimeout = () => {};
globalThis.fetch = async url => {
  requests.push(String(url));
  return new Response(JSON.stringify(String(url).endsWith("/executions")
    ? {items: [], evidence_hash: "a".repeat(64)} : binding),
    {headers: {"content-type": "application/json"}});
};
const controller = createStrategyCandidateLabController({
  $: id => ids[id] || null,
  storage: {getItem: key => store.get(key) ?? null, setItem: (key, value) => store.set(key, value), removeItem: key => store.delete(key)},
  getSelectedTask: () => current, getSelectedTaskId: () => current?.id || "",
  getBlockedReason: () => "",
  getStrategyCandidateLab: async taskId => ({task_id: taskId, can_start: true, candidates: {}, workflow: {}}),
});
controller.bind({addEventListener() {}});
controller.render(); controller.renderAvailability();
await controller.selectTask(null); await controller.refresh();
assert.equal(mountCount, 0);
assert.equal(boundClicks, 0);
assert.deepEqual(requests, []);
current = {id: "strategy-one", task_type: "strategy"};
await controller.ENTRY;
assert.deepEqual(events, ["mount", "reset"]);
assert.equal(boundClicks, 1);
assert.equal(field.value, "server intent");
assert.equal(launcher.open, true);
assert.ok(requests.some(url => url.endsWith("/strategy-workbench/draft")));
assert.ok(requests.some(url => url.endsWith("/strategy-workbench/executions")));
assert.equal(ids.strategyCandidateLabBody.hidden, true);
field.value = "edited intent";
controller.handleClick({target: {closest: query => query === "[data-candidate-lab-fold-toggle]" ? {} : null}, preventDefault() {}});
controller.handleClick({target: {closest: query => query === "[data-candidate-lab-fold-toggle]" ? {} : null}, preventDefault() {}});
assert.equal(field.value, "edited intent");
assert.equal(controller.reveal("lazy_fixture"), true);
assert.equal(ids.strategyCandidateLabBody.hidden, false);
assert.equal(store.get("marvis_strategy_candidate_lab_expanded_v1:strategy-one"), "1");
await controller.selectTask(current);
controller.render();
assert.equal(field.value, "edited intent");
assert.equal(mountCount, 1);
assert.equal(boundClicks, 1);
assert.equal(events.filter(event => event === "reset").length, 1);
current = null;
controller.clear();
assert.equal(mountCount, 1);
'''.replace("controller.ENTRY", f"controller.{entry}")
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr or result.stdout
