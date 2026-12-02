// @ts-check
import { escapeHtml } from "./ui-utils.js";
import { reportUiError } from "./ui-feedback.js";
import { validationContractCandidateValue, validationContractScalar } from "./validation-contract-panel.js";

/** @typedef {Omit<import("./validation-contract-panel.js").PanelContext, "parentTaskId"> & {parentTaskId?: string | null, throwOnError?: boolean}} LoadOptions */
/** @typedef {HTMLFormElement & {elements: HTMLFormControlsCollection & Record<string, HTMLInputElement>}} ContractForm */
/**
 * @param {{
 *   $: typeof import("./ui-utils.js").$, api: typeof import("./api.js").api,
 *   taskSession: {taskId: string | null, task: any, requests: ReturnType<typeof import("./task-request-scope.js").createTaskRequestScope>,
 *     panels: {contract: {loadVersion: number, taskId: string, value: Record<string, any> | null, context: LoadOptions | null}}},
 *   workbenchTaskId: () => string | null, usesPmmlScoringWorkflow: () => boolean, isWorkbenchTaskId: (id: string) => boolean,
 *   selectedTaskIsValidationBatch: () => boolean, selectedTaskIsAgentMode: () => boolean,
 *   validationBatchPanelController: {selectTask: (task: any, opts: {force: boolean}) => Promise<unknown>, markContractConfirmed: (id: string) => number},
 *   renderValidationInputContract: (record: Record<string, any> | null, options: LoadOptions) => void,
 *   continueAgentValidationBatch: (options: {resumeChildId: string}) => Promise<unknown>,
 *   startAgentValidation: () => Promise<unknown>, refreshTasks: () => Promise<unknown>,
 *   setActionStatus: (message: string, kind: string) => void, loadAgentMessages: (id: string) => Promise<unknown>,
 *   runAction: (action: () => Promise<void>, options: {actionId: string, busyText: string}) => unknown,
 * }} options
 */
export function createValidationContractActions({
  $, api, taskSession, workbenchTaskId, usesPmmlScoringWorkflow, isWorkbenchTaskId,
  selectedTaskIsValidationBatch, selectedTaskIsAgentMode, validationBatchPanelController,
  renderValidationInputContract, continueAgentValidationBatch, startAgentValidation,
  refreshTasks, setActionStatus, loadAgentMessages, runAction,
}) {
  const taskRequests = taskSession.requests;

  /** @param {string | null} taskId @param {LoadOptions} options */
  async function loadValidationInputContract(taskId = workbenchTaskId(), options = {}) {
    const parentTaskId = String(options.parentTaskId || "");
    const batchMode = Boolean(parentTaskId);
    if (!taskId || (!batchMode && !usesPmmlScoringWorkflow())) return null;
    const loadVersion = ++taskSession.panels.contract.loadVersion;
    const request = taskRequests.begin("validation-contract");
    const renderOptions = { ...options, taskId, parentTaskId };
    if (batchMode && taskSession.taskId === parentTaskId) {
      const panel = $("batchValidationContractPanel");
      panel?.classList.remove("hidden");
      if (panel) {
        panel.innerHTML = '<div class="validation-batch-loading" role="status">正在读取此模型的验证字段合同…</div>';
        delete panel.dataset.renderSignature;
        delete panel.dataset.renderSource;
      }
    }
    try {
      const record = await api(`/api/tasks/${encodeURIComponent(taskId)}/validation-input-contract`, { signal: request.signal });
      if (!taskRequests.accepts(request) || loadVersion !== taskSession.panels.contract.loadVersion) return null;
      if (batchMode) {
        if (taskSession.taskId !== parentTaskId || !selectedTaskIsValidationBatch()) return null;
        renderValidationInputContract(record, renderOptions);
      } else if (isWorkbenchTaskId(taskId)) {
        renderValidationInputContract(record, renderOptions);
      }
      return record;
    } catch (error) {
      if (!taskRequests.accepts(request) || loadVersion !== taskSession.panels.contract.loadVersion) return null;
      if (batchMode && taskSession.taskId === parentTaskId) {
        const panel = $("batchValidationContractPanel");
        panel?.classList.remove("hidden");
        if (panel) {
          panel.innerHTML = `<div class="validation-batch-load-error" role="alert"><strong>验证字段合同读取失败</strong><span>${escapeHtml((/** @type {Error|null} */ (error))?.message || "请稍后重试。")}</span></div>`;
          delete panel.dataset.renderSignature;
          delete panel.dataset.renderSource;
        }
      }
      if (options.throwOnError) throw error;
      // The scan result remains the fallback until a contract record exists.
      return null;
    } finally {
      taskRequests.finish(request);
    }
  }

  /** @param {ContractForm} form */
  async function submitValidationInputContract(form) {
    const record = taskSession.panels.contract.value;
    const taskId = form.dataset.validationContractTaskId || workbenchTaskId() || taskSession.taskId;
    const parentTaskId = form.dataset.validationContractParentTaskId || "";
    const context = taskSession.panels.contract.context || {};
    if (
      !record
      || !taskId
      || taskSession.panels.contract.taskId !== taskId
      || record.status !== "pending_confirmation"
    ) return;
    if (parentTaskId) {
      if (taskSession.taskId !== parentTaskId || !selectedTaskIsValidationBatch()) return;
    } else if (!isWorkbenchTaskId(taskId)) {
      return;
    }
    const contract = record.contract || {};
    const status = form.querySelector("[data-validation-contract-status]");
    const button = /** @type {HTMLButtonElement} */ (form.querySelector("[data-validation-contract-submit]"));
    const candidateKeys = [
      "target_col",
      "split_col",
      "time_col",
      "pmml_output_field",
      "model_params",
      "feature_metadata_selection",
    ];
    const selectedCandidates = Object.fromEntries(
      candidateKeys.map((key) => [key, validationContractCandidateValue(form, contract, key)]),
    );
    if (
      parentTaskId
      && (
        candidateKeys.some((key) => selectedCandidates[key] === undefined)
        || !form.elements.time_granularity.value
      )
    ) {
      if (status) status.textContent = "请逐项选择所有候选字段和时间粒度。";
      return;
    }
    const metadata = selectedCandidates.feature_metadata_selection || {};
    button.disabled = true;
    if (status) status.textContent = "正在校验字段…";
    try {
      const confirmed = await api(`/api/tasks/${encodeURIComponent(taskId)}/validation-input-contract`, {
        method: "PUT",
        body: JSON.stringify({
          revision: record.revision,
          target_col: selectedCandidates.target_col,
          positive_label: validationContractScalar(form.elements.positive_label.value),
          negative_label: validationContractScalar(form.elements.negative_label.value),
          split_col: selectedCandidates.split_col,
          split_value_mapping: {
            train: validationContractScalar(form.elements.split_train.value),
            test: validationContractScalar(form.elements.split_test.value),
            oot: validationContractScalar(form.elements.split_oot.value),
          },
          time_col: selectedCandidates.time_col,
          time_granularity: form.elements.time_granularity.value,
          pmml_output_field: selectedCandidates.pmml_output_field,
          model_params: selectedCandidates.model_params || {},
          metadata_sheet: metadata.metadata_sheet ?? null,
          feature_col: metadata.feature_col,
          category_col: metadata.category_col,
          importance_col: metadata.importance_col,
          transformations: contract.transformations || [],
        }),
      });
      if (parentTaskId) {
        if (taskSession.taskId !== parentTaskId) return;
        await validationBatchPanelController.selectTask(taskSession.task, { force: true });
        if (taskSession.taskId !== parentTaskId || !selectedTaskIsValidationBatch()) return;
        const remaining = validationBatchPanelController.markContractConfirmed(taskId);
        if (taskSession.panels.contract.taskId === taskId) {
          renderValidationInputContract(confirmed, context);
        }
        const modelLabel = [context.item?.modelName, context.item?.modelVersion]
          .filter(Boolean)
          .join(" · ");
        setActionStatus(
          remaining > 0
            ? `${modelLabel || "当前模型"}字段已确认，正在继续自动审查。`
            : "字段已确认，正在继续自动审查。",
          "success",
        );
        await continueAgentValidationBatch({ resumeChildId: taskId });
        return;
      }
      if (!isWorkbenchTaskId(taskId)) return;
      renderValidationInputContract(confirmed, { taskId });
      // The header reads 待确认 from the task record; reload it (eval S10).
      try {
        await refreshTasks();
      } catch (_) {
        // The confirmation stands; the next poll refreshes the header.
      }
      if (!isWorkbenchTaskId(taskId)) return;
      setActionStatus(
        selectedTaskIsAgentMode()
          ? "验证字段已确认，正在继续 PMML 打分测试。"
          : "验证字段已确认，下一步点右侧「运行」做 PMML 打分测试。",
        "success",
      );
      if (selectedTaskIsAgentMode()) {
        const input = /** @type {HTMLTextAreaElement} */ ($("agentComposerInput"));
        input.value = "继续";
        await startAgentValidation();
      }
    } catch (error) {
      button.disabled = false;
      if (status) status.textContent = (/** @type {Error|null} */ (error))?.message || "字段确认失败";
      // B-line: in Agent mode the backend also posts a diagnosis card with
      // ways forward; show it now instead of on the next poll.
      if (!parentTaskId && isWorkbenchTaskId(taskId) && selectedTaskIsAgentMode()) {
        void loadAgentMessages(taskId).catch(reportUiError);
      }
      throw error;
    }
  }

  /** @param {Document} root */
  function bind(root) {
    root.addEventListener("click", (event) => {
      const target = /** @type {Element | null} */ (event.target);
      if (!target?.closest?.("[data-validation-contract-close]")) return;
      taskSession.panels.contract.loadVersion += 1;
      renderValidationInputContract(null, {
        panelId: "batchValidationContractPanel",
        parentTaskId: taskSession.taskId,
      });
    });
    root.addEventListener("submit", (event) => {
      const target = /** @type {Element | null} */ (event.target);
      const form = /** @type {ContractForm | null} */ (target?.closest?.("#validationContractForm"));
      if (!form) return;
      event.preventDefault();
      runAction(() => submitValidationInputContract(form), {
        actionId: "validationContract",
        busyText: "正在确认验证字段…",
      });
    });
  }

  return { loadValidationInputContract, submitValidationInputContract, bind };
}
