import { sendAgentMessage } from "../agent-message-submission.js";
import { escapeHtml } from "../ui-utils.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";

const TASK_TYPES = new Set(["modeling"]);
const TERMINAL = new Set(["done", "failed", "cancelled"]);
export function createRejectInferencePanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask, api = dependencies.api;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries([
    "Panel", "Form", "Refresh", "UseDataset", "Dataset", "Target", "Decision", "Accepted", "Rejected", "DecisionSource",
    "SplitCol", "TrainValues", "HoldoutValues", "NoHoldout", "LabelSource", "LabelObserved", "Method", "Rate", "Weight",
    "ScoreMode", "Scored", "ScoreCol", "ScoreDirection", "Unscored", "UnscoredPolicy", "ExcludeHoldout", "TrainingOnly", "Submit", "Status",
  ].map(name => [name, get(`rejectInference${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, datasets = [], plans = null;
  let notice = "", noticeKind = "";
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function fields() {
    el.Scored.hidden = el.ScoreMode.value !== "column";
    el.Unscored.hidden = el.ScoreMode.value !== "none";
    el.HoldoutValues.disabled = pending || el.NoHoldout.checked;
  }
  function operationChanged() {
    el.UnscoredPolicy.innerHTML = '<option value="">请选择无评分口径</option>' +
      (el.Method.value === "parceling" ? '<option value="source_order_parceling">按来源顺序分配</option>' :
        el.Method.value === "fuzzy_augmentation" ? '<option value="uniform_fuzzy">全局统一概率</option>' : '');
    fields();
  }
  function availability() {
    const selected = task(), visible = TASK_TYPES.has(selected?.task_type);
    el.Panel.hidden = !visible;
    if ((visible ? selected.id : "") !== taskId) {
      taskId = visible ? selected.id : ""; generation++; pending = false; snapshot = null; datasets = []; plans = null;
      el.Form.reset();
      for (const name of ["Dataset", "SplitCol", "Target", "Decision", "ScoreCol"]) el[name].innerHTML = "";
      operationChanged(); status("");
      if (visible && el.Panel.open) void reload();
    }
    for (const input of el.Form.querySelectorAll("input,select,textarea,button")) input.disabled = pending || !visible;
    el.HoldoutValues.disabled = pending || !visible || el.NoHoldout.checked;
    el.Submit.disabled = pending || !visible || !snapshot || !plans || active() || !datasets.length;
    renderStatus();
    return visible;
  }
  function datasetChanged() {
    const columns = datasets.find(item => item.id === el.Dataset.value)?.columns || [];
    const options = columns.map(column => `<option translate="no" value="${escapeHtml(column.name)}">${escapeHtml(column.name)}</option>`).join("");
    for (const name of ["SplitCol", "Target", "Decision", "ScoreCol"]) el[name].innerHTML = '<option value="">请选择字段</option>' + options;
    el.TrainValues.value = ""; el.HoldoutValues.value = ""; el.NoHoldout.checked = false; el.LabelObserved.checked = false;
    el.Accepted.value = ""; el.Rejected.value = ""; el.DecisionSource.value = ""; el.LabelSource.value = "";
  }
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
      if (workspace.task_id && workspace.task_id !== id) throw new Error("数据工作区已变化，请刷新后重新选择。");
      datasets = (data.datasets || []).filter(item => item.task_id === id && item.content_hash);
      snapshot = workspace; plans = currentPlans;
      el.Dataset.innerHTML = '<option value="">请选择数据</option>' + datasets.map(item => {
        const name = item.original_name || item.display_name || String(item.source_path || item.id).split(/[\\/]/).pop();
        return `<option translate="no" value="${escapeHtml(item.id)}">${escapeHtml(name)} · ${escapeHtml(item.row_count)}</option>`;
      }).join("");
      datasetChanged(); fields();
      status(datasets.length ? "" : "当前任务尚无已登记数据。", datasets.length ? "" : "warning");
      return true;
    } catch (error) {
      if (current(view) && version === generation) { snapshot = null; plans = null; status(error.message || "读取失败，请刷新。", "error"); }
      return false;
    } finally { if (version === generation) pending = false; availability(); }
  }
  function number(value, integer = false) {
    const raw = String(value).trim(), result = Number(raw);
    if (!raw || !Number.isFinite(result) || (integer && !Number.isSafeInteger(result))
        || (/^[+-]?\d+$/.test(raw) && !Number.isSafeInteger(result))) throw new Error("请输入有限数值；整数须在可精确表示的范围内。");
    return result;
  }
  const list = value => String(value).split(/[,，、]/).map(part => part.trim()).filter(Boolean);
  function request() {
    const dataset = datasets.find(item => item.id === el.Dataset.value);
    if (!dataset || !el.Target.value || !el.Decision.value || !el.Method.value) throw new Error("请选择数据、标签、决策字段和推断方法。");
    if (!el.SplitCol.value || !el.TrainValues.value.trim() || (!el.NoHoldout.checked && !el.HoldoutValues.value.trim())) throw new Error("请明确分区列、训练分区和评估分区，或显式选择无评估分区。");
    if (!el.LabelObserved.checked || !el.LabelSource.value.trim() || !el.DecisionSource.value.trim()) throw new Error("请声明观察标签、编码及标签和决策来源。");
    if (!el.Accepted.value.trim() || !el.Rejected.value.trim()) throw new Error("请明确通过和拒绝取值。");
    if (!el.ExcludeHoldout.checked || !el.TrainingOnly.checked) throw new Error("请确认排除未观察评估样本，并将推断标签仅用于训练。");
    const body = {dataset_id: dataset.id, content_hash: dataset.content_hash, workspace_revision: snapshot.revision,
      target_col: el.Target.value, label_encoding: "1=bad,0=good", label_origin: "observed", label_source: el.LabelSource.value.trim(),
      decision_col: el.Decision.value, accepted_values: list(el.Accepted.value), rejected_values: list(el.Rejected.value), decision_source: el.DecisionSource.value.trim(),
      fit: {scope: "training", split_col: el.SplitCol.value, train_values: list(el.TrainValues.value), holdout_values: el.NoHoldout.checked ? [] : list(el.HoldoutValues.value)},
      method: el.Method.value, reject_bad_rate: number(el.Rate.value), reject_weight: number(el.Weight.value), score_mode: el.ScoreMode.value,
      holdout_rejected_policy: "exclude_unobserved", acknowledgement: "inferred_training_only_not_observed"};
    if (body.reject_bad_rate < 0 || body.reject_bad_rate > 1 || body.reject_weight <= 0) throw new Error("拒绝坏率须在 0 到 1 之间，权重须大于 0。");
    if (body.score_mode === "column" && el.ScoreCol.value && el.ScoreDirection.value) {
      Object.assign(body, {score_col: el.ScoreCol.value, score_direction: el.ScoreDirection.value});
    } else if (body.score_mode === "none" && el.UnscoredPolicy.value) body.unscored_policy = el.UnscoredPolicy.value;
    else throw new Error("请明确评分列和方向，或选择无评分口径。");
    const roles = [body.target_col, body.decision_col, body.fit.split_col, ...(body.score_col ? [body.score_col] : [])];
    if (new Set(roles).size !== roles.length) throw new Error("标签、决策、分区与评分字段不能重叠。");
    if (body.accepted_values.some(value => body.rejected_values.includes(value)) || body.fit.train_values.some(value => body.fit.holdout_values.includes(value))) throw new Error("通过与拒绝取值、训练与评估分区不能重叠。");
    return body;
  }
  async function submit(event) {
    event?.preventDefault?.();
    if (pending || !availability() || !snapshot || !plans || active()) return false;
    if (dependencies.workspaceController?.getState()?.dirty) { status("数据工作区有未保存修改，请保存或撤销后刷新。", "error"); return false; }
    let body;
    try { body = request(); } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, view = capture(), version = ++generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:reject-inference", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验拒绝推断假设…");
    try {
      const result = await sendAgentMessage(api, id, {content: "发起拒绝推断，待审阅后执行。", reject_inference_request: body});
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
  async function selectDataset() {
    const controller = dependencies.workspaceController, view = capture(), id = taskId, version = generation;
    const selected = datasets.find(item => item.id === el.Dataset.value);
    if (!id || !controller || pending) return false;
    try {
      if (!selected) throw new Error("请选择数据。");
      const before = controller.getState();
      if (before.taskId !== id || before.dirty || before.loading || before.saving) throw new Error("请先保存或撤销数据工作区的修改。");
      const [data, workspace] = await Promise.all([
        (dependencies.listDatasets || listDatasets)(id), (dependencies.getDataWorkspace || getDataWorkspace)(id),
      ]);
      if (!current(view) || version !== generation) return false;
      const now = controller.getState();
      if (now.taskId !== id || now.dirty || now.loading || now.saving || now.serverSnapshot?.revision !== workspace.revision) throw new Error("数据工作区已变化，请刷新后重新选择。");
      const fresh = (data.datasets || []).find(item => item.task_id === id && item.id === selected.id);
      if (!fresh || fresh.content_hash !== selected.content_hash) throw new Error("数据工作区已变化，请刷新后重新选择。");
      controller.activateDataset({id: fresh.id, content_hash: fresh.content_hash});
      dependencies.onDatasetPrepared?.(view);
      return true;
    } catch (error) { if (current(view)) status(error.message || "选择失败，请刷新后重试。", "error"); return false; }
  }
  el.Refresh.addEventListener("click", () => void reload());
  el.UseDataset.addEventListener("click", () => void selectDataset());
  el.Dataset.addEventListener("change", datasetChanged); el.Method.addEventListener("change", operationChanged);
  for (const name of ["ScoreMode", "NoHoldout"]) el[name].addEventListener("change", fields);
  el.Form.addEventListener("submit", submit);
  return {renderAvailability: availability, reload, submit, selectDataset, acceptPlan(plan) {
    if (plans && plan?.task_id === taskId) { plans = [...plans.filter(item => item.id !== plan.id), plan]; availability(); }
  }};
}
