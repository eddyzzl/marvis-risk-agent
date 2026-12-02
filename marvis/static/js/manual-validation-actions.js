// @ts-check
import { getUiLocale } from "./i18n.js";
import { reportTitleForTask } from "./task-labels.js";


/** @typedef {{status?: string, report_available?: boolean, [key: string]: unknown}} Task */
/**
 * @param {{
 *   $: typeof import("./ui-utils.js").$, api: typeof import("./api.js").api,
 *   taskSession: {taskId: string|null, task: Task|null, requests: ReturnType<typeof import("./task-request-scope.js").createTaskRequestScope>,
 *     panels: {metrics: {sectionsOwnerId: string|null}}},
 *   workbenchTaskId: () => string|null, isWorkbenchTaskId: (taskId: string) => boolean,
 *   blindCustodyOnlyTask: (task: Task|null) => boolean, usesAgentValidationWorkbench: (task: Task|null) => boolean,
 *   terminalTaskStatuses: Set<string>, pollValidationProgress: (statuses: Set<string>, taskId: string) => Promise<Task|null>,
 *   resetReproducibilityRenderSignatures: () => void, renderValidationResult: (result: Record<string, unknown>) => void,
 *   appendPendingSystemSteps: () => void,
 *   renderMetricPreview: (values: Record<string, unknown>, workbookSource?: unknown, sections?: Record<string, unknown>[]) => void,
 *   loadTaskEvidence: (taskId: string) => Promise<unknown>, setTaskFailureActionStatus: (task: Task|null) => void,
 *   setActionStatus: (message: string, tone: string) => void, scrollToManualWorkflowSection: (stage: string) => void,
 *   openWordPreviewDialog: () => void,
 * }} options
 */
export function createManualValidationActions({
  $, api, taskSession, workbenchTaskId, isWorkbenchTaskId, blindCustodyOnlyTask, usesAgentValidationWorkbench,
  terminalTaskStatuses, pollValidationProgress, resetReproducibilityRenderSignatures, renderValidationResult,
  appendPendingSystemSteps, renderMetricPreview, loadTaskEvidence,
  setTaskFailureActionStatus, setActionStatus, scrollToManualWorkflowSection, openWordPreviewDialog,
}) {
  const taskRequests = taskSession.requests;

  async function validateCurrentTask() {
    const taskId = taskSession.taskId;
    if (!taskId) return;
    // A fresh notebook run produces a fresh reproducibility result; the entry
    // animation is allowed to play once for the new run.
    resetReproducibilityRenderSignatures();
    const result = await api(`api/tasks/${taskId}/notebook`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    if (taskSession.taskId === taskId) {
      renderValidationResult(result);
      appendPendingSystemSteps();
    }
    const finalTask = await pollValidationProgress(new Set(["executed", "failed", "scanned"]), taskId);
    if (taskSession.taskId !== taskId) return;
    if (finalTask?.status === "scanned" || taskSession.task?.status === "scanned") {
      setActionStatus("Notebook 已停止，可重新运行。", "stopped");
      return;
    }
    await loadReportFields(taskId);
    await loadTaskEvidence(taskId);
    if (taskSession.task?.status === "failed" || taskSession.task?.status === "review_required") {
      setTaskFailureActionStatus(taskSession.task || finalTask);
    } else {
      setActionStatus("验证完成。", "success");
      scrollToManualWorkflowSection("notebook");
    }
  }

  async function cancelCurrentNotebook() {
    const taskId = taskSession.taskId;
    if (!taskId) return;
    await api(`api/tasks/${taskId}/notebook/cancel`, { method: "POST" });
    if (taskSession.taskId === taskId) setActionStatus("正在停止 Notebook...", "busy");
    const finalTask = await pollValidationProgress(new Set(["scanned", "failed"]), taskId);
    if (taskSession.taskId !== taskId) return;
    await loadTaskEvidence(taskId);
    if (finalTask?.status === "failed" || taskSession.task?.status === "failed") {
      setTaskFailureActionStatus(finalTask || taskSession.task);
    } else {
      setActionStatus("Notebook 已停止，可重新运行。", "stopped");
    }
  }

  async function cancelCurrentMetrics() {
    const taskId = taskSession.taskId;
    if (!taskId) return;
    await api(`api/tasks/${taskId}/metrics/cancel`, { method: "POST" });
    if (taskSession.taskId === taskId) setActionStatus("正在停止指标生成...", "busy");
    const finalTask = await pollValidationProgress(new Set(["executed", "writing_artifacts", "failed"]), taskId);
    if (taskSession.taskId !== taskId) return;
    await loadTaskEvidence(taskId);
    if (finalTask?.status === "failed" || taskSession.task?.status === "failed") {
      setTaskFailureActionStatus(finalTask || taskSession.task);
    } else if (finalTask?.status === "writing_artifacts" || taskSession.task?.status === "writing_artifacts") {
      setActionStatus("指标与 Excel 已生成。", "success");
    } else {
      setActionStatus("指标生成已停止，可重新生成。", "stopped");
    }
  }

  async function cancelCurrentReport() {
    const taskId = taskSession.taskId;
    if (!taskId) return;
    await api(`api/tasks/${taskId}/report/cancel`, { method: "POST" });
    if (taskSession.taskId === taskId) setActionStatus("正在停止报告生成...", "busy");
    const finalTask = await pollValidationProgress(new Set(["writing_artifacts", "succeeded", "review_required", "failed"]), taskId);
    if (taskSession.taskId !== taskId) return;
    await loadTaskEvidence(taskId);
    if (finalTask?.status === "failed" || taskSession.task?.status === "failed") {
      setTaskFailureActionStatus(finalTask || taskSession.task);
    } else if ((finalTask?.report_available || taskSession.task?.report_available) === true) {
      setActionStatus("Word 报告已生成，可下载。", "success");
    } else {
      setActionStatus("报告生成已停止，可重新生成。", "stopped");
    }
  }

  async function generateMetrics() {
    const taskId = taskSession.taskId;
    if (!taskId) return;
    await api(`api/tasks/${taskId}/metrics`, { method: "POST" });
    if (taskSession.taskId === taskId) {
      appendPendingSystemSteps();
      /** @type {HTMLElement} */ ($("metricPreview")).innerHTML =
        '<div class="result-summary empty">指标与 Excel 正在生成...</div>';
    }
    const finalTask = await pollValidationProgress(new Set(["executed", "writing_artifacts", "failed"]), taskId);
    if (taskSession.taskId !== taskId) return;
    await loadReportFields(taskId);
    await loadTaskEvidence(taskId);
    if (taskSession.task?.status === "failed") {
      setTaskFailureActionStatus(taskSession.task);
    } else if (finalTask?.status === "executed" || taskSession.task?.status === "executed") {
      setActionStatus("指标生成已停止，可重新生成。", "stopped");
    } else {
      setActionStatus("指标与 Excel 已生成。", "success");
      scrollToManualWorkflowSection("metrics");
    }
  }

  async function loadReportFields(taskId = workbenchTaskId()) {
    if (taskId && !isWorkbenchTaskId(taskId)) return;
    if (!taskId || blindCustodyOnlyTask(taskSession.task) || (usesAgentValidationWorkbench(taskSession.task) && taskId === taskSession.taskId)) {
      renderMetricPreview({});
      return;
    }
    const request = taskRequests.begin("report-fields");
    try {
      const payload = await api(`api/tasks/${taskId}/report-fields`, { signal: request.signal });
      if (!taskRequests.accepts(request) || !isWorkbenchTaskId(taskId)) return;
      taskSession.panels.metrics.sectionsOwnerId = taskId;
      renderMetricPreview(
        payload.metric_values || {},
        payload.workbook_source,
        payload.metric_table_sections || [],
      );
    } catch (error) {
      if (taskRequests.accepts(request)) throw error;
    } finally {
      taskRequests.finish(request);
    }
  }

  async function generateReport() {
    const taskId = taskSession.taskId;
    if (!taskId) return;
    await api(`api/tasks/${taskId}/report`, { method: "POST" });
    await pollValidationProgress(terminalTaskStatuses, taskId);
    if (taskSession.taskId !== taskId) return;
    await loadReportFields(taskId);
    if (taskSession.task?.status === "failed") {
      setTaskFailureActionStatus(taskSession.task);
    } else {
      setActionStatus("Word 报告已生成，可下载。", "success");
      scrollToManualWorkflowSection("report");
    }
  }

  function downloadWordReport() {
    const taskId = workbenchTaskId();
    if (!taskId) return;
    window.location.href = `api/tasks/${taskId}/report/download`;
  }

  function downloadExcelAnalysis() {
    const taskId = workbenchTaskId();
    if (!taskId) return;
    window.location.href = `api/tasks/${taskId}/analysis/download`;
  }

  return {
    validateCurrentTask, cancelCurrentNotebook, cancelCurrentMetrics, cancelCurrentReport,
    generateMetrics, loadReportFields, generateReport, downloadWordReport, downloadExcelAnalysis,
    previewWordReport: openWordPreviewDialog,
  };
}

/**
 * @param {{
 *   $: (id: string) => HTMLElement, workbenchTask: () => Task|null, workbenchTaskId: () => string|null,
 *   setActionStatus: (message: string, tone: string) => void,
 * }} options
 */
export function createWordReportPreview({ $, workbenchTask, workbenchTaskId, setActionStatus }) {
  const dialog = () => /** @type {HTMLDialogElement} */ ($("wordPreviewDialog"));
  const frame = () => /** @type {HTMLIFrameElement} */ ($("wordPreviewFrame"));

  /** @param {string} taskId */
  function loadPreview(taskId) {
    frame().src = `api/tasks/${taskId}/report/preview?ui_locale=${getUiLocale()}&t=${Date.now()}`;
  }

  function openWordPreviewDialog() {
    const taskId = workbenchTaskId();
    if (!taskId) return;
    const task = workbenchTask();
    const title = task ? reportTitleForTask(task) : "Word 报告预览";
    $("wordPreviewTitle").textContent = `${title} · Word 报告预览`;
    loadPreview(taskId);
    dialog().showModal();
    setActionStatus("Word 报告预览已打开。", "success");
  }

  function closeWordPreviewDialog() {
    dialog().close();
    frame().src = "about:blank";
  }

  function refreshWordPreviewLocale() {
    if (!dialog()?.open) return;
    const taskId = workbenchTaskId();
    if (taskId) loadPreview(taskId);
  }

  return { openWordPreviewDialog, closeWordPreviewDialog, refreshWordPreviewLocale };
}
