// @ts-check
import { isValidationBatchTask } from "./validation-batch.js";
import { portfolioTurnUsesDeterministicRoute } from "./v2/portfolio_setup_panel.js";
import { signatureFromParts, setHtmlIfChanged } from "./ui-utils.js";
import { renderCurrentTaskWorkspace, renderTaskSnapshot as renderTaskSnapshotView, updateWorkspaceGreeting as updateWorkspaceGreetingView } from "./task-workspace-view.js";

/** @typedef {ReturnType<typeof import("./task-session.js").createTaskSession>} Session */
/** @param {string} mode */
function runModeLabel(mode) {
  return mode === "agent" ? "Agent 模式" : "手动模式";
}

/** @param {{taskSession: Session, $: typeof import("./ui-utils.js").$, taskBusyAction: (id: string|null) => string|null}} options */
export function createCurrentTaskContext({ taskSession, $, taskBusyAction }) {
  function blindCustodyOnlyTask(task = taskSession.task) {
    return Boolean(task?.blind_oot && task.blind_oot.viewer_role !== "develop");
  }

  function selectedTaskIsAgentMode(task = taskSession.task) {
    return !blindCustodyOnlyTask(task) && task?.run_mode === "agent";
  }

  function selectedTaskIsValidationBatch(task = taskSession.task) {
    return isValidationBatchTask(task);
  }

  function selectedTaskIsRiskAnalysisAgent(task = taskSession.task) {
    return task?.run_mode === "agent" && task?.task_type === "vintage";
  }

  function latestRiskAnalysisIntakePhase(messages = taskSession.messages) {
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      const intake = messages[index]?.metadata?.risk_analysis_intake;
      if (intake && typeof intake === "object") return String(intake.phase || "");
    }
    return "";
  }

  function selectedTaskNeedsManualRiskIntake(
    task = taskSession.task,
    messages = taskSession.messages,
  ) {
    if (task?.run_mode !== "manual" || task?.task_type !== "vintage") return false;
    return latestRiskAnalysisIntakePhase(messages) !== "ready";
  }

  function selectedTaskNeedsDeterministicPortfolioTurn(
    task = taskSession.task,
    messages = taskSession.messages,
  ) {
    if (task?.task_type !== "portfolio") return false;
    return portfolioTurnUsesDeterministicRoute(task, messages);
  }

  function syncRiskMaterialUploadControl() {
    const button = $("riskMaterialUploadButton");
    if (!button) return;
    const visible = selectedTaskIsRiskAnalysisAgent()
      || selectedTaskNeedsManualRiskIntake();
    button.classList.toggle("hidden", !visible);
    /** @type {HTMLButtonElement} */ (button).disabled = !visible || taskBusyAction(taskSession.taskId) === "agent";
  }

  return {
    blindCustodyOnlyTask, selectedTaskIsAgentMode, selectedTaskIsValidationBatch, selectedTaskIsRiskAnalysisAgent,
    selectedTaskNeedsManualRiskIntake, selectedTaskNeedsDeterministicPortfolioTurn, syncRiskMaterialUploadControl,
  };
}

/**
 * @param {{
 *   $: typeof import("./ui-utils.js").$, taskSession: Session, workbenchTask: () => any,
 *   refreshBlindOot: () => unknown, refreshNotebookTrust: (task: any, opts: {force: boolean}) => Promise<unknown>,
 *   renderSignatures: {currentTask: string}, taskStopped: (task: any) => boolean,
 *   taskStatusLabel: (task: any) => string, taskStatusTone: (task: any) => string,
 *   taskDisplayName: (task: any) => string, taskTypeLabel: (type: string) => string, taskKindIconHtml: (task: any) => string,
 *   setWorkspaceActionStatus: Function,
 *   getStatusOverride: () => any, setTaskFailureActionStatus: Function, taskActionStatusSnapshot: Function,
 *   syncTaskHeroGlassLayout: () => void,
 * }} options
 */
export function createCurrentTaskRenderer({
  $, taskSession, workbenchTask, refreshBlindOot, refreshNotebookTrust, renderSignatures,
  taskStopped, taskStatusLabel, taskStatusTone, taskDisplayName, taskTypeLabel, taskKindIconHtml, setWorkspaceActionStatus,
  getStatusOverride, setTaskFailureActionStatus, taskActionStatusSnapshot, syncTaskHeroGlassLayout,
}) {
  /** @param {Record<string, any>|null} task */
  function currentTaskSignature(task) {
    if (!task) return "empty";
    return signatureFromParts([
      task.id || "",
      task.name || "",
      task.status || "",
      task.workflow_status || "",
      task.blind_oot?.viewer_role || "",
      task.failure_stage || "",
      task.active_job_kind || "",
      task.status_message || "",
      task.model_name || "",
      task.item_count || "",
      task.validation_workflow_version || 0,
      task.report_available ? 1 : 0,
      taskStopped(task) ? 1 : 0,
      // Plan-rail state can change after the task payload has already rendered.
      // Include the derived label/tone so a failed current plan invalidates a
      // stale optimistic “已完成/已提交” hero without waiting for task fields to
      // change independently.
      taskStatusLabel(task),
      taskStatusTone(task),
    ]);
  }

  function renderTaskSnapshot() {
    renderTaskSnapshotView({
      selectedTask: taskSession.task,
      getElementById: $,
      taskTypeLabel,
      taskKindIconHtml,
      runModeLabel,
    });
    // The title capsule leads with the task kind's glyph, like the sidebar row.
    setHtmlIfChanged($("currentTaskGlyph"), taskSession.task ? taskKindIconHtml(taskSession.task) : "");
    // The capsule may cut a long name; the full name stays one hover away.
    const title = $("currentTaskTitle");
    title?.setAttribute("translate", taskSession.task ? "no" : "yes");
    const fullTitle = String(title?.textContent || "").trim();
    if (title && title.title !== fullTitle) title.title = fullTitle;
  }

  function updateWorkspaceGreeting(now = new Date()) {
    updateWorkspaceGreetingView({ now, getElementById: $ });
  }

  function renderCurrentTask({ force = false } = {}) {
    refreshBlindOot();
    void refreshNotebookTrust(workbenchTask(), { force });
    const nextSignature = currentTaskSignature(taskSession.task);
    if (!force && renderSignatures.currentTask === nextSignature) return;
    renderSignatures.currentTask = nextSignature;

    renderCurrentTaskWorkspace({
      selectedTask: taskSession.task,
      selectedTaskId: taskSession.taskId,
      getElementById: $,
      taskDisplayName,
      renderTaskSnapshot,
      setActionStatus: setWorkspaceActionStatus,
      updateGreeting: updateWorkspaceGreetingView,
      statusOverride: getStatusOverride(),
      setTaskFailureActionStatus,
      taskActionStatusSnapshot,
      syncTaskHeroGlassLayout,
    });
  }

  return { renderCurrentTask, renderTaskSnapshot, updateWorkspaceGreeting };
}
