// @ts-check
import { normalizeValidationBatchPayload, usesAgentValidationWorkbench } from "./validation-batch.js";

/**
 * Owns the ordered, single-flight Agent review of the selected validation batch.
 * @param {{
 *   taskSession: {task: object | null, taskId: string | null},
 *   api: (path: string) => Promise<any>,
 *   composerPreferences: {acceptanceMode: string},
 *   renderAgentAcceptanceModePreference: () => void,
 *   validationBatchPanelController: {
 *     selectTask: (task: object | null, options: {force: boolean}) => Promise<unknown>,
 *     selectChild: (id: string) => unknown
 *   },
 *   llmSettingsController: {settings: {enabled_models?: unknown[]}},
 *   loadLLMSettings: (options: {silent: boolean}) => Promise<unknown>,
 *   setActionStatus: (text: string, tone: string, detail?: string) => void,
 *   applyProjectedValidationChild: (id: string, options: {force: boolean}) => Promise<unknown>,
 *   waitForAgentValidation: (id: string) => Promise<unknown>,
 *   dispatchAgentValidation: (id: string) => Promise<{status?: string} | undefined>,
 *   renderEmptyConversationAction: () => void
 * }} options
 */
export function createValidationBatchAutoRun({
  taskSession, api, composerPreferences, renderAgentAcceptanceModePreference, validationBatchPanelController,
  llmSettingsController, loadLLMSettings, setActionStatus, applyProjectedValidationChild,
  waitForAgentValidation, dispatchAgentValidation, renderEmptyConversationAction,
}) {
  let agentBatchAutoRunGeneration = 0;
  /** @type {Promise<void> | null} */
  let agentBatchAutoRunPromise = null;

  function invalidateAgentBatchAutoRun() {
    agentBatchAutoRunGeneration += 1;
  }

  function maybeResumeAgentValidationBatch() {
    if (!usesAgentValidationWorkbench(taskSession.task)) return;
    void continueAgentValidationBatch();
  }

  /** @param {{status?: string} | null} task */
  function agentBatchChildIsTerminal(task) {
    return ["succeeded", "failed", "cancelled"].includes(
      String(task?.status || "").toLowerCase(),
    );
  }

  /** @param {ReturnType<typeof normalizeValidationBatchPayload>} payload */
  function agentBatchAutoRunIsFinished(payload) {
    const parentStatus = String(payload?.status || "").toLowerCase();
    if (["completed", "succeeded", "failed", "cancelled"].includes(parentStatus)) {
      return true;
    }
    /** @type {Array<{status?: string, reportComplete?: boolean}>} */
    const items = payload?.items || [];
    if (!items.length) return true;
    return items.every((item) => {
      const status = String(item.status || "").toLowerCase();
      if (["succeeded", "failed", "cancelled"].includes(status)) return true;
      return status === "review_required" && Boolean(item.reportComplete);
    });
  }

  /** @param {string} childId */
  async function agentBatchChildNeedsInputConfirmation(childId) {
    try {
      const record = await api(
        `/api/tasks/${encodeURIComponent(childId)}/validation-input-contract`,
      );
      return record?.status === "pending_confirmation" || record?.status === "blocked";
    } catch (_error) {
      return false;
    }
  }

  async function continueAgentValidationBatch({ resumeChildId = "" } = {}) {
    if (!usesAgentValidationWorkbench(taskSession.task)) return;
    if (agentBatchAutoRunPromise) return agentBatchAutoRunPromise;
    const run = runContinueAgentValidationBatch({ resumeChildId });
    const tracked = run.finally(() => {
      if (agentBatchAutoRunPromise === tracked) agentBatchAutoRunPromise = null;
      renderEmptyConversationAction();
    });
    agentBatchAutoRunPromise = tracked;
    return agentBatchAutoRunPromise;
  }

  async function runContinueAgentValidationBatch({ resumeChildId = "" } = {}) {
    const generation = agentBatchAutoRunGeneration;
    const parentId = taskSession.taskId;
    if (!parentId || !usesAgentValidationWorkbench(taskSession.task)) return;
    composerPreferences.acceptanceMode = "auto_accept";
    renderAgentAcceptanceModePreference();
    let payload;
    try {
      await validationBatchPanelController.selectTask(taskSession.task, { force: true });
      const raw = await api(`api/validation-batches/${encodeURIComponent(parentId)}`);
      payload = normalizeValidationBatchPayload(raw, parentId);
    } catch (error) {
      setActionStatus("读取多模型任务失败，无法自动审查。", "error", /** @type {{message?: string} | null} */ (error)?.message || "");
      return;
    }
    if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
    if (agentBatchAutoRunIsFinished(payload)) return;
    if (!llmSettingsController.settings.enabled_models?.length) {
      await loadLLMSettings({ silent: true });
      if (!llmSettingsController.settings.enabled_models?.length) {
        setActionStatus("待配置大模型", "info", "请在对话输入区配置大模型后继续自动审查。草稿仍可编辑和确认。");
        return;
      }
    }
    const items = [...(payload.items || [])].sort((left, right) => left.ordinal - right.ordinal);
    const resumeId = String(resumeChildId || "").trim();
    let seenResume = !resumeId;
    setActionStatus("正在按自动审查逐个执行模型验证…", "busy");
    for (const item of items) {
      if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
      const childId = item.childTaskId;
      if (!childId) continue;
      if (item.pendingReportDraft) continue;
      if (!seenResume) {
        if (childId === resumeId) seenResume = true;
        else continue;
      }
      let child;
      try {
        child = await api(`api/tasks/${encodeURIComponent(childId)}`);
      } catch (error) {
        setActionStatus(
          `${item.modelName || "当前模型"}读取失败，自动审查已停下。`,
          "error",
          /** @type {{message?: string} | null} */ (error)?.message || "",
        );
        return;
      }
      if (agentBatchChildIsTerminal(child)) continue;
      validationBatchPanelController.selectChild(childId);
      await applyProjectedValidationChild(childId, { force: true });
      if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
      const modelLabel = [item.modelName, item.modelVersion].filter(Boolean).join(" · ")
        || "当前模型";
      setActionStatus(`正在自动审查：${modelLabel}`, "busy");
      if (child.active_job_kind) {
        await waitForAgentValidation(childId);
      } else {
        const result = await dispatchAgentValidation(childId);
        if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
        if (result?.status === "awaiting_confirmation") {
          setActionStatus(
            `${modelLabel}字段有歧义，请确认后再继续自动审查。`,
            "success",
          );
          return;
        }
      }
      if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
      let latest = child;
      try {
        latest = await api(`api/tasks/${encodeURIComponent(childId)}`);
      } catch (_error) {
        latest = child;
      }
      if (
        !agentBatchChildIsTerminal(latest)
        && await agentBatchChildNeedsInputConfirmation(childId)
      ) {
        setActionStatus(
          `${modelLabel}字段有歧义，请确认后再继续自动审查。`,
          "success",
        );
        return;
      }
      try {
        await validationBatchPanelController.selectTask(taskSession.task, { force: true });
      } catch (_error) {
        // Switcher refresh is presentational.
      }
    }
    if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
    setActionStatus("自动审查已完成全部模型。", "success");
  }

  return {
    invalidateAgentBatchAutoRun,
    maybeResumeAgentValidationBatch,
    continueAgentValidationBatch,
    get running() { return Boolean(agentBatchAutoRunPromise); },
  };
}
