// @ts-check
/** @typedef {{id: string, model_name?: string, item_count?: number, active_job_kind?: string|null, [key: string]: any}} Task */
/**
 * @param {{
 *   taskSession: ReturnType<typeof import("./task-session.js").createTaskSession>,
 *   api: typeof import("./api.js").api, taskDisplayName: (task: Task) => string,
 *   selectedTaskIsValidationBatch: () => boolean, syncSelectedTaskFromCache: () => void,
 *   renderCurrentTask: () => void, renderTaskList: () => void,
 *   reconcileDriverGateSubmissions: (id: string, state: {serverBusy: boolean}) => void,
 *   ensureActiveTaskProgressPolling: () => void,
 * }} options
 */
export function createTaskListCache({
  taskSession, api, taskDisplayName, selectedTaskIsValidationBatch, syncSelectedTaskFromCache,
  renderCurrentTask, renderTaskList, reconcileDriverGateSubmissions, ensureActiveTaskProgressPolling,
}) {
  const taskRequests = taskSession.requests;
  /** @type {Task[]} */
  let taskCache = [];

  /** @param {number} itemCount */
  function stampValidationBatchItemCount(itemCount) {
    const count = Number(itemCount);
    if (!selectedTaskIsValidationBatch() || !Number.isInteger(count) || count < 1) return;
    const nextName = taskDisplayName({ ...taskSession.task, item_count: count });
    const currentName = String(taskSession.task.model_name || "").trim();
    if (Number(taskSession.task?.item_count) === count && currentName === nextName) return;
    taskSession.refreshTask({ ...taskSession.task, item_count: count, model_name: nextName });
    taskCache = taskCache.map((task) => (
      task.id === taskSession.taskId ? { ...task, item_count: count, model_name: nextName } : task
    ));
    renderCurrentTask();
    renderTaskList();
  }

  function recentlyUpdatedTasks() {
    return [...taskCache].sort((left, right) => (
      String(right.updated_at || right.created_at || "").localeCompare(String(left.updated_at || left.created_at || ""))
    ));
  }

  async function refreshTasks() {
    const request = taskRequests.begin("task-list", { includeSelection: false });
    try {
      const tasks = await api("api/tasks", { signal: request.signal });
      if (!taskRequests.accepts(request)) return;
      taskCache = tasks;
      syncSelectedTaskFromCache();
      for (const task of taskCache) {
        reconcileDriverGateSubmissions(task?.id, { serverBusy: Boolean(task?.active_job_kind) });
      }
      ensureActiveTaskProgressPolling();
    } catch (error) {
      if (taskRequests.accepts(request)) throw error;
    } finally {
      taskRequests.finish(request);
    }
  }

  return { getTasks: () => taskCache, recentlyUpdatedTasks, refreshTasks, stampValidationBatchItemCount };
}
