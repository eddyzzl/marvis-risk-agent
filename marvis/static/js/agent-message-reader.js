// @ts-check
import { agentRerunMessageFingerprint } from "./agent-conversation-view.js";
import { latestPendingReportDraftMessageId } from "./report-draft-table.js";

/** @typedef {{id?: string, metadata?: {optimistic?: boolean, streaming?: boolean}}} AgentMessage */
/**
 * Applies message reads only to the selected workbench visit.
 * @param {{
 *   api: typeof import('./api.js').api, taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>,
 *   taskInitialRerunIds: Map<string, Set<string>>, workbenchTaskId: () => string | null,
 *   isWorkbenchTaskId: (id: string) => boolean, findTaskInCache: (id: string | null) => object | null,
 *   selectedTaskIsAgentMode: (task: object | null) => boolean, taskUsesPlanRail: (task: object | null) => boolean,
 *   renderAgentConversation: () => void,
 * }} options
 */
export function createAgentMessageReader({
  api, taskSession, taskInitialRerunIds, workbenchTaskId, isWorkbenchTaskId, findTaskInCache,
  selectedTaskIsAgentMode, taskUsesPlanRail, renderAgentConversation,
}) {
  const taskRequests = taskSession.requests;

  /** @param {object[]} nextMessages */
  function shouldPreserveOptimisticAgentMessages(nextMessages = []) {
    const optimisticCount = taskSession.messages.filter((message) => message?.metadata?.optimistic).length;
    return optimisticCount > 0 && nextMessages.length < taskSession.messages.length;
  }

  function agentMessageCanPollIncrementally({ preserveOptimistic = false } = {}) {
    if (preserveOptimistic || !taskSession.messages.length) return false;
    if (latestPendingReportDraftMessageId(taskSession.messages)) return false;
    return !taskSession.messages.some((message) => message?.metadata?.optimistic || message?.metadata?.streaming);
  }

  /** @param {AgentMessage[]} nextMessages */
  function mergeIncrementalAgentMessages(nextMessages = []) {
    if (!nextMessages.length) return false;
    const seen = new Set(taskSession.messages.map((message) => message.id).filter(Boolean));
    const additions = nextMessages.filter((message) => !seen.has(message.id));
    if (!additions.length) return false;
    taskSession.appendMessages(taskRequests.capture(), additions);
    return true;
  }

  /** @param {string | null} taskId */
  async function loadAgentMessages(taskId = workbenchTaskId(), { preserveOptimistic = false } = {}) {
    if (taskId && !isWorkbenchTaskId(taskId)) return;
    const messageTask = (
      (taskId === taskSession.modelId && taskSession.model)
      || findTaskInCache(taskId)
      || taskSession.task
    );
    // Driver tasks have a conversation in manual mode too (controls, no LLM).
    const hasConversation = selectedTaskIsAgentMode(messageTask) || taskUsesPlanRail(messageTask);
    if (!taskId || !hasConversation) {
      taskSession.replaceMessages(taskRequests.capture(), []);
      renderAgentConversation();
      return;
    }
    const useIncremental = agentMessageCanPollIncrementally({ preserveOptimistic });
    const lastMessageId = useIncremental ? taskSession.messages[taskSession.messages.length - 1]?.id : "";
    const suffix = lastMessageId ? `?after_id=${encodeURIComponent(lastMessageId)}` : "";
    const request = taskRequests.begin("messages", { operation: "agent" });
    try {
      const payload = await api(`api/tasks/${taskId}/agent/messages${suffix}`, { signal: request.signal });
      if (!taskRequests.accepts(request) || !isWorkbenchTaskId(taskId)) return;
      /** @type {AgentMessage[]} */
      const nextMessages = payload.messages || [];
      if (!taskSession.messages.length) {
        // Loading history cannot reconstruct the evidence of past reruns. Only
        // newly observed triggers may freeze the live result the user just saw.
        const initialIds = taskInitialRerunIds.get(taskId) || new Set();
        for (const message of nextMessages) {
          if (agentRerunMessageFingerprint(message)) initialIds.add(String(message.id || ""));
        }
        taskInitialRerunIds.set(taskId, initialIds);
      }
      if (payload.incremental) {
        if (mergeIncrementalAgentMessages(nextMessages)) renderAgentConversation();
        return;
      }
      if (preserveOptimistic && shouldPreserveOptimisticAgentMessages(nextMessages)) {
        // Keep local messages while refreshing matching server metadata (for
        // example labels returned after the UI language changes).
        const nextById = new Map(nextMessages.filter((message) => message.id).map((message) => [message.id, message]));
        const existingIds = new Set(taskSession.messages.map((message) => message.id).filter(Boolean));
        const merged = taskSession.messages.map((message) => nextById.get(message.id) || message);
        merged.push(...nextMessages.filter((message) => !message.id || !existingIds.has(message.id)));
        taskSession.replaceMessages(request, merged, taskId);
        renderAgentConversation();
        return;
      }
      taskSession.replaceMessages(request, nextMessages, taskId);
      renderAgentConversation();
    } catch (error) {
      if (taskRequests.accepts(request)) throw error;
    } finally {
      taskRequests.finish(request);
    }
  }

  return { loadAgentMessages };
}
