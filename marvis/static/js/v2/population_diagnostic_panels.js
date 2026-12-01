import { sendAgentMessage } from "../agent-message-submission.js";
import { getDataWorkspace, listDatasets } from "./api_v2.js";

const TASK_TYPES = new Set(["data_join", "feature_analysis", "modeling"]);
const TERMINAL = new Set(["done", "failed", "cancelled"]);

function integer(value, min, message) {
  const raw = String(value).trim(), result = Number(raw);
  if (!/^\d+$/.test(raw) || !Number.isSafeInteger(result) || result < min) throw new Error(message);
  return result;
}

function finite(value) {
  const raw = String(value).trim(), result = Number(raw);
  if (!raw || !Number.isFinite(result)) throw new Error("请输入有限数值。");
  return result;
}

const list = value => String(value).split(/[,，、]/).map(part => part.trim()).filter(Boolean);

function sentinels(input) {
  if (!input.value.trim()) return undefined;
  const values = list(input.value).map(finite);
  if (new Set(values).size !== values.length) throw new Error("特殊值不能重复。");
  return values;
}

function population(column, values, label) {
  const items = list(values.value);
  if (!column.value || !items.length) throw new Error(`请明确${label}的字段和取值。`);
  if (new Set(items).size !== items.length) throw new Error(`${label}取值不能重复。`);
  return {column: column.value, values: items};
}

// Shared lifecycle of a read-only diagnostic panel: load task-owned datasets
// and plans, build one typed request, submit it through the conversation API.
export function createReviewedDatasetPanel(prefix, config, dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask, api = dependencies.api;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries(["Panel", "Form", "Refresh", "Dataset", "Submit", "Status", ...config.fields]
    .map(name => [name, get(`${prefix}${name}`)]));
  let taskId = "", generation = 0, pending = false, snapshot = null, datasets = [], plans = null;
  let notice = "", noticeKind = "";
  const materials = config.materialSource;
  const hasInputs = () => materials ? snapshot?.materials?.length : datasets.length;
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function options(select, placeholder, items) {
    select.replaceChildren();
    if (placeholder !== null) {
      const option = document.createElement("option"); option.value = ""; option.textContent = placeholder;
      select.append(option);
    }
    for (const [value, label] of items) {
      const option = document.createElement("option"); option.value = value; option.textContent = label;
      option.setAttribute("translate", "no");
      select.append(option);
    }
  }
  const view = {el, options, columns: () => datasets.find(item => item.id === el.Dataset.value)?.columns || []};
  function availability() {
    const selected = task(), visible = (config.taskTypes || TASK_TYPES).has(selected?.task_type);
    el.Panel.hidden = !visible;
    if ((visible ? selected.id : "") !== taskId) {
      taskId = visible ? selected.id : ""; generation++; pending = false; snapshot = null; datasets = []; plans = null;
      el.Form.reset(); el.Dataset?.replaceChildren(); config.datasetChanged?.(view); config.fieldsChanged?.(view);
      materials?.render(view, []); status("");
      if (visible && el.Panel.open) void reload();
    }
    for (const input of el.Form.querySelectorAll("input,select,textarea,button")) input.disabled = pending || !visible;
    el.Submit.disabled = pending || !visible || !snapshot || !plans || active() || !hasInputs();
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
    const id = taskId, viewId = capture(), version = ++generation;
    pending = true; availability(); status("正在读取来源数据…");
    try {
      const sources = materials ? materials.load(id, api) : Promise.all([
        (dependencies.listDatasets || listDatasets)(id), (dependencies.getDataWorkspace || getDataWorkspace)(id),
      ]);
      const [loaded, currentPlans] = await Promise.all([sources, readPlans(id)]);
      if (!current(viewId) || version !== generation) return false;
      plans = currentPlans;
      if (materials) {
        if (!Array.isArray(loaded?.materials) || !Number.isSafeInteger(loaded.workspace_revision) || loaded.workspace_revision < 0) {
          throw new Error("无法核验材料版本，请刷新。");
        }
        snapshot = {revision: loaded.workspace_revision, materials: loaded.materials};
        materials.render(view, loaded.materials);
      } else {
        const [data, workspace] = loaded;
        if (workspace.task_id && workspace.task_id !== id) throw new Error("数据工作区已变化，请刷新后重新选择。");
        datasets = (data.datasets || []).filter(item => item.task_id === id && item.content_hash);
        snapshot = workspace;
        options(el.Dataset, "请选择数据", datasets.map(item => [item.id,
          `${item.original_name || item.display_name || String(item.source_path || item.id).split(/[\\/]/).pop()} · ${item.row_count} · ${item.content_hash.slice(0, 8)}`]));
        config.datasetChanged(view); config.fieldsChanged?.(view);
      }
      status(hasInputs() ? "" : (materials?.emptyMessage || "当前任务尚无已登记数据。"), hasInputs() ? "" : "warning");
      return true;
    } catch (error) {
      if (current(viewId) && version === generation) { snapshot = null; plans = null; status(error.message || "读取失败，请刷新。", "error"); }
      return false;
    } finally { if (version === generation) pending = false; availability(); }
  }
  async function submit(event) {
    event?.preventDefault?.();
    if (pending || !availability() || !snapshot || !plans || active()) return false;
    if (dependencies.workspaceController?.getState()?.dirty) { status("数据工作区有未保存修改，请保存或撤销后刷新。", "error"); return false; }
    let body;
    try {
      let source = {};
      if (!materials) {
        const dataset = datasets.find(item => item.id === el.Dataset.value);
        if (!dataset) throw new Error("请选择数据。");
        source = {dataset_id: dataset.id, content_hash: dataset.content_hash};
      }
      body = {operation: config.operation, ...source, workspace_revision: snapshot.revision, ...config.request(view)};
    } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, viewId = capture(), version = ++generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity(`panel:${config.operation}`, id) : {};
    if (!lease) return false;
    pending = true; availability(); status(config.pendingMessage || "正在核验诊断口径…");
    try {
      const message = config.message ? config.message(body) : {content: config.command, feature_diagnostic_request: body};
      const result = await sendAgentMessage(api, id, message);
      if (!current(viewId) || version !== generation) return false;
      if (Array.isArray(result.messages)) dependencies.onMessages?.(result.messages, viewId);
      plans = null;
      status(result.status === "clarification_required" ? "请查看对话提示并补充口径。" : "计划待审阅，尚未执行。", "warning");
      await dependencies.onSubmitted?.(result, viewId);
      if (!current(viewId) || version !== generation) return false;
      try {
        const currentPlans = await readPlans(id);
        if (!current(viewId) || version !== generation) return false;
        plans = currentPlans;
      } catch {
        if (!current(viewId) || version !== generation) return false;
        status("请求已处理，计划状态暂不可用；请刷新后核对。", "warning");
      }
      return result.status !== "clarification_required";
    } catch (error) {
      if (current(viewId) && version === generation) {
        if ([409, 412].includes(Number(error.status))) snapshot = null;
        status(error.message || "提交失败，请刷新后重试。", "error");
      }
      return false;
    } finally { if (version === generation) pending = false; dependencies.endActivity?.(lease); availability(); }
  }
  el.Panel.addEventListener("toggle", () => { if (el.Panel.open && !snapshot && !pending) void reload(); });
  el.Refresh.addEventListener("click", () => void reload());
  el.Dataset?.addEventListener("change", () => { config.datasetChanged(view); config.fieldsChanged?.(view); });
  for (const name of config.watch || []) el[name].addEventListener("change", () => config.fieldsChanged?.(view));
  el.Form.addEventListener("input", () => { if (!pending && noticeKind === "error") status(""); });
  el.Form.addEventListener("submit", submit);
  return {renderAvailability: availability, reload, submit, acceptPlan(plan) {
    if (plans && plan?.task_id === taskId) { plans = [...plans.filter(item => item.id !== plan.id), plan]; availability(); }
  }};
}

export function createPsiDiagnosticPanel(dependencies) {
  return createReviewedDatasetPanel("psiDiagnostic", {
    operation: "compute_psi", command: "发起两总体PSI",
    fields: ["Feature", "BaseColumn", "BaseValues", "CompareColumn", "CompareValues", "Bins", "MinRows", "Sentinels"],
    datasetChanged({el, options, columns}) {
      const items = columns().map(column => [column.name, column.name]);
      for (const name of ["Feature", "BaseColumn", "CompareColumn"]) options(el[name], "请选择字段", items);
      for (const name of ["BaseValues", "CompareValues", "Sentinels"]) el[name].value = "";
    },
    request({el}) {
      if (!el.Feature.value) throw new Error("请选择一个特征。");
      const base = population(el.BaseColumn, el.BaseValues, "基准人群");
      const compare = population(el.CompareColumn, el.CompareValues, "比较人群");
      if ([base.column, compare.column].includes(el.Feature.value)) throw new Error("比较的特征不能用来定义人群。");
      if (base.column === compare.column && base.values.length === compare.values.length
          && base.values.every(value => compare.values.includes(value))) throw new Error("基准人群和比较人群不能是同一个定义。");
      const body = {feature: el.Feature.value, base, compare,
        bins: integer(el.Bins.value, 2, "分箱数须为 2 到 100 的整数。"),
        min_population_rows: integer(el.MinRows.value, 1, "每个人群最少行数须为正整数。")};
      if (body.bins > 100) throw new Error("分箱数须为 2 到 100 的整数。");
      const special = sentinels(el.Sentinels);
      if (special) body.sentinel_values = special;
      return body;
    },
  }, dependencies);
}

export function createCorrelationDiagnosticPanel(dependencies) {
  return createReviewedDatasetPanel("correlationDiagnostic", {
    operation: "correlation_analysis", command: "发起相关性诊断",
    fields: ["Features", "Method", "Threshold", "MinPairs", "Scope", "PopulationGroup", "PopulationColumn",
             "PopulationValues", "Sentinels"],
    watch: ["Scope"],
    datasetChanged({el, options, columns}) {
      const items = columns().map(column => [column.name, column.name]);
      options(el.Features, null, items);
      options(el.PopulationColumn, "请选择字段", items);
      for (const name of ["PopulationValues", "Sentinels"]) el[name].value = "";
    },
    fieldsChanged({el}) { el.PopulationGroup.hidden = el.Scope.value !== "population"; },
    request({el}) {
      const features = [...el.Features.selectedOptions].map(option => option.value);
      if (features.length < 2 || features.length > 50) throw new Error("请选择 2 到 50 个特征。");
      if (!el.Method.value) throw new Error("请选择相关方法。");
      const threshold = finite(el.Threshold.value);
      if (!(threshold > 0 && threshold < 1)) throw new Error("相关阈值须大于 0 且小于 1。");
      const body = {features, method: el.Method.value, threshold,
        min_pair_rows: integer(el.MinPairs.value, 3, "最少成对行数须为不小于 3 的整数。")};
      if (el.Scope.value === "all_rows") body.all_rows_acknowledgement = "all_rows_of_this_dataset";
      else if (el.Scope.value === "population") {
        body.population = population(el.PopulationColumn, el.PopulationValues, "样本人群");
        if (features.includes(body.population.column)) throw new Error("人群字段不能同时作为相关特征。");
      } else throw new Error("请选择样本范围。");
      const special = sentinels(el.Sentinels);
      if (special) body.sentinel_values = special;
      return body;
    },
  }, dependencies);
}
