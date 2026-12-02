// @ts-check
import { createStrategyCandidateLabController } from "./v2/strategy_candidate_lab_controller.js";
import { createStrategyHistoryMappingPanel } from "./v2/strategy_history_mapping_panel.js";

/** @typedef {ReturnType<typeof import("./task-session.js").createTaskSession>} TaskSession */

/** @typedef {ReturnType<TaskSession["requests"]["capture"]>} View */

/**
 * @param {{
 *   $: (id: string) => HTMLElement | null, taskSession: TaskSession,
 *   latestOpenGateMessage: () => unknown, selectedTaskIsBusy: () => boolean,
 *   setActionStatus: (message: string, kind: string) => void, renderAgentConversation: () => void,
 *   pollAgentMessagesUntilSettled: (id: string, request: Promise<unknown>, options: {preserveOptimistic: boolean}) => unknown,
 *   settleCandidateLabSubmission: (taskId: string) => Promise<unknown>, refreshAgentMessages: (id: string) => Promise<unknown>,
 *   resetPlanFetchThrottle: (id: string) => void, renderWorkflowStepper: (options?: {force: boolean}) => void,
 * }} options
 */
export function createWorkbenchStrategyPanels({
  $, taskSession, latestOpenGateMessage, selectedTaskIsBusy, setActionStatus, renderAgentConversation,
  pollAgentMessagesUntilSettled, settleCandidateLabSubmission, refreshAgentMessages, resetPlanFetchThrottle,
  renderWorkflowStepper,
}) {
  const strategyCandidateLabController = createStrategyCandidateLabController({
    captureView: () => taskSession.requests.capture(),
    /** @param {View} view */
    isCurrentView: view => taskSession.requests.current(view),
    $,
    getSelectedTask: () => taskSession.task,
    getSelectedTaskId: () => taskSession.taskId,
    getBlockedReason() {
      if (latestOpenGateMessage()) return "open_gate";
      if (taskSession.task?.task_type === "strategy" && selectedTaskIsBusy()) return "active_plan";
      return "";
    },
    setActionStatus,
    /** @param {object[]} messages @param {View} view */
    setAgentMessages(messages, view) { taskSession.replaceMessages(view, messages); },
    renderAgentConversation, pollAgentMessagesUntilSettled, settleCandidateLabSubmission, refreshAgentMessages,
    resetPlanFetchThrottle, renderWorkflowStepper,
  });

  /** @type {ReturnType<typeof createStrategyHistoryMappingPanel> | null} */
  let strategyHistoryMappingView = null;
  const strategyHistoryMappingPanel = {
    /** @param {{id: string, task_type?: string} | null} task */
    selectTask(task) {
      if (!strategyHistoryMappingView) {
        if (task?.task_type !== "strategy") return Promise.resolve();
        // Candidate Lab mounts its template synchronously before this selection.
        strategyHistoryMappingView = createStrategyHistoryMappingPanel({ root: $("strategyHistoryMappingPanel") });
      }
      return strategyHistoryMappingView.selectTask(task);
    },
  };
  const dataHistoryMappingPanel = createStrategyHistoryMappingPanel({
    root: $("dataHistoryMappingPanel"), taskTypes: ["data_join"], registerSources: true, hideOutsideTaskTypes: true,
  });
  return { strategyCandidateLabController, strategyHistoryMappingPanel, dataHistoryMappingPanel };
}
