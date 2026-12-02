"""F17: per-task panel state lives in the task session, exercised through app.js code.

Each test slices the real app.js functions and runs them in node against the
real ``createTaskSession()``; DOM and rendering collaborators are recorded
doubles so the assertions are about state ownership and render decisions.
"""

import subprocess
from pathlib import Path

from tests.javascript_source import slice_function

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "marvis/static/app.js").read_text(encoding="utf-8")


def run_node(body: str, *functions: str) -> None:
    helpers = "\n".join(slice_function(APP, name) for name in functions)
    script = '''
import assert from "node:assert/strict";
import { createTaskSession } from "./marvis/static/js/task-session.js";
import { signatureFromParts } from "./marvis/static/js/ui-utils.js";
const taskSession = createTaskSession();
const taskRequests = taskSession.requests;
const calls = [];
''' + helpers + body
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, timeout=20,
    check=False)
    assert result.returncode == 0, result.stderr


def test_panel_groups_are_sealed_and_owned_per_session():
    run_node('''
const other = createTaskSession();
taskSession.panels.metrics.values = { ks: 0.3 };
assert.deepEqual(other.panels.metrics.values, {});
assert.throws(() => { taskSession.panels.metrics.valuez = 1; }, TypeError);
assert.throws(() => { taskSession.panels.extra = {}; }, TypeError);
assert.deepEqual(Object.keys(taskSession.panels).sort(),
  ["contract", "metrics", "notebook", "reportDraft", "scroll"]);
''')


METRIC_DOUBLES = '''
import {createValidationMetricPreview} from "./marvis/static/js/validation-metric-preview.js";
let modelName = "A卡";
const element = {dataset:{},querySelectorAll:()=>[],addEventListener(){},
  set innerHTML(html){calls.push(["card",html]);}};
globalThis.document={getElementById:id=>id==="metricPreview"?element:null};
const {renderMetricPreview,rememberScoreEvidence}=createValidationMetricPreview({
  taskSession, renderSignatures:{}, workbenchTask:()=>({model_name:modelName}),
  workbenchTaskId:()=>taskSession.taskId, renderMetricSectionVisibility(){},
  taskFailureStage:()=>"", usesPmmlScoringWorkflow:()=>true,
});
const sections = [{ title: "分箱", tables: [{ layout: "bin_table" }] }];
'''


def test_metric_preview_records_owner_and_skips_identical_repaints():
    run_node(METRIC_DOUBLES + '''
taskSession.selectTask({ id: "a" });
renderMetricPreview({ ks: 0.31 }, null, sections);
assert.equal(taskSession.panels.metrics.valuesTaskId, "a");
assert.deepEqual(taskSession.panels.metrics.tableSections,sections);
// A poll with the same payload leaves the DOM alone.
renderMetricPreview({ ks: 0.31 }, null, sections);
assert.equal(calls.filter(([kind]) => kind === "card").length, 1);
// The model name and the score tile are part of the signature.
modelName = "B卡";
renderMetricPreview();
taskSession.panels.metrics.scoreEvidence = { kind: "pmml", taskId: "a", data: {status:"pass",input_row_count:7,success_count:7} };
renderMetricPreview();
const html=calls.filter(([kind])=>kind==="card").map(([,value])=>value);
assert.equal(html.length,3);
assert.match(html[0],/A卡/); assert.match(html[1],/B卡/);
assert.doesNotMatch(html[1],/PMML 打分，成功行数/);
assert.match(html[2],/PMML 打分，成功行数/);
''')


def test_score_evidence_keeps_tile_on_empty_poll_and_repaints_only_its_owner():
    run_node(METRIC_DOUBLES + '''
taskSession.selectTask({ id: "a" });
renderMetricPreview({ ks: 0.31 }, null, sections);
const cards = () => calls.filter(([kind]) => kind === "card").length;
taskSession.panels.metrics.sectionsOwnerId = "b";
rememberScoreEvidence("pmml", { status: "pass" }, "a");
// The sections on screen belong to another model: remember, do not repaint.
assert.equal(taskSession.panels.metrics.scoreEvidence.kind, "pmml");
assert.equal(cards(), 1);
// An empty poll for the same model keeps the tile.
rememberScoreEvidence("pmml", {}, "a");
assert.equal(taskSession.panels.metrics.scoreEvidence.data.status, "pass");
taskSession.panels.metrics.sectionsOwnerId = "a";
rememberScoreEvidence("reproducibility", {summary:{status:"pass",mismatch_count:0}}, "a");
assert.equal(cards(), 2);
// Unchanged evidence never repaints.
rememberScoreEvidence("reproducibility", {summary:{status:"pass",mismatch_count:0}}, "a");
assert.equal(cards(), 2);
''')


CONTRACT_DOUBLES = '''
let pmml = true;
let current = "m1";
const usesPmmlScoringWorkflow = () => pmml;
const workbenchTaskId = () => current;
const taskFailureStage = () => "";
const taskStopped = () => false;
const taskBusyAction = () => "";
const stepFingerprint = steps => steps.length;
const notebookStepsForRail = () => [];
const metricStepsForRail = () => [];
const contract = taskSession.panels.contract;
'''


def test_pmml_run_waits_only_for_the_current_models_unconfirmed_contract():
    run_node(CONTRACT_DOUBLES + '''
import {createValidationStepActions} from './marvis/static/js/validation-step-actions.js';
const {stepActionBlockedReason}=createValidationStepActions({taskSession,workbenchTaskId,usesPmmlScoringWorkflow});
const WAIT = "请先确认上面的验证字段";
assert.equal(stepActionBlockedReason("notebook"), "");
contract.value = { status: "pending_confirmation" };
contract.taskId = "m2";
assert.equal(stepActionBlockedReason("notebook"), "", "another model's contract never blocks");
contract.taskId = "m1";
assert.equal(stepActionBlockedReason("notebook"), WAIT);
assert.equal(stepActionBlockedReason("report"), "");
pmml = false;
assert.equal(stepActionBlockedReason("notebook"), "");
pmml = true;
contract.value = { status: "ready" };
assert.equal(stepActionBlockedReason("notebook"), "");
''')


def test_workflow_rail_signature_follows_the_current_contract_status():
    run_node(CONTRACT_DOUBLES + '''
const task = { id: "m1", status: "scanned" };
const {createWorkbenchStatusFixture}=await import('./tests/js/workbench-status-fixture.mjs');
const {workflowStepperSignature}=await createWorkbenchStatusFixture(taskSession);
const before = workflowStepperSignature(task);
contract.taskId = "m1";
contract.value = { status: "pending_confirmation" };
const pending = workflowStepperSignature(task);
assert.notEqual(pending, before);
contract.value = { status: "ready" };
assert.notEqual(workflowStepperSignature(task), pending);
// Another model's contract does not churn this rail.
contract.taskId = "m2";
assert.equal(workflowStepperSignature(task), before);
''')


NOTEBOOK_DOUBLES = '''
import {createValidationStepModel} from "./marvis/static/js/validation-step-model.js";
const notebookStepTone = status => status === "ok" ? "succeeded" : (status === "error" ? "failed" : "pending");
const {v2WorkflowSubsteps}=createValidationStepModel({taskSession,notebookStepTone});
'''


def test_logical_substeps_read_evidence_from_the_sessions_notebook_steps():
    run_node(NOTEBOOK_DOUBLES + '''
taskSession.panels.notebook.steps = [{ id: "system-repro-parse", status: "ok", detail: "kept" }];
const running = v2WorkflowSubsteps("notebook", "running");
assert.deepEqual(running.map(step => [step.id, step.status]),
  [["system-repro-parse", "ok"], ["system-repro-pmml", "pending"], ["system-repro-validate", "pending"]]);
assert.equal(running[0].detail, "kept");
assert.equal(running[0].system, true);
assert.deepEqual(v2WorkflowSubsteps("notebook", "failed").map(step => step.status), ["succeeded", "pending", "pending"]);
assert.deepEqual(v2WorkflowSubsteps("notebook", "succeeded").map(step => step.status), ["succeeded", "succeeded", "succeeded"]);
assert.deepEqual(v2WorkflowSubsteps("notebook", "stopped").map(step => step.status), ["succeeded", "stopped", "stopped"]);
taskSession.panels.notebook.steps = [];
assert.deepEqual(v2WorkflowSubsteps("notebook", "failed").map(step => step.status), ["failed", "pending", "pending"]);
''')


def test_notebook_renderer_stores_every_normalized_step_and_repaints_the_rail():
    run_node('''
await import("./marvis/static/js/pet_catalog.js");
const {createValidationScanEvidence} = await import("./marvis/static/js/validation-scan-evidence.js");
const mergePendingSystemSteps = steps => [...steps, { id: "system-pending" }];
const renderReproducibilitySectionVisibility = () => calls.push("repro");
const renderMetricSectionVisibility = () => calls.push("metrics");
const renderWorkflowStepper = () => calls.push(["rail", taskSession.panels.notebook.steps.length]);
const steps = Array.from({ length: 12 }, (_, index) => ({ id: `cell-${index}` }));
const {renderNotebookSteps}=createValidationScanEvidence({taskSession, mergePendingSystemSteps,
  renderReproducibilitySectionVisibility,renderMetricSectionVisibility,renderWorkflowStepper});
steps.push({id:"system-repro-parse",system:true,cell_indexes:[1,2],source_previews:["a","b"]});
renderNotebookSteps(steps,[{cell_index:1,status:"running"},{cell_index:2,status:"done"}]);
assert.deepEqual(taskSession.panels.notebook.steps[12].cell_indexes,[2]);
assert.deepEqual(taskSession.panels.notebook.steps[12].source_previews,["b"]);
assert.equal(taskSession.panels.notebook.steps[12].status,"done");
assert.equal(taskSession.panels.notebook.steps.length, 14);
assert.deepEqual(calls, ["repro", "metrics", ["rail", 14]]);
''')


def test_agent_conversation_does_not_jump_while_its_scroll_is_being_restored():
    run_node("""
const { createScrollFixture } = await import("./tests/js/result-scroll-fixture.mjs");
const view = createScrollFixture(taskSession);
taskSession.selectTask({ id: "a" });
assert.equal(view.follows(), true);
const scroll = taskSession.panels.scroll;
scroll.suppressAutoScrollTaskId = "a";
assert.equal(view.follows(), false);
scroll.suppressAutoScrollTaskId = "b";
assert.equal(view.follows(), true);
taskSession.panels.reportDraft.expanded = true;
assert.equal(view.follows(), false);
taskSession.panels.reportDraft.expanded = false;
view.scroll(300);
assert.equal(view.follows(), false);
view.scroll(600);
assert.equal(view.follows(), true);
""")


def test_result_scroll_is_remembered_except_while_this_task_restores_it():
    run_node("""
const { createScrollFixture } = await import("./tests/js/result-scroll-fixture.mjs");
const view = createScrollFixture(taskSession);
taskSession.selectTask({ id: "a" });
view.scroll(200);
assert.deepEqual(JSON.parse(view.stored.get("positions")), { a: 200 });
taskSession.panels.scroll.pendingRestoreTaskId = "a";
view.scroll(330);
assert.deepEqual(JSON.parse(view.stored.get("positions")), { a: 200 });
taskSession.panels.scroll.pendingRestoreTaskId = "b";
view.scroll(450);
assert.deepEqual(JSON.parse(view.stored.get("positions")), { a: 450 });
""")
