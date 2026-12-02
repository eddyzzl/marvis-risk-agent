import "../../marvis/static/js/pet_catalog.js";
import { createWorkbenchConversation } from "../../marvis/static/js/workbench-conversation.js";
import { createConversationMessageLayout } from "../../marvis/static/js/conversation-message-layout.js";
import { createAgentMessageDisplay } from "../../marvis/static/js/agent-message-display.js";

export function conversationViewFixture(taskSession, { elementById, timeline = {}, layout = {}, ...overrides } = {}) {
  const noop = () => {};
  globalThis.document = {getElementById: id => elementById?.(id) ?? null};
  globalThis.requestAnimationFrame = noop;
  const agentMessageDisplay = createAgentMessageDisplay();
  const driverManualMessageStepStatus = overrides.driverManualMessageStepStatus || (() => "");
  const messageLayout = createConversationMessageLayout({
    taskSession, agentMessageDisplay, agentVisibleContent: message => message.content || "", agentStageLabel: () => "",
    driverGateMessageInteractionState: () => ({actionable: false, stepStatus: "", pendingClaim: ""}),
    driverManualMessageStepStatus,
  });
  return createWorkbenchConversation({
    taskSession, agentMessageDisplay, driverManualMessageStepStatus, messageLayout: {...messageLayout, ...layout},
    agentTyping: {signature: () => [], isTyping: () => false, resetAgentTypingState: noop},
    timeline: {
      freezeAgentSectionSnapshotsForReruns: noop, snapshotsForTask: () => [], agentTimelineVisibleStages: () => [],
      clearAgentStageMessages: noop, restoreResultScrollDefaultOrder: noop, appendAgentTimeline: () => false,
      renderAgentTimeline: noop, ...timeline,
    },
    planRailController: {planId: () => "plan-1", resetFetchThrottle: noop},
    workbenchTaskId: () => taskSession.modelId || taskSession.taskId, selectedTaskIsAgentMode: () => true,
    selectedTaskNeedsManualRiskIntake: () => false, completedReportReadyForDownloads: () => false,
    renderEmptyConversationAction: noop, renderReportDraftWorkspace: noop, renderCandidateAvailability: noop,
    syncRiskMaterialUploadControl: noop, renderComposerControls: noop, setThreadFilterAvailable: noop,
    syncAgentComposerClearance: noop, resetManualAnalysis: noop, renderDriverManualAnalysis: noop,
    renderWorkflowStepper: noop, syncConversationResultFolds: noop, parkReportDraftCard: noop,
    placeReportDraftCard: noop, syncFaces: noop, requestAgentConversationScrollToLatest: noop,
    ...overrides,
  });
}
