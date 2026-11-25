import { sendAgentMessage } from "../agent-message-submission.js";

const TERMINAL = new Set(["done", "failed", "cancelled"]);
const PARTITIONS = {development: "开发", validation: "验证", oot: "时间外"};
export function createBusinessContextPanel(dependencies) {
  const get = dependencies.getElementById || (id => document.getElementById(id));
  const task = dependencies.getSelectedTask, api = dependencies.api;
  const capture = dependencies.captureView || (() => task()?.id);
  const current = dependencies.isCurrentView || (view => task()?.id === view);
  const el = Object.fromEntries(["Panel", "Form", "Refresh", "Sample", "Partition", "BusinessLine", "DecisionNode",
    "Population", "Responsibility", "Currency", "Origin", "Receipt", "Use", "Submit", "Status"].map(name => [name, get(`businessContext${name}`)]));
  let taskId = "", generation = 0, pending = false, options = null, plans = null, selected = null;
  let notice = "", noticeKind = "";
  const active = () => plans?.some(plan => !TERMINAL.has(plan.status));
  function status(text, kind = "") { notice = text; noticeKind = kind; renderStatus(); }
  function renderStatus() {
    const blocked = !pending && active() && noticeKind !== "error";
    el.Status.textContent = blocked ? "已有待确认或执行中的计划，请先完成或取消。" : notice;
    el.Status.className = `model-monitoring-status ${blocked ? "warning" : noticeKind}`;
  }
  function option(value, label) {
    const node = document.createElement("option");
    node.value = value; node.textContent = label;
    return node;
  }
  function resetDeclaration() {
    for (const name of ["BusinessLine", "DecisionNode", "Population", "Responsibility", "Currency", "Origin", "Receipt"])
      el[name].value = "";
    el.Use.checked = false;
  }
  function availability() {
    const selectedTask = task(), visible = selectedTask?.task_type === "strategy";
    el.Panel.hidden = !visible;
    if ((visible ? selectedTask.id : "") !== taskId) {
      taskId = visible ? selectedTask.id : ""; generation++; pending = false; options = null; plans = null; selected = null;
      el.Form.reset(); el.Sample.replaceChildren(); el.Partition.replaceChildren(); el.Receipt.replaceChildren(); status("");
      if (visible && el.Panel.open) void reload();
    }
    for (const input of el.Form.querySelectorAll("input,select,textarea,button")) input.disabled = pending || !visible;
    el.Receipt.disabled = pending || !visible || el.Origin.value !== "observed";
    el.Submit.disabled = pending || !visible || !options || !plans || active() || !selected;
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
    pending = true; selected = null; resetDeclaration(); el.Partition.replaceChildren(); availability(); status("正在核验业务上下文来源…");
    try {
      const [data, currentPlans] = await Promise.all([api(`api/tasks/${encodeURIComponent(id)}/business-context-options`), readPlans(id)]);
      if (!current(view) || version !== generation) return false;
      if (data.task_id !== id || !Array.isArray(data.samples) || !Array.isArray(data.label_receipts))
        throw new Error("业务上下文来源不可用，请刷新。");
      options = data; plans = currentPlans;
      el.Sample.replaceChildren(option("", "请选择原生样本版本"), ...data.samples.map(sample => {
        const node = option(sample.bundle_artifact_id, `${sample.sample_design_id} · ${sample.bundle_content_hash.slice(0, 12)}`);
        node.setAttribute("translate", "no"); return node;
      }));
      el.Receipt.replaceChildren(option("", "不提供；仅保存来源声明"), ...data.label_receipts.map(receipt => {
        const node = option(receipt.artifact_id, `${receipt.created_at} · ${receipt.artifact_id.slice(0, 12)}`);
        node.setAttribute("translate", "no"); return node;
      }));
      status(!data.samples.length ? "当前没有可绑定的原生样本版本，请先固化样本设计。"
        : data.unavailable_samples ? "已排除失效或非当前工作区的样本版本。" : "", data.samples.length ? "" : "warning");
      return true;
    } catch (error) {
      if (current(view) && version === generation) { options = null; plans = null; status(error.message || "读取失败，请刷新。", "error"); }
      return false;
    } finally { if (version === generation) pending = false; availability(); }
  }
  function sourceChanged() {
    resetDeclaration(); selected = options?.samples.find(item => item.bundle_artifact_id === el.Sample.value) || null;
    el.Partition.replaceChildren(option("", "请选择风险样本分区"), ...Object.entries(selected?.partitions || {}).map(([key, count]) => {
      const node = option(key, PARTITIONS[key] || key); node.disabled = count <= 0; return node;
    }));
    availability();
  }
  function request() {
    if (!selected || !el.Partition.value || !(selected.partitions[el.Partition.value] > 0)) throw new Error("请选择样本版本及非空风险分区。");
    const declaration = {business_line: el.BusinessLine.value.trim(), decision_node: el.DecisionNode.value.trim(),
      population: el.Population.value.trim(), responsibility_source: el.Responsibility.value.trim(),
      partition: el.Partition.value, declared_label_origin: el.Origin.value};
    if (Object.values(declaration).some(value => !value) || !el.Use.checked) throw new Error("请完整填写业务声明并确认其证据边界。");
    if (el.Currency.value.trim()) declaration.currency = el.Currency.value.trim();
    const body = {bundle_artifact_id: selected.bundle_artifact_id, bundle_content_hash: selected.bundle_content_hash,
      declaration, acknowledgement: "declaration_does_not_certify_labels_or_effects"};
    if (el.Receipt.value) {
      const receipt = options.label_receipts.find(item => item.artifact_id === el.Receipt.value);
      if (!receipt || declaration.declared_label_origin !== "observed") throw new Error("标签收据与来源声明不一致，请重新选择。");
      body.labeling_evidence_ref = {artifact_id: receipt.artifact_id, content_hash: receipt.content_hash};
    }
    return {request_kind: "standard_workflow", workflow: "bind_business_context", workflow_inputs: body};
  }
  async function submit(event) {
    event?.preventDefault();
    if (pending || !availability() || el.Submit.disabled) return false;
    let body;
    try { body = request(); } catch (error) { status(error.message, "error"); return false; }
    const id = taskId, view = capture(), version = generation;
    const lease = dependencies.beginActivity ? dependencies.beginActivity("panel:business-context", id) : {};
    if (!lease) return false;
    pending = true; availability(); status("正在核验业务上下文来源与声明…");
    try {
      const result = await sendAgentMessage(api, id, {content: "绑定业务上下文", strategy_request: body});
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
        if ([409, 412].includes(Number(error.status))) options = null;
        status(error.message || "提交失败，请刷新后重试。", "error");
      }
      return false;
    } finally { if (version === generation) pending = false; dependencies.endActivity?.(lease); availability(); }
  }
  el.Panel.addEventListener("toggle", () => { if (el.Panel.open && !options && !pending) void reload(); });
  el.Refresh.addEventListener("click", () => void reload());
  el.Sample.addEventListener("change", sourceChanged);
  el.Origin.addEventListener("change", () => { el.Receipt.value = ""; el.Use.checked = false; availability(); });
  function clearCorrectedError() { if (!pending && noticeKind === "error") status(""); }
  el.Form.addEventListener("input", clearCorrectedError);
  el.Form.addEventListener("change", clearCorrectedError);
  el.Form.addEventListener("submit", event => void submit(event));
  return {renderAvailability: availability, reload, submit, sourceChanged,
    acceptPlan(plan) { if (plan?.task_id !== taskId) return; plans = [...(plans || []).filter(item => item.id !== plan.id), plan]; availability(); }};
}
