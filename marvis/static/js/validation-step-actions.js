// @ts-check
import { RAIL_ARTIFACT_ICONS } from "./conversation-artifacts.js";
import { escapeHtml, setHtmlIfChanged } from "./ui-utils.js";

/** @typedef {{action?: string, actionLabel?: string}} Step */
/** @typedef {Record<string, any>} Task */
/**
 * @param {{
 *   $: (id: string) => HTMLElement | null, taskSession: {taskId: string | null, panels: {contract: {value: Task | null, taskId: string | null}}},
 *   workflowSteps: Step[], workbenchTask: () => Task | null, workbenchTaskId: () => string | null,
 *   taskBusyAction: (id?: string) => string | null, taskServerBusyAction: (task: Task | null) => string | null,
 *   selectedTaskIsBusy: () => boolean, selectedTaskIsAgentMode: () => boolean, usesPmmlScoringWorkflow: () => boolean,
 *   canRunStepAction: (action: string) => boolean, recommendedAction: () => string | null, syncArtifacts: () => void,
 * }} options
 */
export function createValidationStepActions({
  $, taskSession, workflowSteps, workbenchTask, workbenchTaskId, taskBusyAction, taskServerBusyAction,
  selectedTaskIsBusy, selectedTaskIsAgentMode, usesPmmlScoringWorkflow, canRunStepAction, recommendedAction, syncArtifacts,
}) {
  /** @param {Step} step */
  function stepStopAction(step, task = workbenchTask()) {
    const status = task?.status || "";
    const selectedBusyAction = taskBusyAction(task?.id);
    if (step.action === "notebook" && status === "running") return "cancelNotebook";
    if (step.action === "metrics" && status === "computing_metrics") return "cancelMetrics";
    if (step.action === "report" && (selectedBusyAction === "report" || taskServerBusyAction(task) === "report")) return "cancelReport";
    return null;
  }

  /** @param {Step} step */
  function completedReportReadyForDownloads(step, task = workbenchTask()) {
    const selectedBusyAction = taskBusyAction(task?.id);
    return (
      step.action === "report" &&
      selectedBusyAction !== "report" &&
      task?.report_available === true &&
      ["succeeded", "review_required"].includes(task?.status)
    );
  }

  // Mockup rail (2026-10-19): finished reports are listed as 产物 rows. The
  // button words stay "预览 / 下载Word / 下载Excel" because the Agent's
  // report-ready message points the user at exactly these labels.
  /** @param {Step} step */
  function stepDownloadActionsHtml(step) {
    if (!completedReportReadyForDownloads(step)) return "";
    return [
      '<div class="step-download-actions">',
      '<p class="rail-artifacts-label">产物</p>',
      '<div class="rail-artifact">',
      RAIL_ARTIFACT_ICONS.doc,
      '<span class="rail-artifact-name"><b>验证报告</b><small>Word</small></span>',
      '<button class="button compact step-action-button secondary" type="button" data-step-action="previewWordReport">',
      "预览",
      "</button>",
      '<button class="button compact step-action-button primary word" type="button" data-step-action="downloadWordReport">',
      "下载Word",
      "</button>",
      "</div>",
      '<div class="rail-artifact">',
      RAIL_ARTIFACT_ICONS.sheet,
      '<span class="rail-artifact-name"><b>指标明细</b><small>Excel</small></span>',
      '<button class="button compact step-action-button excel" type="button" data-step-action="downloadExcelAnalysis">',
      "下载Excel",
      "</button>",
      "</div>",
      "</div>",
    ].join("");
  }

  // Keep the existing readiness checks and actions while placing their controls
  // in the header's dedicated output popover instead of inside the progress rail.
  function renderTaskArtifacts() {
    const body = $("taskArtifactsBody");
    if (!body) return;
    const task = workbenchTask();
    const reportStep = workflowSteps.find((step) => step.action === "report");
    const html = task?.task_type === "validation" && reportStep ? stepDownloadActionsHtml(reportStep) : "";
    body.dataset.taskId = workbenchTaskId() || "";
    setHtmlIfChanged(body, html);
    syncArtifacts();
  }

  // The PMML run needs confirmed validation fields; without them the click
  // only came back as an English 422 nobody saw (eval S10).
  /** @param {string} actionId */
  function stepActionBlockedReason(actionId) {
    if (actionId !== "notebook" || !usesPmmlScoringWorkflow()) return "";
    const taskId = workbenchTaskId() || taskSession.taskId || "";
    if (!taskSession.panels.contract.value || taskSession.panels.contract.taskId !== taskId) return "";
    return taskSession.panels.contract.value.status === "ready" ? "" : "请先确认上面的验证字段";
  }

  /** @param {Step} step */
  function stepActionButtonHtml(step, stepStatus = "") {
    if (selectedTaskIsAgentMode()) return "";
    if (!step.action || completedReportReadyForDownloads(step)) return "";
    const selectedBusy = selectedTaskIsBusy();
    const stopAction = stepStopAction(step);
    const isStopAction = Boolean(stopAction);
    const action = stopAction || step.action;
    const canRunAction = isStopAction || canRunStepAction(step.action);
    const blockedReason = isStopAction ? "" : stepActionBlockedReason(step.action);
    const disabled = !taskSession.taskId || (selectedBusy && !isStopAction) || !canRunAction || Boolean(blockedReason);
    const recommended = !isStopAction && recommendedAction() === step.action;
    const tone = isStopAction ? "danger" : recommended ? "primary" : "secondary";
    const label = isStopAction ? "停止" : step.actionLabel || "执行";
    const title = !taskSession.taskId
      ? "请先选择任务"
      : (selectedBusy && !isStopAction)
        ? "当前任务正在执行"
        : !canRunAction
          ? (stepStatus === "succeeded" ? "这一步已完成" : "请先完成上一步")
        : blockedReason
          ? blockedReason
        : isStopAction
          ? "停止当前执行"
          : "";
    return [
      `<button class="button compact step-action-button ${tone}" type="button" data-step-action="${escapeHtml(action)}"${disabled ? " disabled" : ""}${title ? ` title="${escapeHtml(title)}"` : ""}>`,
      escapeHtml(label),
      "</button>",
    ].join("");
  }

  return { completedReportReadyForDownloads, renderTaskArtifacts, stepActionBlockedReason, stepActionButtonHtml };
}
