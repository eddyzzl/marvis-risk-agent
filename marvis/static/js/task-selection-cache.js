// @ts-check
import {
  rememberSelectedTaskId as rememberStoredSelectedTaskId,
  storedSelectedTaskId as readStoredSelectedTaskId,
} from "./task-workspace-state.js";

/** @typedef {{id: string, [key: string]: any}} Task */
/** @typedef {{taskId: string, itemId: string}} Link */
/**
 * @param {{
 *   taskSession: {taskId: string|null, task: Task|null, modelId: string, selectTask: (task: Task|null, id?: string|null) => void,
 *     refreshTask: (task: Task) => void},
 *   getTasks: () => Task[], selectedTaskStorageKey: string, getDeepLink: () => Link, initialTaskDeepLink: Link,
 *   taskHistory: {sync: (link: Link, options: {mode: "push"|"replace"}) => unknown},
 *   applyAgentTaskComposerPreferences: (id: string) => void, prepareResultScrollRestoreForTask: (id: string) => void,
 * }} options
 */
export function createTaskSelectionCache({
  taskSession, getTasks, selectedTaskStorageKey, getDeepLink, initialTaskDeepLink, taskHistory,
  applyAgentTaskComposerPreferences, prepareResultScrollRestoreForTask,
}) {
  /** @param {string|null} taskId @param {{historyMode?: "push"|"replace", itemId?: string}} options */
  function rememberSelectedTaskId(taskId, { historyMode = "replace", itemId: requestedItemId } = {}) {
    rememberStoredSelectedTaskId(selectedTaskStorageKey, taskId);
    if (!taskId) {
      taskHistory.sync({ taskId: "", itemId: "" }, { mode: historyMode });
      return;
    }
    const currentLink = getDeepLink();
    const itemId = requestedItemId !== undefined ? requestedItemId : (
      (taskId === taskSession.taskId && taskSession.modelId)
      || (currentLink.taskId === taskId ? currentLink.itemId : "")
      || (taskId === initialTaskDeepLink.taskId ? initialTaskDeepLink.itemId : "")
      || ""
    );
    taskHistory.sync({ taskId, itemId }, { mode: historyMode });
  }

  function storedSelectedTaskId() {
    return readStoredSelectedTaskId(selectedTaskStorageKey);
  }

  function restoreSelectedTaskPlaceholder() {
    if (taskSession.taskId) return;
    const storedTaskId = storedSelectedTaskId();
    if (!storedTaskId) return;
    taskSession.selectTask(null, storedTaskId);
  }

  function syncSelectedTaskFromCache() {
    if (!taskSession.taskId) {
      const storedTaskId = storedSelectedTaskId();
      if (storedTaskId) {
        const restored = findTaskInCache(storedTaskId);
        if (restored) {
          taskSession.selectTask(restored);
          applyAgentTaskComposerPreferences(restored.id);
          prepareResultScrollRestoreForTask(restored.id);
          return;
        }
        rememberSelectedTaskId(null);
      }
      taskSession.selectTask(null);
      return;
    }
    const current = findTaskInCache(taskSession.taskId);
    if (current) {
      const wasPlaceholder = !taskSession.task;
      taskSession.refreshTask(current);
      rememberSelectedTaskId(current.id);
      if (wasPlaceholder) {
        applyAgentTaskComposerPreferences(current.id);
        prepareResultScrollRestoreForTask(current.id);
      }
      return;
    }
    taskSession.selectTask(null);
    rememberSelectedTaskId(null);
  }

  /** @param {string} taskId */
  function findTaskInCache(taskId) {
    return getTasks().find((task) => String(task.id) === String(taskId)) || null;
  }

  return { rememberSelectedTaskId, storedSelectedTaskId, restoreSelectedTaskPlaceholder, syncSelectedTaskFromCache, findTaskInCache };
}
