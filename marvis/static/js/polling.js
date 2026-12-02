export function createProgressPollRegistry() {
  return new Map();
}

export function claimProgressPoll(registry, taskId, { background = false } = {}) {
  const existing = registry.get(taskId);
  if (existing) {
    if (background || !existing.background) return { claimed: false, existing };
    existing.cancelled = true;
  }
  const pollState = { background, cancelled: false, promise: null };
  registry.set(taskId, pollState);
  return { claimed: true, pollState };
}

export function releaseProgressPoll(registry, taskId, pollState) {
  if (registry.get(taskId) === pollState) registry.delete(taskId);
}

// A hidden page has no polling timer. Becoming visible wakes every waiter;
// callers share the pulse controller below so this still produces one read.
export function createVisiblePollScheduler({
  documentObj = globalThis.document,
  schedule = setTimeout,
  cancel = clearTimeout,
} = {}) {
  function wait(delay, settlement) {
    return new Promise((resolve) => {
      let timer = null;
      let finished = false;
      const finish = (reason) => {
        if (finished) return;
        finished = true;
        if (timer !== null) cancel(timer);
        documentObj?.removeEventListener("visibilitychange", visibility);
        resolve(reason);
      };
      const visibility = () => {
        if (documentObj?.hidden) {
          if (timer !== null) cancel(timer);
          timer = null;
        } else {
          finish("visible");
        }
      };
      documentObj?.addEventListener("visibilitychange", visibility);
      if (!documentObj?.hidden) timer = schedule(() => finish("poll"), delay);
      settlement?.then(() => finish("settled"), () => finish("settled"));
    });
  }
  const hidden = () => Boolean(documentObj?.hidden);
  function waitUntilVisible() {
    return hidden() ? wait(0) : Promise.resolve();
  }
  return { wait, hidden, waitUntilVisible };
}

export function createTaskPulseController({ read, apply, now = () => Date.now(), minIntervalMs = 1000 }) {
  const records = new Map();
  async function refresh(context) {
    const key = `${context.taskId}:${context.resourceId}`;
    let record = records.get(key);
    if (!record) {
      record = { versions: null, time: -Infinity, pending: null, unchanged: 0 };
      records.set(key, record);
    }
    if (record.pending) return record.pending;
    if (now() - record.time < minIntervalMs) return false;
    record.pending = (async () => {
      const payload = await read(context);
      if (payload.task_id !== context.taskId || payload.resource_task_id !== context.resourceId) {
        throw new Error("Task pulse scope changed");
      }
      const versions = payload.versions;
      if (!versions || typeof versions !== "object") throw new Error("Invalid task pulse");
      const changed = new Set(Object.keys(versions).filter((name) => (
        record.versions?.[name] !== versions[name]
      )));
      // Failed consumers retry on the next tick; never acknowledge a version
      // until its full resource has been applied to the current selection.
      if (await apply(context, changed) === false) return null;
      record.unchanged = changed.size ? 0 : record.unchanged + 1;
      record.versions = { ...versions };
      record.time = now();
      return changed.size > 0;
    })().finally(() => { record.pending = null; });
    return record.pending;
  }
  function delay(context) {
    const record = records.get(`${context.taskId}:${context.resourceId}`);
    // Keep the 2-second state-change target: a 3-5 second idle delay cannot
    // meet it without push. Quiet pages remain below 60 reads per minute.
    return record?.unchanged >= 2 ? 1500 : 1000;
  }
  function invalidate() { records.clear(); }
  return { refresh, delay, invalidate };
}
