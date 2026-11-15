// F3: the desktop workspace keeps its columns at every supported window size.
// Automatic folds and narrow-window popovers never overwrite the user's layout.
export const NARROW_WORKBENCH_WIDTH = 1024;
export const COMPACT_WORKBENCH_WIDTH = 1280;

export function workbenchViewportBand(width) {
  if (width < NARROW_WORKBENCH_WIDTH) return "narrow";
  if (width <= COMPACT_WORKBENCH_WIDTH) return "compact";
  return "wide";
}

export function createWorkbenchViewport({
  doc = globalThis.document,
  windowObj = globalThis.window,
  storage = globalThis.localStorage,
  applySidebarCollapsed,
  setRailCollapsed,
} = {}) {
  const $ = (id) => doc?.getElementById?.(id);
  const shell = $("appShell");
  const workspace = $("validationWorkspace");
  const sidebar = $("taskSidebar");
  const sidebarEntry = $("sidebarBrandTrigger");
  const sidebarToggle = $("sidebarCollapseButton");
  const rail = $("progressRail");
  const railEntry = $("progressRailExpand");
  let started = false;
  let band = "";
  let preferredSidebarCollapsed = false;
  let compactSidebarChoice = null;
  let sidebarOpen = false;
  let railOpen = false;

  function readSidebarPreference() {
    try { return storage?.getItem("sidebarCollapsed") === "1"; } catch (_) { return false; }
  }

  function writeSidebarPreference() {
    try { storage?.setItem("sidebarCollapsed", preferredSidebarCollapsed ? "1" : "0"); } catch (_) {
      // The in-memory choice still works when browser storage is unavailable.
    }
  }

  function sidebarIsCollapsed() {
    return band === "narrow" ? !sidebarOpen
      : band === "compact" ? (compactSidebarChoice ?? true)
        : preferredSidebarCollapsed;
  }

  function railUsesOverlay() {
    return band === "narrow" || (band === "compact" && !sidebarIsCollapsed());
  }

  function focusEntry(element) {
    if (element && !element.hidden) element.focus?.({ preventScroll: true });
  }

  function apply() {
    if (!shell || !workspace) return;
    const focused = doc.activeElement;
    const collapsed = sidebarIsCollapsed();
    const railOverlay = railUsesOverlay();
    const hideRail = railOverlay && !railOpen;
    shell.dataset.viewportLayout = band;
    workspace.dataset.railOverlay = String(railOverlay);
    if (shell.classList.contains("sidebar-collapsed") !== collapsed) applySidebarCollapsed(collapsed);
    if (workspace.classList.contains("rail-collapsed") !== hideRail) {
      setRailCollapsed(hideRail, { persist: false });
    }
    if (collapsed && sidebar?.contains(focused) && focused !== sidebarEntry) focusEntry(sidebarEntry);
    if (hideRail && rail?.contains(focused)) focusEntry(railEntry);
  }

  function resize() {
    const next = workbenchViewportBand(windowObj.innerWidth);
    if (next !== band) {
      band = next;
      compactSidebarChoice = null;
      sidebarOpen = false;
      railOpen = false;
    }
    apply();
  }

  function closeOverlays({ restoreFocus = false } = {}) {
    const sidebarWasOpen = band === "narrow" && sidebarOpen;
    const railWasOpen = railUsesOverlay() && railOpen;
    sidebarOpen = false;
    railOpen = false;
    apply();
    if (restoreFocus) focusEntry(sidebarWasOpen ? sidebarEntry : railWasOpen ? railEntry : null);
    return sidebarWasOpen || railWasOpen;
  }

  function toggleSidebar() {
    if (!started) return;
    if (band === "narrow") {
      sidebarOpen = !sidebarOpen;
      railOpen = false;
      apply();
      focusEntry(sidebarOpen ? sidebarToggle : sidebarEntry);
      return;
    }
    preferredSidebarCollapsed = !sidebarIsCollapsed();
    if (band === "compact") compactSidebarChoice = preferredSidebarCollapsed;
    railOpen = false;
    writeSidebarPreference();
    apply();
  }

  function openRail(event) {
    if (!railUsesOverlay()) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    sidebarOpen = false;
    railOpen = true;
    apply();
    focusEntry($("progressRailCollapse"));
  }

  function onKeydown(event) {
    if (event.key !== "Escape" || doc.querySelector("dialog[open]")) return;
    if (closeOverlays({ restoreFocus: true })) event.preventDefault();
  }

  function onPointerDown(event) {
    if (doc.querySelector("dialog[open]")) return;
    if (band === "narrow" && sidebarOpen
      && !sidebar?.contains(event.target) && !sidebarToggle?.contains(event.target)) {
      closeOverlays();
    } else if (railUsesOverlay() && railOpen
      && !rail?.contains(event.target) && !railEntry?.contains(event.target)) {
      closeOverlays();
    }
  }

  function onClick(event) {
    if (band === "narrow" && sidebarOpen && event.target.closest?.("#taskList .task-row")) {
      closeOverlays({ restoreFocus: true });
    }
  }

  function start() {
    if (started || !shell || !workspace) return;
    started = true;
    preferredSidebarCollapsed = readSidebarPreference();
    resize();
    windowObj.addEventListener("resize", resize, { passive: true });
    railEntry?.addEventListener("click", openRail, true);
    doc.addEventListener("keydown", onKeydown);
    doc.addEventListener("pointerdown", onPointerDown);
    doc.addEventListener("click", onClick);
  }

  function destroy() {
    if (!started) return;
    windowObj.removeEventListener("resize", resize);
    railEntry?.removeEventListener("click", openRail, true);
    doc.removeEventListener("keydown", onKeydown);
    doc.removeEventListener("pointerdown", onPointerDown);
    doc.removeEventListener("click", onClick);
    started = false;
  }

  return { start, destroy, toggleSidebar };
}
