import { sendAgentMessage } from "../agent-message-submission.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";

const TYPES = new Set(["data_join", "feature_analysis", "modeling", "strategy"]);
const TERMINAL = new Set(["done", "failed", "cancelled"]);
const METHODS = {strip: "去除首尾空白", lower: "转为小写", upper: "转为大写"};
export function cleanupInstruction(method, columns, keys) {
  if (!columns.length && !keys.length) throw new Error("请选择文本字段或冲突检查键。");
  if (method && !columns.length) throw new Error("请选择文本字段或清空文本处理方式。");
  if (columns.length && !METHODS[method]) throw new Error("请选择文本处理方式。");
  if ([...columns, ...keys].some(name => !/^[\p{L}_][\p{L}\p{N}_]*$/u.test(name)))
    throw new Error("所选字段含特殊分隔符，请通过明确的加工请求处理。");
  return [columns.length ? `将 ${columns.join("、")} ${METHODS[method]}` : "",
    keys.length ? `仅删除完全重复行，按 ${keys.join("、")} 检查并保留同键冲突` : ""].filter(Boolean).join("；");
}
export function createDataCleanupPanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask, api = dependencies.api;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries(["Panel", "Form", "Refresh", "Source", "Method", "Columns", "Keys", "Submit", "Status"].map(name => [name, get(`dataCleanup${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, plans = null;
  let notice = "", noticeKind = "";
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  const workspace = dependencies.getDataWorkspace || getDataWorkspace;
  const datasets = dependencies.listDatasets || listDatasets;
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function availability() {
    const selected = task(), visible = TYPES.has(selected?.task_type);
    el.Panel.hidden = !visible;
    if ((visible ? selected.id : "") !== taskId) {
      taskId = visible ? selected.id : ""; generation++; pending = false; snapshot = null; plans = null;
      el.Form.reset(); el.Source.textContent = ""; el.Columns.replaceChildren(); el.Keys.replaceChildren(); status("");
      if (visible && el.Panel.open) void reload();
    }
    for (const input of el.Form.querySelectorAll("input,select,textarea,button")) input.disabled = pending || !visible;
    el.Submit.disabled = pending || !visible || !snapshot || !plans || active();
    renderStatus(); return visible;
  }
  async function readPlans(id) {
    const result = await api(`api/tasks/${encodeURIComponent(id)}/plans`);
    if (!Array.isArray(result.plans)) throw new Error("无法核验计划状态，请刷新。");
    return result.plans.filter(plan => plan.task_id === id);
  }
  async function reload() {
    if (!taskId || pending) return false;
    const id = taskId, view = capture(), version = ++generation;
    pending = true; snapshot = null; plans = null; availability(); status("正在读取来源数据…");
    try {
      const [data, state, rows] = await Promise.all([datasets(id), workspace(id), readPlans(id)]);
      if (!current(view) || version !== generation) return false;
      const source = data.datasets?.find(item => item.id === state.active_dataset_id && item.task_id === id && item.content_hash === state.active_dataset_content_hash);
      if (!source || (state.task_id && state.task_id !== id)) throw new Error("请先选择并保存活动数据，再刷新清理选项。");
      el.Form.reset(); el.Source.textContent = `${source.id} · ${source.content_hash.slice(0, 12)}`;
      const option = column => { const node = document.createElement("option"); node.value = column.name; node.textContent = column.name; node.setAttribute("translate", "no"); return node; };
      el.Columns.replaceChildren(...source.columns.map(option)); el.Keys.replaceChildren(...source.columns.map(option));
      snapshot = state; plans = rows; status(""); return true;
    } catch (error) {
      if (current(view) && version === generation) { snapshot = null; plans = null; status(error.message || "读取失败，请刷新。", "error"); }
      return false;
    } finally { if (version === generation) pending = false; availability(); }
  }
  async function submit(event) {
    event?.preventDefault();
    if (pending || !availability() || el.Submit.disabled) return false;
    let content;
    try {
      if (dependencies.workspaceController?.getState()?.dirty) throw new Error("数据工作区有未保存修改，请保存或撤销后刷新。");
      content = cleanupInstruction(el.Method.value, [...el.Columns.selectedOptions].map(x => x.value), [...el.Keys.selectedOptions].map(x => x.value));
    } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, view = capture(), version = generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:data-cleanup", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验清理来源…");
    try {
      const state = await workspace(id);
      if (!current(view) || version !== generation) return false;
      if (state.revision !== snapshot.revision || state.active_dataset_id !== snapshot.active_dataset_id || state.active_dataset_content_hash !== snapshot.active_dataset_content_hash)
        throw new Error("数据工作区已变化，请刷新后重新选择。");
      const result = await sendAgentMessage(api, id, {content});
      if (!current(view) || version !== generation) return false;
      if (Array.isArray(result.messages)) dependencies.onMessages?.(result.messages, view);
      plans = null;
      status("请在对话中核对来源版本与清理步骤。", "warning");
      await dependencies.onSubmitted?.(result, view);
      if (!current(view) || version !== generation) return false;
      const rows = await readPlans(id);
      if (!current(view) || version !== generation) return false;
      plans = rows; return true;
    } catch (error) {
      if (current(view) && version === generation) { snapshot = null; status(error.message || "提交失败，请刷新后重试。", "error"); }
      return false;
    } finally { if (version === generation) pending = false; dependencies.endActivity?.(lease); availability(); }
  }
  el.Panel.addEventListener("toggle", () => { if (el.Panel.open && !snapshot && !pending) void reload(); });
  el.Refresh.addEventListener("click", () => void reload());
  el.Form.addEventListener("change", () => { if (!pending && noticeKind === "error") status(""); });
  el.Form.addEventListener("submit", event => void submit(event));
  return {renderAvailability: availability, reload, submit,
    acceptPlan(plan) { if (plan?.task_id !== taskId) return; plans = [...(plans || []).filter(item => item.id !== plan.id), plan]; availability(); }};
}
