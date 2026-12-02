// @ts-check
import { agentGateUsesConversationOnly, normalizeAgentConversationGateContent, stripGateButtonsHtml } from "./agent-gate-content.js";
import { agentMessageIsResult, agentThinkingHtml, agentMessageMetaHtml, formatAgentMessageContent } from "./agent-message-labels.js";
import { renderAgentMemoryReferences as agentMemoryReferencesHtml, memoryCitationContent } from "./agent-memory-references.js";
import { planStepMessageAttrs } from "./workflow-step-navigation.js";
import { agentMessageIsStreaming, agentMessageIsThinking } from "./agent-typing.js";
import { agentFaceHtml } from "./agent-face.js";
import { hasReportDraftValues } from "./report-draft-table.js";
import { driverGateHasWidget as driverGateHasWidgetController, gateMessageForCurrentTool, lastAssistantMessageId as lastAssistantMessageIdController } from "./v2/driver_manual_analysis.js";
import { conversationActionCardHtml } from "./conversation-action-cards.js";
import { hasWorkflowErrorDiagnostic, workflowMessageContentHtml, repairTimelineState } from "./v2/workflow_error_card.js";
import { renderModelDeliveryPanel as agentMessageModelDeliveryHtml } from "./v2/model_delivery_panel.js";
import { normalizeModelTuningProgress, renderModelTuningMessageProgress } from "./v2/model_tuning_progress.js";
import { isStrategyClarificationMessage as isStrategyClarificationMessageController, renderStrategyClarification as agentMessageStrategyClarificationHtml } from "./v2/strategy_clarification_controller.js";
import { escapeHtml } from "./ui-utils.js";

/** @typedef {Record<string, any>} Message */
/** @typedef {(message: Message) => string} Renderer */
/**
 * @param {{
 *   taskSession: {messages: ReadonlyArray<Message>}, agentMessageDisplay: {repeatCount: (message: Message) => number},
 *   agentVisibleContent: Renderer, agentMessageTablesHtml: Renderer, driverGateMessageIsActionable: (message: Message) => boolean,
 *   agentMessageGateButtonHtml: Renderer, agentMessageGateBodyHtml: ReturnType<typeof import('./agent-gate-content.js').createAgentGateBodyRenderer>,
 *   conversationArtifacts: ReturnType<typeof import('./conversation-artifacts.js').createConversationArtifacts>,
 *   labels: ReturnType<typeof import('./agent-message-labels.js').createAgentMessageLabels>,
 * }} options
 */
export function createAgentMessageRenderer({
  taskSession, agentMessageDisplay, agentVisibleContent, agentMessageTablesHtml,
  driverGateMessageIsActionable, agentMessageGateButtonHtml, agentMessageGateBodyHtml, conversationArtifacts, labels,
}) {
  const { agentStageLabel, agentMessageMetaLabel } = labels;
  const { agentMessageResultDatasetHtml, agentMessageValidationArtifactsHtml, agentMessageReportDownloadHtml } = conversationArtifacts;

  /** @param {Message} message @param {boolean} interactive */
  function agentMessageStrategyClarificationBodyHtml(message, interactive) {
    return agentMessageStrategyClarificationHtml(message, { interactive });
  }

  // B-line: a repair report reads "已撤销" once a later message undoes it, and
  // only the newest still-undoable report keeps its undo button. The full
  // timeline is the source, since incremental pages miss earlier reports.
  function currentRepairTimelineState() {
    const messages = Array.isArray(taskSession.messages)
      ? taskSession.messages
      : [];
    return repairTimelineState(messages);
  }

  /** @param {Message} message @param {unknown} labelStage @param {Record<string, any>} options */
  function agentMessageHtml(message, labelStage = message?.stage, options = {}) {
    message = gateMessageForCurrentTool(message);
    const role = message.role === "user" ? "user" : "assistant";
    const isTuningProgress = role === "assistant"
      && String(message?.metadata?.kind || "") === "tool_progress"
      && Boolean(normalizeModelTuningProgress(message));
    const hasWorkflowError = role === "assistant"
      && hasWorkflowErrorDiagnostic(message?.metadata || {});
    const isStrategyClarification = role === "assistant"
      && !hasWorkflowError
      && isStrategyClarificationMessageController(message);
    // join_c1 turns carry no explicit metadata.kind (backend groups them with
    // "gate" for turn-boundary purposes at turn_handlers.py:612) but are the
    // same needs_confirmation moment — the C1 role-assignment form — so they
    // get the same card treatment.
    const isGate = role === "assistant"
      && !hasWorkflowError
      && (message?.metadata?.kind === "gate" || Boolean(message?.metadata?.join_c1));
    const hasWidget = isGate && driverGateHasWidgetController(message);
    const agentConversationOnly = agentGateUsesConversationOnly(options)
      && !(hasWidget && Boolean(options.isLatestGate));
    const conversationOnly = isGate && agentConversationOnly;
    const className = role === "user"
      ? "agent-message user"
      : `agent-message assistant${isGate ? " has-gate" : ""}${conversationOnly ? " conversation-only-gate" : ""}${isStrategyClarification ? " has-strategy-clarification" : ""}${hasWorkflowError ? " has-workflow-error" : ""}`;
    const streaming = agentMessageIsStreaming(message);
    const thinking = agentMessageIsThinking(message);
    const draftValues = message?.metadata?.draft_values;
    const hasDraftTable = role === "assistant"
      && message?.stage === "word_conclusion_draft"
      && hasReportDraftValues(draftValues)
      && !thinking;
    const displayContent = role === "assistant"
      ? memoryCitationContent(agentVisibleContent(message), message?.metadata || {})
      : agentVisibleContent(message);
    const visibleContent = role === "assistant" && agentGateUsesConversationOnly(options)
      ? normalizeAgentConversationGateContent(displayContent)
      : displayContent;
    const legacyContentHtml = thinking || hasDraftTable
      ? ""
      : formatAgentMessageContent(visibleContent, { markdown: role === "assistant" });
    const contentHtml = thinking
      ? agentThinkingHtml()
      : role === "assistant"
        ? workflowMessageContentHtml(message, () => legacyContentHtml, {
          repairState: message?.metadata?.repair_report ? currentRepairTimelineState() : null,
        })
        : legacyContentHtml;
    const memoryReferencesHtml = role === "assistant"
      ? agentMemoryReferencesHtml(message?.metadata?.memory_references)
      : "";
    // Batch 3b: Agent-mode-only reply guidance travels as structured metadata so
    // the message content stays mode-neutral (marvis/agent/quick_replies.py).
    const replyHint = role === "assistant" && !thinking
      ? String(message?.metadata?.reply_hint || "").trim()
      : "";
    const replyHintHtml = replyHint ? `<p class="agent-reply-hint">${escapeHtml(replyHint)}</p>` : "";
    const messageId = message?.id ? String(message.id) : "";
    // Batch 3a: a regenerated draft supersedes the earlier one, so only the newest
    // revision offers the report entry point (multi-model batches showed two).
    const supersededDraft = hasDraftTable && options.isLatestReportDraft === false;
    const reportDraftHtml = !hasDraftTable
      ? ""
      : supersededDraft
        ? '<p class="report-draft-superseded">这一版报告草稿已被后面的新版本取代。</p>'
        : '<div class="report-draft-slot" data-report-draft-slot></div>';
    const idAttr = messageId ? ` data-agent-message-id="${escapeHtml(messageId)}"` : "";
    const stageAttr = message?.stage
      ? ` data-agent-stage="${escapeHtml(String(message.stage))}"`
      : "";
    const resultAttr = agentMessageIsResult(message) ? ' data-agent-result="true"' : "";
    // D17 (batch 6b): the plan rail's step jumps to its latest message.
    const planStepAttr = planStepMessageAttrs(message?.metadata);
    // VD-2/UX-2: only the latest typed gate (stale-protection identical to manual
    // mode's latestInteractiveScreenMessageId / lastAssistantMessageId) renders
    // its widgets as interactive; earlier gate cards render the same widgets as
    // read-only snapshots so a stale card cannot be actioned against an
    // already-advanced step.
    const interactive = hasWidget
      && Boolean(options.isLatestGate)
      && !conversationOnly
      && driverGateMessageIsActionable(message);
    const clarificationInteractive = !agentConversationOnly && isStrategyClarification
      && Boolean(messageId)
      && messageId === lastAssistantMessageIdController(taskSession.messages);
    const rawBodyHtml = [
      `<div class="agent-message-content${hasDraftTable ? " hidden" : ""}" data-agent-streaming="${streaming ? "true" : "false"}" data-agent-thinking="${thinking ? "true" : "false"}">${contentHtml}</div>`,
      reportDraftHtml,
      isStrategyClarification
        ? agentMessageStrategyClarificationBodyHtml(message, clarificationInteractive)
        : "",
      role === "assistant" && hasWidget
        ? agentMessageGateBodyHtml(message, interactive, { conversationOnly })
        : "",
      role === "assistant" ? renderModelTuningMessageProgress(message) : "",
      role === "assistant" && !hasWidget ? `${agentMessageModelDeliveryHtml(message)}${agentMessageTablesHtml(message)}${agentMessageResultDatasetHtml(message)}${conversationActionCardHtml(message, taskSession.messages)}${agentMessageReportDownloadHtml(message)}${agentMessageValidationArtifactsHtml(message)}` : "",
      role === "assistant" && !conversationOnly ? agentMessageGateButtonHtml(message) : "",
    ].join("");
    const bodyHtml = agentConversationOnly
      && role === "assistant"
      && (isGate || hasWorkflowError || isStrategyClarification)
      ? stripGateButtonsHtml(rawBodyHtml)
      : rawBodyHtml;
    return [
      `<article class="${className}"${idAttr}${stageAttr}${resultAttr}${planStepAttr}${role === "assistant" && !options.hideMeta ? ' data-run-start="true"' : ""}>`,
      // D6: the first message of each consecutive Agent run shows the mascot
      // avatar (data-run-start). Every Agent message carries a face so the
      // 只看结果 filter can show one on a result whose run-start is filtered out;
      // CSS hides the rest. Faces render idle and syncLiveAgentFaces sets the
      // newest run-start live, so a status change never re-renders the messages.
      role === "assistant"
        ? agentFaceHtml(!options.hideMeta ? { face: "idle", label: agentStageLabel(labelStage) } : { face: "idle" })
        : "",
      role === "assistant" && (!options.hideMeta || isTuningProgress) ? agentMessageMetaHtml(agentMessageMetaLabel(message, labelStage), agentStageLabel(labelStage)) : "",
      // Agent prose stays in the normal conversation flow.  Functional widgets
      // inside bodyHtml (ingest notice, C1 table, screening panel, etc.) retain
      // their own visual shells; the entire reply is no longer wrapped in a
      // large coloured gate card.
      bodyHtml,
      agentMessageDisplay.repeatCount(message) > 1
        ? `<span class="agent-message-repeat" data-agent-repeat-count="${agentMessageDisplay.repeatCount(message)}">相同消息 ×${agentMessageDisplay.repeatCount(message)}</span>`
        : "",
      replyHintHtml,
      memoryReferencesHtml,
      "</article>",
    ].join("");
  }

  return agentMessageHtml;
}
