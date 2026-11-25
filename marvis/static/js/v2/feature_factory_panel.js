import { sendAgentMessage } from "../agent-message-submission.js";
import { escapeHtml } from "../ui-utils.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";

const TASK_TYPES = new Set(["data_join", "feature_analysis", "modeling", "portfolio", "strategy", "vintage"]);
const TERMINAL = new Set(["done", "failed", "cancelled"]);
const OBS = { ObservationId: "observation_id", ObservationEntity: "entity", ObservationTime: "observation_at" };
const DETAIL = { EventId: "event_id", DetailEntity: "entity", EventTime: "event_at", KnownAt: "known_at", Amount: "amount", Distinct: "distinct_value" };

export function createFeatureFactoryPanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const api = dependencies.api;
  const el = Object.fromEntries(["Panel", "Form", "Refresh", "Observations", "Details", ...Object.keys(OBS), ...Object.keys(DETAIL),
    "Namespace", "Timezone", "Unit", "Scale", "CoverageStart", "CoverageEnd", "CoverageBasis", "KnownBasis", "Windows", "Prefix", "Submit", "Status",
  ].map(name => [name, get(`featureFactory${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, datasets = [], plans = null;
  let notice = "", noticeKind = "";
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function availability() {
    const selected = task(), visible = TASK_TYPES.has(selected?.task_type);
    el.Panel.hidden = !visible;
    if ((visible ? selected.id : "") !== taskId) {
      taskId = visible ? selected.id : ""; generation++; pending = false; snapshot = null; datasets = []; plans = null;
      el.Form.reset();
      for (const name of ["Observations", "Details", ...Object.keys(OBS), ...Object.keys(DETAIL)]) el[name].innerHTML = "";
      status("");
      if (visible && el.Panel.open) void reload();
    }
    for (const input of el.Form.querySelectorAll("input,select,textarea,button")) input.disabled = pending || !visible;
    el.Submit.disabled = pending || !visible || !snapshot || !plans || active() || !datasets.length;
    renderStatus();
    return visible;
  }
  function columns(id) {
    return '<option value="">请选择字段</option>' + (datasets.find(item => item.id === id)?.columns || []).map(column =>
      `<option translate="no" value="${escapeHtml(column.name)}">${escapeHtml(column.name)}</option>`).join("");
  }
  function sourceChanged(group, source) { for (const name of Object.keys(group)) el[name].innerHTML = columns(source.value); }
  async function readPlans(id) {
    const result = await api(`api/tasks/${encodeURIComponent(id)}/plans`);
    if (!Array.isArray(result.plans)) throw new Error("无法核验计划状态，请刷新。");
    return result.plans.filter(plan => plan.task_id === id);
  }
  async function reload() {
    if (!taskId || pending) return false;
    const id = taskId, view = capture(), version = ++generation;
    pending = true; availability(); status("正在读取来源数据…");
    try {
      const [data, workspace, currentPlans] = await Promise.all([
        (dependencies.listDatasets || listDatasets)(id), (dependencies.getDataWorkspace || getDataWorkspace)(id), readPlans(id),
      ]);
      if (!current(view) || version !== generation) return false;
      datasets = (data.datasets || []).filter(item => item.task_id === id && item.content_hash);
      snapshot = workspace; plans = currentPlans;
      const options = '<option value="">请选择数据</option>' + datasets.map(item => {
        const name = item.original_name || item.display_name || String(item.source_path || item.id).split(/[\\/]/).pop();
        return `<option translate="no" value="${escapeHtml(item.id)}">${escapeHtml(name)} · ${escapeHtml(item.row_count)} 行</option>`;
      }).join("");
      el.Observations.innerHTML = options; el.Details.innerHTML = options;
      sourceChanged(OBS, el.Observations); sourceChanged(DETAIL, el.Details);
      status(datasets.length ? "" : "请先将观察表和明细表登记到当前任务。", datasets.length ? "" : "warning");
      return true;
    } catch (error) {
      if (current(view) && version === generation) { snapshot = null; plans = null; status(error.message || "读取失败，请刷新。", "error"); }
      return false;
    } finally { if (version === generation) pending = false; availability(); }
  }
  function request() {
    const observations = datasets.find(item => item.id === el.Observations.value), details = datasets.find(item => item.id === el.Details.value);
    if (!observations || !details) throw new Error("请选择观察表和明细表。");
    const mapped = (group, source) => Object.fromEntries(Object.entries(group).map(([name, key]) => {
      const value = el[name].value;
      if (!source.columns?.some(column => column.name === value)) throw new Error("请明确每个字段的角色。");
      return [key, value];
    }));
    const contract = { observation: mapped(OBS, observations), detail: mapped(DETAIL, details) };
    for (const [name, key] of Object.entries({Namespace:"entity_namespace", Timezone:"timezone", Unit:"amount_unit",
      CoverageStart:"coverage_start", CoverageEnd:"coverage_end", CoverageBasis:"coverage_basis", KnownBasis:"known_at_basis", Prefix:"prefix"})) {
      const value = el[name].value.trim();
      if (!value) throw new Error("请补齐实体、时间、金额及覆盖口径；不会自动推断。");
      contract[key] = value;
    }
    if (!/^\d+$/.test(el.Scale.value) || Number(el.Scale.value) > 18) throw new Error("金额小数位必须是 0 至 18 的整数。");
    contract.amount_scale = Number(el.Scale.value);
    contract.windows_days = [...el.Windows.selectedOptions].map(option => Number(option.value));
    if (!contract.windows_days.length) throw new Error("请至少选择一个时间窗。");
    return { observation_dataset_id: observations.id, observation_content_hash: observations.content_hash,
      detail_dataset_id: details.id, detail_content_hash: details.content_hash, workspace_revision: snapshot.revision, contract };
  }
  async function submit(event) {
    event?.preventDefault?.();
    if (pending || !availability() || !snapshot || !plans || active()) return false;
    if (dependencies.workspaceController?.getState()?.dirty) { status("数据工作区有未保存修改，请保存或撤销后刷新。", "error"); return false; }
    let body;
    try { body = request(); } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, view = capture(), version = ++generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:feature-factory", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验明细特征口径…");
    try {
      const result = await sendAgentMessage(api, id, {content: "发起明细特征工厂，待审阅后执行。", feature_factory_request: body});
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
  async function selectResult(requestId, proposalHash) {
    const controller = dependencies.workspaceController, view = capture(), id = taskId;
    if (!id || !controller) return false;
    try {
      const before = controller.getState();
      if (before.taskId !== id || before.dirty || before.loading || before.saving) throw new Error("请先保存或撤销数据工作区的修改。");
      const [result, workspace] = await Promise.all([
        api(`/api/tasks/${encodeURIComponent(id)}/feature-factory/requests/${encodeURIComponent(requestId)}?proposal_hash=${encodeURIComponent(proposalHash)}`),
        (dependencies.getDataWorkspace || getDataWorkspace)(id),
      ]);
      if (!current(view)) return false;
      const now = controller.getState();
      if (now.taskId !== id || now.dirty || now.loading || now.saving || now.serverSnapshot?.revision !== workspace.revision) throw new Error("数据工作区已变化，请刷新后重新选择。");
      if (result.status !== "completed") throw new Error("特征结果尚未完成，不能选择为活动数据。");
      controller.activateDataset({id: result.dataset_id, content_hash: result.content_hash});
      dependencies.onDatasetPrepared?.(view);
      return true;
    } catch (error) { if (current(view)) dependencies.onError?.(error); return false; }
  }
  el.Panel.addEventListener("toggle", () => { if (el.Panel.open && !snapshot && !pending) void reload(); });
  el.Refresh.addEventListener("click", () => void reload());
  el.Observations.addEventListener("change", () => sourceChanged(OBS, el.Observations));
  el.Details.addEventListener("change", () => sourceChanged(DETAIL, el.Details));
  el.Form.addEventListener("submit", submit);
  (dependencies.eventRoot || document).addEventListener("click", event => {
    const button = event.target?.closest?.("[data-feature-factory-use]");
    if (!button || button.disabled) return;
    event.preventDefault(); button.disabled = true;
    void selectResult(button.dataset.featureFactoryUse, button.dataset.proposalHash).finally(() => { button.disabled = false; });
  });
  return {renderAvailability: availability, reload, submit, selectResult, acceptPlan(plan) {
    if (plans && plan?.task_id === taskId) { plans = [...plans.filter(item => item.id !== plan.id), plan]; availability(); }
  }};
}
