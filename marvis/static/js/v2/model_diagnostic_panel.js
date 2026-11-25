import { sendAgentMessage } from "../agent-message-submission.js";
import { escapeHtml } from "../ui-utils.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";

const TERMINAL = new Set(["done", "failed", "cancelled"]);

export function createModelDiagnosticPanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const api = dependencies.api;
  const task = dependencies.getSelectedTask;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries([
    "Panel", "Form", "Operation", "Model", "CsiFields", "SegmentFields", "InputMode", "Dataset",
    "Single", "Multiple", "Months", "AddMonth", "MonthCol", "Features", "Source", "Warn", "Fail",
    "Segment", "Split", "MinRows", "MaxSegments", "MissingSegment", "LabelSource", "LabelEncoding",
    "Refresh", "Submit", "Status",
  ].map(name => [name, get(`modelDiagnostic${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, models = [], datasets = [], plans = null;
  let notice = "", noticeKind = "";
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));

  function status(text, kind = "") {
    notice = text; noticeKind = kind;
    renderStatus();
  }
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function availability() {
    const selected = task();
    const visible = selected?.task_type === "modeling";
    el.Panel.hidden = !visible;
    if ((visible ? selected.id : "") !== taskId) {
      taskId = visible ? selected.id : ""; generation++;
      pending = false; snapshot = null; models = []; datasets = []; plans = null;
      el.Model.innerHTML = ""; el.Dataset.innerHTML = ""; el.Months.innerHTML = "";
      el.Features.innerHTML = ""; el.Segment.innerHTML = ""; el.MonthCol.innerHTML = "";
      el.Source.value = ""; el.LabelSource.value = ""; el.LabelEncoding.checked = false;
      status("");
      if (visible && el.Panel.open) void reload();
    }
    for (const input of el.Form.querySelectorAll("input,select,textarea,button")) input.disabled = pending || !visible;
    el.Submit.disabled = pending || !visible || !snapshot || !plans || active() || !models.length;
    renderStatus();
    return visible;
  }
  const datasetLabel = item => item.original_name || item.display_name || String(item.source_path || item.id).split(/[\\/]/).pop();
  function datasetOptions() {
    return '<option value="">请选择数据</option>' + datasets.map(item => `<option value="${escapeHtml(item.id)}">${escapeHtml(datasetLabel(item))} · ${escapeHtml(item.row_count)} 行</option>`).join("");
  }
  function columnOptions(datasetId) {
    return '<option value="">请选择字段</option>' + (datasets.find(item => item.id === datasetId)?.columns || []).map(column => `<option translate="no" value="${escapeHtml(column.name)}">${escapeHtml(column.name)}</option>`).join("");
  }
  function fields() {
    const csi = el.Operation.value === "feature_csi_trend";
    const multiple = el.InputMode.value === "multiple";
    el.CsiFields.hidden = !csi; el.SegmentFields.hidden = csi;
    el.Single.hidden = multiple; el.Multiple.hidden = !multiple;
  }
  function modelChanged() {
    const model = models.find(item => item.id === el.Model.value);
    const original = model?.config?.dataset_id || "";
    el.Dataset.value = datasets.some(item => item.id === original) ? original : "";
    el.MonthCol.innerHTML = columnOptions(el.Dataset.value);
    el.Segment.innerHTML = columnOptions(original);
    el.Features.innerHTML = (model?.config?.features || []).map(name => `<option translate="no" value="${escapeHtml(name)}" selected>${escapeHtml(name)}</option>`).join("");
    el.Split.value = ""; el.LabelEncoding.checked = false;
  }
  function addMonth() {
    if (el.Months.children.length >= 120) { status("最多支持 120 张逐月表。", "error"); return; }
    const row = document.createElement("div");
    row.className = "model-monitoring-fields";
    row.dataset.modelDiagnosticMonthRow = "1";
    row.innerHTML = `<label>数据<select data-month-dataset>${datasetOptions()}</select></label><label>月份<input data-month-value type="month" aria-label="数据月份" /></label><button type="button" data-remove-month class="button compact secondary">移除</button>`;
    el.Months.append(row);
  }
  async function readPlans(id) {
    const result = await api(`api/tasks/${encodeURIComponent(id)}/plans`);
    if (!Array.isArray(result.plans)) throw new Error("无法核验计划状态，请刷新。");
    return result.plans.filter(plan => plan.task_id === id);
  }
  async function reload() {
    if (!taskId || pending) return false;
    const id = taskId, view = capture(), version = ++generation;
    pending = true; availability(); status("正在读取实验与数据…");
    try {
      const [experiments, data, workspace, currentPlans] = await Promise.all([
        api(`api/tasks/${encodeURIComponent(id)}/experiments`),
        (dependencies.listDatasets || listDatasets)(id),
        (dependencies.getDataWorkspace || getDataWorkspace)(id), readPlans(id),
      ]);
      if (!current(view) || version !== generation) return false;
      models = (experiments.experiments || []).filter(item => item.task_id === id && item.artifact_id && (item.config?.target_type || "binary") === "binary");
      datasets = (data.datasets || []).filter(item => item.task_id === id && item.content_hash);
      snapshot = workspace; plans = currentPlans;
      el.Model.innerHTML = '<option value="">请选择实验</option>' + models.map(item => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.recipe_id)} · ${escapeHtml(item.id.slice(-8))}</option>`).join("");
      el.Dataset.innerHTML = datasetOptions();
      el.Months.innerHTML = ""; addMonth(); addMonth(); modelChanged(); fields();
      status(models.length ? "" : "尚无带训练产物的二分类实验。", models.length ? "" : "warning");
      return true;
    } catch (error) {
      if (current(view) && version === generation) { snapshot = null; plans = null; status(error.message || "读取失败，请刷新。", "error"); }
      return false;
    } finally {
      if (version === generation) pending = false;
      availability();
    }
  }
  function request() {
    const model = models.find(item => item.id === el.Model.value);
    if (!model) throw new Error("请选择当前任务的实验。");
    const common = { operation: el.Operation.value, experiment_id: model.id,
      workspace_revision: snapshot.revision, analysis_generation: snapshot.analysis_generation };
    if (common.operation === "feature_csi_trend") {
      const features = Array.from(el.Features.selectedOptions, option => option.value);
      const source = el.Source.value.trim(), warn = Number(el.Warn.value), fail = Number(el.Fail.value);
      if (!features.length || !source) throw new Error("请选择特征并填写数据来源与月份口径。");
      if (!el.Warn.value || !el.Fail.value || !Number.isFinite(warn) || !Number.isFinite(fail) || warn < 0 || warn >= fail) throw new Error("技术阈值需满足 0 ≤ 预警 < 失败。");
      const base = { ...common, feature_cols: features, source_declaration: source, thresholds: { warn, fail } };
      if (el.InputMode.value === "single") {
        if (!el.Dataset.value || !el.MonthCol.value) throw new Error("请选择数据和月份列。");
        return { ...base, dataset_id: el.Dataset.value, month_col: el.MonthCol.value };
      }
      const rows = Array.from(el.Months.children, row => [row.querySelector("[data-month-dataset]").value, row.querySelector("[data-month-value]").value]);
      if (!rows.length || rows.some(([dataset, month]) => !dataset || !month)) throw new Error("请完整选择每张逐月表及其 YYYY-MM 月份。");
      if (new Set(rows.map(row => row[0])).size !== rows.length || new Set(rows.map(row => row[1])).size !== rows.length) throw new Error("逐月表和月份均不能重复。");
      return { ...base, dataset_ids: rows.map(row => row[0]), months: rows.map(row => row[1]) };
    }
    const minimum = Number(el.MinRows.value), maximum = Number(el.MaxSegments.value);
    if (!el.Segment.value || !el.Split.value || !el.LabelSource.value.trim() || !el.LabelEncoding.checked) throw new Error("请明确分群、评估分区、标签来源和 1坏0好/缺失标签排除口径。");
    if (!Number.isInteger(minimum) || minimum < 2 || minimum > 10000000 || !Number.isInteger(maximum) || maximum < 1 || maximum > 500) throw new Error("请核对最小样本数和最多分群数。");
    return { ...common, dataset_id: model.config.dataset_id, segment_col: el.Segment.value, split: el.Split.value,
      min_group_rows: minimum, max_segments: maximum, missing_segment_policy: el.MissingSegment.value,
      label_encoding: "1=bad,0=good", label_source: el.LabelSource.value.trim(), missing_label_policy: "exclude" };
  }
  async function submit(event) {
    event?.preventDefault?.();
    if (pending || !availability() || !snapshot || !plans || active()) return false;
    if (dependencies.workspaceController?.getState()?.dirty) { status("数据工作区有未保存修改，请保存或撤销后刷新。", "error"); return false; }
    let body;
    try { body = request(); } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, view = capture(), version = ++generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:model-diagnostic", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验诊断来源…");
    try {
      const result = await sendAgentMessage(api, id, { content: "发起模型诊断，待审阅后执行。", model_diagnostic_request: body });
      if (!current(view) || version !== generation) return false;
      if (Array.isArray(result.messages)) dependencies.onMessages?.(result.messages, view);
      status(result.status === "clarification_required" ? "诊断口径需要补充，请查看对话提示后修改。" : "计划待审阅，尚未执行。", result.status === "clarification_required" ? "warning" : "success");
      plans = null;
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
        status(error.message || "提交失败，请刷新选项后重试。", "error");
      }
      return false;
    } finally {
      if (version === generation) pending = false;
      dependencies.endActivity?.(lease); availability();
    }
  }
  el.Panel.addEventListener("toggle", () => { if (el.Panel.open && !snapshot && !pending) void reload(); });
  el.Refresh.addEventListener("click", () => void reload());
  el.Operation.addEventListener("change", fields); el.InputMode.addEventListener("change", fields);
  el.Model.addEventListener("change", modelChanged);
  el.Dataset.addEventListener("change", () => { el.MonthCol.innerHTML = columnOptions(el.Dataset.value); });
  el.AddMonth.addEventListener("click", addMonth);
  el.Months.addEventListener("click", event => { event.target.closest("[data-remove-month]")?.closest("[data-model-diagnostic-month-row]")?.remove(); });
  el.Form.addEventListener("submit", submit);
  return { renderAvailability: availability, reload, submit, acceptPlan(plan) {
    if (plans && plan?.task_id === taskId) { plans = [...plans.filter(item => item.id !== plan.id), plan]; availability(); }
  } };
}
