// @ts-check
import { agentPersistentTimelineElementIds } from "./agent-evidence-timeline.js";
import { renderAgentMarkdown } from "./render-agent.js";
import { attachCalibrationInteractions } from "./metric-tables.js";
import { renderAdoptionGate as agentMessageAdoptionGateHtml } from "./v2/adoption_gate_controller.js";
import { driverManualAnalysisHtml as driverManualAnalysisHtmlController } from "./v2/driver_manual_analysis.js";
import { confirmationSnapshotsEqual, driverGateActionable, driverGatePendingClaimSignature, renderDriverGateButton } from "./v2/driver_gate_confirm.js";
import { renderDedupPicker as agentMessageDedupPickerHtml, renderJoinKeyPicker as agentMessageJoinKeyPickerHtml, renderJoinC1Form as agentMessageC1FormHtml } from "./v2/join_gate_controller.js";
import { renderModelingSetupPanel as agentMessageModelingSetupHtml } from "./v2/modeling_setup_panel.js";
import { renderModelDeliveryPanel as agentMessageModelDeliveryHtml } from "./v2/model_delivery_panel.js";
import { renderFeatureBinningGate as agentMessageFeatureBinningHtml } from "./v2/feature_binning_gate.js";
import { renderSpecialValueGate as agentMessageSpecialValuesHtml } from "./v2/special_value_gate.js";
import { renderScreenGateTable as agentMessageScreenTableHtml } from "./v2/screen_gate_controller.js";
import { renderStrategyClarification as agentMessageStrategyClarificationHtml } from "./v2/strategy_clarification_controller.js";
import { $ } from "./ui-utils.js";

/** @typedef {Record<string, any>} Message */
/**
 * @param {{
 *   taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>,
 *   planRailController: ReturnType<typeof import('./v2/plan_rail_controller.js').createPlanRailController>,
 *   findTaskInCache: (id: string) => Record<string, any> | null,
 *   agentMessageTablesHtml: (message: Message) => string,
 *   conversationArtifacts: ReturnType<typeof import('./conversation-artifacts.js').createConversationArtifacts>,
 *   removeAgentTimelineBuckets: () => void, resetAgentTypingState: () => void, syncConversationResultFolds: () => void,
 *   loadAgentMessages: (id: string) => Promise<unknown>, refreshTasks: () => Promise<unknown>,
 *   renderAgentConversation: () => void, renderWorkflowStepper: (options: {force: boolean}) => void,
 * }} options
 */
export function createDriverAnalysis({
  taskSession, planRailController, findTaskInCache, agentMessageTablesHtml, conversationArtifacts,
  removeAgentTimelineBuckets, resetAgentTypingState, syncConversationResultFolds,
  loadAgentMessages, refreshTasks, renderAgentConversation, renderWorkflowStepper,
}) {
  const {agentMessageReportDownloadHtml, agentMessageResultDatasetHtml} = conversationArtifacts;
  /** @type {string | null} */
  let lastDriverManualAnalysisSignature = null;

  /** @param {Message} message */
  function driverManualMessageStepStatus(message) {
    const metadata = message?.metadata || {};
    const currentPlanId = planRailController.planId(taskSession.taskId);
    const messagePlanId = String(
      metadata.plan_id
      || metadata.failure_envelope?.plan_id
      || "",
    );
    if (currentPlanId && messagePlanId && messagePlanId !== currentPlanId) {
      return "historical";
    }
    const stepId = metadata.step_id
      || metadata.failure_envelope?.failed_step_id
      || "";
    return planRailController.planStep(
      { ...metadata, step_id: stepId },
      taskSession.taskId,
    )?.status || "";
  }

  /** @param {Message} message */
  function driverGateMessageInteractionState(message) {
    const metadata = message?.metadata || {};
    const taskId = taskSession.taskId || "";
    const planId = String(metadata.plan_id || "");
    const stepId = String(metadata.step_id || "");
    const localBusyAction = String(taskSession.activities.action(taskId) || "");
    const localBusy = ["driver_execute", "agent"].includes(localBusyAction);
    const currentTask = findTaskInCache(taskId) || taskSession.task;
    const serverBusy = Boolean(currentTask?.active_job_kind);

    // C1 material-role assignment can be opened before a plan exists. It has no
    // CAS binding yet, but it must still respect task-level execution ownership.
    if (!planId || !stepId) {
      const prePlanC1 = Boolean(metadata.join_c1) && !planId && !stepId;
      return {
        actionable: prePlanC1 && !localBusy && !serverBusy,
        localBusy,
        serverBusy,
        pendingClaim: "",
        stepStatus: "",
      };
    }

    const step = planRailController.planStep(metadata, taskId);
    const stepStatus = String(step?.status || driverManualMessageStepStatus(message));
    const messageSnapshot = metadata.confirmation_snapshot || {};
    const snapshot = step?.confirmation_snapshot || {};
    const snapshotCurrent = confirmationSnapshotsEqual(messageSnapshot, snapshot, {
      requireStep: true,
    });
    const gate = {
      taskId,
      planId,
      stepId,
      stepStatus,
      snapshot,
      localBusy,
      serverBusy,
    };
    return {
      actionable: snapshotCurrent && driverGateActionable(gate),
      localBusy,
      serverBusy,
      pendingClaim: driverGatePendingClaimSignature(gate),
      stepStatus,
    };
  }

  /** @param {Message} message */
  function driverGateMessageIsActionable(message) {
    return driverGateMessageInteractionState(message).actionable;
  }

  /** @param {Message[]} messages */
  function driverManualAnalysisHtml(messages) {
    return driverManualAnalysisHtmlController(messages, {
      renderAgentMarkdown,
      renderC1Form: agentMessageC1FormHtml,
      renderDedupPicker: agentMessageDedupPickerHtml,
      renderJoinKeyPicker: agentMessageJoinKeyPickerHtml,
      renderModelingSetup: agentMessageModelingSetupHtml,
      renderScreenTable: agentMessageScreenTableHtml,
      renderTables: agentMessageTablesHtml,
      renderModelDelivery: agentMessageModelDeliveryHtml,
      renderResultDataset: agentMessageResultDatasetHtml,
      renderReportDownload: agentMessageReportDownloadHtml,
      renderAdoptionGate: agentMessageAdoptionGateHtml,
      renderFeatureBinning: agentMessageFeatureBinningHtml,
      renderSpecialValues: agentMessageSpecialValuesHtml,
      renderStrategyClarification: agentMessageStrategyClarificationHtml,
      // The plain-gate confirm control now lives in the middle analysis section
      // (not the rail). renderDriverGateButton already returns "" for gates that
      // carry a structured widget, so only genuinely plain gates get this button —
      // reusing the same document-level data-driver-confirm handler.
      renderGateConfirm: agentMessageGateButtonHtml,
      // Retry history remains in agentMessages for auditability. Resolve each
      // message's step against the current plan so recovered failures cannot steal
      // the interactive slot from the newly-opened gate.
      stepStatus: driverManualMessageStepStatus,
      isGateActionable: driverGateMessageIsActionable,
    });
  }

  /** @param {Message[]} messages */
  function renderDriverManualAnalysis(messages) {
    const panel = $("agentConversationPanel");
    const container = $("agentMessages");
    if (!panel || !container) return;
    // Gate interactivity also depends on the current plan step state. A retry can
    // move failed -> done and open the next gate without appending a new message,
    // so include per-message step status in the cache key or the stale failure DOM
    // survives even after the plan cache advances.
    const currentPlanId = planRailController.planId(taskSession.taskId);
    const planStepStatuses = (messages || []).map((message) => {
      const metadata = message?.metadata || {};
      return [
        String(message?.id || ""),
        String(metadata.step_id || metadata.failure_envelope?.failed_step_id || ""),
        String(driverManualMessageStepStatus(message)),
        driverGateMessageInteractionState(message),
      ];
    });
    const signature = JSON.stringify({
      messagesRevision: taskSession.messagesRevision,
      currentPlanId,
      planStepStatuses,
    });
    if (signature === lastDriverManualAnalysisSignature) { syncConversationResultFolds(); return; }
    removeAgentTimelineBuckets();
    resetAgentTypingState();
    panel.classList.remove("hidden");
    panel.classList.add("driver-analysis-mode");
    panel.setAttribute("aria-hidden", "false");
    panel.setAttribute("aria-label", "分析结果");
    container.innerHTML = driverManualAnalysisHtml(messages);
    lastDriverManualAnalysisSignature = signature;
    attachCalibrationInteractions(container);
    syncConversationResultFolds();
    // Keep the (hidden-for-driver) validation sections ordered after the analysis
    // panel so a later switch to a validation task restores cleanly.
    const scrollContent = $("resultScrollContent");
    if (scrollContent) {
      scrollContent.appendChild(panel);
      for (const elementId of agentPersistentTimelineElementIds()) {
        if (elementId === "agentConversationPanel") continue;
        const element = $(elementId);
        if (element) scrollContent.appendChild(element);
      }
    }
  }

  /** @param {string | null} taskId */
  async function refreshDriverGateState(taskId) {
    if (!taskId) return;
    try {
      // Message rendering may schedule another plan read. Complete that work
      // before the authoritative post-mutation read advances its request scope.
      await Promise.all([loadAgentMessages(taskId), refreshTasks()]);
      planRailController.resetFetchThrottle(taskId);
      const plan = await planRailController.maybeFetchPlan(taskId);
      if (!plan) throw new Error("最新执行计划加载失败。");
    } finally {
      if (taskSession.taskId === taskId) {
        renderAgentConversation();
        renderWorkflowStepper({ force: true });
      }
    }
  }

  /** @param {Message} message */
  function agentMessageGateButtonHtml(message) {
    // UX-10: resolve the gate step's own tool (the step it is confirming) so the
    // button copy can state the consequence (确认并执行拼接/确认所选特征/...).
    const step = planRailController.planStep(message?.metadata || {});
    return renderDriverGateButton(message, {
      gateStepTool: step?.tool_ref?.tool || "",
      interactive: driverGateMessageIsActionable(message),
    });
  }

  function invalidate() {
    lastDriverManualAnalysisSignature = null;
  }

  return {
    driverManualMessageStepStatus, driverGateMessageInteractionState, driverGateMessageIsActionable,
    agentMessageGateButtonHtml, renderDriverManualAnalysis, refreshDriverGateState, invalidate,
  };
}
