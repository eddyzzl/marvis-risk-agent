// @ts-check
import { createTaskPulseController } from "./polling.js";
import { isValidationBatchTask, usesAgentValidationWorkbench } from "./validation-batch.js";

/**
 * Refreshes the resources whose server revision changed, in workbench display order.
 * @param {{
 *   api: typeof import('./api.js').api, taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>,
 *   pollScheduler: {hidden: () => boolean, wait: (delay: number, settlement?: Promise<void>) => Promise<unknown>},
 *   workbenchTaskId: () => string, workbenchTask: () => object | null, isWorkbenchTaskId: (id: string) => boolean,
 *   refreshTasks: () => Promise<unknown>, renderTaskList: () => void, findTaskInCache: (id: string) => object | null,
 *   validationBatchPanelController: {selectTask: (task: object, options: {force: boolean, refreshProjectedChild: boolean}) => Promise<unknown>},
 *   planRailController: {resetFetchThrottle: (id: string, options: {invalidate: boolean}) => void,
 *     maybeFetchPlan: (id: string, options: {throwOnError: boolean}) => Promise<unknown>},
 *   loadAgentMessages: (id: string, options: {preserveOptimistic:boolean}) => Promise<unknown>,
 *   loadTaskEvidence: (id: string, options: {loadContract:boolean, throwOnError:boolean}) => Promise<unknown>,
 *   loadReportFields: (id: string) => Promise<unknown>,
 *   loadValidationInputContract: (id: string, options: {throwOnError:boolean}) => Promise<unknown>,
 *   selectedTaskIsAgentMode: (task: object | null) => boolean, taskUsesPlanRail: (task: object | null) => boolean,
 *   renderChangedValidationViews: () => void, reloadDataWorkspace: (id: string, options: {silent:boolean}) => Promise<unknown>,
 * }} options
 */
export function createWorkbenchTaskPulse({
  api, taskSession, pollScheduler, workbenchTaskId, workbenchTask, isWorkbenchTaskId,
  refreshTasks, renderTaskList, findTaskInCache, validationBatchPanelController, planRailController,
  loadAgentMessages, loadTaskEvidence, loadReportFields, loadValidationInputContract,
  selectedTaskIsAgentMode, taskUsesPlanRail, renderChangedValidationViews, reloadDataWorkspace,
}) {
  const taskRequests = taskSession.requests;

  const taskPulseController = createTaskPulseController({
    /** @param {ReturnType<typeof taskPulseContext>} context */
    read: (context) => {
      const child = context.resourceId !== context.taskId
        ? `?child_task_id=${encodeURIComponent(context.resourceId)}` : "";
      return api(`/api/tasks/${encodeURIComponent(context.taskId)}/pulse${child}`);
    },
    apply: applyTaskPulseChanges,
  });
  /** @param {Document} document */
  function bindVisibility(document) {
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) {
        taskPulseController.invalidate();
        const taskId = workbenchTaskId();
        if (taskId) void refreshTaskPulse(taskId).catch(() => null);
      }
    });
  }

  /** @param {string} taskId */
  function taskPulseContext(taskId) {
    const selected = isWorkbenchTaskId(taskId);
    const parentId = selected ? taskSession.taskId : taskId;
    return {
      taskId: parentId,
      resourceId: selected ? workbenchTaskId() : taskId,
      view: taskRequests.capture({ operation: "agent" }),
      selected,
    };
  }

  /** @param {ReturnType<typeof taskPulseContext>} context @param {Set<string>} changed */
  async function applyTaskPulseChanges(context, changed) {
    const current = () => !context.selected || (
      taskRequests.current(context.view) && workbenchTaskId() === context.resourceId
    );
    if (!current() || pollScheduler.hidden()) return false;
    if (changed.has("task_list") || changed.has("task")) await refreshTasks();
    if (!current() || pollScheduler.hidden()) return false;
    if (!context.selected) { renderTaskList(); return true; }
    const taskId = context.resourceId;
    if (taskId !== context.taskId && changed.has("model_task")) {
      const task = await api(`/api/tasks/${encodeURIComponent(taskId)}`);
      if (!current() || pollScheduler.hidden()) return false;
      taskSession.projectModel(context.view, task);
    }
    if (changed.has("batch") && isValidationBatchTask(taskSession.task)) {
      const batch = await validationBatchPanelController.selectTask(taskSession.task, {
        force: true, refreshProjectedChild: false,
      });
      if (!batch) return false;
    }
    if (!current() || pollScheduler.hidden()) return false;
    // Observe rerun triggers while the previous evidence is still on screen.
    // Otherwise the same pulse could freeze new metrics as a historical result.
    if (changed.has("messages") && (selectedTaskIsAgentMode(workbenchTask()) || taskUsesPlanRail(workbenchTask()) || usesAgentValidationWorkbench(taskSession.task))) {
      await loadAgentMessages(taskId, { preserveOptimistic: true });
    }
    if (!current() || pollScheduler.hidden()) return false;
    if (changed.has("evidence")) await loadTaskEvidence(taskId, { loadContract: false, throwOnError: true });
    if (!current() || pollScheduler.hidden()) return false;
    if (changed.has("contract")) await loadValidationInputContract(taskId, { throwOnError: true });
    if (!current() || pollScheduler.hidden()) return false;
    if (changed.has("report_fields")) await loadReportFields(taskId);
    if (!current() || pollScheduler.hidden()) return false;
    if (changed.has("plans") && taskUsesPlanRail(taskSession.task)) {
      planRailController.resetFetchThrottle(context.taskId, { invalidate: false });
      await planRailController.maybeFetchPlan(context.taskId, { throwOnError: true });
    }
    if (!current()) return false;
    if (changed.size) renderChangedValidationViews();
    return true;
  }

  /** @param {string} taskId */
  async function refreshTaskPulse(taskId) {
    const context = taskPulseContext(taskId);
    if (pollScheduler.hidden()) await pollScheduler.wait(0);
    if (context.selected && !taskRequests.current(context.view)) return null;
    try {
      if (await taskPulseController.refresh(context) === null) return null;
    } catch (error) {
      if (![403, 404].includes(/** @type {{status: number} | null} */ (error)?.status ?? 0)) throw error;
      // The selected task may have been removed or access revoked. The scoped
      // list is still readable and clears a no-longer-visible selection.
      if (!pollScheduler.hidden()) await refreshTasks();
      return null;
    }
    return taskId === taskSession.modelId ? taskSession.model : findTaskInCache(taskId);
  }

  /** @param {string} taskId @param {Promise<unknown>} pendingPromise */
  async function pollAgentMessagesUntilSettled(taskId, pendingPromise) {
    const selection = taskRequests.capture({ operation: "agent" });
    let settled = false;
    const settlement = pendingPromise.then(
      () => { settled = true; },
      () => { settled = true; },
    );
    while (!settled && taskRequests.current(selection) && isWorkbenchTaskId(taskId)) {
      const reason = await pollScheduler.wait(pulseDelayForTask(taskId), settlement);
      if (reason === "settled" || settled || !taskRequests.current(selection) || !isWorkbenchTaskId(taskId)) break;
      try {
        await refreshTaskPulse(taskId);
      } catch (_) {
        // The primary request path owns user-visible errors; retry the pulse.
      }
    }
    if (taskRequests.current(selection) && !pollScheduler.hidden()) await reloadDataWorkspace(taskId, { silent: true });
  }
  /** @param {string} taskId */
  function pulseDelayForTask(taskId) {
    return taskPulseController.delay(taskPulseContext(taskId));
  }

  return { bindVisibility, refreshTaskPulse, pulseDelayForTask, pollAgentMessagesUntilSettled };
}
