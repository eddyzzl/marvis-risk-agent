// @ts-check
import { handleBusinessObjectiveEvent } from "./business-objective.js";
import { reportUiError } from "./ui-feedback.js";
import { handleAdoptionConfirmClick } from "./v2/adoption_gate_controller.js";
import {
  handleConversationActionChange,
  handleConversationActionClick,
} from "./conversation-action-cards.js";
import { handleDriverConfirmClick } from "./v2/driver_gate_confirm.js";
import {
  handleDatasetTablePointerOut,
  handleDatasetTablePointerOver,
} from "./v2/artifact_view.js";
import {
  handleC1ConfirmClick,
  handleC1PreviewClick,
  handleC1RoleChange,
  handleDedupConfirmClick,
  handleDedupExcludeClick,
  handleJoinKeyConfirmClick,
  handleJoinKeyOptionChange,
} from "./v2/join_gate_controller.js";
import {
  handleModelingSetupInteraction,
  handleModelingWeightAdjustClick,
} from "./v2/modeling_setup_panel.js";
import { mountWorkflowWidgetInteractions } from "./v2/workflow_widgets.js";
import { handleFeatureBinningClick } from "./v2/feature_binning_gate.js";
import { handleSpecialValueClick } from "./v2/special_value_gate.js";
import {
  handleScreenAdjustClick,
  handleScreenAgentRecommendClick,
  handleScreenBulkClick,
  handleScreenChipClick,
  handleScreenConfirmClick,
  handleScreenPageClick,
  handleScreenMetricFilterInput,
  handleScreenPickChange,
  handleScreenSearchInput,
  handleScreenSortClick,
} from "./v2/screen_gate_controller.js";
import {
  handleStrategyClarificationChange,
  handleStrategyClarificationSubmit,
} from "./v2/strategy_clarification_controller.js";

/** @typedef {ReturnType<typeof import('./task-session.js').createTaskSession>} TaskSession */

/**
 * Capture the live task selection when a gate action starts.
 * @param {{
 *   taskSession: TaskSession, driverGateApi: ReturnType<typeof import('./v2/driver_gate_confirm.js').createDriverGateApi>,
 *   agentAcceptanceModeValue: () => string, setActionStatus: (...args: any[]) => void,
 *   renderAgentConversation: () => void, pollAgentMessagesUntilSettled: (...args: any[]) => Promise<unknown>,
 *   refreshDriverGateState: (taskId: string) => Promise<void>, renderWorkflowStepper: (...args: any[]) => void,
 *   planRailController: {resetFetchThrottle: (taskId: string) => void}, renderBusyActivity: (...args: any[]) => void
 * }} options
 */
export function createConversationGateContexts({
  taskSession, driverGateApi, agentAcceptanceModeValue, setActionStatus, renderAgentConversation,
  pollAgentMessagesUntilSettled, refreshDriverGateState, renderWorkflowStepper, planRailController,
  renderBusyActivity,
}) {
  function common() {
    const selection = taskSession.requests.capture();
    return {
      getSelectedTaskId: () => taskSession.taskId,
      api: driverGateApi,
      /** @param {...any} args */
      setActionStatus: (...args) => {
        if (taskSession.requests.current(selection)) setActionStatus(...args);
      },
      /** @param {unknown[]} messages */
      setAgentMessages: (messages) => {
        if (taskSession.requests.current(selection)) taskSession.replaceMessages(selection, messages);
      },
      renderAgentConversation,
      pollAgentMessagesUntilSettled,
      refreshAgentMessages: refreshDriverGateState,
      /** @param {string} taskId */
      resetFetchThrottle: (taskId) => planRailController.resetFetchThrottle(taskId),
      renderWorkflowStepper,
      setDriverExecutionBusy: taskSession.activities.channel("driver_execute", renderBusyActivity),
    };
  }

  const acceptance = () => ({ ...common(), agentAcceptanceModeValue });
  return {
    acceptance,
    confirm: () => ({ ...common(), getSelectedTask: () => taskSession.task }),
    screen: () => ({ ...acceptance(), getAgentMessages: () => taskSession.messages }),
  };
}

/**
 * @param {Document} document
 * @param {{
 *   contexts: ReturnType<typeof createConversationGateContexts>, api: typeof import('./api.js').api,
 *   taskSession: TaskSession, handleEmptyConversationAction: EventListener, loadAgentMessages: (taskId: string) => Promise<unknown>,
 *   renderAgentConversation: () => void, businessAcceptanceController: {handleClick: EventListener},
 *   historicalReplayController: {handle: EventListener}, collectionWorkspaceController: {handle: EventListener},
 *   handleReportDraftConfirmClick: EventListener
 * }} options
 */
export function bindConversationInteractions(document, {
  contexts, api, taskSession, handleEmptyConversationAction, loadAgentMessages, renderAgentConversation,
  businessAcceptanceController, historicalReplayController, collectionWorkspaceController, handleReportDraftConfirmClick,
}) {
  /** @param {Event} event */
  async function handleTypedResultDownload(event) {
    const link = event.target instanceof Element && event.target.closest("[data-result-file-download]");
    if (!(link instanceof HTMLAnchorElement)) return;
    event.preventDefault();
    if (link.dataset.downloading === "true") return;
    link.dataset.downloading = "true";
    try {
      const blob = await api(link.getAttribute("href") || "", { responseType: "blob" });
      const href = URL.createObjectURL(blob);
      const download = document.createElement("a");
      download.href = href;
      download.download = link.getAttribute("download") || "";
      download.click();
      window.setTimeout(() => URL.revokeObjectURL(href), 1000);
    } catch (error) {
      reportUiError(error);
    } finally {
      delete link.dataset.downloading;
    }
  }

  mountWorkflowWidgetInteractions(document);
  document.addEventListener("click", handleTypedResultDownload);
  document.addEventListener("click", handleEmptyConversationAction);
  document.addEventListener("click", handleModelingSetupInteraction);
  document.addEventListener("input", handleModelingSetupInteraction);
  document.addEventListener("click", (event) => handleModelingWeightAdjustClick(event, contexts.acceptance()));
  document.addEventListener("click", (event) => handleAdoptionConfirmClick(event, contexts.confirm()));
  // V3 D-6/D-8: SQL proposal and monitoring form cards in the conversation.
  document.addEventListener("change", (event) => handleConversationActionChange(event, {
    getMessages: () => taskSession.messages,
  }));
  document.addEventListener("click", (event) => handleConversationActionClick(event, {
    getSelectedTaskId: () => taskSession.taskId,
    getMessages: () => taskSession.messages,
    api,
    /** @param {string} taskId */
    refreshAgentMessages: async (taskId) => {
      await loadAgentMessages(taskId);
      if (taskSession.taskId === taskId) renderAgentConversation();
    },
  }));
  document.addEventListener("click", (event) => handleFeatureBinningClick(event, contexts.confirm()));
  document.addEventListener("click", (event) => handleSpecialValueClick(event, contexts.confirm()));
  document.addEventListener("click", (event) => handleStrategyClarificationSubmit(event, contexts.confirm()));
  document.addEventListener("click", (event) => businessAcceptanceController.handleClick(event));
  for (const type of ["click", "input", "change", "submit"]) {
    document.addEventListener(type, (event) => historicalReplayController.handle(event));
    document.addEventListener(type, (event) => collectionWorkspaceController.handle(event));
  }
  document.addEventListener("click", handleBusinessObjectiveEvent);
  document.addEventListener("change", handleBusinessObjectiveEvent);
  document.addEventListener("change", handleStrategyClarificationChange);

  document.addEventListener("click", (event) => handleC1ConfirmClick(event, contexts.acceptance()));
  document.addEventListener("click", (event) => handleC1PreviewClick(event, contexts.acceptance()));
  document.addEventListener("change", handleC1RoleChange);
  document.addEventListener("mouseover", handleDatasetTablePointerOver);
  document.addEventListener("mouseout", handleDatasetTablePointerOut);

  document.addEventListener("click", (event) => handleScreenAdjustClick(event, contexts.screen()));
  document.addEventListener("click", (event) => handleScreenConfirmClick(event, contexts.screen()));
  document.addEventListener("click", (event) => handleScreenSortClick(event, contexts.screen()));
  document.addEventListener("click", (event) => handleScreenChipClick(event, contexts.screen()));
  document.addEventListener("click", (event) => handleScreenPageClick(event, contexts.screen()));
  document.addEventListener("click", (event) => handleScreenBulkClick(event, contexts.screen()));
  document.addEventListener("click", (event) => handleScreenAgentRecommendClick(event, contexts.screen()));
  document.addEventListener("input", (event) => handleScreenSearchInput(event, contexts.screen()));
  document.addEventListener("input", (event) => handleScreenMetricFilterInput(event, contexts.screen()));
  document.addEventListener("change", handleScreenPickChange);

  document.addEventListener("click", (event) => handleJoinKeyConfirmClick(event, contexts.acceptance()));
  document.addEventListener("change", handleJoinKeyOptionChange);
  document.addEventListener("click", (event) => handleDedupConfirmClick(event, contexts.acceptance()));
  document.addEventListener("click", (event) => handleDedupExcludeClick(event, contexts.acceptance()));

  document.addEventListener("click", (event) => handleDriverConfirmClick(event, contexts.confirm()));
  document.addEventListener("click", handleReportDraftConfirmClick);
}
