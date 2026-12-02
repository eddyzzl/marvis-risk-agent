import { api as defaultApi } from "./api.js";

const noticeRequests = new WeakMap();

export async function refreshNotebookCapabilityNotice(element, enabled, request = defaultApi) {
  if (!element) return;
  const sequence = (noticeRequests.get(element) || 0) + 1;
  noticeRequests.set(element, sequence);
  element.hidden = !enabled;
  if (!enabled) return;
  element.textContent = "正在读取 Notebook 执行边界…";
  try {
    const { notebook_execution: capability } = await request("/api/health");
    if (noticeRequests.get(element) !== sequence) return;
    if (!capability) throw new Error("Notebook 执行能力尚未确认。");
    element.textContent = "";
    for (const text of [capability.warning, capability.limitations].filter(Boolean)) {
      const part = element.ownerDocument.createElement("span");
      part.textContent = `${text} `;
      element.append(part);
    }
  } catch (error) {
    if (noticeRequests.get(element) === sequence) element.textContent = error.message || "Notebook 执行能力读取失败。";
  }
}

export function createNotebookTrustController({
  container, request = defaultApi, onVisibilityChange = () => {},
  isWorkbenchTaskId, runAction, startAgentValidation, validateCurrentTask, setActionStatus,
} = {}) {
  let signature = "";
  let sequence = 0;
  const document = container?.ownerDocument;

  async function refresh(task, { force = false } = {}) {
    if (!container) return;
    const applicable = task?.task_type === "validation" && Number(task.validation_workflow_version) === 1;
    const next = applicable ? `${task.id}:${task.updated_at || ""}:${task.status}:${task.active_job_kind || ""}` : "";
    if (!force && signature === next) return;
    signature = next;
    const current = ++sequence;
    if (!applicable) { container.hidden = true; container.replaceChildren(); onVisibilityChange(); return; }
    try {
      const trust = await request(`/api/tasks/${encodeURIComponent(task.id)}/notebook-trust`);
      if (current !== sequence) return;
      container.hidden = !trust.required || trust.confirmed;
      if (container.hidden) { container.replaceChildren(); return; }
      const message = document.createElement("p");
      message.textContent = trust.message;
      const label = document.createElement("label");
      const approved = document.createElement("input");
      approved.type = "checkbox";
      approved.dataset.notebookTrustField = "approved";
      const labelText = document.createElement("span");
      labelText.textContent = "我已核验此 Notebook，并信任它在本机执行。";
      label.append(approved, labelText);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button compact primary";
      button.dataset.notebookTrustAction = "confirm";
      const continueRun = ["scanned", "failed"].includes(task.status);
      button.textContent = continueRun ? "信任并继续" : "确认信任";
      button.disabled = true;
      const status = document.createElement("p");
      status.setAttribute("role", "status");
      status.dataset.notebookTrustStatus = "true";
      approved.addEventListener("change", () => {
        button.disabled = !approved.checked || !trust.notebook_sha256 || Boolean(task.active_job_kind);
      });
      button.addEventListener("click", async () => {
        if (button.disabled || !approved.checked || current !== sequence) return;
        button.disabled = true;
        try {
          await request(`/api/tasks/${encodeURIComponent(task.id)}/notebook-trust`, {
            method: "POST", body: JSON.stringify({ confirmed: true, notebook_sha256: trust.notebook_sha256 }),
          });
          if (current !== sequence) return;
          container.hidden = true;
          onVisibilityChange();
          if (!isWorkbenchTaskId(task.id)) return;
          if (continueRun) {
            await runAction(task.run_mode === "agent" ? startAgentValidation : validateCurrentTask);
          } else {
            setActionStatus("Notebook 信任已确认。", "success");
          }
        } catch (error) {
          if (current !== sequence) return;
          approved.checked = false;
          status.textContent = error.message || "信任确认未保存，请重新核验 Notebook。";
          // Never retry or restore the user's check after a changed-file refusal.
          signature = "";
        }
      });
      container.replaceChildren(message, label, button, status);
    } catch (error) {
      if (current !== sequence) return;
      container.hidden = false;
      container.textContent = error.message || "Notebook 信任状态读取失败。";
      signature = "";
    } finally {
      if (current === sequence) onVisibilityChange();
    }
  }

  return { refresh };
}
