// @ts-check
import { actionStatusPresentation } from "./task-status.js";
import { taskUsesPlanRail } from "./v2/plan_rail_controller.js";
import { agentFaceForStatus, syncLiveAgentFaces } from "./agent-face.js";
import { escapeHtml, signatureFromParts } from "./ui-utils.js";
import { describeError, errorCode } from "./api.js";

export const validationBatchErrorTitle = "批次操作失败。";

// Platform refusals that reach the user verbatim.
/** @type {Array<[RegExp, string]>} */
const ACTION_ERROR_TEXT = [
  [/validation input contract requires confirmation/i, "请先确认上面的验证字段，再运行。"],
  [/task already has an active stage/i, "这个任务正在执行另一步，请等它结束。"],
];

/** @param {string} message @param {string} kind @param {unknown} detail */
export function describeActionStatus(message, kind, detail) {
  if (!message) return "";
  const compactDetail = compactActionStatusDetail(detail);
  if (compactDetail && compactDetail !== message) return `${message} · ${compactDetail}`;
  return message;
}

/** @param {unknown} value */
export function compactActionStatusDetail(value, maxChars = 180) {
  const firstLine = String(value || "").split(/\r?\n/, 1)[0].trim();
  if (firstLine.length <= maxChars) return firstLine;
  return `${firstLine.slice(0, Math.max(0, maxChars - 1)).trimEnd()}…`;
}

/** @param {unknown} error */
export function humanizeActionError(error) {
  if (errorCode(error)) return describeError(error, { localize: false });
  const text = String(/** @type {{message?: unknown} | null} */ (error)?.message || error || "");
  const match = ACTION_ERROR_TEXT.find(([pattern]) => pattern.test(text));
  return match ? match[1] : text;
}

/**
 * Owns current action feedback, task-scoped overrides and live status faces.
 * @param {{
 *   $: (id: string) => HTMLElement | null,
 *   taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>,
 *   status: ReturnType<typeof import('./workbench-status.js').createWorkbenchStatus>,
 *   onLayout: FrameRequestCallback,
 * }} options
 */
export function createActionFeedback({ $, taskSession, status, onLayout }) {
  const {
    taskStopped, taskPlanWorkflowStatusSnapshot, taskResolvedStatus,
    taskStoppedActionStatusTitle, taskStoppedActionStatusMessage,
    taskFailureActionStatusMessage, taskFailureActionStatusTitle, taskActionStatusSnapshot,
  } = status;
  /** @type {string | null} */
  let lastStatusSignature = null;
  /** @type {{taskId: string, message: string, kind: string, detail: string} | null} */
  let actionStatusOverride = null;
  let liveAgentFace = "idle";

  /** @param {{parentTaskId?: string, message?: string}} options */
  function restoreValidationBatchActionStatusAfterRecovery({ parentTaskId, message } = {}) {
    const normalizedParentTaskId = String(parentTaskId || "");
    if (!normalizedParentTaskId || taskSession.taskId !== normalizedParentTaskId) return false;
    const info = actionStatusPill(validationBatchErrorTitle, "error", taskSession.task);
    const transientErrorSignature = signatureFromParts([
      taskSession.taskId,
      validationBatchErrorTitle,
      "error",
      message || "",
      info?.label || "",
      info?.tone || "",
    ]);
    if (lastStatusSignature !== transientErrorSignature) return false;
    const snapshot = taskActionStatusSnapshot(taskSession.task);
    setActionStatus(snapshot.message, snapshot.kind, snapshot.detail);
    return true;
  }

  /** @param {string} message @param {string} kind */
  function actionStatusPill(
    message,
    kind,
    task = taskSession.task,
  ) {
    const usesPlanWorkflow = Boolean(task && taskUsesPlanRail(task));
    return actionStatusPresentation(message, kind, {
      task,
      stopped: taskStopped(task),
      usesPlanWorkflow,
      workflowSnapshot: usesPlanWorkflow ? taskPlanWorkflowStatusSnapshot(task) : null,
      // The word comes from the same resolver as the sidebar row and the rail.
      status: task ? taskResolvedStatus(task) : null,
    });
  }

  /** @param {string[] | null} parts */
  function setActionErrorDetail(message = "", kind = "info", parts = null) {
    const detail = $("actionErrorDetail");
    if (!detail) return;
    if (parts) {
      // Each platform phrase keeps its own canonical text node so locale
      // changes can translate and restore it independently of the separator.
      detail.innerHTML = parts.map((part) => `<span>${escapeHtml(part)}</span>`).join(" · ");
    } else {
      detail.textContent = message || "";
    }
    detail.setAttribute("role", kind === "error" ? "alert" : "status");
    detail.setAttribute("aria-live", kind === "error" ? "assertive" : "polite");
    detail.className = `action-error-detail ${kind === "error" ? "error" : ""}`.trim();
  }

  /** @param {string} message */
  function setActionStatus(message, kind = "info", detail = "") {
    const info = actionStatusPill(message, kind, taskSession.task);
    const nextSignature = signatureFromParts([
      taskSession.taskId || "",
      message || "",
      kind || "info",
      detail || "",
      info?.label || "",
      info?.tone || "",
    ]);
    if (lastStatusSignature === nextSignature) return;
    lastStatusSignature = nextSignature;

    const pill = $("actionStatus");
    if (pill) {
      pill.textContent = info ? info.label : "";
      pill.className = `task-pill ${info ? info.tone : ""}`.trim();
      if (pill.dataset) pill.dataset.status = info ? info.key : "";
      const hero = /** @type {HTMLElement | null} */ (pill.closest(".task-hero"));
      if (hero) hero.dataset.tone = info ? info.tone : "";
    }
    liveAgentFace = agentFaceForStatus(info);
    const statusFace = $("taskStatusFace");
    if (statusFace) {
      statusFace.hidden = !info;
      statusFace.dataset.face = liveAgentFace;
    }
    syncLiveAgentFaces($("resultScrollContent"), liveAgentFace);
    const compactDetail = compactActionStatusDetail(detail);
    const detailParts = [message, compactDetail !== message ? compactDetail : ""].filter(Boolean);
    setActionErrorDetail(describeActionStatus(message, kind, detail), kind, detailParts);
    requestAnimationFrame(onLayout);
  }

  /** @param {string} message */
  function setActionStatusOverride(message, kind = "info", detail = "") {
    if (!taskSession.taskId) {
      setActionStatus(message, kind, detail);
      return;
    }
    actionStatusOverride = { taskId: taskSession.taskId, message, kind, detail };
    setActionStatus(message, kind, detail);
  }

  function clearActionStatusOverride(taskId = taskSession.taskId) {
    if (!actionStatusOverride) return;
    if (!taskId || actionStatusOverride.taskId === taskId) actionStatusOverride = null;
  }

  function setTaskFailureActionStatus(task = taskSession.task) {
    if (taskStopped(task)) {
      setActionStatus(
        taskStoppedActionStatusTitle(task),
        "stopped",
        taskStoppedActionStatusMessage(task),
      );
      return true;
    }
    const message = taskFailureActionStatusMessage(task);
    if (!message) return false;
    const kind = task.status === "review_required" ? "review" : "error";
    setActionStatus(taskFailureActionStatusTitle(task), kind, message);
    return true;
  }

  /** @param {string} message @param {string | undefined} detail */
  function setWorkspaceActionStatus(message, kind = "info", detail = undefined) {
    const snapshot = taskActionStatusSnapshot(taskSession.task);
    const persistentDetail = detail === undefined && snapshot.message === message
      ? snapshot.detail || ""
      : detail || "";
    setActionStatus(message, kind, persistentDetail);
  }

  return {
    setActionStatus, setActionStatusOverride, clearActionStatusOverride,
    setTaskFailureActionStatus, setWorkspaceActionStatus,
    restoreValidationBatchActionStatusAfterRecovery,
    currentOverride: () => actionStatusOverride?.taskId === taskSession.taskId ? actionStatusOverride : null,
    syncFaces: () => syncLiveAgentFaces($("resultScrollContent"), liveAgentFace),
  };
}
