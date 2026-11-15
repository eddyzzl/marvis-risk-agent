// DOM, storage and timer boundaries for tests that import the real companion.
export async function createPetFixture(taskSession) {
  await import('../../marvis/static/js/pet_catalog.js');
  const state = await import('../../marvis/static/js/state.js');
  const { createPetCompanion } = await import('../../marvis/static/js/pet-companion.js');
  const storage = new Map(), reads = [], writes = [], timers = [], cancelled = [], events = [], properties = {};
  const classes = new Set();
  const view = { position: 'fixed', minOffset: 14, busy: false, gate: null, left: 220, top: 20, petLeft: 260, petTop: 100 };
  const classList = {
    contains: value => classes.has(value), add: value => classes.add(value), remove: value => classes.delete(value),
    toggle(value, enabled) { if (enabled) classes.add(value); else classes.delete(value); },
  };
  const pet = {
    dataset: {}, classList, offsetWidth: 104, offsetHeight: 116,
    style: { setProperty: (key, value) => { properties[key] = value; events.push(['style', key, value]); } },
    setAttribute() {},
    getBoundingClientRect: () => ({
      left: properties['--pet-offset-left'] === undefined ? view.petLeft : view.left + parseFloat(properties['--pet-offset-left']),
      top: pet.style.top ? parseFloat(pet.style.top) : view.petTop,
    }),
  };
  const sticker = { dataset: {}, children: [], replaceChildren() { this.children = []; }, appendChild(child) { this.children.push(child); } };
  const select = { value: '' };
  const workspace = { getBoundingClientRect: () => ({ left: view.left, top: view.top }) };
  const $ = id => ({ petCompanion: pet, petSticker: sticker, settingsPetSelect: select, validationWorkspace: workspace }[id] || null);
  globalThis.localStorage = {
    getItem(key) { reads.push(key); return storage.get(key) ?? null; },
    setItem(key, value) { storage.set(key, value); writes.push([key, value]); },
    removeItem(key) { storage.delete(key); },
  };
  globalThis.document = { documentElement: { dataset: {} }, createElement: () => ({ style: {}, setAttribute() {} }) };
  globalThis.getComputedStyle = () => ({ position: view.position, getPropertyValue: () => `${view.minOffset}px` });
  globalThis.window = {
    innerWidth: 1600, innerHeight: 1000,
    addEventListener: (name, listener) => events.push(['listen', name, listener]),
    removeEventListener: (name, listener) => events.push(['unlisten', name, listener]),
  };
  globalThis.setTimeout = (callback, delay) => { timers.push({ callback, delay }); return timers.length; };
  globalThis.clearTimeout = id => cancelled.push(id);
  const controller = createPetCompanion({
    $, taskSession, taskStopped: task => task?.stopped === true,
    selectedTaskIsBusy: () => view.busy, latestOpenGateMessage: () => view.gate,
    driverGateRedFlags: gate => gate?.metadata?.red_flags || [],
  });
  return { controller, state, storage, reads, writes, timers, cancelled, events, properties, classes, view, pet, sticker, select };
}
