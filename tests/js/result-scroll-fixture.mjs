import { createResultScrollController } from "../../marvis/static/js/result-scroll.js";

export function createScrollFixture(taskSession) {
  const frames = new Map();
  const listeners = new Map();
  const stored = new Map();
  const scrolls = [];
  const cancelled = [];
  let frameId = 0;
  let now = 1000;
  const mode = { agent: true };
  const panel = {
    scrollTop: 600, clientHeight: 400, scrollHeight: 1000,
    scrollTo: (options) => scrolls.push(options.top),
    addEventListener: (type, handler) => listeners.set(type, handler),
  };
  const frame = (callback) => { frames.set(++frameId, callback); return frameId; };
  globalThis.window = {
    requestAnimationFrame: frame,
    cancelAnimationFrame: (id) => { frames.delete(id); cancelled.push(id); },
    addEventListener() {},
  };
  globalThis.requestAnimationFrame = frame;
  globalThis.document = {
    addEventListener: (type, handler) => listeners.set(type, handler),
    querySelector: () => null,
  };
  globalThis.localStorage = {
    getItem: (key) => stored.get(key), setItem: (key, value) => stored.set(key, value),
    removeItem: (key) => stored.delete(key),
  };
  Object.defineProperty(globalThis, "performance", { value: { now: () => now }, configurable: true });
  const controller = createResultScrollController({
    $: (id) => id === "resultScrollContent" ? panel : null,
    taskSession, taskResolvedStatus: () => ({ key: "running" }),
    selectedTaskIsAgentMode: () => mode.agent,
    conversationResultFolds: {}, resultScrollPositionsStorageKey: "positions",
  });
  controller.bind();
  function flush() {
    while (frames.size) {
      const [id, callback] = frames.entries().next().value;
      frames.delete(id);
      callback();
    }
  }
  function scroll(top, { user = true } = {}) {
    if (user) listeners.get("touchmove")();
    else now += 500;
    panel.scrollTop = top;
    listeners.get("scroll")();
    flush();
  }
  function follows() {
    const before = scrolls.length;
    controller.requestAgentConversationScrollToLatest();
    flush();
    return scrolls.length > before;
  }
  return { controller, scroll, flush, follows, mode, panel, stored, cancelled };
}
