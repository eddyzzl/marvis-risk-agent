// @ts-check
import { normalizeValidationBatchPayload } from "./validation-batch.js";

/** @typedef {ReturnType<typeof import("./task-session.js").createTaskSession>} TaskSession */
/**
 * @param {{
 *   taskSession: TaskSession, reportDraftState: ReturnType<typeof import("./report-draft-state.js").createReportDraftState>,
 *   workbenchTaskId: () => string | null, api: typeof import("./api.js").api,
 *   claimBusy: (action: string, label: string, id: string) => any, releaseBusy: (lease: any) => void,
 *   setActionStatus: (label: string, kind: string, detail?: string) => void, renderAgentConversation: () => void,
 *   pollAgentMessagesUntilSettled: (id: string, request: Promise<void>) => Promise<unknown>,
 *   refreshTasks: () => Promise<unknown>, loadAgentMessages: (id: string) => Promise<unknown>,
 * }} options
 */
export function createReportDraftConfirmation({
  taskSession, reportDraftState, workbenchTaskId, api, claimBusy, releaseBusy, setActionStatus,
  renderAgentConversation, pollAgentMessagesUntilSettled, refreshTasks, loadAgentMessages,
}) {
  const taskRequests = taskSession.requests;

  /** @param {MouseEvent} event */
  function handleReportDraftConfirmClick(event) {
    const button = /** @type {HTMLButtonElement | null} */ (/** @type {Element | null} */ (event.target)?.closest?.("[data-report-draft-confirm]"));
    if (!button || button.disabled) return;
    event.preventDefault();
    void submitVisibleReportDraft(button);
  }

  /** @param {HTMLButtonElement} button */
  async function submitVisibleReportDraft(button) {
    const table = /** @type {HTMLElement | null} */ (button.closest("[data-report-draft-table]"));
    const taskId = table?.dataset.reportDraftTaskId;
    if (!table || !taskId || taskId !== workbenchTaskId() || taskSession.panels.scroll.pendingContentLoadTaskId
      || reportDraftState.isConfirming(taskId)) return;
    const originalLabel = button.textContent;
    button.disabled = true;
    button.textContent = "正在生成报告…";
    reportDraftState.setConfirming([taskId], true);
    const busy = claimBusy("report_confirm", "正在生成报告…", taskId);
    const selection = taskRequests.capture();
    try {
      await reportDraftState.save(taskId);
      const draftPayload = reportDraftState.payload(taskId);
      if (!draftPayload) throw new Error("当前草稿尚未就绪");
      const result = await api(`api/tasks/${encodeURIComponent(taskId)}/agent/report-draft/confirm`, {
        method: "POST",
        body: JSON.stringify(draftPayload),
      });
      reportDraftState.discard(taskId);
      if (!taskRequests.current(selection)) return;
      taskSession.replaceMessages(selection, result?.messages);
      renderAgentConversation();
      await pollAgentMessagesUntilSettled(taskId, Promise.resolve());
      await refreshTasks();
      if (taskRequests.current(selection)) setActionStatus("报告结论已确认，正在生成 Word 和 Excel…", "busy");
    } catch (error) {
      if (!taskRequests.current(selection)) return;
      button.disabled = false;
      button.textContent = originalLabel || "确认并生成报告";
      setActionStatus("确认报告失败", "error", /** @type {Error | null} */ (error)?.message || "");
    } finally {
      reportDraftState.setConfirming([taskId], false);
      releaseBusy(busy);
    }
  }

  /** @param {{parentTaskId?: string}} options */
  async function confirmAllValidationBatchReportDrafts({ parentTaskId } = {}) {
    const parentId = String(parentTaskId || taskSession.taskId || "").trim();
    if (!parentId) return;
    /** @type {Record<string, unknown>} */
    const overrides = {};
    /** @type {string[]} */
    let confirmationTaskIds = [];
    const busy = claimBusy("report_confirm_all", "正在生成全部报告…", parentId);
    if (!busy) return;
    const selection = taskRequests.capture({ includeModel: false });
    try {
      /** @type {{items: {childTaskId: string, status: string, pendingReportDraft: boolean}[]}} */
      const detail = normalizeValidationBatchPayload(await api(`api/validation-batches/${encodeURIComponent(parentId)}`));
      const pendingIds = detail.items.filter((item) => item.pendingReportDraft && !["failed", "cancelled"].includes(item.status)).map((item) => item.childTaskId);
      if (pendingIds.some((id) => reportDraftState.isConfirming(id))) {
        throw new Error("有模型正在确认报告，请等待本次确认完成。");
      }
      confirmationTaskIds = pendingIds;
      reportDraftState.setConfirming(confirmationTaskIds, true);
      await reportDraftState.flush(pendingIds);
      for (const id of pendingIds) {
        const saved = reportDraftState.payload(id);
        if (saved) overrides[id] = saved;
      }
      await api(`api/validation-batches/${encodeURIComponent(parentId)}/report-drafts/confirm-all`, {
        method: "POST",
        body: JSON.stringify({ overrides }),
      });
      pendingIds.forEach((id) => reportDraftState.discard(id));
      if (!taskRequests.current(selection)) return;
      setActionStatus("已确认全部报告草稿，正在生成 Word、Excel 和汇总文档…", "busy");
      const currentChildId = workbenchTaskId();
      if (currentChildId) {
        await loadAgentMessages(currentChildId);
        await pollAgentMessagesUntilSettled(currentChildId, Promise.resolve());
      }
      await refreshTasks();
    } catch (error) {
      if (taskRequests.current(selection)) setActionStatus("全部确认失败", "error", /** @type {Error | null} */ (error)?.message || "");
      throw error;
    } finally {
      reportDraftState.setConfirming(confirmationTaskIds, false);
      releaseBusy(busy);
    }
  }

  return { handleReportDraftConfirmClick, submitVisibleReportDraft, confirmAllValidationBatchReportDrafts };
}
