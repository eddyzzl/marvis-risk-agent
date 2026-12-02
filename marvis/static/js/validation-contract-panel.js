// @ts-check
import { escapeHtml, setTextIfChanged } from "./ui-utils.js";
import { readableValueText } from "./table-presentation.js";

/** @param {Record<string, any>} contract @param {string} key */
function validationContractCandidates(contract, key) {
  const values = [];
  const seen = new Set();
  for (const candidate of contract?.candidates?.[key] || []) {
    const value = candidate?.value;
    const identity = JSON.stringify(value);
    if (identity === undefined || seen.has(identity)) continue;
    seen.add(identity);
    values.push(value);
  }
  return values;
}

/** @param {Record<string, any>} contract @param {string} key @param {string} label */
function validationContractSelectHtml(contract, key, label, { requireExplicit = false } = {}) {
  const values = validationContractCandidates(contract, key);
  return [
    `<label>${escapeHtml(label)}<select name="${escapeHtml(key)}"${requireExplicit ? " required" : ""}>`,
    requireExplicit ? '<option value="" selected disabled>请选择候选值</option>' : "",
    ...values.map((value, index) => {
      // Structured candidates read as business words, not JSON (eval S1/S2).
      const text = value && typeof value === "object"
        ? readableValueText(value)
        : String(value);
      return `<option value="${index}">${escapeHtml(text)}</option>`;
    }),
    "</select></label>",
  ].join("");
}

/** @param {HTMLFormElement} form @param {Record<string, any>} contract @param {string} key */
export function validationContractCandidateValue(form, contract, key) {
  const rawIndex = /** @type {HTMLSelectElement | null} */ (form.elements.namedItem(key))?.value;
  if (rawIndex === undefined || rawIndex === null || rawIndex === "") return undefined;
  const index = Number(rawIndex);
  if (!Number.isInteger(index) || index < 0) return undefined;
  return validationContractCandidates(contract, key)[index];
}

/** @param {unknown} value */
export function validationContractScalar(value) {
  const text = String(value ?? "").trim();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch (_) {
    return text;
  }
}

/** @typedef {{id?: string, modelName?: string, modelVersion?: string}} BatchItem */
/** @typedef {{taskId?: string, panelId?: string, parentTaskId?: string, item?: BatchItem | null, source?: string}} PanelContext */
/**
 * @param {{
 *   $: typeof import("./ui-utils.js").$,
 *   taskSession: {taskId: string | null, panels: {contract: {taskId: string, value: Record<string, any> | null, context: PanelContext | null}}},
 *   workbenchTaskId: () => string | null, usesPmmlScoringWorkflow: () => boolean,
 *   isWorkbenchTaskId: (id: string) => boolean, selectedTaskIsValidationBatch: () => boolean,
 *   renderWorkflowStepper: () => void, validationBatchPanelController: {markContractConfirmed?: (id: string) => unknown},
 * }} options
 */
export function createValidationContractPanel({
  $, taskSession, workbenchTaskId, usesPmmlScoringWorkflow, isWorkbenchTaskId,
  selectedTaskIsValidationBatch, renderWorkflowStepper, validationBatchPanelController,
}) {
  // The scan card's 验证输入契约 line was written at scan time ("等待用户确认");
  // once the fields are confirmed it says so (eval S10). Used both when the
  // card is built and when the contract arrives later, so polls write the same
  // text and leave the card alone.
  const SCAN_CONTRACT_CONFIRMED_TEXT = "验证字段已确认。";

  function scanContractConfirmed() {
    const taskId = workbenchTaskId() || taskSession.taskId || "";
    return taskSession.panels.contract.taskId === taskId && taskSession.panels.contract.value?.status === "ready";
  }

  /** @param {Record<string, any>} check */
  function scanCheckMessage(check) {
    if (check?.id === "validation_input_contract" && check.status !== "error" && scanContractConfirmed()) {
      return SCAN_CONTRACT_CONFIRMED_TEXT;
    }
    return check?.message || "";
  }

  function syncScanContractCheck() {
    const item = document.querySelector('#scanSummary [data-check-id="validation_input_contract"]');
    const line = item?.querySelector("small");
    // Only the confirmed wording is patched in; the card's own rebuild owns
    // every other state (no extra attributes, so polls compare equal).
    if (!line || item?.classList.contains("error") || !scanContractConfirmed()) return;
    setTextIfChanged(line, SCAN_CONTRACT_CONFIRMED_TEXT);
  }

  /** @param {Record<string, any> | null} record @param {PanelContext} options */
  function renderValidationInputContract(record, options = {}) {
    const taskId = String(options.taskId || workbenchTaskId() || taskSession.taskId || "");
    const parentTaskId = String(options.parentTaskId || "");
    const item = options.item || null;
    const panelId = options.panelId || (
      parentTaskId ? "batchValidationContractPanel" : "validationContractPanel"
    );
    const panel = $(panelId);
    if (!panel) return;
    // The scan result carries the contract as it was at scan time; once the
    // contract endpoint's record is on screen for this task, an older copy
    // from the scan must not replace it (polling ran both, so the confirmed
    // panel flashed back to the pending form every second).
    if (
      options.source === "scan"
      && panel.dataset.renderSource === "api"
      && panel.dataset.renderTaskId === taskId
      && !panel.classList.contains("hidden")
    ) {
      return;
    }
    const batchMode = Boolean(parentTaskId);
    const matchesWorkspace = batchMode
      ? taskSession.taskId === parentTaskId && selectedTaskIsValidationBatch()
      : usesPmmlScoringWorkflow() && isWorkbenchTaskId(taskId);
    if (!record || !matchesWorkspace) {
      panel.classList.add("hidden");
      panel.innerHTML = "";
      delete panel.dataset.renderSignature;
      delete panel.dataset.renderSource;
      delete panel.dataset.renderTaskId;
      if (taskSession.panels.contract.context?.panelId === panelId) {
        taskSession.panels.contract.value = null;
        taskSession.panels.contract.taskId = "";
        taskSession.panels.contract.context = null;
      }
      return;
    }
    const previousContractState = `${taskSession.panels.contract.taskId}|${taskSession.panels.contract.value?.status || ""}`;
    taskSession.panels.contract.value = record;
    taskSession.panels.contract.taskId = taskId;
    // The PMML run button and the scan card's contract line follow the
    // contract (stepActionBlockedReason, syncScanContractCheck).
    if (previousContractState !== `${taskId}|${record.status || ""}`) {
      renderWorkflowStepper();
      syncScanContractCheck();
    }
    taskSession.panels.contract.context = {
      taskId,
      parentTaskId,
      item,
      panelId,
    };
    // Evidence polling reloads the contract every few seconds (a batch's
    // projected child is polled like any other task). Rebuilding an unchanged
    // form would wipe what the user typed and swap the submit button mid-click.
    const renderSignature = [panelId, taskId, parentTaskId, record.status || "", record.revision ?? ""].join("|");
    panel.dataset.renderSource = options.source === "scan" ? "scan" : "api";
    panel.dataset.renderTaskId = taskId;
    if (panel.dataset.renderSignature === renderSignature && panel.innerHTML && !panel.classList.contains("hidden")) {
      return;
    }
    panel.dataset.renderSignature = renderSignature;
    panel.classList.remove("hidden");
    const modelLabel = [item?.modelName, item?.modelVersion].filter(Boolean).join(" · ");
    const batchHead = batchMode
      ? [
        '<div class="validation-batch-contract-head">',
        '<div><span class="validation-batch-contract-eyebrow">BATCH CHILD INPUT CONTRACT</span>',
        `<h4>确认验证字段${modelLabel ? ` · ${escapeHtml(modelLabel)}` : ""}</h4></div>`,
        '<button type="button" class="button compact secondary" data-validation-contract-close>收起合同</button>',
        "</div>",
      ].join("")
      : '<h4>确认验证字段</h4>';
    if (record.status === "ready") {
      if (batchMode) validationBatchPanelController.markContractConfirmed?.(taskId);
      panel.innerHTML = batchMode
        ? `${batchHead}<p>此模型的验证字段已经确认。</p>`
        : '<h4>验证字段已确认</h4><p>契约已就绪，可以执行 PMML 打分测试。</p>';
      return;
    }
    if (record.status !== "pending_confirmation") {
      panel.innerHTML = batchMode
        ? `${batchHead}<p>验证字段暂不可确认：${escapeHtml(record.status || "未知状态")}</p>`
        : `<h4>验证字段暂不可确认</h4><p>${escapeHtml(record.status || "未知状态")}</p>`;
      return;
    }
    const contract = record.contract || {};
    const timeField = validationContractCandidates(contract, "time_col")[0] || "";
    const timeGranularity = /date|day|dt/i.test(String(timeField)) ? "date" : "month";
    const algorithm = validationContractCandidates(contract, "algorithm")[0]
      || contract.pmml_manifest?.algorithm
      || "-";
    const formContextAttributes = [
      ` data-validation-contract-task-id="${escapeHtml(taskId)}"`,
      ` data-validation-contract-parent-task-id="${escapeHtml(parentTaskId)}"`,
      ` data-validation-contract-panel-id="${escapeHtml(panelId)}"`,
    ].join("");
    const explicitChoice = { requireExplicit: false };
    panel.innerHTML = [
      `<form id="validationContractForm"${formContextAttributes}>`,
      batchHead,
      batchMode
        ? `<p>已识别此模型的字段，算法：${escapeHtml(algorithm)}。核对或调整下方字段后，点击「确认此模型字段」。</p>`
        : `<p>已从 Notebook、PMML、样本和数据字典识别候选。算法：${escapeHtml(algorithm)}。请确认后继续。</p>`,
      '<div class="validation-contract-grid">',
      validationContractSelectHtml(contract, "target_col", "目标字段", explicitChoice),
      '<label>坏样本值<input name="positive_label" value="1" /></label>',
      '<label>好样本值<input name="negative_label" value="0" /></label>',
      validationContractSelectHtml(contract, "split_col", "样本划分字段", explicitChoice),
      '<label>训练集取值<input name="split_train" value="train" /></label>',
      '<label>测试集取值<input name="split_test" value="test" /></label>',
      '<label>时间外样本取值<input name="split_oot" value="oot" /></label>',
      validationContractSelectHtml(contract, "time_col", "时间字段", explicitChoice),
      `<label>时间粒度<select name="time_granularity"><option value="date"${timeGranularity === "date" ? " selected" : ""}>日</option><option value="month"${timeGranularity === "month" ? " selected" : ""}>月</option></select></label>`,
      validationContractSelectHtml(contract, "pmml_output_field", "PMML 分数字段", explicitChoice),
      validationContractSelectHtml(contract, "model_params", "模型参数来源", explicitChoice),
      validationContractSelectHtml(contract, "feature_metadata_selection", "特征元数据列", explicitChoice),
      "</div>",
      '<div class="validation-contract-actions">',
      `<button class="button primary" type="submit" data-validation-contract-submit>${batchMode ? "确认此模型字段" : "确认字段并继续"}</button>`,
      '<span class="status" data-validation-contract-status></span>',
      "</div>",
      "</form>",
    ].join("");
    if (batchMode) {
      window.requestAnimationFrame(() => panel.scrollIntoView?.({ block: "nearest", behavior: "smooth" }));
    }
  }

  return { renderValidationInputContract, scanCheckMessage, syncScanContractCheck };
}
