// @ts-check
/** @typedef {{taskSearchInput: HTMLInputElement, taskSearchToggle: HTMLButtonElement, taskSearchClose: HTMLButtonElement,
 * searchScrim: HTMLElement, taskList: HTMLElement}} SearchControls */
/** @param {{
 *   getElementById:<K extends keyof SearchControls>(id:K)=>SearchControls[K], documentRef?:Document, windowRef?:Window,
 *   getQuery?:()=>string, setQuery?:(value:string)=>void, renderTaskList?:()=>void
 * }} options */
export function createTaskSearchController({
  getElementById,
  documentRef = document,
  windowRef = window,
  getQuery = () => "",
  setQuery = () => {},
  renderTaskList = () => {},
}) {
  let active = false;

  function openTaskSearch() {
    if (active) return;
    active = true;
    documentRef.body.classList.add("search-active");
    getElementById("taskSearchToggle").setAttribute("aria-expanded", "true");
    const input = getElementById("taskSearchInput");
    windowRef.requestAnimationFrame(() => {
      input.focus();
      input.select();
    });
  }

  function closeTaskSearch({ focusToggle = false } = {}) {
    if (!active) return;
    active = false;
    documentRef.body.classList.remove("search-active");
    getElementById("taskSearchToggle").setAttribute("aria-expanded", "false");
    const input = getElementById("taskSearchInput");
    if (input.value || getQuery()) {
      input.value = "";
      setQuery("");
      renderTaskList();
    }
    if (focusToggle) getElementById("taskSearchToggle").focus();
  }

  function toggleTaskSearch() {
    if (active) {
      closeTaskSearch({ focusToggle: true });
    } else {
      openTaskSearch();
    }
  }

  function bind() {
    getElementById("taskSearchInput").oninput = (event) => {
      setQuery((/** @type {HTMLInputElement} */ (event.currentTarget)).value);
      renderTaskList();
    };
    getElementById("taskSearchToggle").onclick = toggleTaskSearch;
    const taskSearchShortcutIsMac = /Mac|iPhone|iPad/.test(String(windowRef.navigator?.platform || windowRef.navigator?.userAgent || ""));
    documentRef.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && active) {
        closeTaskSearch({ focusToggle: true });
        return;
      }
      // ⌘K on macOS (Ctrl+K there edits text), Ctrl+K elsewhere; never behind a dialog.
      const modifier = taskSearchShortcutIsMac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
      if (!modifier || event.altKey || event.shiftKey || event.isComposing) return;
      if (String(event.key || "").toLowerCase() !== "k") return;
      if (documentRef.querySelector("dialog[open]")) return;
      event.preventDefault();
      openTaskSearch();
    });
    {
      const toggle = getElementById("taskSearchToggle");
      toggle?.setAttribute("aria-keyshortcuts", taskSearchShortcutIsMac ? "Meta+K" : "Control+K");
      const hint = toggle?.querySelector(".list-search-kbd");
      if (hint) hint.textContent = taskSearchShortcutIsMac ? "⌘K" : "Ctrl K";
    }
    getElementById("taskSearchClose").onclick = () => closeTaskSearch({ focusToggle: true });
    getElementById("searchScrim").onclick = () => closeTaskSearch({ focusToggle: true });
    getElementById("taskList").addEventListener("click", () => closeTaskSearch());
  }

  return {
    bind, closeTaskSearch,
    isActive: () => active,
    openTaskSearch,
    toggleTaskSearch,
  };
}
