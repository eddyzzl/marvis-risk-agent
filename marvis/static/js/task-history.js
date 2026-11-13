import { parseTaskDeepLink, taskSelectionSearch } from "./validation-batch.js";

const stateKey = "marvisTaskHistoryIndex";

// Only accepted user navigation adds entries. Polls and model projections
// replace the current entry; a rejected Back returns to its original entry.
export function createTaskHistoryController({ windowLike = window, navigate } = {}) {
  const history = windowLike.history;
  const location = windowLike.location;
  let accepted = null;
  let pending = null;
  let processing = false;
  let restoring = null;
  let started = false;

  const href = () => `${location.pathname || "/"}${location.search || ""}${location.hash || ""}`;
  const indexOf = (state) => Number.isInteger(state?.[stateKey]) ? state[stateKey] : null;
  const stateAt = (index) => ({ ...(history?.state || {}), [stateKey]: index });

  function start() {
    if (started || !history?.replaceState || !location) return;
    const index = indexOf(history.state) ?? 0;
    try {
      history.replaceState(stateAt(index), "", href());
    } catch (_) {
      return;
    }
    started = true;
    accepted = { index, href: href() };
    windowLike.addEventListener?.("popstate", onPopState);
  }

  function sync(selection, { mode = "replace" } = {}) {
    start();
    if (!accepted || processing || restoring !== null) return;
    const next = `${location.pathname || "/"}${taskSelectionSearch(location.search, selection)}${location.hash || ""}`;
    if (next === href()) return;
    const push = mode === "push" && typeof history.pushState === "function";
    const index = accepted.index + (push ? 1 : 0);
    try {
      history[push ? "pushState" : "replaceState"](stateAt(index), "", next);
      accepted = { index, href: next };
    } catch (_) {
      // Embedded browsers may disallow history changes; task selection works.
    }
  }

  function restoreAccepted() {
    const currentIndex = indexOf(history.state);
    if (currentIndex !== null && currentIndex !== accepted.index && history.go) {
      restoring = accepted.index;
      history.go(accepted.index - currentIndex);
    } else {
      history.replaceState(stateAt(accepted.index), "", accepted.href);
    }
  }

  async function onPopState() {
    if (restoring !== null && indexOf(history.state) === restoring) {
      restoring = null;
      return;
    }
    pending = { index: indexOf(history.state), href: href(), selection: parseTaskDeepLink(location.search) };
    if (processing) return;
    processing = true;
    try {
      while (pending) {
        const target = pending;
        pending = null;
        let applied = false;
        try {
          applied = await navigate(target.selection, { isCurrent: () => pending === null });
        } catch (_) {
          // Loading/navigation errors must not leave the URL on another task.
        }
        if (pending) continue;
        if (applied) {
          accepted = { index: target.index ?? accepted.index, href: target.href };
          history.replaceState(stateAt(accepted.index), "", target.href);
        } else {
          restoreAccepted();
        }
      }
    } finally {
      processing = false;
    }
  }

  return { start, sync };
}
