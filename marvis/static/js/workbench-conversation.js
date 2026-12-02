// @ts-check
import { agentMessageIsResult } from "./agent-message-labels.js";
import { syncAgentEvidenceCards } from "./agent-evidence-presentation.js";
import { $ } from "./ui-utils.js";
import { agentReportMessagesForDisplay } from "./agent-conversation-view.js";
import { latestSuggestedReply } from "./composer-suggestion.js";
import { attachCalibrationInteractions } from "./metric-tables.js";
import { filterRecoveredWorkflowFailures } from "./v2/driver_manual_analysis.js";
import { hideSupersededTuningThinking } from "./v2/model_tuning_progress.js";
import { taskUsesPlanRail } from "./v2/plan_rail_controller.js";
import { agentMessageHasStructuredContent } from "./conversation-message-layout.js";

/** @typedef {Record<string, any>} Message */
/** @typedef {() => void} Refresh */
/**
 * @param {{
 *   taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>,
 *   agentTyping: ReturnType<typeof import('./agent-typing.js').createAgentTyping>,
 *   agentMessageDisplay: ReturnType<typeof import('./agent-message-display.js').createAgentMessageDisplay>,
 *   timeline: ReturnType<typeof import('./agent-evidence-timeline.js').createAgentEvidenceTimeline>,
 *   messageLayout: ReturnType<typeof import('./conversation-message-layout.js').createConversationMessageLayout>,
 *   planRailController: {planId: (id: string | null) => string, resetFetchThrottle: (id: string | null, options: {invalidate: boolean}) => void},
 *   workbenchTaskId: () => string | null, selectedTaskIsAgentMode: () => boolean, selectedTaskNeedsManualRiskIntake: () => boolean,
 *   completedReportReadyForDownloads: (step: {action: string}) => boolean, driverManualMessageStepStatus: (message: Message) => string,
 *   renderEmptyConversationAction: Refresh, renderReportDraftWorkspace: Refresh, renderCandidateAvailability: Refresh,
 *   syncRiskMaterialUploadControl: Refresh, renderComposerControls: Refresh, setThreadFilterAvailable: (available: boolean, id: string | null) => void,
 *   syncAgentComposerClearance: Refresh, resetManualAnalysis: Refresh, renderDriverManualAnalysis: (messages: readonly Message[]) => void,
 *   renderWorkflowStepper: (options: {force: boolean}) => void, syncConversationResultFolds: Refresh,
 *   parkReportDraftCard: Refresh, placeReportDraftCard: Refresh, syncFaces: Refresh, requestAgentConversationScrollToLatest: Refresh,
 * }} options
 */
export function createWorkbenchConversation({
  taskSession, agentTyping, agentMessageDisplay, timeline, messageLayout, planRailController, workbenchTaskId,
  selectedTaskIsAgentMode, selectedTaskNeedsManualRiskIntake, completedReportReadyForDownloads, driverManualMessageStepStatus,
  renderEmptyConversationAction, renderReportDraftWorkspace, renderCandidateAvailability, syncRiskMaterialUploadControl,
  renderComposerControls, setThreadFilterAvailable, syncAgentComposerClearance, resetManualAnalysis, renderDriverManualAnalysis,
  renderWorkflowStepper, syncConversationResultFolds, parkReportDraftCard, placeReportDraftCard, syncFaces, requestAgentConversationScrollToLatest,
}) {
  /** @type {string | null} */
  let lastAgentRenderSignature = null;
  /** @type {string | null} */
  let lastAgentStructuralSignature = null;
  /** @type {Message[]} */
  let lastAgentTimelineMessages = [];

  /** @param {Message[]} messages */
  function changedAgentMessageContents(messages) {
    const previous = new Map(lastAgentTimelineMessages.map(message => [message.id, message]));
    return messages.filter(message => previous.get(message.id) !== message || agentTyping.isTyping(message.id));
  }

  function renderAgentConversation() {
    renderEmptyConversationAction();
    renderReportDraftWorkspace();
    const panel = $("agentConversationPanel");
    const composer = $("agentComposer");
    const workspace = $("resultWorkspace");
    if (!panel) return;
    renderCandidateAvailability();
    const isAgent = selectedTaskIsAgentMode();
    const showManualRiskIntake = selectedTaskNeedsManualRiskIntake();
    if (!isAgent) syncAgentEvidenceCards({ isAgent: false });
    // Driver tasks (data_join / feature / modeling) show the same conversation +
    // controls in BOTH modes. Manual = the user operates the controls (no free-text
    // composer, no LLM); agent = an LLM operates them + free-text composer.
    const showConversation = isAgent || taskUsesPlanRail(taskSession.task);
    panel.classList.toggle("hidden", !showConversation);
    panel.setAttribute("aria-hidden", showConversation ? "false" : "true");
    composer?.classList.toggle("hidden", !(isAgent || showManualRiskIntake));
    composer?.classList.toggle("manual-risk-intake", showManualRiskIntake);
    composer?.setAttribute("aria-hidden", isAgent || showManualRiskIntake ? "false" : "true");
    workspace?.classList.toggle("agent-composer-active", isAgent || showManualRiskIntake);
    const composerInput = /** @type {HTMLTextAreaElement | null} */ ($("agentComposerInput"));
    if (composerInput) {
      // V3 UI-6: the Agent's suggested reply for this turn shows as the
      // placeholder and → takes it; otherwise the plain prompt (not takeable).
      const suggestion = isAgent && !showManualRiskIntake
        ? latestSuggestedReply(taskSession.messages)
        : "";
      if (composerInput.dataset) composerInput.dataset.suggestion = suggestion;
      composerInput.placeholder = suggestion || (showManualRiskIntake
        ? "输入分析类型或材料口径"
        : "输入执行步骤或问题");
    }
    syncRiskMaterialUploadControl();
    renderComposerControls();
    setThreadFilterAvailable(showConversation && isAgent, taskSession.taskId);
    requestAnimationFrame(syncAgentComposerClearance);
    panel.classList.remove("driver-analysis-mode");
    panel.setAttribute("aria-label", "Agent 对话");
    // Manual mode for a driver task is a TOOL, not a conversation: render the step
    // outputs as analysis panels (no speaker labels / chat bubbles) and put the gate
    // confirm controls in the step rail — exactly like 模型验证 manual mode. Only agent
    // mode is a genuine LLM conversation; keeping manual mode conversation-free is what
    // proves the agent-mode dialogue isn't pre-written.
    if (showConversation && !isAgent && taskUsesPlanRail(taskSession.task)) {
      lastAgentTimelineMessages = [];
      lastAgentRenderSignature = null;
      lastAgentStructuralSignature = null;
      renderDriverManualAnalysis(taskSession.messages);
      planRailController.resetFetchThrottle(taskSession.taskId, { invalidate: false });
      renderWorkflowStepper({ force: true });
      return;
    }
    // Any render that is NOT the driver-manual path leaves #agentMessages in a
    // different state (agent timeline buckets, or emptied). Drop the manual-analysis
    // cache so a later switch back into a manual driver task rebuilds it even if the
    // messages are byte-identical to the last manual render.
    resetManualAnalysis();
    if (!showConversation) {
      taskSession.replaceMessages(taskSession.requests.capture(), []);
      lastAgentRenderSignature = null;
      lastAgentStructuralSignature = null;
      lastAgentTimelineMessages = [];
      agentTyping.resetAgentTypingState();
      timeline.clearAgentStageMessages();
      timeline.restoreResultScrollDefaultOrder();
      syncConversationResultFolds();
      return;
    }
    // Resource refreshes and typing ticks share this renderer. Keep receipt
    // revisions separate from display state so unchanged history and edits
    // retain their DOM carrier.
    timeline.freezeAgentSectionSnapshotsForReruns();
    syncAgentEvidenceCards({
      isAgent,
      snapshots: timeline.snapshotsForTask(workbenchTaskId()),
      messages: taskSession.messages,
    });
    const visibleStages = timeline.agentTimelineVisibleStages();
    const reportMessages = agentReportMessagesForDisplay(taskSession.messages);
    const displayedMessages = agentMessageDisplay.project(hideSupersededTuningThinking(
      taskUsesPlanRail(taskSession.task)
        ? filterRecoveredWorkflowFailures(reportMessages, driverManualMessageStepStatus)
        : reportMessages,
    ), { isExcluded: (/** @type {Message} */ message) => agentMessageHasStructuredContent(message) || agentMessageIsResult(message) });
    const reportArtifactsReady = completedReportReadyForDownloads({ action: "report" });
    const currentPlanId = taskUsesPlanRail(taskSession.task)
      ? planRailController.planId(taskSession.taskId) : "";
    const contextSignature = JSON.stringify([
      taskSession.taskId, taskSession.modelId, currentPlanId, reportArtifactsReady,
    ]);
    const structuralSignature = `${messageLayout.structuralSignature(displayedMessages, visibleStages)}|${contextSignature}`;
    const typingSignature = agentTyping.signature();
    const signature = JSON.stringify([taskSession.messagesRevision, structuralSignature, typingSignature]);
    if (signature === lastAgentRenderSignature) { syncConversationResultFolds(); return; }
    if (
      lastAgentStructuralSignature !== null
      && structuralSignature === lastAgentStructuralSignature
      && messageLayout.updateContents(changedAgentMessageContents(displayedMessages))
    ) {
      // Fast path: structural layout unchanged (typewriter tick / streaming
      // delta). We only patched the content of the affected messages, so the
      // metric-section bars and other animated descendants are not moved or
      // re-rendered, which avoids the flicker observed during agent streaming.
      lastAgentRenderSignature = signature;
      lastAgentTimelineMessages = displayedMessages;
      syncConversationResultFolds();
      requestAgentConversationScrollToLatest();
      return;
    }
    // A tail append may change contextual widgets on an older message (latest
    // gate/draft, settled form, repair report). Compare the old prefix using the
    // NEW context before allowing a DOM-preserving append.
    const prefix = displayedMessages.slice(0, lastAgentTimelineMessages.length);
    const unchangedPrefix = lastAgentStructuralSignature !== null
      && `${messageLayout.structuralSignature(prefix, visibleStages, displayedMessages)}|${contextSignature}` === lastAgentStructuralSignature;
    const appended = unchangedPrefix && timeline.appendAgentTimeline(displayedMessages, lastAgentTimelineMessages);
    lastAgentRenderSignature = signature;
    lastAgentStructuralSignature = structuralSignature;
    if (appended) {
      lastAgentTimelineMessages = displayedMessages;
      syncFaces();
      attachCalibrationInteractions($("agentMessages"));
      syncConversationResultFolds();
      requestAgentConversationScrollToLatest();
      if (taskUsesPlanRail(taskSession.task)) {
        planRailController.resetFetchThrottle(taskSession.taskId, { invalidate: false });
        renderWorkflowStepper({ force: true });
      }
      return;
    }
    timeline.clearAgentStageMessages();
    parkReportDraftCard();
    timeline.renderAgentTimeline(displayedMessages);
    lastAgentTimelineMessages = displayedMessages;
    placeReportDraftCard();
    syncFaces();
    attachCalibrationInteractions($("agentMessages"));
    syncConversationResultFolds();
    requestAgentConversationScrollToLatest();
    // The conversation just changed (a driver turn likely created/advanced the
    // plan). Plan-rail tasks have no validation poll tick to refresh the right
    // rail, so force a fresh plan fetch + re-render here (only on real changes,
    // since this is the post-signature full-rebuild path).
    if (taskUsesPlanRail(taskSession.task)) {
      planRailController.resetFetchThrottle(taskSession.taskId, { invalidate: false });
      renderWorkflowStepper({ force: true });
    }
  }

  function invalidate({ layout = false } = {}) {
    lastAgentRenderSignature = null;
    if (layout) lastAgentStructuralSignature = null;
  }

  function renderChangedMessages() {
    invalidate();
    renderAgentConversation();
  }

  return { render: renderAgentConversation, invalidate, renderChangedMessages };
}
