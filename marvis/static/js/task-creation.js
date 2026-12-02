// @ts-check
import { defaultTaskType } from "./task-types.js";

/** @typedef {{id: string, task_type?: string, run_mode?: string, validator?: string}} Task */
/** @typedef {{firstMessage?: string, onCreated?: ((task: Task) => void) | null}} StartOptions */
/** @typedef {{initialGoal: string, label: string}} TaskDefinition */
/** @typedef {{selectTask(task: Task): Promise<unknown> | void}} TaskPanel */

/**
 * @param {{
 *   $: (id: string) => any,
 *   createTaskDialog: {createTask(): Promise<Task | null>, activeTaskType(): string},
 *   homeComposer: {reset(): void}, setSelectedTask: (task: Task) => void,
 *   rememberSelectedTaskId: (id: string) => void, renderStoredStateSummaries: () => void,
 *   strategyCandidateLabController: TaskPanel, strategyHistoryMappingPanel: TaskPanel,
 *   dataHistoryMappingPanel: TaskPanel, refreshTasks: () => Promise<unknown>,
 *   reloadDataWorkspace: (id: string, options: {silent: boolean}) => Promise<unknown>,
 *   loadReportFields: () => Promise<unknown>, setCreateStatus: (message: string) => void,
 *   closeTaskDialog: () => void, usesAgentValidationWorkbench: (task: Task) => boolean,
 *   taskTypeDefinition: (type: string) => TaskDefinition,
 *   autoGrowComposerInput: () => void, updateAgentSendDisabled: () => void,
 * }} dependencies
 */
export function createTaskSelection({
  $, createTaskDialog, homeComposer, setSelectedTask, rememberSelectedTaskId, renderStoredStateSummaries,
  strategyCandidateLabController, strategyHistoryMappingPanel, dataHistoryMappingPanel, refreshTasks,
  reloadDataWorkspace, loadReportFields, setCreateStatus, closeTaskDialog, usesAgentValidationWorkbench,
  taskTypeDefinition, autoGrowComposerInput, updateAgentSendDisabled,
}) {
  /** @param {Task} task */
  function prefillAgentTaskInstruction(task) {
    if (task?.run_mode !== "agent") return;
    if (usesAgentValidationWorkbench(task)) return;
    const input = $("agentComposerInput");
    if (!input || input.value.trim()) return;
    const definition = taskTypeDefinition(task.task_type || createTaskDialog.activeTaskType());
    input.value = definition.initialGoal;
    autoGrowComposerInput();
    updateAgentSendDisabled();
  }

  /** @param {Task} task */
  function rememberLastValidator(task) {
    const validator = String(task?.validator || $("validator")?.value || "").trim();
    if (!validator) return;
    try {
      localStorage.setItem("marvis_last_validator", validator);
    } catch (_) {
      // Optional per-viewer convenience.
    }
  }

  // onCreated fires as soon as the task exists, before the loads below, so a
  // later failure is reported on the task rather than on the home card.
  /** @param {StartOptions} options */
  async function createTask({ onCreated = null } = {}) {
    const task = await createTaskDialog.createTask();
    if (!task) return null;
    rememberLastValidator(task);
    // Created from the home card or its 高级设置 dialog: the home page starts fresh.
    homeComposer.reset();
    onCreated?.(task);
    setSelectedTask(task);
    rememberSelectedTaskId(task.id);
    renderStoredStateSummaries();
    const candidateLabLoadPromise = strategyCandidateLabController.selectTask(task);
    void strategyHistoryMappingPanel.selectTask(task);
    void dataHistoryMappingPanel.selectTask(task);
    await refreshTasks();
    await reloadDataWorkspace(task.id, { silent: true });
    await loadReportFields();
    await candidateLabLoadPromise;
    setCreateStatus("任务已创建。");
    closeTaskDialog();
    prefillAgentTaskInstruction(task);
    return task;
  }

  return createTask;
}

/**
 * @param {{
 *   $: (id: string) => any, taskSession: {readonly taskId: string | null},
 *   createTask: (options: StartOptions) => Promise<Task | null>,
 *   ensureValidationMaterialSelection: (task: Task) => Promise<Task | null>,
 *   createTaskDialog: {activeTaskType(): string}, setCreateStatus: (message: string) => void,
 *   usesAgentValidationWorkbench: (task: Task) => boolean, requestTaskSelection: (task: Task) => Promise<unknown>,
 *   setActionStatus: (message: string, kind: string) => void, continueAgentValidationBatch: () => Promise<unknown>,
 *   taskTypeDefinition: (type?: string) => TaskDefinition, loadAgentMessages: (id: string | null) => Promise<unknown>,
 *   renderAll: () => void, sendFirstAgentMessage: (task: Task, message: string) => Promise<boolean>,
 *   dispatchDriverStart: (id: string | null) => Promise<unknown>, taskUsesPlanRail: (task: Task) => boolean,
 *   claimBusy: (action: string, message: string, id: string) => any, releaseBusy: (lease: any) => void,
 *   scanCurrentTask: () => Promise<unknown>, loadTaskEvidence: (id: string) => Promise<unknown>,
 * }} dependencies
 */
export function createTaskStarter({
  $, taskSession, createTask, ensureValidationMaterialSelection, createTaskDialog, setCreateStatus,
  usesAgentValidationWorkbench, requestTaskSelection, setActionStatus, continueAgentValidationBatch,
  taskTypeDefinition, loadAgentMessages, renderAll, sendFirstAgentMessage, dispatchDriverStart, taskUsesPlanRail,
  claimBusy, releaseBusy, scanCurrentTask, loadTaskEvidence,
}) {
  let createTaskInFlight = false;

  /** @param {boolean} isSubmitting */
  function setCreateTaskSubmitting(isSubmitting) {
    const button = $("createTaskButton");
    if (!button) return;
    button.disabled = isSubmitting;
    button.dataset.createBusy = isSubmitting ? "true" : "false";
  }

  // firstMessage (home page, batch 5): in agent mode the sentence the user typed
  // on the home page becomes the task's first Agent message. onCreated: see
  // createTask.
  /** @param {StartOptions} options */
  async function createTaskAndScan({ firstMessage = "", onCreated = null } = {}) {
    if (createTaskInFlight) {
      setCreateStatus("任务正在创建，请稍候。");
      return null;
    }
    createTaskInFlight = true;
    setCreateTaskSubmitting(true);
    try {
      let task = await createTask({ onCreated });
      if (!task) return null;
      task = await ensureValidationMaterialSelection(task);
      if (!task) return null;
      const isValidationTask = (task.task_type || createTaskDialog.activeTaskType() || defaultTaskType) === "validation";
      if (usesAgentValidationWorkbench(task)) {
        await requestTaskSelection(task);
        setActionStatus("正在按自动审查逐个执行模型验证…", "busy");
        await continueAgentValidationBatch();
        return;
      }
      if (task.run_mode === "agent") {
        const taskId = task.id || taskSession.taskId;
        const activeDialogTaskType = createTaskDialog.activeTaskType();
        const definition = taskTypeDefinition(task.task_type || activeDialogTaskType);
        await loadAgentMessages(taskId);
        renderAll();
        if (!isValidationTask && task.task_type === "vintage") {
          // The home card already chose the analysis, and the intake takes a
          // first message that names one as its answer: starting first only
          // asked 「你想分析什么」 again (eval round 1, S7).
          if (await sendFirstAgentMessage(task, firstMessage)) return;
          await dispatchDriverStart(taskId);
          renderAll();
          setActionStatus("风险分析任务已创建，请先告诉 Agent 要分析什么。", "success");
          return;
        }
        if (!isValidationTask && task.task_type === "portfolio") {
          await dispatchDriverStart(taskId);
          renderAll();
          setActionStatus("组合分析任务已创建，请填写经业务确认的组合口径。", "success");
          return;
        }
        if (await sendFirstAgentMessage(task, firstMessage)) return;
        if (!isValidationTask && definition.initialGoal) {
          // createTask() already seeded the conversation composer via
          // prefillAgentTaskInstruction; just focus it (the V2 plan dialog is retired).
          $("agentComposerInput")?.focus?.();
          setActionStatus(`${definition.label}任务已创建，已填入建议目标，确认后发送即可。`, "success");
          return;
        }
        setActionStatus("Agent 任务已创建，等待你的下一条指令。", "success");
        return;
      }
      // Manual mode for a driver task (data_join / feature / modeling): start the
      // deterministic, control-driven flow (no LLM). Validation manual still scans.
      if (taskUsesPlanRail(task)) {
        const taskId = task.id || taskSession.taskId;
        await dispatchDriverStart(taskId);
        renderAll();
        // Manual risk intake parses the analysis command deterministically.
        if (task.task_type === "vintage" && await sendFirstAgentMessage(task, firstMessage)) return;
        setActionStatus(`${taskTypeDefinition(task.task_type).label}任务已创建，请在下方逐步确认。`, "success");
        return;
      }
      const busy = claimBusy("scan", "任务已创建，正在自动扫描材料...", task.id);
      setActionStatus("任务已创建，正在自动扫描材料...", "busy");
      try {
        await scanCurrentTask();
        await loadTaskEvidence(task.id);
      } finally {
        releaseBusy(busy);
      }
      return task;
    } finally {
      createTaskInFlight = false;
      setCreateTaskSubmitting(false);
    }
  }

  return createTaskAndScan;
}
