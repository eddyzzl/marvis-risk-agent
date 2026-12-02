// @ts-check
import { emptyConversationAction, emptyConversationActionHtml } from "./conversation-action-cards.js";
import { usesAgentValidationWorkbench } from "./validation-batch.js";
import { reportUiError } from "./ui-feedback.js";
import { taskUsesPlanRail } from "./v2/plan_rail_controller.js";
import { workflowSteps } from "./state.js";
import { $ } from "./ui-utils.js";

/** @typedef {Record<string, any>} Task */
/** @typedef {ReturnType<typeof import('./task-session.js').createTaskSession>} TaskSession */
/**
 * @param {{
 *   taskSession: TaskSession, workbenchTask: () => Task | null, workbenchTaskId: () => string | null,
 *   getModelAvailability: () => {loaded: boolean, enabled: boolean}, selectedTaskIsBusy: () => boolean,
 *   selectedTaskIsAgentMode: () => boolean, getBatch: (id: string | null) => Task | null, isBatchStarting: () => boolean,
 *   openModelSettings: () => void, autoGrowComposerInput: () => void,
 *   runAction: (operation: () => Promise<unknown>, options: {actionId: string, taskId: string | null}) => unknown,
 *   maybeResumeAgentValidationBatch: () => void, startAgentValidation: () => Promise<unknown>, continueAgentValidationBatch: (options?: {resumeChildId: string}) => Promise<unknown>,
 *   ensureMaterialSelection: (task: Task | null, options: {force: boolean}) => Promise<Task | null>,
 *   handleAgentMaterialSelectionRequest: (id: string | null) => Promise<unknown>,
 * }} options
 */
export function createEmptyConversationControls({
  taskSession, workbenchTask, workbenchTaskId, selectedTaskIsBusy, selectedTaskIsAgentMode, getModelAvailability,
  getBatch, isBatchStarting, openModelSettings, autoGrowComposerInput, runAction, startAgentValidation,
  continueAgentValidationBatch, maybeResumeAgentValidationBatch, ensureMaterialSelection, handleAgentMaterialSelectionRequest,
}) {
  function currentEmptyConversationAction() {
    const model = getModelAvailability();
    return emptyConversationAction({ task: workbenchTask(), parent: taskSession.task,
      messages: taskSession.messages,
      loaded: taskSession.messagesLoaded,
      modelSettingsLoaded: model.loaded, hasModel: model.enabled,
      busy: selectedTaskIsBusy(), batch: getBatch(taskSession.taskId),
      batchStarting: isBatchStarting(),
    });
  }

  function renderEmptyConversationAction() {
    const host = $("emptyConversationAction");
    if (!host) return;
    const action = selectedTaskIsAgentMode() ? currentEmptyConversationAction() : "";
    const signature = `${workbenchTaskId()}|${action}`;
    if (host.dataset.signature !== signature) {
      host.innerHTML = emptyConversationActionHtml(action);
      host.dataset.signature = signature;
    }
    host.hidden = !action;
  }

  function startEmptyValidation() {
    const input = /** @type {HTMLTextAreaElement | null} */ ($("agentComposerInput"));
    if (!input || input.value.trim() || currentEmptyConversationAction() !== "instruction") return;
    input.value = "开始验证";
    autoGrowComposerInput();
    void runAction(startAgentValidation, { actionId: "agent", taskId: workbenchTaskId() });
  }

  /** @param {Event} event */
  async function handleEmptyConversationAction(event) {
    const target = /** @type {Element | null} */ (event.target);
    const control = /** @type {HTMLButtonElement | null} */ (target?.closest?.("[data-empty-conversation-action]"));
    if (!control || control.disabled) return;
    const action = control.dataset.emptyConversationAction;
    if (action !== currentEmptyConversationAction()) return;
    event.preventDefault();
    if (action === "configure") { openModelSettings(); return; }
    if (action === "instruction") { $("agentComposerInput")?.focus(); return; }
    control.disabled = true;
    const view = taskSession.requests.capture();
    try {
      if (action === "queue") await continueAgentValidationBatch();
      else if (action === "materials") {
        if (usesAgentValidationWorkbench(taskSession.task)) {
          const task = await ensureMaterialSelection(workbenchTask(), { force: true });
          if (!task || !taskSession.requests.current(view)) return;
          taskSession.projectModel(view, task);
          renderEmptyConversationAction();
          await continueAgentValidationBatch({ resumeChildId: task.id });
        } else await handleAgentMaterialSelectionRequest(workbenchTaskId());
      }
    } catch (error) { reportUiError(error); }
    finally { control.disabled = false; renderEmptyConversationAction(); }
  }

  function getBlockedTaskId() {
    return currentEmptyConversationAction() === "configure" ? workbenchTaskId() : "";
  }

  /** @param {string | null} blockedTaskId */
  function resumeAfterSettingsSaved(blockedTaskId) {
    if (!blockedTaskId || blockedTaskId !== workbenchTaskId() || !getModelAvailability().enabled) return;
    if (usesAgentValidationWorkbench(taskSession.task)) maybeResumeAgentValidationBatch();
    else if (workbenchTask()?.task_type === "validation" && currentEmptyConversationAction() === "instruction") startEmptyValidation();
  }

  return { renderEmptyConversationAction, handleEmptyConversationAction, getBlockedTaskId, resumeAfterSettingsSaved };
}

/**
 * @param {{
 *   taskSession: TaskSession, workbenchTask: () => Task | null, workbenchTaskId: () => string | null,
 *   selectedTaskIsAgentMode: () => boolean, usesPmmlScoringWorkflow: () => boolean,
 *   workflowIndex: (status: string, task: Task | null) => number, workflowStepStatus: (index: number, activeIndex: number, task: Task | null) => string,
 *   conversationResultFolds: ReturnType<typeof import('./conversation-result-folds.js').createConversationResultFolds>,
 *   driverManualMessageStepStatus: (message: Task) => string, driverGateMessageIsActionable: (message: Task) => boolean,
 * }} options
 */
export function createValidationResultFolds({
  taskSession, workbenchTask, workbenchTaskId, selectedTaskIsAgentMode, usesPmmlScoringWorkflow, workflowIndex,
  workflowStepStatus, conversationResultFolds, driverManualMessageStepStatus, driverGateMessageIsActionable,
}) {
  function validationConversationFoldCards() {
    if (!selectedTaskIsAgentMode() || taskUsesPlanRail(taskSession.task)) return [];
    const stages = [
      { stage: "scan", id: "scanSection", step: "scan", title: "材料识别" },
      { stage: "reproducibility", id: "notebookSection", step: "notebook", title: usesPmmlScoringWorkflow() ? "PMML打分测试" : "分数一致性" },
      { stage: "metrics", id: "metricSection", step: "metrics", title: "指标概览" },
    ];
    const receipts = taskSession.messages.filter(message => message?.role === "assistant"
      && !message.metadata?.tool_call && !message.metadata?.streaming
      && (stages.some(item => item.stage === message.stage) || ["word_conclusion_draft", "word_conclusion_generated", "report"].includes(message.stage)));
    const latestStage = receipts.at(-1)?.stage;
    const task = workbenchTask();
    const activeIndex = workflowIndex(task?.status, task);
    return stages.flatMap(item => {
      const element = $(item.id);
      if (!element || element.classList.contains("hidden") || element.classList.contains("agent-evidence-awaiting-only")
          || !receipts.some(message => message.stage === item.stage)) return [];
      const index = workflowSteps.findIndex(step => step.id === item.step);
      const completed = workflowStepStatus(index, activeIndex, task) === "succeeded";
      const controls = item.stage === "scan" && ["notebookTrustPanel", "validationContractPanel"].some(id => {
        const panel = $(id);
        return panel && !panel.hidden && !panel.classList.contains("hidden")
          && Boolean(panel.querySelector("button,input,select,textarea"));
      });
      return [{
        element, key: `validation:${workbenchTaskId()}:${item.stage}`, title: item.title,
        rowCount: element.querySelector("table") ? element.querySelectorAll("tbody tr").length : null,
        summary: [], completed, keepOpen: controls || latestStage === item.stage,
      }];
    });
  }

  function syncConversationResultFolds() {
    const root = $("resultScrollContent");
    conversationResultFolds.sync({
      root,
      taskId: taskSession.taskId,
      messages: taskSession.messages,
      stepStatus: driverManualMessageStepStatus,
      isGateActionable: driverGateMessageIsActionable,
      cards: validationConversationFoldCards(),
    });
  }

  return syncConversationResultFolds;
}
