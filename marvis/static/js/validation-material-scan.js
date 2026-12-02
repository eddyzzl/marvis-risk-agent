// @ts-check

/** @typedef {ReturnType<typeof import("./task-session.js").createTaskSession>} TaskSession */
/** @typedef {Record<string, any> & {id: string}} Task */
/**
 * @param {{
 *   api: typeof import("./api.js").api, taskSession: TaskSession,
 *   materialBindingDialog: {ensureMaterialSelection(task: Task, options: {isCurrent: () => boolean}): Promise<Task | null>},
 *   refreshTasks: () => Promise<unknown>, requestTaskSelection: (task: Task) => Promise<unknown>,
 *   rememberSelectedTaskId: (id: string) => void, renderCurrentTask: () => void, renderTaskList: () => void,
 *   setActionStatus: (message: string, tone: string) => void, renderScanResult: (result: any) => void,
 *   setTaskFailureActionStatus: (task: Task) => void, selectedTaskIsAgentMode: (task: Task) => boolean, scrollToScan: () => void,
 * }} options
 */
export function createValidationMaterialScan({
  api, taskSession, materialBindingDialog, refreshTasks, requestTaskSelection, rememberSelectedTaskId,
  renderCurrentTask, renderTaskList, setActionStatus, renderScanResult, setTaskFailureActionStatus,
  selectedTaskIsAgentMode, scrollToScan,
}) {
  const requests = taskSession.requests;

  /** @param {Task|null} task */
  async function ensureValidationMaterialSelection(task) {
    if (!task || (task.task_type || "validation") !== "validation") return task;
    if (task.id !== taskSession.taskId) return null;
    const visit = requests.capture();
    const selected = await materialBindingDialog.ensureMaterialSelection(task, { isCurrent: () => requests.current(visit) });
    if (!requests.current(visit)) return null;
    if (!selected) {
      if (task.id) {
        await refreshTasks();
        if (!requests.current(visit)) return null;
        await requestTaskSelection(taskSession.task || task);
      }
      if (requests.current(visit)) setActionStatus("等待选择验证材料。", "info");
      return null;
    }
    taskSession.selectTask(selected);
    rememberSelectedTaskId(selected.id);
    await refreshTasks();
    if (!requests.current(visit)) return null;
    renderCurrentTask();
    renderTaskList();
    return taskSession.task || selected;
  }

  async function scanCurrentTask() {
    const visit = requests.capture();
    const task = await ensureValidationMaterialSelection(taskSession.task);
    if (!task?.id || !requests.current(visit)) return;
    const result = await api(`api/tasks/${task.id}/scan`, { method: "POST" });
    if (requests.current(visit)) renderScanResult(result);
    await refreshTasks();
    if (!requests.current(visit)) return;
    if (taskSession.task?.status === "failed") {
      setTaskFailureActionStatus(taskSession.task);
      return;
    }
    setActionStatus(selectedTaskIsAgentMode(taskSession.task) ? "材料完备性识别完成。" : "材料扫描完成。", "success");
    scrollToScan();
  }

  return { ensureValidationMaterialSelection, scanCurrentTask };
}
