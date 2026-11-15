/** Applies sidebar chrome while the viewport controller owns layout preference. */
export function createWorkbenchSidebar({ $, petCompanion, toggleSidebar: toggleSidebarCollapsed }) {
  const { petIsPinnedToWorkspaceLeftEdge, pinPetToWorkspaceLeftEdge, ensurePetWithinViewport } = petCompanion;
  let sidebarCollapsed = false;
  let sidebarSlideTimer = null;

  function applySidebarCollapsed(collapsed) {
    const shouldKeepPetOnLeftEdge = petIsPinnedToWorkspaceLeftEdge();
    sidebarCollapsed = Boolean(collapsed);
    const shell = $("appShell");
    // Keep expanded text laid out at the expanded width while the grid column slides away.
    const expandedWidth =
      parseInt(getComputedStyle(document.documentElement).getPropertyValue("--sidebar-width"), 10) || 314;
    document.documentElement.style.setProperty("--rail-content-width", `${expandedWidth}px`);
    if (document.body.classList.contains("anim-ready")) {
      document.body.classList.add("sidebar-sliding");
      clearTimeout(sidebarSlideTimer);
      sidebarSlideTimer = setTimeout(() => document.body.classList.remove("sidebar-sliding"), 340);
    }
    shell.classList.toggle("sidebar-collapsed", sidebarCollapsed);
    window.requestAnimationFrame(() => {
      if (shouldKeepPetOnLeftEdge) {
        pinPetToWorkspaceLeftEdge({ persist: true });
      } else {
        ensurePetWithinViewport({ persist: true });
      }
      if (document.body.classList.contains("anim-ready")) {
        window.setTimeout(() => {
          if (shouldKeepPetOnLeftEdge) {
            pinPetToWorkspaceLeftEdge({ persist: true });
          } else {
            ensurePetWithinViewport({ persist: true });
          }
        }, 340);
      }
    });
    const button = $("sidebarCollapseButton");
    button.setAttribute("aria-expanded", String(!sidebarCollapsed));
    button.setAttribute("aria-label", sidebarCollapsed ? "展开侧栏" : "收起侧栏");
    button.title = sidebarCollapsed ? "展开侧栏" : "收起侧栏";
    const brandTrigger = $("sidebarBrandTrigger");
    brandTrigger.classList.toggle("is-collapse-trigger", sidebarCollapsed);
    brandTrigger.tabIndex = sidebarCollapsed ? 0 : -1;
    if (sidebarCollapsed) {
      brandTrigger.setAttribute("role", "button");
      brandTrigger.setAttribute("aria-label", "展开侧栏");
      brandTrigger.title = "展开侧栏";
    } else {
      brandTrigger.removeAttribute("role");
      brandTrigger.removeAttribute("aria-label");
      brandTrigger.removeAttribute("title");
    }
  }

  function restoreSidebarCollapsed() {
    try {
      applySidebarCollapsed(localStorage.getItem("sidebarCollapsed") === "1");
    } catch (_) {
      applySidebarCollapsed(false);
    }
  }

  function expandSidebarFromBrand(event) {
    if (!sidebarCollapsed) return;
    event?.preventDefault();
    toggleSidebarCollapsed();
  }

  function handleSidebarBrandKeydown(event) {
    if (!sidebarCollapsed || !["Enter", " "].includes(event.key)) return;
    expandSidebarFromBrand(event);
  }

  return { applySidebarCollapsed, restoreSidebarCollapsed, expandSidebarFromBrand, handleSidebarBrandKeydown, toggleSidebarCollapsed };
}
