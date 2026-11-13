import { api, onApiConnectionResult } from "./api.js";
import { errorCode, errorDiagnostic, renderError } from "./error-messages.js";
import { onUiLocaleChange, t } from "./i18n.js";

const errorListeners = new Set();
export function reportUiError(error) {
  if (error?.name === "AbortError") return;
  // Do not log request bodies, arbitrary backend payloads, or credentials.
  console.error("MARVIS UI error", { name: error?.name || "Error", diagnostic: errorDiagnostic(error) });
  for (const listener of errorListeners) listener(error);
}

export function installUiFeedback({ document: doc = document, window: win = window } = {}) {
  const host = doc.createElement("div");
  host.className = "ui-feedback";
  const connection = doc.createElement("div");
  connection.id = "connectionNotice";
  connection.className = "connection-notice";
  connection.setAttribute("role", "status");
  connection.hidden = true;
  const failure = doc.createElement("div");
  failure.id = "applicationErrorNotice";
  failure.className = "application-error-notice";
  failure.setAttribute("role", "alert");
  failure.hidden = true;
  const copy = doc.createElement("div");
  const dismiss = doc.createElement("button");
  dismiss.type = "button";
  dismiss.className = "button compact secondary";
  failure.append(copy, dismiss);
  host.append(connection, failure);
  doc.body.append(host);

  let failures = 0;
  let timer = null;
  let probe = null;
  let destroyed = false;
  let latestError = null;
  function render() {
    host.setAttribute("aria-label", t("应用状态"));
    connection.textContent = t("连接已断开，正在重试");
    connection.hidden = failures < 2;
    dismiss.textContent = t("关闭");
    if (latestError) renderError(copy, latestError);
  }
  function clearTimer() { clearTimeout(timer); timer = null; }
  async function checkConnection() {
    if (destroyed || probe || doc.hidden || failures === 0) return;
    clearTimer();
    const owner = new AbortController();
    probe = owner;
    try {
      // Only a read-only health request is retried. Never replay failed actions.
      await api("/api/health", { signal: owner.signal, timeoutMs: 1200 });
    } catch (_error) {
      // The API result subscriber owns reachability; HTTP errors still prove
      // a connection. Cancellation on hiding the page is not a failure.
    } finally {
      if (probe === owner) probe = null;
      if (!destroyed && failures && !doc.hidden) timer = setTimeout(checkConnection, 1500);
    }
  }
  const unsubscribe = onApiConnectionResult((reachable) => {
    const previous = failures;
    failures = reachable ? 0 : failures + 1;
    if (previous !== failures) render();
    if (reachable) clearTimer();
    else if (!probe) void checkConnection();
  });
  const showError = (error) => {
    latestError = error;
    renderError(copy, error);
    failure.hidden = false;
  };
  errorListeners.add(showError);
  const reject = (event) => {
    if (event.reason?.name === "AbortError") return;
    reportUiError({ name: event.reason?.name, detail: { code: errorCode(event.reason) || "unexpected_error" } });
  };
  const uncaught = (event) => {
    if (!event.error || event.error.name === "AbortError") return;
    reportUiError({ name: event.error.name, detail: { code: errorCode(event.error) || "unexpected_error" } });
  };
  const visibility = () => {
    clearTimer();
    if (doc.hidden) probe?.abort();
    else void checkConnection();
  };
  dismiss.addEventListener("click", () => { latestError = null; failure.hidden = true; });
  win.addEventListener("unhandledrejection", reject);
  win.addEventListener("error", uncaught);
  win.addEventListener("online", visibility);
  doc.addEventListener("visibilitychange", visibility);
  const locale = onUiLocaleChange(render);
  render();
  return {
    destroy() {
      destroyed = true;
      clearTimer();
      probe?.abort();
      unsubscribe();
      locale?.();
      errorListeners.delete(showError);
      win.removeEventListener("unhandledrejection", reject);
      win.removeEventListener("error", uncaught);
      win.removeEventListener("online", visibility);
      doc.removeEventListener("visibilitychange", visibility);
      host.remove();
    },
  };
}
