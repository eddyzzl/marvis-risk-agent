// @ts-check
import { escapeHtml } from "./ui-utils.js";

/** @typedef {ReturnType<typeof import("./task-session.js").createTaskSession>} TaskSession */
/** @typedef {{scan?: object, notebook_steps?: object[], notebook_cells?: object[],
 *             pmml_scoring?: object, reproducibility?: object}} Evidence */
/**
 * @param {{
 *   $:(id:string)=>HTMLElement, taskSession:TaskSession, workbenchTaskId:()=>string | null, workbenchTask:()=>object | null,
 *   taskUsesPlanRail:(task:object | null)=>boolean, selectedTaskIsAgentMode:(task?:object | null)=>boolean,
 *   usesPmmlScoringWorkflow:(task?: object | null)=>boolean, notebookReproducibilityComplete:(task:object | null)=>boolean,
 *   metricOverviewComplete:(task:object | null)=>boolean,
 *   setActionStatus:(text:string,tone:string)=>void, renderScoringEvidenceEmpty:()=>void, renderMetricPreviewEmpty:()=>void,
 *   resetReproducibilityRenderSignatures:()=>void, renderWorkflowStepper:()=>void,
 *   renderScanResult:(result:object,cells:object[])=>void, renderNotebookSteps:(steps:object[],cells:object[])=>void,
 *   renderPmmlScoringEvidence:(evidence:object)=>void, renderReproducibilityEvidence:(evidence:object)=>void,
 *   renderValidationInputContract:(record:null,options?:{panelId:string})=>void, renderTaskSnapshot:()=>void,
 *   onEvidenceChanged:()=>void
 * }} options
 */
export function createValidationEvidencePresenter({
  $, taskSession, workbenchTaskId, workbenchTask, taskUsesPlanRail, selectedTaskIsAgentMode,
  usesPmmlScoringWorkflow, notebookReproducibilityComplete, metricOverviewComplete,
  setActionStatus, renderScoringEvidenceEmpty, renderMetricPreviewEmpty, resetReproducibilityRenderSignatures,
  renderWorkflowStepper, renderScanResult, renderNotebookSteps, renderPmmlScoringEvidence, renderReproducibilityEvidence,
  renderValidationInputContract, renderTaskSnapshot, onEvidenceChanged,
}) {
  function shouldShowReproducibilitySection() {
    return Boolean(workbenchTaskId() && notebookReproducibilityComplete(workbenchTask()));
  }

  function renderReproducibilitySectionVisibility() {
    // Driver tasks (data_join / feature / modeling) have no validation notebook
    // section — they run through the conversation + plan rail.
    if (taskUsesPlanRail(taskSession.task)) {
      $("notebookSection")?.classList.add("hidden");
      return;
    }
    const title = $("scoringSectionTitle");
    if (title) title.textContent = usesPmmlScoringWorkflow(workbenchTask()) ? "PMML打分测试" : "分数一致性";
    $("notebookSection")?.classList.toggle("hidden", !shouldShowReproducibilitySection());
  }

  function shouldShowMetricSection() {
    return Boolean(workbenchTaskId() && metricOverviewComplete(workbenchTask()));
  }

  function renderMetricSectionVisibility() {
    // Driver tasks render metrics inline in the conversation, not in the validation
    // metric section.
    if (taskUsesPlanRail(taskSession.task)) {
      $("metricSection")?.classList.add("hidden");
      return;
    }
    $("metricSection")?.classList.toggle("hidden", !shouldShowMetricSection());
  }

  /** @param {{status?: unknown} | null} result */
  function renderValidationResult(result) {
    if (!result?.status) return;
    setActionStatus(
      usesPmmlScoringWorkflow() ? "PMML 打分测试已提交执行。" : "Notebook 已提交执行。",
      "busy",
    );
  }

  function resetEvidenceSummaries() {
    taskSession.panels.notebook.steps = [];
    renderScoringEvidenceEmpty();
    renderMetricPreviewEmpty();
    resetReproducibilityRenderSignatures();
    renderWorkflowStepper();
  }

  /** @param {Evidence} evidence */
  function renderEvidence(evidence = {}) {
    renderReproducibilitySectionVisibility();
    if (evidence.scan && Object.keys(evidence.scan).length > 0) {
      renderScanResult(evidence.scan, evidence.notebook_cells || []);
    } else {
      renderNotebookSteps(evidence.notebook_steps || [], evidence.notebook_cells || []);
    }
    if (usesPmmlScoringWorkflow()) {
      renderPmmlScoringEvidence(evidence.pmml_scoring || {});
    } else {
      renderReproducibilityEvidence(evidence.reproducibility || {});
    }
    if (selectedTaskIsAgentMode()) {
      onEvidenceChanged();
    }
  }

  /** @param {string} actionId @param {string} message */
  function renderActionError(actionId, message) {
    const summaryId = actionId === "scan" ? "scanSummary" : actionId === "notebook" ? "reproducibilitySummary" : "";
    const summary = summaryId && $(summaryId);
    if (!summary) return;
    summary.className = "result-summary error";
    summary.innerHTML = `<strong>操作失败。</strong><span>${escapeHtml(message)}</span>`;
    if (actionId === "scan") updateAgentScanSectionVisibility();
  }

  function scanSummaryHasResult() {
    const scanSummary = $("scanSummary");
    return Boolean(scanSummary && !scanSummary.classList.contains("empty") && scanSummary.textContent.trim());
  }

  function updateAgentScanSectionVisibility() {
    const scanSection = $("scanSection");
    if (!scanSection) return;
    // Driver tasks (data_join / feature / modeling) never use the validation
    // scan→notebook→metrics flow — they drive everything through the conversation +
    // plan rail. Hide the scan section entirely so a manual driver task doesn't show
    // a dead "点击扫描材料开始" prompt with no scan button to click.
    if (taskUsesPlanRail(taskSession.task)) {
      scanSection.classList.add("hidden");
      return;
    }
    if (!selectedTaskIsAgentMode(workbenchTask())) {
      scanSection.classList.remove("hidden");
      return;
    }
    const hasScanResult = scanSummaryHasResult() || $("notebookTrustPanel")?.hidden === false;
    scanSection.classList.toggle("hidden", !hasScanResult);
  }

  function updateAgentReportSectionVisibility() {
    const reportSection = $("reportSection");
    if (!reportSection) return;
    const hasReportMessages = ["agentReportLeadMessages", "agentReportMessages"]
      .some((targetId) => Boolean($(targetId)?.children.length));
    reportSection.setAttribute("aria-hidden", hasReportMessages ? "false" : "true");
  }

  function renderStoredStateSummaries() {
    renderReproducibilitySectionVisibility();
    renderMetricSectionVisibility();
    const scanEmptyText = taskSession.taskId ? "点击\"扫描材料\"开始" : "选择任务后点击\"扫描材料\"开始";
    $("scanSummary").className = "result-summary empty";
    $("scanSummary").textContent = selectedTaskIsAgentMode() ? "" : scanEmptyText;
    taskSession.panels.contract.loadVersion += 1;
    renderValidationInputContract(null);
    renderValidationInputContract(null, { panelId: "batchValidationContractPanel" });
    updateAgentScanSectionVisibility();
    resetEvidenceSummaries();
    updateAgentReportSectionVisibility();
    renderTaskSnapshot();
  }
  return {
    renderValidationResult, resetEvidenceSummaries, renderEvidence, renderStoredStateSummaries, renderActionError,
    renderReproducibilitySectionVisibility, renderMetricSectionVisibility, updateAgentScanSectionVisibility,
    updateAgentReportSectionVisibility,
  };
}

/**
 * @param {{
 *   api:typeof import("./api.js").api, taskSession:TaskSession, workbenchTaskId:()=>string | null, workbenchTask:()=>object | null,
 *   isWorkbenchTaskId:(id:string)=>boolean, blindCustodyOnlyTask:(task:object | null)=>boolean,
 *   usesAgentValidationWorkbench:(task:object | null)=>boolean, notebookReproducibilityComplete:(task:object | null)=>boolean,
 *   renderEvidence:(evidence:Evidence)=>void, resetEvidenceSummaries:()=>void, loadValidationInputContract:(id:string)=>Promise<unknown>
 * }} options
 */
export function createTaskEvidenceReader({
  api, taskSession, workbenchTaskId, workbenchTask, isWorkbenchTaskId, blindCustodyOnlyTask,
  usesAgentValidationWorkbench, notebookReproducibilityComplete, renderEvidence, resetEvidenceSummaries, loadValidationInputContract,
}) {
  const taskRequests = taskSession.requests;
  return async function loadTaskEvidence(taskId = workbenchTaskId(), { loadContract = true, throwOnError = false } = {}) {
    if (taskId && !isWorkbenchTaskId(taskId)) return;
    if (!taskId || blindCustodyOnlyTask(taskSession.task) || (usesAgentValidationWorkbench(taskSession.task) && taskId === taskSession.taskId)) {
      resetEvidenceSummaries();
      return;
    }
    const request = taskRequests.begin("evidence");
    try {
      const evidence = await api(`/api/tasks/${taskId}/evidence`, { signal: request.signal });
      if (!taskRequests.accepts(request) || !isWorkbenchTaskId(taskId)) return;
      renderEvidence(evidence || {});
      if (loadContract) await loadValidationInputContract(taskId);
    } catch (error) {
      if (taskRequests.accepts(request) && !notebookReproducibilityComplete(workbenchTask())) {
        resetEvidenceSummaries();
      }
      if (throwOnError && taskRequests.accepts(request)) throw error;
    } finally {
      taskRequests.finish(request);
    }
  };
}
