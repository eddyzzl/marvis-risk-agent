// @ts-check
/** @typedef {{id: string, task_type?: string}} Task */
/** @typedef {{historyMode?: string, itemId?: string, isCurrent?: () => boolean, focusComposer?: boolean}} NavigationOptions */

/**
 * @param {{
 *   $: (id: string) => any, taskSession: {taskId: string | null, task: Task | null},
 *   showPlatformConfirm: (options: Record<string, string>) => Promise<boolean>,
 *   dataWorkspacePanel: {clear(): void, reload(id: string, options: object): Promise<boolean>,
 *     selectTask(id: string): Promise<unknown>, requestNavigation(navigate: () => unknown): Promise<unknown>},
 *   blindCustodyOnlyTask: (task: Task | null) => boolean, setActionStatus: (summary: string, kind?: string, detail?: string) => void,
 *   selectTask: (task: Task, options: NavigationOptions) => void, deselectCurrentTask: (options: NavigationOptions) => void,
 *   findTaskInCache: (id: string) => Task | null,
 *   rememberSelectedTaskId: (id: string | null, options: NavigationOptions) => void,
 *   closeTaskDialog: () => void, homeComposer: {focusInput(): void}, renderCurrentTask: (options: object) => void, renderTaskList: () => void,
 * }} options
 */
export function createTaskNavigation({
  $, taskSession, showPlatformConfirm, dataWorkspacePanel, blindCustodyOnlyTask, setActionStatus,
  selectTask, deselectCurrentTask, findTaskInCache, rememberSelectedTaskId, closeTaskDialog, homeComposer, renderCurrentTask, renderTaskList,
}) {
  /** @param {NavigationOptions} options */
  async function openTaskTypeWelcome({ historyMode = "push", isCurrent = () => true, focusComposer = false } = {}) {
    let applied = false;
    try {
      await dataWorkspacePanel.requestNavigation(() => {
        if (!isCurrent()) return;
        const taskDialog = $("taskDialog");
        if (taskDialog?.open) closeTaskDialog();
        if (taskSession.taskId || taskSession.task) {
          deselectCurrentTask({ historyMode });
        } else {
          rememberSelectedTaskId(null, { historyMode });
          setActionStatus("");
          renderCurrentTask({ force: true });
          renderTaskList();
        }
        if (focusComposer) homeComposer.focusInput();
        applied = true;
      });
    } catch (error) {
      reportDataWorkspaceError(error);
    }
    return applied;
  }

  /** @param {unknown} error */
  function reportDataWorkspaceError(error) {
    const failure = /** @type {{message?: string, status?: number} | null} */ (error);
    const detail = failure?.message || "数据工作区同步失败。";
    if (Number(failure?.status) === 412) {
      setActionStatus("数据工作区版本冲突。", "error", detail);
      return;
    }
    setActionStatus("数据工作区同步失败。", "error", detail);
  }

  async function resolveDataWorkspaceNavigationChoice() {
    const saveFirst = await showPlatformConfirm({
      title: "数据工作区有未保存修改",
      message: "切换任务前保存当前字段语义吗？",
      confirmText: "保存并切换",
      cancelText: "其他选项",
    });
    if (saveFirst) return "save";
    // <dialog> dispatches its close event after the first confirmation promise
    // resolves. Opening the discard confirmation in the same turn lets that
    // stale close event immediately close the new dialog. Cross one render frame
    // so the second choice remains visible and the user can still abort the task
    // switch without losing the draft.
    await new Promise((resolve) => requestAnimationFrame(() => resolve(undefined)));
    const discard = await showPlatformConfirm({
      title: "放弃数据工作区修改？",
      message: "放弃后，本次目标字段、字段角色和业务名称修改不会保存。",
      confirmText: "放弃并切换",
      cancelText: "留在当前任务",
      tone: "danger",
    });
    return discard ? "discard" : "cancel";
  }

  /** @param {string | null} taskId @param {{silent?: boolean}} options */
  async function reloadDataWorkspace(taskId = taskSession.taskId, options = {}) {
    const normalizedTaskId = String(taskId || "").trim();
    if (!normalizedTaskId || !taskUsesDataWorkspace(taskSession.task)) {
      dataWorkspacePanel.clear();
      return false;
    }
    if (taskSession.taskId !== normalizedTaskId) return false;
    return dataWorkspacePanel.reload(normalizedTaskId, options);
  }

  /** @param {Task | null} task */
  function taskUsesDataWorkspace(task) {
    if (blindCustodyOnlyTask(task)) return false;
    return [
      "data_join",
      "feature_analysis",
      "modeling",
      "strategy",
      "vintage",
      "portfolio",
    ].includes(task?.task_type || "");
  }

  /** @param {Task} task @param {NavigationOptions} options */
  async function requestTaskSelection(task, { historyMode = "push", itemId, isCurrent = () => true } = {}) {
    if (!task?.id) return false;
    if (taskSession.taskId === task.id && taskSession.task) {
      if (!isCurrent()) return false;
      selectTask(task, { historyMode, itemId });
      return true;
    }
    let applied = false;
    try {
      await dataWorkspacePanel.requestNavigation(async () => {
        if (!isCurrent()) return;
        selectTask(task, { historyMode, itemId });
        applied = true;
        if (taskUsesDataWorkspace(task)) await dataWorkspacePanel.selectTask(task.id);
        else dataWorkspacePanel.clear();
      });
    } catch (error) {
      reportDataWorkspaceError(error);
    }
    return applied;
  }

  /** @param {string} taskId @param {NavigationOptions} options */
  async function openCachedTask(taskId, options = {}) {
    const task = findTaskInCache(taskId);
    return task ? requestTaskSelection(task, options) : false;
  }

  /** @param {{taskId: string, itemId: string}} selection @param {{isCurrent: () => boolean}} options */
  function navigateHistorySelection({ taskId, itemId }, { isCurrent }) {
    if (!taskId) return openTaskTypeWelcome({ historyMode: "replace", isCurrent });
    return openCachedTask(taskId, { historyMode: "replace", itemId, isCurrent });
  }

  return { openCachedTask, navigateHistorySelection, openTaskTypeWelcome, requestTaskSelection, reloadDataWorkspace, reportDataWorkspaceError, resolveDataWorkspaceNavigationChoice };
}
