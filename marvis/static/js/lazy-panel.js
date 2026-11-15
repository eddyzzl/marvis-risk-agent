// @ts-check

/**
 * Construct a settings panel when it is first opened. The constructors already
 * load their initial state; reuse that request instead of immediately refreshing
 * it a second time. Concurrent opens share only the in-flight read.
 * @param {() => {ready: Promise<unknown>, refresh: () => Promise<unknown>}} create
 */
export function createLazyRefreshPanel(create) {
  /** @type {ReturnType<typeof create> | null} */
  let panel = null;
  /** @type {Promise<unknown> | null} */
  let pending = null;
  return {
    refresh() {
      if (pending) return pending;
      const first = panel === null;
      panel ??= create();
      pending = Promise.resolve(first ? panel.ready : panel.refresh()).finally(() => {
        pending = null;
      });
      return pending;
    },
  };
}
