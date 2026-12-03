// An id belongs to a logical submission, including retries after a lost
// response. Successful completion releases it so repeating the same words is
// still a new user action. Nothing is stored in browser persistent storage.
const submissions = new Map();
// After an unknown failure the same words are treated as a retry only for a
// short while. Later, identical words ("确认" at the next gate) are a new
// action; reusing the old id would replay the earlier receipt instead.
export const RETRY_WINDOW_MS = 120000;
// A receipt the server still reports as processing is retried with the same id
// only while a turn could still be running (the longest default turn budget
// plus a minute); after that, the same words are a new action again.
export const PENDING_WINDOW_MS = 16 * 60 * 1000;

export function agentMessageTimeoutMs(settings, payload = {}) {
  const models = settings?.enabled_models || settings?.models || [];
  const selected = payload.model_id ? models.filter((model) => model.model_id === payload.model_id) : models;
  const seconds = Math.max(900, ...selected.map((model) => {
    const value = Number(model.turn_max_seconds);
    return Number.isFinite(value) && value > 0 ? Math.min(value, 86400) : 900;
  }));
  return (seconds + 60) * 1000;
}

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, canonical(value[key])]));
  }
  return value;
}

function newMessageId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  // Non-secure embedded hosts may omit randomUUID but expose getRandomValues.
  if (globalThis.crypto?.getRandomValues) {
    return Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),
      (byte) => byte.toString(16).padStart(2, "0")).join("");
  }
  // Old test/embedded contexts still need a valid per-send id. This is an
  // idempotency token, never an authorization credential.
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
}

export function sendAgentMessage(api, taskId, payload, options = {}) {
  const key = JSON.stringify([String(taskId), canonical(payload)]);
  let submission = submissions.get(key);
  if (submission?.pending) return submission.pending;
  if (submission?.expiresAt !== undefined && Date.now() > submission.expiresAt) {
    submissions.delete(key);
    submission = undefined;
  }
  if (!submission) {
    submission = { id: payload.client_message_id || newMessageId(), pending: null, expiresAt: undefined };
    submissions.set(key, submission);
  }
  // Create the body once, before dispatch. Transport retries use the same id.
  const body = JSON.stringify({ ...payload, client_message_id: submission.id });
  const request = api(`/api/tasks/${encodeURIComponent(taskId)}/agent/messages`, {
    ...options, method: "POST", body,
  });
  const pending = Promise.resolve(request).then(
    (result) => {
      submission.pending = null;
      if (result?.client_message_pending) {
        submission.expiresAt = Date.now() + PENDING_WINDOW_MS;
        const error = new Error(result.message || "消息仍在处理中，请稍后查看任务状态。");
        error.name = "AgentMessagePending";
        throw error;
      }
      submissions.delete(key);
      return result;
    },
    (error) => {
      submission.pending = null;
      // A definite client error allows a new deliberate attempt after fixing
      // the input. Unknown transport/server failures retain the receipt id.
      if (Number(error?.status) >= 400 && Number(error?.status) < 500) submissions.delete(key);
      else submission.expiresAt = Date.now() + RETRY_WINDOW_MS;
      throw error;
    },
  );
  submission.pending = pending;
  return pending;
}
