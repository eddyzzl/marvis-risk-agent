import { sendAgentMessage } from "../agent-message-submission.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";

const TASK_TYPES = new Set(["data_join", "feature_analysis", "modeling"]);
const TERMINAL = new Set(["done", "failed", "cancelled"]);

export function createFeatureDiagnosticPanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask, api = dependencies.api;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries([
    "Panel", "Form", "Refresh", "Dataset", "Feature", "Scope", "Training", "SplitCol", "TrainValues", "HoldoutValues", "NoHoldout",
    "Exploration", "ExplorationAck", "Method", "Bins", "MaxBins", "MinShare", "MinBinPct", "BreakpointsGroup", "Breakpoints",
    "SeedGroup", "Seed", "Monotonic", "Target", "LabelSource", "LabelObserved", "MissingLabels", "Sentinels", "Submit", "Status",
  ].map(name => [name, get(`featureDiagnostic${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, datasets = [], plans = null;
  let notice = "", noticeKind = "";
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function options(select, placeholder, items) {
    select.replaceChildren();
    const add = (value, label, raw) => {
      const option = document.createElement("option"); option.value = value; option.textContent = label;
      if (raw) option.setAttribute("translate", "no");
      select.append(option);
    };
    add("", placeholder, false);
    for (const [value, label] of items) add(value, label, true);
  }
  function fields() {
    el.Training.hidden = el.Scope.value !== "training";
    el.Exploration.hidden = el.Scope.value !== "exploratory_full";
    el.Bins.hidden = !el.Method.value || el.Method.value === "manual";
    el.BreakpointsGroup.hidden = el.Method.value !== "manual";
    el.MinShare.hidden = !["equal_frequency", "chimerge"].includes(el.Method.value);
    el.SeedGroup.hidden = el.Method.value !== "tree";
    el.HoldoutValues.disabled = pending || el.NoHoldout.checked;
  }
  function availability() {
    const selected = task(), visible = TASK_TYPES.has(selected?.task_type);
    el.Panel.hidden = !visible;
    if ((visible ? selected.id : "") !== taskId) {
      taskId = visible ? selected.id : ""; generation++; pending = false; snapshot = null; datasets = []; plans = null;
      el.Form.reset();
      for (const name of ["Dataset", "Feature", "SplitCol", "Target"]) el[name].replaceChildren();
      fields(); status("");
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
    const items = columns.map(column => [column.name, column.name]);
    for (const name of ["Feature", "SplitCol", "Target"]) options(el[name], "请选择字段", items);
    for (const name of ["TrainValues", "HoldoutValues", "LabelSource", "Sentinels"]) el[name].value = "";
    el.NoHoldout.checked = false; el.LabelObserved.checked = false; el.ExplorationAck.checked = false;
    fields();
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
      options(el.Dataset, "请选择数据", datasets.map(item => [item.id,
        `${item.original_name || item.display_name || String(item.source_path || item.id).split(/[\\/]/).pop()} · ${item.row_count} · ${item.content_hash.slice(0, 8)}`]));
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
    const dataset = datasets.find(item => item.id === el.Dataset.value), feature = el.Feature.value;
    if (!dataset || !feature || !el.Method.value || !el.Monotonic.value) throw new Error("请选择数据、单个特征、方法和单调要求。");
    const fit = {scope: el.Scope.value};
    if (fit.scope === "training") {
      if (!el.SplitCol.value || !el.TrainValues.value.trim() || (!el.NoHoldout.checked && !el.HoldoutValues.value.trim())) throw new Error("请明确分区列、训练分区和评估分区，或显式选择无评估分区。");
      Object.assign(fit, {split_col: el.SplitCol.value, train_values: list(el.TrainValues.value), holdout_values: el.NoHoldout.checked ? [] : list(el.HoldoutValues.value)});
      if (feature === fit.split_col || fit.train_values.some(value => fit.holdout_values.includes(value))) throw new Error("训练与评估分区不能重叠，分区列不能用作特征。");
    } else if (fit.scope === "exploratory_full" && el.ExplorationAck.checked) {
      fit.full_fit_acknowledgement = "exploratory_only_not_independent_evaluation";
    } else throw new Error("全量拟合须明确声明仅作探索，不用于独立评估。");
    if (!el.Target.value || !el.LabelObserved.checked || !el.LabelSource.value.trim() || !el.MissingLabels.value) throw new Error("请明确观察标签、1坏0好编码、来源及缺失标签处理。");
    if (feature === el.Target.value || fit.split_col === el.Target.value) throw new Error("标签列不能同时作为特征或分区列。");
    const binning = {method: el.Method.value, monotonic: el.Monotonic.value};
    if (binning.method === "manual") {
      binning.breakpoints = list(el.Breakpoints.value).map(value => number(value));
      if (!binning.breakpoints.length || binning.breakpoints.some((v, i, a) => i && v <= a[i - 1])) throw new Error("手动边界须严格递增且不能重复。");
    } else {
      binning.max_bins = number(el.MaxBins.value, true);
      if (binning.max_bins < 2 || binning.max_bins > 1000) throw new Error("最多分箱须在 2 到 1000 之间。");
    }
    if (["equal_frequency", "chimerge"].includes(binning.method)) {
      binning.min_bin_pct = number(el.MinBinPct.value);
      if (binning.min_bin_pct < 0 || binning.min_bin_pct > 0.5) throw new Error("最小分箱占比须在 0 到 0.5 之间。");
    }
    if (binning.method === "tree") {
      binning.seed = number(el.Seed.value, true);
      if (binning.seed < 0 || binning.seed > 2147483647) throw new Error("随机种子须为 0 到 2147483647 的整数。");
    }
    const body = {operation: "bin_feature", dataset_id: dataset.id, content_hash: dataset.content_hash,
      workspace_revision: snapshot.revision, feature, fit, binning,
      labels: {target_col: el.Target.value, encoding: "1=bad,0=good", origin: "observed", source_declaration: el.LabelSource.value.trim(), missing_policy: el.MissingLabels.value}};
    if (el.Sentinels.value.trim()) {
      body.sentinel_values = list(el.Sentinels.value).map(value => number(value));
      if (new Set(body.sentinel_values).size !== body.sentinel_values.length) throw new Error("特殊值不能重复。");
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
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:feature-diagnostic", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验分箱口径…");
    try {
      const result = await sendAgentMessage(api, id, {content: "发起单变量分箱", feature_diagnostic_request: body});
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
  el.Dataset.addEventListener("change", datasetChanged);
  for (const name of ["Scope", "Method", "NoHoldout"]) el[name].addEventListener("change", fields);
  el.Form.addEventListener("input", () => { if (!pending && noticeKind === "error") status(""); });
  el.Form.addEventListener("submit", submit);
  return {renderAvailability: availability, reload, submit, acceptPlan(plan) {
    if (plans && plan?.task_id === taskId) { plans = [...plans.filter(item => item.id !== plan.id), plan]; availability(); }
  }};
}
