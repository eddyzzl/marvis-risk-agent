// @ts-check
import {
  loadResultScrollPositions as loadStoredResultScrollPositions,
  persistResultScrollPositions as persistStoredResultScrollPositions,
} from "./task-workspace-state.js";

// Follow-mode state machine: the typewriter only pulls the viewport to the
// bottom while agentAutoScrollFollows is true. recomputeAgentAutoScrollFollow
// runs on scroll events that arrive within AGENT_USER_SCROLL_INPUT_WINDOW_MS
// of a real wheel/touch — programmatic scrollTo() calls (typewriter snap-to-
// bottom, saved-position restore) reach the handler with no recent input, so
// they leave the flag alone and cannot override a still-fresh user scroll-up.
const AGENT_AUTO_SCROLL_BOTTOM_TOLERANCE_PX = 2;
const AGENT_USER_SCROLL_INPUT_WINDOW_MS = 250;

/**
 * @param {{
 *   $: (id: string) => HTMLElement | null,
 *   taskSession: {taskId: string | null, task: unknown, panels: {
 *     scroll: {pendingContentLoadTaskId: string | null, pendingRestoreTaskId: string | null, suppressAutoScrollTaskId: string | null},
 *     reportDraft: {expanded: boolean}
 *   }},
 *   taskResolvedStatus: (task: unknown) => {key: string},
 *   selectedTaskIsAgentMode: () => boolean,
 *   conversationResultFolds: ReturnType<typeof import('./conversation-result-folds.js').createConversationResultFolds>,
 *   resultScrollPositionsStorageKey: string
 * }} options
 */
export function createResultScrollController({
  $, taskSession, taskResolvedStatus, selectedTaskIsAgentMode, conversationResultFolds, resultScrollPositionsStorageKey,
}) {
  const resultScrollPositionsByTask = new Map();
  /** @type {number | null} */
  let agentAutoScrollFrame = null;
  /** @type {number | null} */
  let resultScrollPersistFrame = null;
  /** @type {number | null} */
  let taskContentSettleTimer = null;
  /** @type {number | null} */
  let taskHeroGlassFrame = null;
  /** @type {boolean | null} */
  let taskHeroGlassActive = null;
  let taskHeroCanScroll = false;
  let agentAutoScrollFollows = true;
  let lastUserScrollInputAt = 0;

  function loadResultScrollPositions() {
    loadStoredResultScrollPositions(resultScrollPositionsStorageKey, resultScrollPositionsByTask);
  }

  function persistResultScrollPositions() {
    persistStoredResultScrollPositions(resultScrollPositionsStorageKey, resultScrollPositionsByTask);
  }

  function scheduleResultScrollPositionsPersist() {
    if (resultScrollPersistFrame !== null) return;
    resultScrollPersistFrame = window.requestAnimationFrame(() => {
      resultScrollPersistFrame = null;
      persistResultScrollPositions();
    });
  }

  /** @param {HTMLElement} hero @param {HTMLElement} workspace @param {boolean} glassActive */
  function setTaskHeroGlassActive(hero, workspace, glassActive) {
    if (taskHeroGlassActive === glassActive) return;
    taskHeroGlassActive = glassActive;
    hero.classList.toggle("is-glass-active", glassActive);
    workspace.classList.toggle("is-glass-active", glassActive);
  }

  function updateTaskHeroGlassState({ measureScroll = false } = {}) {
    const scrollContent = $("resultScrollContent");
    const hero = $("taskHero");
    const workspace = $("resultWorkspace");
    if (!scrollContent || !hero || !workspace) return;
    if (measureScroll) {
      taskHeroCanScroll = scrollContent.scrollHeight > scrollContent.clientHeight + 1;
    }
    const glassActive = taskHeroCanScroll && scrollContent.scrollTop > 6;
    setTaskHeroGlassActive(hero, workspace, glassActive);
  }

  /** @param {string | null} taskId */
  function beginTaskContentLoad(taskId) {
    if (taskContentSettleTimer !== null) {
      window.clearTimeout(taskContentSettleTimer);
      taskContentSettleTimer = null;
    }
    taskSession.panels.scroll.pendingContentLoadTaskId = taskId || null;
    const workspace = $("validationWorkspace");
    workspace?.classList.remove("is-task-content-settling");
    workspace?.classList.toggle("is-task-content-loading", Boolean(taskId));
  }

  function finishTaskContentLoad(taskId = taskSession.panels.scroll.pendingContentLoadTaskId) {
    if (taskId && taskSession.panels.scroll.pendingContentLoadTaskId !== taskId) return;
    taskSession.panels.scroll.pendingContentLoadTaskId = null;
    const workspace = $("validationWorkspace");
    if (!workspace) return;
    workspace.classList.remove("is-task-content-loading");
    if (!taskId) {
      workspace.classList.remove("is-task-content-settling");
      return;
    }
    workspace.classList.add("is-task-content-settling");
    taskContentSettleTimer = window.setTimeout(() => {
      taskContentSettleTimer = null;
      workspace.classList.remove("is-task-content-settling");
    }, 220);
  }

  function clearTaskContentLoad() {
    if (taskContentSettleTimer !== null) {
      window.clearTimeout(taskContentSettleTimer);
      taskContentSettleTimer = null;
    }
    taskSession.panels.scroll.pendingContentLoadTaskId = null;
    const workspace = $("validationWorkspace");
    workspace?.classList.remove("is-task-content-loading");
    workspace?.classList.remove("is-task-content-settling");
  }

  function rememberResultScrollPosition(taskId = taskSession.taskId) {
    const scrollContent = $("resultScrollContent");
    if (!scrollContent || !taskId) return;
    resultScrollPositionsByTask.set(taskId, scrollContent.scrollTop);
    scheduleResultScrollPositionsPersist();
  }

  /** @param {string | null} taskId */
  function prepareResultScrollRestoreForTask(taskId) {
    if (!taskId) return;
    taskSession.panels.scroll.pendingRestoreTaskId = taskId;
    taskSession.panels.scroll.suppressAutoScrollTaskId = taskId;
    // Reset on every task switch so a stale `false` from the previous task
    // does not stop the next task's typewriter from auto-following.
    agentAutoScrollFollows = true;
    if (agentAutoScrollFrame !== null) {
      window.cancelAnimationFrame(agentAutoScrollFrame);
      agentAutoScrollFrame = null;
    }
  }

  function applyResultScrollPosition(taskId = taskSession.taskId) {
    const scrollContent = $("resultScrollContent");
    if (!scrollContent || !taskId) return;
    if (!resultScrollPositionsByTask.has(taskId) && taskResolvedStatus(taskSession.task).key === "done") {
      const delivery = conversationResultFolds.lastDeliveryTarget(scrollContent);
      if (delivery) {
        conversationResultFolds.revealTarget(delivery);
        scrollContent.scrollTop += delivery.getBoundingClientRect().top - scrollContent.getBoundingClientRect().top;
        updateTaskHeroGlassState({ measureScroll: true });
        return;
      }
    }
    const savedTop = resultScrollPositionsByTask.get(taskId) || 0;
    const maxTop = Math.max(0, scrollContent.scrollHeight - scrollContent.clientHeight);
    scrollContent.scrollTop = Math.min(savedTop, maxTop);
    updateTaskHeroGlassState({ measureScroll: true });
  }

  function syncAgentAutoScrollFollowFromCurrentPosition(taskId = taskSession.taskId) {
    if (taskId !== taskSession.taskId || !selectedTaskIsAgentMode()) return;
    const scrollContent = $("resultScrollContent");
    if (!scrollContent) return;
    if (scrollContent.scrollHeight <= scrollContent.clientHeight) {
      agentAutoScrollFollows = true;
      return;
    }
    const distance = scrollContent.scrollHeight - scrollContent.scrollTop - scrollContent.clientHeight;
    agentAutoScrollFollows = distance <= AGENT_AUTO_SCROLL_BOTTOM_TOLERANCE_PX;
  }

  function nextAnimationFrame() {
    return new Promise((resolve) => window.requestAnimationFrame(resolve));
  }

  async function restoreResultScrollPositionAfterRender(taskId = taskSession.taskId) {
    if (!taskId) return;
    await nextAnimationFrame();
    await nextAnimationFrame();
    if (taskSession.taskId !== taskId) {
      if (taskSession.panels.scroll.suppressAutoScrollTaskId === taskId) taskSession.panels.scroll.suppressAutoScrollTaskId = null;
      return;
    }
    applyResultScrollPosition(taskId);
    if (taskSession.panels.scroll.pendingRestoreTaskId === taskId) taskSession.panels.scroll.pendingRestoreTaskId = null;
    if (taskSession.panels.scroll.suppressAutoScrollTaskId === taskId) taskSession.panels.scroll.suppressAutoScrollTaskId = null;
    syncAgentAutoScrollFollowFromCurrentPosition(taskId);
  }

  function scheduleTaskHeroGlassState() {
    if (taskHeroGlassFrame !== null) return;
    taskHeroGlassFrame = requestAnimationFrame(() => {
      taskHeroGlassFrame = null;
      updateTaskHeroGlassState();
    });
  }

  function handleResultScroll() {
    if (taskSession.panels.scroll.pendingRestoreTaskId !== taskSession.taskId) {
      rememberResultScrollPosition();
    }
    scheduleTaskHeroGlassState();
    recomputeAgentAutoScrollFollow();
  }

  function recomputeAgentAutoScrollFollow() {
    if (!selectedTaskIsAgentMode()) return;
    const scrollContent = $("resultScrollContent");
    if (!scrollContent) return;
    // Programmatic scrolls reach this handler without a preceding wheel/touch
    // event. Treat them as no-ops so the typewriter's own snap-to-bottom cannot
    // re-enable follow-mode the user just disengaged a few milliseconds ago.
    if (performance.now() - lastUserScrollInputAt > AGENT_USER_SCROLL_INPUT_WINDOW_MS) return;
    if (scrollContent.scrollHeight <= scrollContent.clientHeight) return;
    const distance =
      scrollContent.scrollHeight - scrollContent.scrollTop - scrollContent.clientHeight;
    if (distance < 0) return;
    agentAutoScrollFollows = distance <= AGENT_AUTO_SCROLL_BOTTOM_TOLERANCE_PX;
  }

  function noteAgentUserScrollInput() {
    lastUserScrollInputAt = performance.now();
  }

  /** @param {WheelEvent} event */
  function routeWorkspaceWheelToResult(event) {
    const scrollContent = $("resultScrollContent");
    const appShell = $("appShell");
    const target = event.target instanceof Element ? event.target : null;
    if (!scrollContent || !appShell || !target) return;
    if (event.defaultPrevented || event.ctrlKey) return;
    if (!appShell.contains(target)) return;
    if (scrollTargetIsWithin(target, "#taskSidebar, #progressRail, #workflowStepper, #taskInspector")) return;
    if (scrollTargetIsWithin(target, "#resultScrollContent")) return;
    if (scrollTargetIsWithin(target, "dialog, textarea, select, input, .metric-table-scroll")) return;

    const previousTop = scrollContent.scrollTop;
    const previousLeft = scrollContent.scrollLeft;
    scrollContent.scrollTop += event.deltaY;
    scrollContent.scrollLeft += event.deltaX;
    if (scrollContent.scrollTop !== previousTop || scrollContent.scrollLeft !== previousLeft) {
      event.preventDefault();
    }
  }

  /** @param {Element} target @param {string} selector */
  function scrollTargetIsWithin(target, selector) {
    return target instanceof Element && Boolean(target.closest(selector));
  }

  function syncTaskHeroGlassLayout() {
    const workspace = $("resultWorkspace");
    const head = document.querySelector("#resultWorkspace .workspace-head");
    if (!workspace || !head) return;
    const headHeight = head.getBoundingClientRect().height;
    if (Number.isFinite(headHeight) && headHeight > 0) {
      workspace.style.setProperty("--workspace-head-space", `${Math.ceil(headHeight)}px`);
      // The plan rail floats below the header row, which can wrap to two lines.
      // Measured to the row's bottom so the folded-out details card (a floating
      // panel on the left) does not push the rail down.
      const row = head.querySelector(".task-hero-top");
      const rowBottom = row ? row.getBoundingClientRect().bottom - head.getBoundingClientRect().top : headHeight;
      $("validationWorkspace")?.style.setProperty("--task-head-height", `${Math.ceil(rowBottom > 0 ? rowBottom : headHeight)}px`);
    }
    syncAgentComposerClearance();
    updateTaskHeroGlassState({ measureScroll: true });
  }

  /** @param {boolean} collapsed */
  function setTaskHeroCollapsed(collapsed) {
    const hero = $("taskHero");
    if (!hero) return;
    hero.classList.toggle("is-collapsed", collapsed);
    const details = $("taskHeroDetails");
    if (details) {
      details.setAttribute("aria-hidden", collapsed ? "true" : "false");
      details.toggleAttribute("inert", collapsed);
    }
    const toggle = $("taskHeroToggle");
    if (toggle) {
      const label = collapsed ? "展开任务详情" : "收起任务详情";
      toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
      toggle.setAttribute("aria-label", label);
      toggle.setAttribute("title", label);
    }
    // The head shrank/grew, so scroll padding, composer clearance and the
    // scroll-driven glass tint all need a recompute once layout settles.
    requestAnimationFrame(syncTaskHeroGlassLayout);
  }

  /** @param {MouseEvent} event */
  function handleTaskHeroToggle(event) {
    // Interactive descendants (path-copy button, form controls) keep their own
    // behaviour instead of folding the card.
    if (event.target instanceof Element && event.target.closest("a[href], button:not(#taskHeroToggle), [data-copy], input, select, textarea, .task-hero-batch-switcher, .task-hero-top-right, .task-thread-filter")) {
      return;
    }
    // Don't fold when the user is finishing a text selection inside the card.
    const selection = typeof window.getSelection === "function" ? window.getSelection() : null;
    const hero = $("taskHero");
    if (!hero) return;
    if (selection && !selection.isCollapsed && selection.anchorNode && hero.contains(selection.anchorNode)) {
      return;
    }
    setTaskHeroCollapsed(!hero.classList.contains("is-collapsed"));
  }

  function syncAgentComposerClearance() {
    const workspace = $("resultWorkspace");
    const composer = $("agentComposer");
    if (!workspace || !composer || composer.classList.contains("hidden")) return;
    const composerHeight = composer.getBoundingClientRect().height;
    const composerGap = parseFloat(getComputedStyle(workspace).getPropertyValue("--agent-composer-gap")) || 28;
    if (!Number.isFinite(composerHeight) || composerHeight <= 0) return;
    workspace.style.setProperty("--agent-composer-clearance", `${Math.ceil(composerHeight + composerGap)}px`);
  }

  function requestAgentConversationScrollToLatest() {
    if (!selectedTaskIsAgentMode()) return;
    if (taskSession.panels.reportDraft.expanded) return;
    if (taskSession.panels.scroll.suppressAutoScrollTaskId === taskSession.taskId) return;
    if (!agentAutoScrollFollows) return;
    const scrollContent = $("resultScrollContent");
    if (!scrollContent) return;
    if (agentAutoScrollFrame !== null) {
      window.cancelAnimationFrame(agentAutoScrollFrame);
    }
    agentAutoScrollFrame = window.requestAnimationFrame(() => {
      agentAutoScrollFrame = null;
      scrollContent.scrollTo({ top: scrollContent.scrollHeight, behavior: "auto" });
      scheduleTaskHeroGlassState();
    });
  }

  function bind() {
    /** @type {HTMLElement} */ ($("resultScrollContent")).addEventListener("scroll", handleResultScroll, { passive: true });
    document.addEventListener("wheel", routeWorkspaceWheelToResult, { passive: false });
    // Note real user-driven scroll inputs so recomputeAgentAutoScrollFollow can
    // distinguish them from typewriter/restore-driven programmatic scrolls.
    document.addEventListener("wheel", noteAgentUserScrollInput, { passive: true });
    document.addEventListener("touchstart", noteAgentUserScrollInput, { passive: true });
    document.addEventListener("touchmove", noteAgentUserScrollInput, { passive: true });
    window.addEventListener("resize", syncTaskHeroGlassLayout);
    // The header row also re-wraps when the sidebar or the rail is toggled, which
    // is not a window resize.
    if (typeof ResizeObserver === "function") {
      const heroRow = document.querySelector("#resultWorkspace .task-hero-top");
      if (heroRow) new ResizeObserver(() => requestAnimationFrame(syncTaskHeroGlassLayout)).observe(heroRow);
    }

    $("taskHero")?.addEventListener("click", handleTaskHeroToggle);
    // The details card floats over the conversation: a press anywhere outside the
    // task header (or Escape) folds it again (2026-10-19 user feedback).
    document.addEventListener("pointerdown", (event) => {
      const hero = $("taskHero");
      if (!hero || hero.classList.contains("is-collapsed")) return;
      if (event.target instanceof Node && hero.contains(event.target)) return;
      setTaskHeroCollapsed(true);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      const hero = $("taskHero");
      if (!hero || hero.classList.contains("is-collapsed") || document.querySelector("dialog[open]")) return;
      setTaskHeroCollapsed(true);
    });
    // Re-measure once the fold animation settles so scroll padding and the glass
    // tint reflect the hero's final height, not its mid-transition height.
    $("taskHeroDetails")?.addEventListener("transitionend", () => syncTaskHeroGlassLayout());
  }

  return {
    loadResultScrollPositions,
    persistResultScrollPositions,
    syncTaskHeroGlassLayout,
    scheduleTaskHeroGlassState,
    syncAgentComposerClearance,
    prepareResultScrollRestoreForTask,
    beginTaskContentLoad,
    nextAnimationFrame,
    finishTaskContentLoad,
    rememberResultScrollPosition,
    restoreResultScrollPositionAfterRender,
    clearTaskContentLoad,
    requestAgentConversationScrollToLatest,
    /** @param {string} taskId */
    forgetPosition: (taskId) => resultScrollPositionsByTask.delete(taskId),
    bind,
  };
}
