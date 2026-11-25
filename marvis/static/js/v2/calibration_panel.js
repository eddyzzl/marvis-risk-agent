import { sendAgentMessage } from "../agent-message-submission.js";
import { escapeHtml } from "../ui-utils.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";

const TASK_TYPES = new Set(["modeling"]);
const TERMINAL = new Set(["done", "failed", "cancelled"]);
export function createCalibrationPanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask, api = dependencies.api;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries([
    "Panel", "Form", "Refresh", "Model", "Dataset", "Target", "LabelSource", "LabelObserved", "Source", "InputSpace",
    "SplitCol", "FitValues", "EvalValues", "EvaluationMode", "MissingPolicy", "Method", "MinSamples", "Bins",
    "Probability", "Independence", "Mutation", "Submit", "Status",
  ].map(name => [name, get(`calibration${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, datasets = [], models = [], plans = null;
  let notice = "", noticeKind = "";
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function fields() {
    el.EvalValues.disabled = pending || el.EvaluationMode.value !== "separate";
  }
  function modelChanged() {
    const model = models.find(item => item.id === el.Model.value);
    el.Dataset.value = datasets.some(item => item.id === model?.config?.dataset_id) ? model.config.dataset_id : "";
    datasetChanged();
    el.Independence.checked = false; el.Mutation.checked = false; el.Probability.checked = false;
  }
  function availability() {
    const selected = task(), visible = TASK_TYPES.has(selected?.task_type);
    el.Panel.hidden = !visible;
    if ((visible ? selected.id : "") !== taskId) {
      taskId = visible ? selected.id : ""; generation++; pending = false; snapshot = null; datasets = []; models = []; plans = null;
      el.Form.reset();
      for (const name of ["Model", "Dataset", "SplitCol", "Target"]) el[name].innerHTML = "";
      fields(); status("");
      if (visible && el.Panel.open) void reload();
    }
    for (const input of el.Form.querySelectorAll("input,select,textarea,button")) input.disabled = pending || !visible;
    el.EvalValues.disabled = pending || !visible || el.EvaluationMode.value !== "separate";
    el.Submit.disabled = pending || !visible || !snapshot || !plans || active() || !datasets.length || !models.length;
    renderStatus();
    return visible;
  }
  function datasetChanged() {
    const columns = datasets.find(item => item.id === el.Dataset.value)?.columns || [];
    const options = columns.map(column => `<option translate="no" value="${escapeHtml(column.name)}">${escapeHtml(column.name)}</option>`).join("");
    for (const name of ["SplitCol", "Target"]) el[name].innerHTML = '<option value="">请选择字段</option>' + options;
    el.FitValues.value = ""; el.EvalValues.value = ""; el.LabelObserved.checked = false;
    el.LabelSource.value = ""; el.Source.value = ""; el.InputSpace.value = "";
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
      const [data, workspace, currentPlans, experiments] = await Promise.all([
        (dependencies.listDatasets || listDatasets)(id), (dependencies.getDataWorkspace || getDataWorkspace)(id), readPlans(id),
        api(`api/tasks/${encodeURIComponent(id)}/experiments`),
      ]);
      if (!current(view) || version !== generation) return false;
      if (workspace.task_id && workspace.task_id !== id) throw new Error("数据工作区已变化，请刷新后重新选择。");
      datasets = (data.datasets || []).filter(item => item.task_id === id && item.content_hash);
      snapshot = workspace; plans = currentPlans;
      models = (experiments.experiments || []).filter(item => item.task_id === id && item.artifact_id && (item.config?.target_type || "binary") === "binary");
      el.Model.innerHTML = '<option value="">请选择实验</option>' + models.map(item => `<option translate="no" value="${escapeHtml(item.id)}">${escapeHtml(item.recipe_id)} · ${escapeHtml(item.id.slice(-8))}</option>`).join("");
      el.Dataset.innerHTML = '<option value="">请选择数据</option>' + datasets.map(item => {
        const name = item.original_name || item.display_name || String(item.source_path || item.id).split(/[\\/]/).pop();
        return `<option translate="no" value="${escapeHtml(item.id)}">${escapeHtml(name)} · ${escapeHtml(item.row_count)}</option>`;
      }).join("");
      modelChanged(); fields();
      status(models.length ? "" : "尚无带训练产物的二分类实验。", models.length ? "" : "warning");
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
    const model = models.find(item => item.id === el.Model.value);
    if (!dataset || !model || !el.Target.value || !el.Method.value) throw new Error("请选择实验、数据、标签和校准方法。");
    if (!el.SplitCol.value || !el.FitValues.value.trim() || !el.EvaluationMode.value || (el.EvaluationMode.value === "separate" && !el.EvalValues.value.trim())) throw new Error("请明确分区列、拟合分区和评估方式。");
    if (!el.LabelObserved.checked || !el.LabelSource.value.trim() || !el.Source.value.trim() || !el.InputSpace.value || !el.MissingPolicy.value) throw new Error("请声明观察标签、来源、输入空间及缺失标签处理。");
    if (!el.Probability.checked || !el.Independence.checked || !el.Mutation.checked) throw new Error("请确认概率口径、独立性限制及模型更新范围。");
    const body = {experiment_id: model.id, dataset_id: dataset.id, content_hash: dataset.content_hash, workspace_revision: snapshot.revision,
      target_col: el.Target.value, label_encoding: "1=bad,0=good", label_origin: "observed", label_source: el.LabelSource.value.trim(),
      missing_label_policy: el.MissingPolicy.value, input_space: el.InputSpace.value, source_declaration: el.Source.value.trim(),
      split_col: el.SplitCol.value, fit_values: list(el.FitValues.value), evaluation_mode: el.EvaluationMode.value,
      evaluation_values: el.EvaluationMode.value === "separate" ? list(el.EvalValues.value) : [],
      method: el.Method.value, min_samples: number(el.MinSamples.value, true), n_bins: number(el.Bins.value, true),
      score_semantics: "model_probability_1_bad", independence_acknowledgement: "calibration_does_not_establish_model_independence",
      mutation_acknowledgement: "update_existing_model_pmml_unchanged"};
    if (body.min_samples < 2 || body.min_samples > 10000000 || body.n_bins < 2 || body.n_bins > 1000) throw new Error("最小样本量须为 2–10000000，分箱数须为 2–1000。");
    if (body.target_col === body.split_col || body.fit_values.some(value => body.evaluation_values.includes(value))) throw new Error("标签与分区字段、分离评估与拟合分区不能重叠。");
    if (!body.fit_values.length || (body.evaluation_mode === "separate" && !body.evaluation_values.length)) throw new Error("请明确拟合和评估分区取值。");
    for (const values of [body.fit_values, body.evaluation_values]) if (new Set(values).size !== values.length) throw new Error("分区取值不能重复。");
    return body;
  }
  async function submit(event) {
    event?.preventDefault?.();
    if (pending || !availability() || !snapshot || !plans || active()) return false;
    if (dependencies.workspaceController?.getState()?.dirty) { status("数据工作区有未保存修改，请保存或撤销后刷新。", "error"); return false; }
    let body;
    try { body = request(); } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, view = capture(), version = ++generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:calibration", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验校准来源与口径…");
    try {
      const result = await sendAgentMessage(api, id, {content: "发起模型校准，待审阅后执行。", calibration_request: body});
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
  el.Model.addEventListener("change", modelChanged);
  el.Dataset.addEventListener("change", datasetChanged);
  el.EvaluationMode.addEventListener("change", fields);
  el.Form.addEventListener("submit", event => void submit(event));
  return {renderAvailability: availability, reload, submit,
    acceptPlan(plan) { if (plan?.task_id !== taskId) return; plans = [...(plans || []).filter(item => item.id !== plan.id), plan]; availability(); }};
}
