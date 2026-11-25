import { sendAgentMessage } from "../agent-message-submission.js";
import { escapeHtml } from "../ui-utils.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";

const TASK_TYPES = new Set(["data_join", "feature_analysis", "modeling", "strategy", "vintage"]);
const TERMINAL = new Set(["done", "failed", "cancelled"]);
export function createBadDefinitionPanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask, api = dependencies.api;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries(["Panel", "Form", "Refresh", "Source", "States", "Mob", "AtMob", "Threshold",
    "MinTransitions", "MobSource", "Semantics", "Use", "Submit", "Status"].map(name => [name, get(`badDefinition${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, datasets = [], plans = null, sources = [], selected = null;
  let notice = "", noticeKind = "";
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function clearSource() {
    selected = null; el.Mob.innerHTML = ""; el.States.textContent = "";
    for (const name of ["AtMob", "Threshold", "MinTransitions", "MobSource"]) el[name].value = "";
    el.Semantics.checked = false; el.Use.checked = false;
  }
  function availability() {
    const selectedTask = task(), visible = TASK_TYPES.has(selectedTask?.task_type);
    el.Panel.hidden = !visible;
    if ((visible ? selectedTask.id : "") !== taskId) {
      taskId = visible ? selectedTask.id : ""; generation++; pending = false; snapshot = null; datasets = []; plans = null; sources = [];
      el.Form.reset(); el.Source.innerHTML = ""; clearSource(); status("");
      if (visible && el.Panel.open) void reload();
    }
    for (const input of el.Form.querySelectorAll("input,select,textarea,button")) input.disabled = pending || !visible;
    el.Submit.disabled = pending || !visible || !snapshot || !plans || active() || !selected;
    renderStatus();
    return visible;
  }
  async function readPlans(id) {
    const result = await api(`api/tasks/${encodeURIComponent(id)}/plans`);
    if (!Array.isArray(result.plans)) throw new Error("无法核验计划状态，请刷新。");
    return result.plans.filter(plan => plan.task_id === id);
  }
  async function reload() {
    if (!taskId || pending) return false;
    const id = taskId, view = capture(), version = ++generation;
    pending = true; clearSource(); availability(); status("正在读取来源数据…");
    try {
      const [data, workspace, currentPlans] = await Promise.all([
        (dependencies.listDatasets || listDatasets)(id), (dependencies.getDataWorkspace || getDataWorkspace)(id), readPlans(id),
      ]);
      if (!current(view) || version !== generation) return false;
      if (workspace.task_id && workspace.task_id !== id) throw new Error("数据工作区已变化，请刷新后重新选择。");
      datasets = (data.datasets || []).filter(item => item.task_id === id && item.content_hash);
      snapshot = workspace; plans = currentPlans;
      sources = plans.flatMap(plan => (plan.steps || []).filter(step => step.status === "done" && step.output_ref
        && step.tool_ref?.plugin === "strategy" && step.tool_ref?.tool === "roll_rate_matrix").map(step => ({plan, step})));
      el.Source.innerHTML = '<option value="">请选择已完成滚动率步骤</option>' + sources.map(({plan, step}) =>
        `<option translate="no" value="${escapeHtml(step.id)}">${escapeHtml(plan.goal || plan.id)} · ${escapeHtml(step.title)} · ${escapeHtml(step.id.slice(-8))}</option>`).join("");
      status(sources.length ? "" : "当前任务没有已完成的滚动率来源。", sources.length ? "" : "warning");
      return true;
    } catch (error) {
      if (current(view) && version === generation) { snapshot = null; plans = null; status(error.message || "读取失败，请刷新。", "error"); }
      return false;
    } finally { if (version === generation) pending = false; availability(); }
  }
  async function sourceChanged() {
    clearSource();
    const source = sources.find(item => item.step.id === el.Source.value);
    if (!source) { availability(); return false; }
    const view = capture(), version = ++generation;
    pending = true; availability(); status("正在核验滚动率来源…");
    try {
      const ref = source.step.output_ref.replace(/^metrics:/, "");
      const output = await api(`api/step-outputs/${encodeURIComponent(ref)}`);
      if (!current(view) || version !== generation) return false;
      const dataset = datasets.find(item => item.id === output.assumptions?.dataset_id);
      if (!dataset || dataset.content_hash !== output.source_evidence?.dataset_content_hash || !Array.isArray(output.states))
        throw new Error("滚动率来源已变化，请重新计算或刷新。");
      selected = source;
      el.States.textContent = output.states.join(" → ");
      el.Mob.innerHTML = '<option value="">请选择账龄字段</option>' + (dataset.columns || []).map(column =>
        `<option translate="no" value="${escapeHtml(column.name)}">${escapeHtml(column.name)}</option>`).join("");
      status(""); return true;
    } catch (error) {
      if (current(view) && version === generation) { clearSource(); status(error.message || "读取失败，请刷新。", "error"); }
      return false;
    } finally { if (version === generation) pending = false; availability(); }
  }
  function numeric(value, integer = false) {
    const raw = String(value).trim(), result = Number(raw);
    if (!raw || !Number.isFinite(result) || (integer && !Number.isSafeInteger(result))) throw new Error("请输入有限数值；整数须在可精确表示的范围内。");
    return result;
  }
  function request() {
    if (!selected || !el.Mob.value || !el.MobSource.value.trim()) throw new Error("请选择滚动率来源、账龄字段并声明账龄来源。");
    if (!el.Semantics.checked || !el.Use.checked) throw new Error("请确认状态顺序与候选建议的用途。");
    const body = {source_plan_id: selected.plan.id, source_step_id: selected.step.id, source_output_ref: selected.step.output_ref,
      workspace_revision: snapshot.revision, mob_col: el.Mob.value, mob_source: el.MobSource.value.trim(),
      at_mob: numeric(el.AtMob.value, true), roll_back_threshold: numeric(el.Threshold.value), min_transitions: numeric(el.MinTransitions.value, true),
      state_semantics: "first_good_remaining_delinquent_best_to_worst", use_acknowledgement: "candidate_only_adoption_requires_confirmation"};
    if (body.at_mob < 1 || body.at_mob > 1200 || body.roll_back_threshold < 0 || body.roll_back_threshold > 1
        || body.min_transitions < 1 || body.min_transitions > 10000000) throw new Error("候选账龄须为 1–1200，回滚阈值为 0–1，最小转移数为 1–10000000。");
    return body;
  }
  async function submit(event) {
    event?.preventDefault?.();
    if (pending || !availability() || !snapshot || !plans || active()) return false;
    if (dependencies.workspaceController?.getState()?.dirty) { status("数据工作区有未保存修改，请保存或撤销后刷新。", "error"); return false; }
    let body;
    try { body = request(); } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, view = capture(), version = ++generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:bad-definition", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验坏定义建议来源与口径…");
    try {
      const result = await sendAgentMessage(api, id, {content: "发起坏定义建议，待审阅后执行。", bad_definition_request: body});
      if (!current(view) || version !== generation) return false;
      if (Array.isArray(result.messages)) dependencies.onMessages?.(result.messages, view);
      plans = null;
      status(result.status === "clarification_required" ? "请查看对话提示并补充口径。" : "计划待审阅，尚未执行。", "warning");
      await dependencies.onSubmitted?.(result, view);
      if (!current(view) || version !== generation) return false;
      try {
        const currentPlans = await readPlans(id);
        if (!current(view) || version !== generation) return false;
        plans = currentPlans;
      } catch {
        if (!current(view) || version !== generation) return false;
        status("请求已处理，计划状态暂不可用；请刷新后核对。", "warning");
      }
      return result.status !== "clarification_required";
    } catch (error) {
      if (current(view) && version === generation) {
        if ([409, 412].includes(Number(error.status))) snapshot = null;
        status(error.message || "提交失败，请刷新后重试。", "error");
      }
      return false;
    } finally { if (version === generation) pending = false; dependencies.endActivity?.(lease); availability(); }
  }
  el.Panel.addEventListener("toggle", () => { if (el.Panel.open && !snapshot && !pending) void reload(); });
  el.Refresh.addEventListener("click", () => void reload());
  el.Source.addEventListener("change", () => void sourceChanged());
  el.Form.addEventListener("submit", event => void submit(event));
  return {renderAvailability: availability, reload, submit, sourceChanged,
    acceptPlan(plan) { if (plan?.task_id !== taskId) return; plans = [...(plans || []).filter(item => item.id !== plan.id), plan]; availability(); }};
}
