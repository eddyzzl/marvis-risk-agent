// @ts-check
import { humanizeActionError } from "./action-feedback.js";
import { describeError } from "./api.js";

/** @typedef {ReturnType<typeof import("./task-activity.js").createTaskActivityOwner>} TaskActivities */
/** @typedef {NonNullable<ReturnType<TaskActivities["claim"]>>} Lease */
/** @typedef {{actionId?: string, taskScoped?: boolean, taskId?: string | null, busyText?: string, operation?: string, renderAfter?: boolean}} ActionOptions */

/** @param {unknown} taskId */
export function requireTaskId(taskId, actionName = "当前操作") {
  const normalizedTaskId = String(taskId || "").trim();
  if (!normalizedTaskId) {
    throw new Error(`${actionName}缺少任务 ID，请刷新任务列表后重试。`);
  }
  return normalizedTaskId;
}

/**
 * @param {{
 *   taskActivities: TaskActivities, taskSession: {readonly taskId: string | null}, isWorkbenchTaskId: (id: string) => boolean,
 *   setActionStatus: (message: string, kind: string) => void, refreshBusyViews: () => void, renderAgentConversation: () => void,
 * }} options
 */
export function createWorkbenchActivity({
  taskActivities, taskSession, isWorkbenchTaskId, setActionStatus, refreshBusyViews, renderAgentConversation,
}) {
  /** @param {Lease} lease @param {boolean} active */
  function renderBusyActivity(lease, active) {
    if (active && (!lease.taskId || isWorkbenchTaskId(lease.taskId))) {
      setActionStatus("正在执行下一步…", "busy");
    }
    refreshBusyViews();
    // A gate widget is drawn read-only while a driver turn holds the task; the
    // widget controllers render the reply before releasing it, so the release
    // itself must redraw the conversation (eval S6: the re-diagnosed join key
    // picker stayed read-only until a page reload). The render is signature-
    // guarded and only rebuilds when a gate's actionable state flips.
    if (!active) renderAgentConversation();
  }

  /** @param {string} actionId @param {string} message @param {string | null} taskId @param {string} operation */
  function claimBusy(actionId, message = "", taskId = taskSession.taskId, operation = actionId) {
    const lease = taskActivities.claim(taskId, actionId, operation);
    if (!lease) return null;
    if (!taskId || isWorkbenchTaskId(taskId)) {
      setActionStatus(message || "正在处理...", "busy");
    }
    renderBusyActivity(lease, false);
    return lease;
  }

  /** @param {Lease | null} lease */
  function releaseBusy(lease) {
    if (lease && taskActivities.release(lease)) renderBusyActivity(lease, false);
  }

  return { claimBusy, releaseBusy, renderBusyActivity };
}

/**
 * @param {{
 *   taskSession: {readonly taskId: string | null}, taskRequests: ReturnType<typeof import("./task-request-scope.js").createTaskRequestScope>,
 *   claimBusy: (action: string, message: string, id?: string | null, operation?: string) => Lease | null,
 *   releaseBusy: (lease: Lease | null) => void, setActionStatus: (message: string, kind: string, detail?: string) => void,
 *   actionCancelledStatusTitle: (action: string) => string, actionFailureStatusTitle: (action: string) => string,
 *   refreshTasks: () => Promise<unknown>, setMemoryError: (message: string) => void, setDraftError: (message: string) => void,
 *   renderActionError: (id: string, message: string) => void, showComingSoonToast: (message: string, options: {durationMs: number}) => void,
 *   setCreateStatus: (message: string, kind: string) => void, renderAll: () => void,
 * }} options
 */
export function createWorkbenchActionRunner({
  taskSession, taskRequests, claimBusy, releaseBusy, setActionStatus, actionCancelledStatusTitle, actionFailureStatusTitle,
  refreshTasks, setMemoryError, setDraftError, renderActionError, showComingSoonToast, setCreateStatus, renderAll,
}) {
  /** @param {() => unknown} action @param {ActionOptions} options */
  async function runAction(action, options = {}) {
    const actionId = options.actionId || null;
    const taskScoped = options.taskScoped !== false;
    const taskId = Object.prototype.hasOwnProperty.call(options, "taskId")
      ? options.taskId
      : taskSession.taskId;
    const selection = taskRequests.capture();
    let shouldRenderAfter = options.renderAfter !== false;
    const busy = actionId && taskScoped
      ? claimBusy(actionId, options.busyText || "正在处理...", taskId, options.operation || actionId)
      : null;
    if (actionId && taskScoped && !busy) return;
    try {
      await action();
    } catch (error) {
      if (taskScoped && !taskRequests.current(selection)) return;
      shouldRenderAfter = true;
      if (/** @type {Error | null} */ (error)?.name === "AbortError") {
        if (actionId && taskScoped) setActionStatus(actionCancelledStatusTitle(actionId), "stopped");
        return;
      }
      if (taskSession.taskId && taskScoped) {
        try {
          await refreshTasks();
        } catch (_) {
          // Keep the original action error visible when status refresh also fails.
        }
      }
      if (taskScoped && !taskRequests.current(selection)) return;
      const message = describeError(error, { localize: false });
      if (actionId === "agentMemory") setMemoryError(message);
      if (actionId === "draftTools") setDraftError(message);
      if (actionId && taskScoped) renderActionError(actionId, message);
      if (actionId && taskScoped) setActionStatus(actionFailureStatusTitle(actionId), "error", message);
      // The status pill only carries a label and is re-rendered right after;
      // a failed step button says why where the user is looking (eval S10).
      if (actionId && taskScoped && ["scan", "notebook", "metrics", "report"].includes(actionId)) {
        showComingSoonToast(`${actionFailureStatusTitle(actionId)}${humanizeActionError(error)}`, { durationMs: 5200 });
      }
      else if (!actionId) setCreateStatus(message, "error");
    } finally {
      releaseBusy(busy);
      if (shouldRenderAfter && (!taskScoped || taskRequests.current(selection))) renderAll();
    }
  }

  return runAction;
}
