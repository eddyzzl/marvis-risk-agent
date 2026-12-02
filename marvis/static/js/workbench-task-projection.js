// @ts-check
/** @typedef {{id: string, task_type?: string, [key: string]: any}} Task */
/** @typedef {ReturnType<typeof import("./task-session.js").createTaskSession>} Session */
/** @param {Session} taskSession @param {(task: Task|null) => boolean} usesAgentValidationWorkbench */
export function createWorkbenchTaskView(taskSession, usesAgentValidationWorkbench) {
  function workbenchTask() {
    if (usesAgentValidationWorkbench(taskSession.task) && taskSession.model) {
      return taskSession.model;
    }
    return taskSession.task;
  }

  function workbenchTaskId() {
    if (usesAgentValidationWorkbench(taskSession.task) && taskSession.modelId) {
      return taskSession.modelId;
    }
    return taskSession.taskId;
  }

  /** @param {string|null} taskId */
  function isWorkbenchTaskId(taskId) {
    const id = String(taskId || "");
    return Boolean(id) && (id === taskSession.taskId || id === taskSession.modelId);
  }

  return { workbenchTask, workbenchTaskId, isWorkbenchTaskId };
}

/**
 * @param {{
 *   $: typeof import("./ui-utils.js").$, api: typeof import("./api.js").api,
 *   taskSession: Session, usesAgentValidationWorkbench: (task: Task|null) => boolean,
 *   isWorkbenchTaskId: (id: string) => boolean, resetAgentTypingState: () => void,
 *   beginTaskContentLoad: (id: string) => void, finishTaskContentLoad: (id: string) => void,
 *   rememberSelectedTaskId: (id: string|null) => void, loadTaskEvidence: (id: string) => Promise<unknown>,
 *   loadAgentMessages: (id: string) => Promise<unknown>, loadReportFields: (id: string) => Promise<unknown>,
 *   renderAll: () => void, nextAnimationFrame: () => Promise<unknown>, setReportDraftExpanded: (expanded: boolean) => void,
 * }} options
 */
export function createProjectedValidationChildLoader({
  $, api, taskSession, usesAgentValidationWorkbench, isWorkbenchTaskId, resetAgentTypingState,
  beginTaskContentLoad, finishTaskContentLoad, rememberSelectedTaskId, loadTaskEvidence, loadAgentMessages,
  loadReportFields, renderAll, nextAnimationFrame, setReportDraftExpanded,
}) {
  const taskRequests = taskSession.requests;
  let projectedChildContentLoadVersion = 0;

  /** @param {number} loadVersion @param {boolean} childChanged */
  function isCurrentProjectedChildLoad(loadVersion, childChanged) {
    return !childChanged || loadVersion === projectedChildContentLoadVersion;
  }

  /** @param {string} childTaskId */
  async function applyProjectedValidationChild(childTaskId, { force = false } = {}) {
    const normalizedChildId = String(childTaskId || "").trim();
    if (!normalizedChildId || !usesAgentValidationWorkbench(taskSession.task)) return false;
    if (
      !force
      && taskSession.modelId === normalizedChildId
      && taskSession.model
    ) {
      return true;
    }
    const childChanged = taskSession.modelId !== normalizedChildId;
    const loadVersion = childChanged
      ? ++projectedChildContentLoadVersion
      : projectedChildContentLoadVersion;
    if (childChanged) {
      resetAgentTypingState();
      beginTaskContentLoad(normalizedChildId);
      taskSession.panels.scroll.suppressAutoScrollTaskId = taskSession.taskId;
      const scrollContent = $("resultScrollContent");
      if (scrollContent) scrollContent.scrollTop = 0;
    }
    taskSession.selectModel(normalizedChildId);
    const request = taskRequests.begin("projected-child");
    try {
      let childTask;
      try {
        childTask = await api(`api/tasks/${encodeURIComponent(normalizedChildId)}`, { signal: request.signal });
      } catch (_error) {
        if (!taskRequests.accepts(request)) return false;
        childTask = {
          id: normalizedChildId,
          task_type: "validation",
          run_mode: "agent",
          validation_workflow_version: 2,
        };
      }
      if (!taskRequests.accepts(request) || !isWorkbenchTaskId(normalizedChildId)) return false;
      taskSession.projectModel(request, childTask);
      rememberSelectedTaskId(taskSession.taskId);
      await loadTaskEvidence(normalizedChildId);
      if (!taskRequests.accepts(request) || !isCurrentProjectedChildLoad(loadVersion, childChanged)) return false;
      await loadAgentMessages(normalizedChildId);
      if (!taskRequests.accepts(request) || !isCurrentProjectedChildLoad(loadVersion, childChanged)) return false;
      await loadReportFields(normalizedChildId);
      if (!taskRequests.accepts(request) || !isCurrentProjectedChildLoad(loadVersion, childChanged)) return false;
      renderAll();
      if (childChanged) {
        await nextAnimationFrame();
        await nextAnimationFrame();
        if (!taskRequests.accepts(request)) return false;
        // The report layer belongs to the model that was open; the new one starts in the conversation.
        setReportDraftExpanded(false);
      }
      return true;
    } finally {
      const ownsCompletion = taskRequests.accepts(request);
      taskRequests.finish(request);
      if (ownsCompletion && loadVersion === projectedChildContentLoadVersion) {
        if (taskSession.panels.scroll.suppressAutoScrollTaskId === taskSession.taskId) {
          taskSession.panels.scroll.suppressAutoScrollTaskId = null;
        }
        finishTaskContentLoad(normalizedChildId);
      }
    }
  }

  return applyProjectedValidationChild;
}
