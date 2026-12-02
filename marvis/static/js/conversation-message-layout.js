// @ts-check
import { $ } from "./ui-utils.js";
import { agentThinkingHtml, formatAgentMessageContent } from "./agent-message-labels.js";
import { renderAgentMemoryReferences as agentMemoryReferencesHtml, memoryCitationContent } from "./agent-memory-references.js";
import { lastGateMessageId, updateAgentMessageContentsInPlace as updateAgentMessageContentsInPlaceDom } from "./agent-conversation-mount.js";
import { agentMessageIsStreaming, agentMessageIsThinking } from "./agent-typing.js";
import { latestPendingReportDraftMessageId, latestReportDraftMessageId } from "./report-draft-table.js";
import { lastAssistantMessageId as lastAssistantMessageIdController } from "./v2/driver_manual_analysis.js";
import { settledConversationActionIds } from "./conversation-action-cards.js";
import { hasWorkflowErrorDiagnostic } from "./v2/workflow_error_card.js";
import { taskUsesPlanRail } from "./v2/plan_rail_controller.js";
import { isStrategyClarificationMessage as isStrategyClarificationMessageController } from "./v2/strategy_clarification_controller.js";

/** @typedef {Record<string, any>} Message */

/** @param {Message} message */
export function agentMessageHasStructuredContent(message) {
  if (message?.role === "user") return false;
  const metadata = message?.metadata || {};
  return hasWorkflowErrorDiagnostic(metadata)
    || (Array.isArray(metadata.ingest_notices) && metadata.ingest_notices.length > 0)
    || Boolean(metadata.repair_report)
    || Boolean(metadata.repair_undo);
}

/**
 * @param {{
 *   taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>,
 *   agentMessageDisplay: ReturnType<typeof import('./agent-message-display.js').createAgentMessageDisplay>,
 *   agentVisibleContent: (message: Message) => string, agentStageLabel: (stage: unknown) => string,
 *   driverGateMessageInteractionState: (message: Message) => {actionable: boolean, stepStatus: string, pendingClaim: string},
 *   driverManualMessageStepStatus: (message: Message) => string,
 * }} options
 */
export function createConversationMessageLayout({
  taskSession, agentMessageDisplay, agentVisibleContent, agentStageLabel,
  driverGateMessageInteractionState, driverManualMessageStepStatus,
}) {
  /** @param {Message[]} messages @param {string[]} visibleStages @param {Message[]} contextMessages */
  function agentStructuralSignature(messages = [], visibleStages = [], contextMessages = messages) {
    const latestGateId = lastGateMessageId(contextMessages);
    const latestPendingDraftId = latestPendingReportDraftMessageId(contextMessages);
    const latestDraftId = latestReportDraftMessageId(contextMessages);
    const settledActions = settledConversationActionIds(taskSession.messages);
    const lastAssistantId = lastAssistantMessageIdController(contextMessages);
    let previousAssistantLabel = "";
    const skeleton = messages.map((message) => {
      const role = message?.role === "user" ? "user" : "assistant";
      const label = role === "user" ? "" : agentStageLabel(message?.stage);
      const hideMeta = Boolean(label && label === previousAssistantLabel);
      previousAssistantLabel = label || "";
      const metadata = message?.metadata || {};
      const revision = taskSession.messageRevision(message);
      const gate = (metadata.kind === "gate" || metadata.join_c1)
        ? driverGateMessageInteractionState(message) : null;
      return {
        id: message?.id || "", role, stage: message?.stage || "", label, hideMeta,
        repeatCount: agentMessageDisplay.repeatCount(message),
        // All metadata (including memory citations, snapshots and widget data)
        // participates, but its complete value is compared only on receipt.
        presentation: revision?.presentation,
        structuredContent: agentMessageHasStructuredContent(message) ? revision?.content : "",
        thinking: agentMessageIsThinking(message),
        flags: {
          is_latest_gate: Boolean(latestGateId) && String(message?.id || "") === latestGateId,
          gate_actionable: Boolean(gate?.actionable),
          gate_status: gate?.stepStatus || "",
          gate_claim: gate?.pendingClaim || "",
          step_status: taskUsesPlanRail(taskSession.task) ? driverManualMessageStepStatus(message) : "",
          conversation_action: metadata.conversation_action
            ? settledActions.has(String(message?.id || "")) : "",
          report_draft: message?.stage === "word_conclusion_draft"
            ? [String(message?.id || "") === latestDraftId, String(message?.id || "") === latestPendingDraftId] : "",
          // These cards depend on later timeline events as well as their own
          // metadata, so a new event keeps the existing full-render behavior.
          repair_report: metadata.repair_report ? contextMessages.at(-1)?.id || "" : "",
          clarification: isStrategyClarificationMessageController(message)
            ? String(message?.id || "") === lastAssistantId : "",
        },
      };
    });
    return JSON.stringify({ skeleton, visibleStages });
  }

  /** @param {Message[]} messages */
  function updateAgentMessageContentsInPlace(messages = []) {
    return updateAgentMessageContentsInPlaceDom(messages, {
      getElementById: $,
      isStreaming: agentMessageIsStreaming,
      isThinking: agentMessageIsThinking,
      thinkingHtml: agentThinkingHtml,
      visibleContent: (/** @type {Message} */ message) => message?.role === "assistant"
        ? memoryCitationContent(agentVisibleContent(message), message?.metadata || {})
        : agentVisibleContent(message),
      formatMessageContent: formatAgentMessageContent,
      memoryReferencesHtml: agentMemoryReferencesHtml,
      hasStructuredContent: agentMessageHasStructuredContent,
    });
  }

  return { structuralSignature: agentStructuralSignature, updateContents: updateAgentMessageContentsInPlace };
}
