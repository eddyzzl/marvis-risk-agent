// @ts-check
import { collectReportDraftValues, hasReportDraftValues, latestPendingReportDraftMessageId, reportDraftCardHtml, reportDraftFeedbackHtml, reportDraftPreviewHtml } from "./report-draft-table.js";
import { createReportDraftState } from "./report-draft-state.js";

/** @typedef {HTMLInputElement | HTMLTextAreaElement} DraftField */

/**
 * @param {{
 *   taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>,
 *   api: typeof import("./api.js").api, $: typeof import("./ui-utils.js").$,
 *   workbenchTask: () => {task_type?: string, model_name?: string} | null,
 *   workbenchTaskId: () => string | null, selectedTaskIsAgentMode: () => boolean
 * }} options
 */
export function createReportDraftWorkspace({ $, api, taskSession, workbenchTask, workbenchTaskId, selectedTaskIsAgentMode }) {
  const reportDraftState = createReportDraftState({ api, onChange: updateReportDraftSaveStatus });
  // D13 (batch 6a): the report draft is a card in the conversation, and 展开全文
  // opens that same element as an editing layer over the conversation, so there
  // is one editor for one edit buffer. Its open/owner/signature state is
  // taskSession.panels.reportDraft.

  /** @param {Element | null} panel @returns {DraftField[]} */
  function draftFields(panel) {
    return Array.from(/** @type {NodeListOf<DraftField> | undefined} */ (panel?.querySelectorAll("[data-report-draft-key]")) || []);
  }

  /** @param {string | null} taskId @param {Record<string, any>} entry */
  function updateReportDraftSaveStatus(taskId, entry) {
    if (taskId !== workbenchTaskId()) return;
    const panel = $("reportDraftWorkspace");
    const status = panel?.querySelector("[data-report-draft-save-status]");
    if (status) status.textContent = entry.confirming ? "正在确认报告 · 编辑已暂停" : entry.status;
    const feedback = panel?.querySelector("[data-report-draft-feedback]");
    if (feedback) feedback.innerHTML = reportDraftFeedbackHtml(entry);
    const confirm = /** @type {HTMLButtonElement | null | undefined} */ (panel?.querySelector("[data-report-draft-confirm]"));
    if (confirm) confirm.disabled = Boolean(entry.conflict || entry.pending || entry.confirming);
    draftFields(panel).forEach((field) => { field.readOnly = Boolean(entry.confirming); });
    panel?.querySelectorAll("[data-report-draft-save], [data-report-draft-revise], [data-report-draft-resolve]").forEach((button) => { /** @type {HTMLButtonElement} */ (button).disabled = Boolean(entry.confirming); });
  }

  // restoreFocus: a user open/close (button, Esc) moves focus; a close forced by
  // a task or model switch leaves focus where the user put it.
  /** @param {boolean} open */
  function setReportDraftExpanded(open, { restoreFocus = false } = {}) {
    const panel = $("reportDraftWorkspace");
    const next = Boolean(open) && panel !== null && !panel.hidden;
    if (next === taskSession.panels.reportDraft.expanded && panel?.classList.contains("is-expanded") === next) return;
    taskSession.panels.reportDraft.expanded = next;
    if (!panel) return;
    panel.classList.toggle("is-expanded", next);
    $("resultWorkspace")?.classList.toggle("report-layer-open", next);
    const expand = /** @type {HTMLButtonElement | null} */ (panel.querySelector("[data-report-draft-expand]"));
    if (expand) {
      expand.textContent = next ? "收起" : "展开全文";
      expand.setAttribute("aria-expanded", String(next));
    }
    if (next) {
      setReportCardMoreOpen(panel, true);
      panel.querySelectorAll(".report-card-row.is-editing").forEach((row) => row.classList.remove("is-editing"));
    } else {
      refreshReportCardPreviews(panel);
    }
    placeReportDraftCard();
    if (!restoreFocus) return;
    if (next) /** @type {DraftField | null} */ (panel.querySelector("[data-report-draft-key]"))?.focus({ preventScroll: true });
    else /** @type {HTMLButtonElement | null} */ (panel.querySelector("[data-report-draft-expand]"))?.focus({ preventScroll: true });
  }

  /** @param {Element | null} panel @param {boolean} open */
  function setReportCardMoreOpen(panel, open) {
    const more = /** @type {HTMLElement | null | undefined} */ (panel?.querySelector("[data-report-card-more]"));
    if (more) more.hidden = !open;
    panel?.querySelector("[data-report-card-more-toggle]")?.setAttribute("aria-expanded", String(open));
  }

  /** @param {Element | null} panel */
  function refreshReportCardPreviews(panel) {
    panel?.querySelectorAll("[data-report-card-row]").forEach((row) => {
      const field = /** @type {DraftField | null} */ (row.querySelector("[data-report-draft-key]"));
      const preview = row.querySelector("[data-report-card-preview]");
      if (!field || !preview) return;
      preview.innerHTML = reportDraftPreviewHtml(field.value);
      row.toggleAttribute("data-empty", !String(field.value || "").trim());
    });
  }

  /** @param {Element | null} row */
  function beginReportCardEdit(row) {
    if (!row || taskSession.panels.reportDraft.expanded) return;
    row.classList.add("is-editing");
    const field = /** @type {DraftField | null} */ (row.querySelector("[data-report-draft-key]"));
    if (!field) return;
    field.focus();
    const end = String(field.value || "").length;
    field.setSelectionRange?.(end, end);
  }

  /** @param {Element | null} row */
  function endReportCardEdit(row) {
    if (!row?.classList.contains("is-editing")) return;
    row.classList.remove("is-editing");
    refreshReportCardPreviews(row.closest("[data-report-draft-table]"));
  }

  // Parked beside the conversation while the timeline is rebuilt (rebuilding
  // clears the message buckets), then slotted back under the latest draft
  // message; an edit in progress keeps its caret.
  // Moving a focused field blurs it (except with moveBefore). While the card
  // moves, the blur is not "leaving the field": the focused field, its caret and
  // the open item are remembered and restored once the card is back in place.
  let reportCardRelocating = false;
  /** @type {{key: string, selector: string, selection: [number, number | null] | null, editingRow: string} | null} */
  let reportCardFocusMemo = null;

  /** @param {HTMLElement} panel */
  function rememberReportCardFocus(panel) {
    const active = /** @type {DraftField | null} */ (document.activeElement);
    if (!active || !panel.contains(active) || active === panel) return;
    reportCardFocusMemo = {
      key: active.dataset?.reportDraftKey || "",
      selector: active.matches?.("[data-report-draft-expand]") ? "[data-report-draft-expand]" : "",
      selection: typeof active.selectionStart === "number" ? [active.selectionStart, active.selectionEnd] : null,
      editingRow: /** @type {HTMLElement | null} */ (active.closest(".report-card-row.is-editing"))?.dataset.reportCardRow || "",
    };
  }

  /** @param {HTMLElement} panel @param {Element} parent @param {Node | null} before */
  function moveReportCard(panel, parent, before = null) {
    reportCardRelocating = true;
    try {
      if (typeof parent.moveBefore === "function" && panel.isConnected && parent.isConnected) {
        parent.moveBefore(panel, before);
      } else {
        parent.insertBefore(panel, before);
      }
    } finally {
      reportCardRelocating = false;
    }
  }

  /** @param {HTMLElement} panel */
  function restoreReportCardFocus(panel) {
    const memo = reportCardFocusMemo;
    reportCardFocusMemo = null;
    if (!memo || !panel.isConnected) return;
    const row = memo.editingRow
      ? panel.querySelector(`[data-report-card-row="${CSS.escape(memo.editingRow)}"]`)
      : null;
    row?.classList.add("is-editing");
    const target = memo.key
      ? /** @type {DraftField | null} */ (panel.querySelector(`[data-report-draft-key="${CSS.escape(memo.key)}"]`))
      : memo.selector ? /** @type {HTMLButtonElement | null} */ (panel.querySelector(memo.selector)) : null;
    if (!target || document.activeElement === target) return;
    target.focus({ preventScroll: true });
    if (memo.selection) /** @type {DraftField} */ (target).setSelectionRange?.(memo.selection[0], memo.selection[1]);
  }

  function parkReportDraftCard() {
    const panel = $("reportDraftWorkspace");
    const home = $("resultWorkspace");
    if (!panel || !home || taskSession.panels.reportDraft.expanded || panel.parentElement === home) return;
    rememberReportCardFocus(panel);
    moveReportCard(panel, home, $("resultScrollContent"));
  }

  function placeReportDraftCard() {
    const panel = $("reportDraftWorkspace");
    if (!panel) return;
    const home = $("resultWorkspace");
    const slot = $("resultScrollContent")?.querySelector("[data-report-draft-slot]");
    const target = taskSession.panels.reportDraft.expanded ? home : !panel.hidden && slot ? slot : home;
    if (target && panel.parentElement !== target) {
      if (!reportCardFocusMemo) rememberReportCardFocus(panel);
      if (target === home) moveReportCard(panel, target, $("resultScrollContent"));
      else moveReportCard(panel, target, null);
    }
    restoreReportCardFocus(panel);
  }

  function renderReportDraftWorkspace({ force = false } = {}) {
    const enabled = workbenchTask()?.task_type === "validation" && selectedTaskIsAgentMode();
    const panel = $("reportDraftWorkspace");
    if (!panel) return;
    if (!enabled) {
      taskSession.panels.reportDraft.cardTaskId = "";
      if (taskSession.panels.reportDraft.expanded) setReportDraftExpanded(false);
      panel.hidden = true;
      return;
    }
    const taskId = /** @type {string} */ (workbenchTaskId());
    const taskMessages = taskSession.messages.filter((item) => !item.task_id || item.task_id === taskId);
    const pendingId = latestPendingReportDraftMessageId(taskMessages);
    const message = [...taskMessages].reverse().find((item) => item.stage === "word_conclusion_draft" && hasReportDraftValues(item.metadata?.draft_values));
    const cached = reportDraftState.get(taskId);
    const pending = Boolean(message && message.id === pendingId);
    const latestReportEvent = [...taskMessages].reverse().find((item) =>
      ["word_conclusion_draft", "word_conclusion_confirmed"].includes(item.stage));
    // Another window may confirm a draft while this window still has edits.
    // Keep those edits reachable, with confirmation disabled, until copied or redrafted.
    const retained = !pending && cached?.dirty;
    const editable = pending || retained;
    const entry = pending ? reportDraftState.receive(taskId, message) : retained ? cached : null;
    // Evidence renders before messages load during a model switch. Missing messages
    // are a loading state; only an explicit confirmation can retire local edits.
    if (retained && latestReportEvent?.stage === "word_conclusion_confirmed") {
      entry.conflict = { unavailable: true };
      entry.status = "草稿已确认或撤回 · 当前修改仍保留";
    }
    const values = entry?.values || message?.metadata?.draft_values || {};
    if (taskSession.panels.reportDraft.cardTaskId !== taskId) {
      taskSession.panels.reportDraft.cardTaskId = taskId;
      if (taskSession.panels.reportDraft.expanded) setReportDraftExpanded(false);
    }
    // No draft yet: there is no card (the conversation shows the progress).
    panel.hidden = !message;
    const signature = JSON.stringify([taskId, message?.id, editable, entry?.messageId, entry?.revision]);
    if (force || signature !== taskSession.panels.reportDraft.renderedSignature) {
      const title = workbenchTask()?.model_name || "当前模型";
      panel.innerHTML = message
        ? reportDraftCardHtml(values, {
          editable,
          taskId,
          state: entry,
          title,
          expanded: taskSession.panels.reportDraft.expanded,
          revision: entry?.revision ?? message.metadata.report_revision,
          messageId: entry?.messageId || message.id,
        })
        : "";
      taskSession.panels.reportDraft.renderedSignature = signature;
    }
    if (entry) updateReportDraftSaveStatus(taskId, entry);
    if (entry && !entry.dirty && !entry.pending) {
      let changed = false;
      draftFields(panel).forEach((field) => {
        const value = String(entry.values[/** @type {string} */ (field.dataset.reportDraftKey)] || "");
        if (field.value !== value) {
          field.value = value;
          changed = true;
        }
      });
      if (changed) refreshReportCardPreviews(panel);
    }
  }

  function bind() {
    document.addEventListener("input", (event) => {
      const target = /** @type {HTMLElement | null} */ (event.target);
      const field = target?.closest?.("[data-report-draft-key]");
      const table = /** @type {HTMLElement | null | undefined} */ (field?.closest("[data-report-draft-table]"));
      if (table) reportDraftState.edit(table.dataset.reportDraftTaskId, collectReportDraftValues(table));
    });
    document.addEventListener("click", (event) => {
      const target = /** @type {HTMLElement | null} */ (event.target);
      const expand = target?.closest?.("[data-report-draft-expand]");
      if (expand) setReportDraftExpanded(!taskSession.panels.reportDraft.expanded, { restoreFocus: true });
      const more = target?.closest?.("[data-report-card-more-toggle]");
      if (more) setReportCardMoreOpen(more.closest("[data-report-draft-table]"), more.getAttribute("aria-expanded") !== "true");
      const preview = target?.closest?.("[data-report-card-preview]");
      if (preview && !target?.closest("a")) beginReportCardEdit(preview.closest("[data-report-card-row]"));
      const save = target?.closest?.("[data-report-draft-save]");
      if (save) void reportDraftState.save(workbenchTaskId()).catch(() => {});
      const resolution = /** @type {HTMLButtonElement | null | undefined} */ (target?.closest?.("[data-report-draft-resolve]"));
      if (resolution) {
        reportDraftState.resolve(workbenchTaskId(), resolution.dataset.reportDraftResolve);
        renderReportDraftWorkspace({ force: true });
      }
      const revise = /** @type {HTMLButtonElement | null | undefined} */ (target?.closest?.("[data-report-draft-revise]"));
      if (revise) {
        setReportDraftExpanded(false);
        const input = /** @type {HTMLTextAreaElement} */ ($("agentComposerInput"));
        input.value = `请根据当前证据修订当前模型报告的「${revise.dataset.reportDraftRevise}」：`;
        input.focus();
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });
    document.addEventListener("keydown", (event) => {
      const target = /** @type {HTMLElement | null} */ (event.target);
      const inReport = Boolean(target?.closest?.("#reportDraftWorkspace"));
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s"
        && workbenchTask()?.task_type === "validation" && selectedTaskIsAgentMode()
        && (inReport || taskSession.panels.reportDraft.expanded)) {
        event.preventDefault();
        void reportDraftState.save(workbenchTaskId()).catch(() => {});
        return;
      }
      const preview = target?.closest?.("[data-report-card-preview]");
      if (preview && ["Enter", " "].includes(event.key)) {
        event.preventDefault();
        beginReportCardEdit(preview.closest("[data-report-card-row]"));
        return;
      }
    });
    // Esc runs before the Inspector's own Escape handler (capture), and is left
    // alone while an IME candidate is open.
    document.addEventListener("keydown", (event) => {
      const target = /** @type {HTMLElement | null} */ (event.target);
      if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;
      const row = target?.closest?.(".report-card-row.is-editing");
      const inspector = $("taskInspector");
      const inspectorOpen = inspector && !inspector.hidden;
      if (row) {
        endReportCardEdit(row);
        /** @type {HTMLElement | null} */ (row.querySelector("[data-report-card-preview]"))?.focus();
      } else if (taskSession.panels.reportDraft.expanded && (target?.closest?.("#reportDraftWorkspace") || !inspectorOpen)) {
        setReportDraftExpanded(false, { restoreFocus: true });
      } else {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
    }, true);
    document.addEventListener("focusout", (event) => {
      const target = /** @type {HTMLElement | null} */ (event.target);
      if (reportCardRelocating) return;
      const row = target?.closest?.(".report-card-row.is-editing");
      if (row && !row.contains(/** @type {Node | null} */ (event.relatedTarget))) endReportCardEdit(row);
    });
    window.addEventListener("beforeunload", (event) => {
      if (reportDraftState.hasUnsaved()) { event.preventDefault(); event.returnValue = ""; }
    });
  }

  return { reportDraftState, renderReportDraftWorkspace, parkReportDraftCard, placeReportDraftCard, setReportDraftExpanded, bind };
}
