// @ts-check
import { agentFrozenSnapshotsByTriggerId, agentRerunMessageFingerprint, agentTimelineStageDefinitions } from "./agent-conversation-view.js";
import { appendAgentTimeline as appendAgentTimelineDom, removeAgentTimelineBuckets as removeAgentTimelineBucketsDom,
  renderAgentTimeline as renderAgentTimelineDom, restoreResultScrollDefaultOrder as restoreResultScrollDefaultOrderDom } from "./agent-conversation-mount.js";
import { createFrozenEvidenceCard as createAgentFrozenSnapshotElement } from "./agent-evidence-presentation.js";

export function agentPersistentTimelineElementIds() {
  return [
    "batchOverviewPanel",
    "scanSection",
    "notebookSection",
    "metricSection",
    "reportSection",
    "agentConversationPanel",
    "planRetryPanel",
    "planDriverActions",
  ];
}

/**
 * @param {{
 *   $:(id:string)=>HTMLElement | null, taskSession:ReturnType<typeof import("./task-session.js").createTaskSession>,
 *   workbenchTaskId:()=>string | null, selectedTaskIsAgentMode:()=>boolean, usesPmmlScoringWorkflow:()=>boolean,
 *   taskInitialRerunIds:Map<string,Set<string>>, parkReportDraftCard:()=>void, updateAgentReportSectionVisibility:()=>void,
 *   agentStageLabel:(stage:string)=>string, agentMessageHtml:(message:object,labelStage:string,options:object)=>string
 * }} options
 */
export function createAgentEvidenceTimeline({
  $, taskSession, workbenchTaskId, selectedTaskIsAgentMode, usesPmmlScoringWorkflow, taskInitialRerunIds,
  parkReportDraftCard, updateAgentReportSectionVisibility, agentStageLabel, agentMessageHtml,
}) {
  // Per-task snapshots capture the live evidence once when a new rerun arrives.
  // Later renders keep that HTML with its trigger as optimistic messages settle.
  /** @type {Map<string, {triggerMessageId:string, triggerFingerprint:string, triggerOptimistic:boolean,
   * previousMessageId:string, stage:string, sectionId:string, contentId:string, label:string,
   * contentClassName:string, contentHtml:string, expanded:boolean}[]>} */
  const taskFrozenSectionSnapshots = new Map();

  /** @param {string} stage */
  function agentFrozenStageConfig(stage) {
    if (stage === "scan") {
      return {
        sectionId: "scanSection",
        contentId: "scanSummary",
        label: "材料识别（历史）",
      };
    }
    if (stage === "reproducibility") {
      const pmmlScoring = usesPmmlScoringWorkflow();
      return {
        sectionId: "notebookSection",
        contentId: "reproducibilitySummary",
        label: pmmlScoring ? "PMML打分测试（历史）" : "分数一致性（历史）",
      };
    }
    if (stage === "metrics") {
      return {
        sectionId: "metricSection",
        contentId: "metricPreview",
        label: "指标概览（历史）",
      };
    }
    return null;
  }

  function freezeAgentSectionSnapshotsForReruns() {
    const taskId = workbenchTaskId();
    if (!taskId || !selectedTaskIsAgentMode()) return;
    const stored = taskFrozenSectionSnapshots.get(taskId) || [];
    // Resolve an optimistic replacement before deciding which triggers are new.
    agentFrozenSnapshotsByTriggerId({
      selectedTaskId: taskId, taskFrozenSectionSnapshots, agentMessages: taskSession.messages,
    });
    const frozenIds = new Set(stored.map(entry => entry.triggerMessageId));
    const initialIds = taskInitialRerunIds.get(taskId) || new Set();
    for (const [index, message] of taskSession.messages.entries()) {
      const fingerprint = agentRerunMessageFingerprint(message);
      if (!fingerprint) continue;
      const stage = message?.metadata?.target_stage;
      const config = agentFrozenStageConfig(stage);
      const messageId = String(message?.id || "");
      if (!config || !messageId || frozenIds.has(messageId) || initialIds.has(messageId)) continue;
      const contentNode = $(config.contentId);
      if (!contentNode || contentNode.classList.contains("empty") || !contentNode.innerHTML.trim()) continue;
      const section = $(config.sectionId);
      const count = stage === "scan" ? section?.dataset.materialCount : undefined;
      stored.push({
        triggerMessageId: messageId,
        triggerFingerprint: fingerprint,
        triggerOptimistic: Boolean(message.metadata?.optimistic),
        previousMessageId: String(taskSession.messages[index - 1]?.id || ""),
        stage,
        sectionId: config.sectionId,
        contentId: config.contentId,
        label: count !== undefined ? `材料识别（历史） · ${count} 个文件` : config.label,
        contentClassName: contentNode.className || "",
        contentHtml: contentNode.innerHTML,
        expanded: false,
      });
      frozenIds.add(messageId);
    }
    if (stored.length) taskFrozenSectionSnapshots.set(taskId, stored);
  }

  function restoreResultScrollDefaultOrder() {
    // Clearing the timeline destroys the message buckets; the report card that
    // may sit in one of them is parked first (batch 6a).
    parkReportDraftCard();
    restoreResultScrollDefaultOrderDom({
      getElementById: $,
      persistentElementIds: agentPersistentTimelineElementIds(),
    });
  }

  function clearAgentStageMessages() {
    const stageMessageIds = [
      "agentScanLeadMessages",
      "agentScanBeforeMessages",
      "agentScanMessages",
      "agentReproducibilityLeadMessages",
      "agentReproducibilityMessages",
      "agentMetricLeadMessages",
      "agentMetricMessages",
      "agentReportLeadMessages",
      "agentReportMessages",
    ];
    for (const targetId of stageMessageIds) {
      const target = $(targetId);
      if (!target) continue;
      target.innerHTML = "";
      target.classList.add("hidden");
    }
    updateAgentReportSectionVisibility();
  }

  function removeAgentTimelineBuckets() {
    parkReportDraftCard();
    removeAgentTimelineBucketsDom(document);
  }

  function agentTimelineVisibleStages() {
    return agentTimelineStageDefinitions()
      .filter(({ sectionId }) => {
        const section = $(sectionId);
        return section && !section.classList.contains("hidden")
          && !section.classList.contains("agent-evidence-awaiting-only")
          && section.getAttribute("aria-hidden") !== "true";
      })
      .map(({ stage }) => stage);
  }

  function agentTimelineDependencies() {
    return {
      getElementById: $,
      visibleStages: agentTimelineVisibleStages(),
      selectedTaskId: workbenchTaskId(),
      taskFrozenSectionSnapshots,
      agentMessages: taskSession.messages,
      createFrozenSnapshotElement: createAgentFrozenSnapshotElement,
      persistentElementIds: agentPersistentTimelineElementIds(),
      agentStageLabel,
      // Agent mode keeps natural-language chat, while agentMessageHtml promotes
      // only the latest typed gate to an interactive control. Historical gates
      // remain conversation-only evidence so stale actions cannot be replayed.
      /** @param {object} message @param {string} labelStage @param {object} options */
      agentMessageHtml: (message, labelStage, options = {}) => agentMessageHtml(
        message,
        labelStage,
        { ...options, conversationOnly: true },
      ),
    };
  }

  /** @param {object[]} messages */
  function renderAgentTimeline(messages = []) {
    renderAgentTimelineDom(messages, agentTimelineDependencies());
  }

  /** @param {object[]} messages @param {object[]} previous */
  function appendAgentTimeline(messages, previous) {
    return appendAgentTimelineDom(messages, previous, agentTimelineDependencies());
  }

  return {
    freezeAgentSectionSnapshotsForReruns, restoreResultScrollDefaultOrder, clearAgentStageMessages, removeAgentTimelineBuckets,
    agentTimelineVisibleStages, renderAgentTimeline, appendAgentTimeline,
    snapshotsForTask: (/** @type {string | null} */ id) => id ? taskFrozenSectionSnapshots.get(id) || [] : [],
  };
}
