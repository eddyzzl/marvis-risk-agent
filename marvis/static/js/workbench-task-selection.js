// @ts-check
/** @typedef {{id: string, task_type?: string}} Task */
/** @typedef {{historyMode?: string, itemId?: string}} NavigationOptions */
/** @typedef {{selectTask(task: Task): unknown}} TaskPanel */
/** @typedef {ReturnType<typeof import("./task-session.js").createTaskSession>} TaskSession */

/**
 * @param {{
 *   taskSession: TaskSession, rememberResultScrollPosition: () => void,
 *   rememberSelectedTaskId: (id: string | null, options: NavigationOptions) => void,
 *   validationBatchPanelController: {selectTask(task: Task, options: {itemId?: string}): unknown, focusRequestedItem(): void, clear(): void},
 *   strategyCandidateLabController: TaskPanel & {refresh(id: string, options: object): unknown, clear(): void},
 *   strategyHistoryMappingPanel: TaskPanel, dataHistoryMappingPanel: TaskPanel, dataWorkspacePanel: {clear(): void},
 *   renderCurrentSelection: () => void, resetAgentTypingState: () => void, invalidateAgentBatchAutoRun: () => void,
 *   setSelectedTask: (task: Task | null) => void, applyAgentTaskComposerPreferences: (id: string) => void,
 *   beginTaskContentLoad: (id: string) => void, prepareResultScrollRestoreForTask: (id: string) => void,
 *   ensureActiveTaskProgressPolling: (task: Task) => void, renderMetricPreview: (data: object) => void,
 *   renderStoredStateSummaries: () => void, renderTaskList: () => void, usesAgentValidationWorkbench: (task: Task) => boolean,
 *   loadTaskEvidence: (id: string) => Promise<unknown>, loadReportFields: (id: string) => Promise<unknown>,
 *   loadAgentMessages: (id: string) => Promise<unknown>, renderAll: () => void,
 *   restoreResultScrollPositionAfterRender: (id: string) => Promise<unknown>, finishTaskContentLoad: (id: string) => void,
 *   maybeResumeAgentValidationBatch: () => unknown, runAction: (action: () => Promise<void>, options: object) => unknown,
 *   clearTaskContentLoad: () => void, resetAgentComposerToGlobalDefaults: () => void, setActionStatus: (message: string) => void,
 * }} options
 */
export function createWorkbenchTaskSelection({
  taskSession, rememberResultScrollPosition, rememberSelectedTaskId, validationBatchPanelController,
  strategyCandidateLabController, strategyHistoryMappingPanel, dataHistoryMappingPanel, dataWorkspacePanel,
  renderCurrentSelection, resetAgentTypingState, invalidateAgentBatchAutoRun, setSelectedTask, applyAgentTaskComposerPreferences,
  beginTaskContentLoad, prepareResultScrollRestoreForTask, ensureActiveTaskProgressPolling, renderMetricPreview,
  renderStoredStateSummaries, renderTaskList, usesAgentValidationWorkbench, loadTaskEvidence, loadReportFields,
  loadAgentMessages, renderAll, restoreResultScrollPositionAfterRender, finishTaskContentLoad, maybeResumeAgentValidationBatch,
  runAction, clearTaskContentLoad, resetAgentComposerToGlobalDefaults, setActionStatus,
}) {
  const taskRequests = taskSession.requests;

  /** @param {Task} task @param {NavigationOptions} options */
  function selectTask(task, { historyMode = "replace", itemId } = {}) {
    rememberResultScrollPosition();
    if (taskSession.taskId === task.id && taskSession.task) {
      taskSession.refreshTask(task);
      rememberSelectedTaskId(task.id, { historyMode, itemId });
      void validationBatchPanelController.selectTask(task, { itemId });
      renderCurrentSelection();
      if (task.task_type === "strategy") {
        void strategyCandidateLabController.refresh(task.id, { silent: true });
      }
      return;
    }
    // Task identity is changing — drop any in-flight typewriter state so a
    // still-revealing message from the previous task can't re-reveal (or worse,
    // leak its visible-prefix via shared messageId) on the new task's panel.
    resetAgentTypingState();
    if (taskSession.taskId !== task.id) {
      invalidateAgentBatchAutoRun();
    }
    setSelectedTask(task);
    rememberSelectedTaskId(task.id, { historyMode, itemId });
    applyAgentTaskComposerPreferences(task.id);
    beginTaskContentLoad(task.id);
    prepareResultScrollRestoreForTask(task.id);
    ensureActiveTaskProgressPolling(task);
    renderMetricPreview({});
    renderStoredStateSummaries();
    const selection = taskRequests.capture({ includeModel: false });
    const validationBatchLoadPromise = validationBatchPanelController.selectTask(task, { itemId });
    const candidateLabLoadPromise = strategyCandidateLabController.selectTask(task);
    void strategyHistoryMappingPanel.selectTask(task);
    void dataHistoryMappingPanel.selectTask(task);
    runAction(async () => {
      try {
        renderTaskList();
        if (!usesAgentValidationWorkbench(task)) {
          await loadTaskEvidence(task.id);
          if (!taskRequests.current(selection)) return;
          await loadReportFields(task.id);
          if (!taskRequests.current(selection)) return;
          await loadAgentMessages(task.id);
        }
        await validationBatchLoadPromise;
        await candidateLabLoadPromise;
      } finally {
        if (taskRequests.current(selection)) {
          renderAll();
          await restoreResultScrollPositionAfterRender(task.id);
          if (taskRequests.current(selection)) {
            validationBatchPanelController.focusRequestedItem();
            finishTaskContentLoad(task.id);
          }
        }
      }
      if (taskRequests.current(selection)) maybeResumeAgentValidationBatch();
    }, { renderAfter: false });
  }

  /** @param {NavigationOptions} options */
  function deselectCurrentTask({ historyMode = "replace" } = {}) {
    invalidateAgentBatchAutoRun();
    rememberResultScrollPosition();
    clearTaskContentLoad();
    setSelectedTask(null);
    rememberSelectedTaskId(null, { historyMode });
    validationBatchPanelController.clear();
    dataWorkspacePanel.clear();
    taskSession.panels.notebook.steps = [];
    taskSession.replaceMessages(taskRequests.capture(), []);
    strategyCandidateLabController.clear();
    resetAgentComposerToGlobalDefaults();
    renderMetricPreview({});
    setActionStatus("");
    renderStoredStateSummaries();
    renderAll();
  }

  return { selectTask, deselectCurrentTask };
}
