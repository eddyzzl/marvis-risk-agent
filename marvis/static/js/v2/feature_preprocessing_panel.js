import { sendAgentMessage } from "../agent-message-submission.js";
import { escapeHtml } from "../ui-utils.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";
import { createDateRecipeEditor } from "./date_recipe_editor.js";

const TASK_TYPES = new Set(["data_join", "feature_analysis", "modeling"]);
const TERMINAL = new Set(["done", "failed", "cancelled"]);
const METHODS = {
  woe_encode: [["equal_frequency", "等频"], ["equal_width", "等宽"], ["manual", "手动边界"], ["chimerge", "卡方合并"], ["tree", "决策树"]],
  normalize: [["minmax", "最小最大值"], ["zscore", "Z-score"]],
  cap_outliers: [["iqr", "IQR（1.5 倍）"], ["quantile", "分位点"]],
};

export function createFeaturePreprocessingPanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask, api = dependencies.api;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries([
    "Panel", "Form", "Refresh", "UseDataset", "Dataset", "Columns", "Operation", "Scope", "Training", "SplitCol", "TrainValues", "HoldoutValues", "NoHoldout",
    "Exploration", "ExplorationAck", "MethodGroup", "Method", "Bins", "MaxBins", "MinBinPct", "BreakpointsGroup", "Breakpoints",
    "CategoryWoe", "MinCount", "Smoothing", "Onehot", "MaxCategories", "Range", "RangeLow", "RangeHigh",
    "Impute", "Strategy", "Constant", "FillType", "FillValue", "Indicators", "Quantiles", "LowerQ", "UpperQ",
    "Labels", "Target", "LabelSource", "LabelObserved", "MissingLabels", "SentinelsGroup", "Sentinels", "Submit", "Status",
    "DateGroup", "ScopeGroup", "ColumnsGroup", "DateColumn", "DateAnchorColumn",
  ].map(name => [name, get(`preprocessing${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, datasets = [], plans = null;
  let notice = "", noticeKind = "";
  const dateEditor = createDateRecipeEditor(get, status);
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function fields() {
    const operation = el.Operation.value, supervised = operation.startsWith("woe_"), dates = operation === "derive_date_features";
    el.DateGroup.hidden = !dates; el.ScopeGroup.hidden = dates; el.ColumnsGroup.hidden = dates;
    el.Training.hidden = dates || el.Scope.value !== "training"; el.Exploration.hidden = dates || el.Scope.value !== "exploratory_full";
    el.MethodGroup.hidden = !METHODS[operation]; el.Bins.hidden = operation !== "woe_encode";
    el.BreakpointsGroup.hidden = operation !== "woe_encode" || el.Method.value !== "manual";
    el.CategoryWoe.hidden = operation !== "woe_encode_categorical"; el.Onehot.hidden = operation !== "onehot_encode";
    el.Range.hidden = operation !== "normalize" || el.Method.value !== "minmax";
    el.Impute.hidden = operation !== "impute_missing"; el.Constant.hidden = el.Strategy.value !== "constant";
    el.Quantiles.hidden = operation !== "cap_outliers" || el.Method.value !== "quantile";
    el.Labels.hidden = !supervised;
    el.SentinelsGroup.hidden = !operation || dates || ["onehot_encode", "woe_encode_categorical"].includes(operation);
    dateEditor.fields();
    el.HoldoutValues.disabled = pending || el.NoHoldout.checked;
  }
  function operationChanged() {
    el.Method.innerHTML = '<option value="">请选择方法</option>' + (METHODS[el.Operation.value] || []).map(([value, label]) =>
      `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`).join("");
    fields();
  }
  function availability() {
    const selected = task(), visible = TASK_TYPES.has(selected?.task_type);
    el.Panel.hidden = !visible;
    if ((visible ? selected.id : "") !== taskId) {
      taskId = visible ? selected.id : ""; generation++; pending = false; snapshot = null; datasets = []; plans = null;
      el.Form.reset();
      dateEditor.reset();
      for (const name of ["Dataset", "Columns", "SplitCol", "Target"]) el[name].innerHTML = "";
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
    el.Columns.innerHTML = options;
    el.SplitCol.innerHTML = '<option value="">请选择字段</option>' + options;
    el.Target.innerHTML = '<option value="">请选择字段</option>' + options;
    el.DateColumn.innerHTML = '<option value="">请选择字段</option>' + options;
    el.DateAnchorColumn.innerHTML = '<option value="">请选择字段</option>' + options;
    dateEditor.reset();
    el.TrainValues.value = ""; el.HoldoutValues.value = ""; el.NoHoldout.checked = false; el.LabelObserved.checked = false;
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
    const columns = Array.from(el.Columns.selectedOptions, option => option.value), operation = el.Operation.value;
    if (operation === "derive_date_features") {
      if (!dataset) throw new Error("请选择数据。");
      return {dataset_id: dataset.id, content_hash: dataset.content_hash, workspace_revision: snapshot.revision, ...dateEditor.request()};
    }
    if (!dataset || !columns.length || !operation) throw new Error("请选择数据、特征和预处理操作。");
    const fit = { scope: el.Scope.value };
    if (fit.scope === "training") {
      if (!el.SplitCol.value || !el.TrainValues.value.trim() || (!el.NoHoldout.checked && !el.HoldoutValues.value.trim())) throw new Error("请明确分区列、训练分区和评估分区，或显式选择无评估分区。");
      Object.assign(fit, {split_col: el.SplitCol.value, train_values: list(el.TrainValues.value),
        holdout_values: el.NoHoldout.checked ? [] : list(el.HoldoutValues.value)});
      if (columns.includes(fit.split_col) || fit.train_values.some(value => fit.holdout_values.includes(value))) throw new Error("训练与评估分区不能重叠，分区列不能用作预处理特征。");
    } else if (fit.scope === "exploratory_full" && el.ExplorationAck.checked) {
      fit.full_fit_acknowledgement = "exploratory_only_not_independent_evaluation";
    } else throw new Error("全量拟合须明确声明仅作探索，不用于独立评估。");
    const transform = {operation};
    if (METHODS[operation]) {
      if (!el.Method.value) throw new Error("请选择方法。");
      transform.method = el.Method.value;
    }
    if (operation === "woe_encode") {
      transform.max_bins = number(el.MaxBins.value, true); transform.min_bin_pct = number(el.MinBinPct.value);
      if (transform.method === "manual") transform.breakpoints = list(el.Breakpoints.value).map(value => number(value));
    } else if (operation === "woe_encode_categorical") {
      transform.min_count = number(el.MinCount.value, true); transform.smoothing = number(el.Smoothing.value);
    } else if (operation === "onehot_encode") transform.max_categories = number(el.MaxCategories.value, true);
    else if (operation === "normalize" && transform.method === "minmax") transform.feature_range = [number(el.RangeLow.value), number(el.RangeHigh.value)];
    else if (operation === "impute_missing") {
      if (!el.Strategy.value) throw new Error("请选择填补策略。");
      transform.strategy = el.Strategy.value; transform.add_indicators = el.Indicators.checked;
      if (transform.strategy === "constant") {
        if (!el.FillValue.value.length) throw new Error("请明确常量填充值。");
        transform.fill_value = el.FillType.value === "text" ? el.FillValue.value : number(el.FillValue.value);
      }
    } else if (operation === "cap_outliers" && transform.method === "quantile") {
      transform.lower_q = number(el.LowerQ.value); transform.upper_q = number(el.UpperQ.value);
    }
    const body = {dataset_id: dataset.id, content_hash: dataset.content_hash, workspace_revision: snapshot.revision, columns, fit, transform};
    if (operation.startsWith("woe_")) {
      if (!el.Target.value || !el.LabelObserved.checked || !el.LabelSource.value.trim() || !el.MissingLabels.value) throw new Error("请明确观察标签、1坏0好编码、来源及缺失标签处理。");
      if (columns.includes(el.Target.value) || el.Target.value === fit.split_col) throw new Error("标签列不能同时作为特征或分区列。");
      body.labels = {target_col: el.Target.value, encoding: "1=bad,0=good", origin: "observed",
        source_declaration: el.LabelSource.value.trim(), missing_policy: el.MissingLabels.value};
    }
    if (!el.SentinelsGroup.hidden && el.Sentinels.value.trim()) {
      const values = list(el.Sentinels.value).map(value => number(value));
      if (new Set(values).size !== values.length) throw new Error("特殊值不能重复。");
      body.sentinel_values = Object.fromEntries(columns.map(column => [column, values]));
    }
    return body;
  }
  async function submit(event) {
    event?.preventDefault?.();
    if (pending || !availability() || !snapshot || !plans || active()) return false;
    if (dependencies.workspaceController?.getState()?.dirty) { status("数据工作区有未保存修改，请保存或撤销后刷新。", "error"); return false; }
    let body;
    try { body = request(); } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, view = capture(), version = ++generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:feature-preprocessing", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验预处理口径…");
    try {
      const result = await sendAgentMessage(api, id, {content: "发起特征预处理，待审阅后执行。", feature_preprocessing_request: body});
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
  el.Dataset.addEventListener("change", datasetChanged); el.Operation.addEventListener("change", operationChanged);
  for (const name of ["Scope", "Method", "Strategy", "NoHoldout"]) el[name].addEventListener("change", fields);
  el.Form.addEventListener("submit", submit);
  return {renderAvailability: availability, reload, submit, selectDataset, acceptPlan(plan) {
    if (plans && plan?.task_id === taskId) { plans = [...plans.filter(item => item.id !== plan.id), plan]; availability(); }
  }};
}


/** Attach the workbench form once an eligible task needs its controls. */
export function createPreprocessingInspector(dependencies) {
  let panel = null;
  return {
    renderAvailability() {
      if (!panel) {
        if (!TASK_TYPES.has(dependencies.getSelectedTask()?.task_type)) return false;
        const template = dependencies.getElementById("preprocessingFormTemplate");
        template.replaceWith(template.content);
        panel = createFeaturePreprocessingPanel(dependencies);
      }
      return panel.renderAvailability();
    },
    acceptPlan(plan) {
      panel?.acceptPlan(plan);
    },
  };
}
