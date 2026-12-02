// Result-card disclosure is presentation state. It never rewrites a message,
// infers metrics from table cells, or changes a workflow's authoritative status.
import { resultNumberText } from "./typed-result-cells.js";

export const CONVERSATION_RESULT_FOLDS_STORAGE_KEY = "marvis_conversation_result_folds";

const CARD_SELECTOR = ".agent-message-tables.result-tables-card[data-result-message-id]";
const STRUCTURED_CARD_SELECTOR = [
  ".modeling-setup-panel", ".screen-table-wrap",
  '.model-delivery-panel[data-model-delivery-source="compare_experiments"]',
  '.model-delivery-panel[data-model-delivery-source="select_experiment"]',
].join(",");
const FOLD_SELECTOR = "details.conversation-result-fold";
const NESTED_SELECTOR = "details.result-table-more";
const DELIVERY_SELECTOR = [
  "[data-result-delivery]", ".model-delivery-panel", ".report-result-download",
  ".result-dataset-download", "[data-report-draft-table]", "#reportSection",
].join(",");
const COMPLETED = new Set(["done", "succeeded", "completed", "skipped", "historical"]);

function messageStepKey(message) {
  const meta = message?.metadata || {};
  const step = meta.step_id || meta.expected_step_id;
  return step
    ? JSON.stringify([meta.plan_id || meta.expected_plan_id || "", step])
    : String(message?.stage || message?.id || "");
}

function deliveryMessage(message) {
  const meta = message?.metadata || {};
  return Boolean(meta.model_delivery || meta.report_download || meta.report_downloads?.length || meta.reason_downloads?.length || meta.post_loan_downloads?.length
    || meta.result_dataset || meta.feature_factory_result || meta.risk_analysis_report || meta.summary_download_url
    || message?.stage === "word_conclusion_draft");
}

function summaryItems(tables) {
  // Backend presentation chooses the meaning and order; the UI only limits
  // the space to three scalar values and treats their values as raw data.
  return tables.flatMap(table => Array.isArray(table?.presentation?.summary)
    ? table.presentation.summary : [])
    .filter(item => item && typeof item.label === "string"
      && ["string", "number"].includes(typeof item.value))
    .slice(0, 3).map(item => ({ label: item.label, value: resultNumberText(item.value) }));
}

export function conversationResultFoldModels(messages = [], {
  stepStatus = () => "", isGateActionable = null,
} = {}) {
  const assistant = messages.filter(message => message?.role === "assistant");
  const latest = assistant.filter(message => String(stepStatus(message) || "") !== "historical")
    .filter(message => message?.metadata?.step_id || message?.metadata?.expected_step_id
      || message?.metadata?.tables?.length || deliveryMessage(message)).at(-1);
  const latestStep = latest ? messageStepKey(latest) : "";
  const models = new Map();
  for (const message of assistant) {
    const id = String(message?.id || "");
    const tables = (Array.isArray(message?.metadata?.tables) ? message.metadata.tables : [])
      .filter(table => !String(table?.title || "").startsWith("择键建议"));
    const meta = message.metadata || {};
    if (!id || (!tables.length && !meta.modeling_setup && !meta.screen && !meta.model_delivery)) continue;
    const status = String(stepStatus(message) || "");
    const completed = status ? COMPLETED.has(status) : meta.execution_completed === true;
    const gate = meta.kind === "gate" || Boolean(meta.join_c1);
    // A busy pending gate can temporarily be non-actionable. Its evidence must
    // remain visible until the platform says that step has completed.
    const activeGate = gate && (!completed || isGateActionable?.(message) === true);
    const stepKey = messageStepKey(message);
    models.set(id, {
      key: id, stepKey, title: String(tables[0]?.title || "结果"),
      rowCount: tables.reduce((count, table) => count + (Array.isArray(table.rows) ? table.rows.length : 0), 0),
      summary: summaryItems(tables), completed,
      // Delivery/download panels are separate siblings, and remain untouched.
      // Their presence must not force a completed parameter table beside them
      // open (historical delivery gates can include many large evidence tables).
      keepOpen: activeGate || message?.stage === "word_conclusion_draft"
        || stepKey === latestStep || !completed,
    });
  }
  return models;
}

function browserStorage() {
  try { return globalThis.localStorage; } catch (_error) { return null; }
}

function readChoices(storage, storageKey) {
  try {
    const value = JSON.parse(storage?.getItem(storageKey) || "{}");
    if (!value || value.version !== 1 || !Array.isArray(value.choices)) return new Map();
    return new Map(value.choices.filter(entry => Array.isArray(entry) && entry.length === 2
      && typeof entry[0] === "string" && typeof entry[1] === "boolean"));
  } catch (_error) { return new Map(); }
}

export function removeUnselectedResultFolds(root, selectedElements) {
  const selected = new Set(selectedElements);
  for (const fold of root.querySelectorAll(FOLD_SELECTOR)) {
    const content = [...fold.children].filter(child => child.tagName !== "SUMMARY");
    if (content.some(child => selected.has(child))) continue;
    // The timeline moves persistent validation sections between stage slots.
    // Their old disclosure may now contain only its summary. If a card merely
    // stopped qualifying, unwrap its existing node so controls and listeners
    // retain their carrier; saved user choices remain in the separate store.
    if (content.length) fold.replaceWith(...content);
    else fold.remove();
  }
}

export function createConversationResultFolds({
  storage = browserStorage(), storageKey = CONVERSATION_RESULT_FOLDS_STORAGE_KEY,
  onChange = () => {},
} = {}) {
  const choices = readChoices(storage, storageKey);
  const records = new WeakMap();
  let mountedRoot = null;
  let task = "";

  function choiceKey(key) { return JSON.stringify([task, String(key)]); }

  function remember(key, open) {
    if (!task || !key) return;
    choices.set(choiceKey(key), Boolean(open));
    try { storage?.setItem(storageKey, JSON.stringify({ version: 1, choices: [...choices] })); }
    catch (_error) { /* Storage quota/private mode must not disable the control. */ }
  }

  function setOpen(details, open, { persist = false } = {}) {
    const record = records.get(details);
    if (record?.keepOpen) open = true;
    details.open = Boolean(open);
    const summary = details.firstElementChild;
    if (summary?.tagName === "SUMMARY") summary.setAttribute("aria-expanded", String(Boolean(open)));
    if (persist && record) remember(record.key, open);
  }

  function onClick(event) {
    const summary = event.target?.closest?.("summary");
    const details = summary?.parentElement;
    if (!details || !records.has(details) || !mountedRoot?.contains(details)) return;
    // A link/control within a summary keeps its own action; the generated
    // compact summaries themselves contain only text.
    if (event.target.closest?.("a,button,input,select,textarea")) return;
    event.preventDefault();
    setOpen(details, !details.open, { persist: true });
    onChange({ taskId: task, target: details });
  }

  function mountRoot(root) {
    if (root === mountedRoot) return;
    mountedRoot?.removeEventListener("click", onClick);
    mountedRoot = root;
    mountedRoot?.addEventListener("click", onClick);
  }

  function renderSummary(summary, model) {
    const signature = JSON.stringify([model.title, model.summary, model.rowCount]);
    if (summary.dataset.resultSummarySignature === signature) return;
    summary.replaceChildren();
    const doc = summary.ownerDocument;
    const title = doc.createElement("span");
    title.className = "conversation-result-fold-title";
    title.textContent = model.title || "结果";
    summary.appendChild(title);
    const metrics = doc.createElement("span");
    metrics.className = "conversation-result-fold-summary";
    const items = Array.isArray(model.summary) ? model.summary.slice(0, 3) : [];
    if (items.length) {
      for (const item of items) {
        const pair = doc.createElement("span");
        const label = doc.createElement("span");
        label.textContent = `${item.label} `;
        const value = doc.createElement("strong");
        value.setAttribute("translate", "no");
        value.textContent = resultNumberText(item.value);
        pair.append(label, value);
        metrics.appendChild(pair);
      }
    } else if (model.rowCount != null) {
      metrics.textContent = `${Math.max(0, Number(model.rowCount) || 0)} 行`;
    }
    summary.appendChild(metrics);
    summary.dataset.resultSummarySignature = signature;
  }

  /**
   * @param {{root?: HTMLElement | null, taskId?: string | null, messages?: readonly Record<string, any>[],
   *   stepStatus?: (message: Record<string, any>) => string, isGateActionable?: (message: Record<string, any>) => boolean,
   *   cards?: {key: string, element: HTMLElement, title: string, summary: object[], rowCount: number | null,
   *     completed: boolean, keepOpen: boolean}[]}} options
   */
  function sync({ root, taskId, messages = [], stepStatus, isGateActionable, cards = [] } = {}) {
    if (!root || !taskId) return;
    mountRoot(root);
    task = String(taskId);
    const models = conversationResultFoldModels(messages, { stepStatus, isGateActionable });
    const selected = [...root.querySelectorAll(CARD_SELECTOR)].map(element => {
      const model = models.get(element.dataset.resultMessageId);
      return model ? { ...model, element } : null;
    }).filter(Boolean);
    for (const element of root.querySelectorAll(STRUCTURED_CARD_SELECTOR)) {
      const owner = element.closest("[data-agent-message-id],[data-result-owner-id]");
      const model = models.get(owner?.dataset?.agentMessageId || owner?.dataset?.resultOwnerId);
      if (!model) continue;
      const source = element.dataset.modelDeliverySource;
      const kind = element.matches(".modeling-setup-panel") ? "setup"
        : element.matches(".screen-table-wrap") ? "screen" : source;
      const title = { setup: "建模设置", screen: "特征筛选", compare_experiments: "候选模型对比", select_experiment: "最终模型选择" }[kind];
      selected.push({
        ...model, element, key: `${model.key}:${kind}`, title,
        // A form without a table has no row count to report. This is a
        // structural fallback only; metric summaries still come exclusively
        // from the backend presentation contract.
        rowCount: model.rowCount || (element.querySelector("table")
          ? element.querySelectorAll("tbody tr").length : null),
      });
    }
    const seen = new Set(selected.map(card => card.element));
    for (const card of cards) {
      if (card?.element && root.contains(card.element) && card.key && !seen.has(card.element)) {
        selected.push(card);
        seen.add(card.element);
      }
    }
    removeUnselectedResultFolds(root, selected.map(card => card.element));
    for (const card of selected) {
      const element = card.element;
      let details = element.parentElement;
      if (!details?.matches(FOLD_SELECTOR)) {
        details = element.ownerDocument.createElement("details");
        details.className = "conversation-result-fold";
        const summary = element.ownerDocument.createElement("summary");
        details.appendChild(summary);
        element.before(details);
        details.appendChild(element);
      }
      const keepOpen = Boolean(card.keepOpen || card.delivery || !card.completed);
      const model = { ...card, keepOpen };
      records.set(details, model);
      details.dataset.resultFoldKey = String(card.key);
      details.classList.toggle("is-locked-open", keepOpen);
      if (card.delivery) details.dataset.resultDelivery = "true";
      else delete details.dataset.resultDelivery;
      renderSummary(details.firstElementChild, model);
      const remembered = choices.get(choiceKey(card.key));
      setOpen(details, keepOpen || (typeof remembered === "boolean" ? remembered : false));
      for (const [index, nested] of element.querySelectorAll(NESTED_SELECTOR).entries()) {
        const key = `${card.key}:table:${nested.dataset.foldKey || index}`;
        records.set(nested, { key, keepOpen: false });
        const nestedChoice = choices.get(choiceKey(key));
        if (typeof nestedChoice === "boolean") setOpen(nested, nestedChoice);
      }
    }
    return selected.length;
  }

  function revealTarget(target) {
    if (!target) return false;
    const details = new Set();
    let parent = target;
    while (parent && parent !== mountedRoot) {
      if (parent.tagName === "DETAILS") details.add(parent);
      parent = parent.parentElement;
    }
    target.querySelectorAll?.(`${FOLD_SELECTOR},${NESTED_SELECTOR}`).forEach(node => details.add(node));
    for (const fold of details) setOpen(fold, true, { persist: true });
    // An inner workflow widget has its own compact-body button. Rail reveal
    // opens it too, so the chosen evidence is actually visible.
    const widgets = [...(target.querySelectorAll?.("[data-workflow-widget].is-collapsed") || [])];
    const ancestorWidget = target.closest?.("[data-workflow-widget].is-collapsed");
    if (ancestorWidget) widgets.push(ancestorWidget);
    for (const widget of widgets) {
      widget.classList.remove("is-collapsed");
      const button = widget.querySelector("[data-workflow-widget-toggle]");
      button?.setAttribute("aria-expanded", "true");
      const title = widget.querySelector(".workflow-widget-title strong")?.textContent || "数据组件";
      button?.setAttribute("aria-label", `收起${title}`);
    }
    return details.size > 0 || widgets.length > 0;
  }

  function lastDeliveryTarget(root = mountedRoot) {
    const visible = [...(root?.querySelectorAll?.(DELIVERY_SELECTOR) || [])]
      .filter(element => !element.closest("[hidden],.hidden,[aria-hidden=\"true\"]"))
      .filter(element => element.getClientRects().length > 0);
    return visible.at(-1) || null;
  }

  function destroy() { mountRoot(null); task = ""; }

  return { sync, revealTarget, lastDeliveryTarget, destroy };
}
