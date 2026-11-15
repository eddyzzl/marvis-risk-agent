"""English UI readiness is atomic, retryable and owned by the latest request."""

from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
PRELUDE = r'''
import assert from "node:assert/strict";
import * as i18n from "./marvis/static/js/i18n.js";
const entries = {"新建任务": "New task"};
function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
}
function fixture(saved = null) {
  const events = [], attributes = new Map(), writes = [];
  const listeners = new Map();
  let observed = 0, disconnected = 0, callback;
  const store = new Map(saved ? [[i18n.UI_LOCALE_STORAGE_KEY, saved]] : []);
  const storage = {
    getItem: key => store.get(key) ?? null,
    setItem(key, value) { store.set(key, value); writes.push([key, value]); },
  };
  const root = {
    nodeType: 1, tagName: "HTML", dataset: {},
    setAttribute: (key, value) => attributes.set(key, value),
    getAttribute: key => attributes.get(key),
    hasAttribute: key => attributes.has(key),
    matches: () => false, closest: () => null,
  };
  const text = {nodeType: 3, data: "新建任务", parentElement: root};
  const doc = {
    documentElement: root,
    defaultView: {
      CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
      MutationObserver: class {
        constructor(listener) { callback = listener; }
        observe() { observed += 1; }
        disconnect() { disconnected += 1; }
      },
      NodeFilter: {SHOW_ELEMENT: 1, SHOW_TEXT: 4, FILTER_ACCEPT: 1, FILTER_REJECT: 2},
    },
    addEventListener(type, listener) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(listener);
    },
    removeEventListener(type, listener) { listeners.get(type)?.delete(listener); },
    querySelectorAll: () => [],
    dispatchEvent(event) {
      events.push({type: event.type, detail: event.detail});
      listeners.get(event.type)?.forEach(listener => listener(event));
    },
    createTreeWalker() { let visited = false; return {nextNode() { if (visited) return null; visited = true; return text; }}; },
  };
  root.ownerDocument = doc;
  return {doc, storage, store, writes, events, attributes, text,
    observed: () => observed, disconnected: () => disconnected,
    mountText() {
      const added = {nodeType: 3, data: "新建任务", parentElement: root};
      callback([{type: "childList", addedNodes: [added]}]);
      return added;
    },
  };
}
'''


def _node(script: str) -> None:
    result = subprocess.run(
        ["node", "--input-type=module", "-e", PRELUDE + script],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_chinese_startup_never_loads_the_english_dictionary():
    _node(r'''
let loads = 0;
i18n.__setI18nStateForTests({dictionaryLoader: () => { loads += 1; return {EN_UI: entries}; }});
const f = fixture();
const ready = i18n.installUiLanguage({document: f.doc, storage: f.storage});
assert.ok(ready instanceof Promise);
assert.equal(i18n.installUiLanguage({document: f.doc, storage: f.storage}), ready);
assert.equal(await ready, "zh");
assert.equal(loads, 0);
assert.equal(f.attributes.get("lang"), "zh-CN");
assert.equal(f.text.data, "新建任务");
assert.equal(f.observed(), 0);
assert.deepEqual(f.events, []);
assert.deepEqual(f.writes, []);
''')


def test_saved_english_startup_waits_for_translation_and_emits_one_initial_change():
    _node(r'''
const download = deferred();
i18n.__setI18nStateForTests({dictionaryLoader: () => download.promise});
const f = fixture("en");
const changes = [];
i18n.onUiLocaleChange((locale, detail) => changes.push({locale, detail}), f.doc);
let settled = false;
const ready = i18n.installUiLanguage({document: f.doc, storage: f.storage});
ready.then(() => { settled = true; });
await Promise.resolve();
assert.equal(settled, false);
assert.equal(i18n.getUiLocale(), "zh");
assert.equal(f.attributes.has("lang"), false);
assert.equal(f.observed(), 0);
assert.equal(i18n.t("新建任务"), "新建任务");
download.resolve({EN_UI: entries});
assert.equal(await ready, "en");
assert.equal(f.attributes.get("lang"), "en");
assert.equal(f.text.data, "New task");
assert.equal(i18n.t("新建任务"), "New task");
assert.equal(f.observed(), 1);
assert.equal(f.mountText().data, "New task");
assert.deepEqual(f.events, [{type: i18n.UI_LOCALE_CHANGE_EVENT, detail: {locale: "en", initial: true}}]);
assert.deepEqual(changes, [{locale: "en", detail: {locale: "en", initial: true}}]);
assert.equal(await i18n.installUiLanguage({document: f.doc, storage: f.storage}), "en");
assert.equal(f.events.length, 1);
assert.deepEqual(f.writes, []);
await i18n.setUiLocale("zh", {document: f.doc, storage: f.storage});
assert.equal(f.text.data, "新建任务");
assert.equal(f.disconnected(), 1);
assert.deepEqual(f.events, [
  {type: i18n.UI_LOCALE_CHANGE_EVENT, detail: {locale: "en", initial: true}},
  {type: i18n.UI_LOCALE_CHANGE_EVENT, detail: {locale: "zh"}},
]);
assert.deepEqual(changes.at(-1), {locale: "zh", detail: {locale: "zh"}});
''')


def test_concurrent_english_choices_share_one_download_and_commit_once():
    _node(r'''
const download = deferred();
let loads = 0;
i18n.__setI18nStateForTests({dictionaryLoader: () => { loads += 1; return download.promise; }});
const f = fixture("zh");
const options = {document: f.doc, storage: f.storage};
const first = i18n.setUiLocale("en", options);
const second = i18n.setUiLocale("en", options);
await Promise.resolve();
assert.equal(loads, 1);
assert.equal(i18n.getUiLocale(), "zh");
assert.deepEqual(f.writes, []);
download.resolve({EN_UI: entries});
await Promise.all([first, second]);
assert.equal(i18n.getUiLocale(), "en");
assert.equal(f.text.data, "New task");
assert.equal(f.writes.length, 1);
assert.deepEqual(f.events, [{type: i18n.UI_LOCALE_CHANGE_EVENT, detail: {locale: "en"}}]);
''')


def test_newer_chinese_choice_cancels_pending_english_but_reuses_loaded_dictionary():
    _node(r'''
const download = deferred();
let loads = 0;
i18n.__setI18nStateForTests({dictionaryLoader: () => { loads += 1; return download.promise; }});
const f = fixture("zh"), options = {document: f.doc, storage: f.storage};
const english = i18n.setUiLocale("en", options);
assert.equal(await i18n.setUiLocale("zh", options), "zh");
download.resolve({EN_UI: entries});
assert.equal(await english, "zh");
assert.equal(i18n.getUiLocale(), "zh");
assert.equal(f.store.get(i18n.UI_LOCALE_STORAGE_KEY), "zh");
assert.deepEqual(f.events, []);
assert.equal(f.observed(), 0);
assert.equal(await i18n.setUiLocale("en", options), "en");
assert.equal(loads, 1);
assert.equal(f.text.data, "New task");
''')


def test_failed_download_preserves_locale_and_storage_and_next_choice_retries():
    _node(r'''
const download = deferred();
const attempts = [];
i18n.__setI18nStateForTests({dictionaryLoader: attempt => {
  attempts.push(attempt);
  return attempt === 0 ? download.promise : {EN_UI: entries};
}});
const f = fixture("zh"), options = {document: f.doc, storage: f.storage};
const first = i18n.setUiLocale("en", options);
const second = i18n.setUiLocale("en", options);
download.reject(new Error("network failure"));
assert.deepEqual(await Promise.all([first, second]), ["zh", "zh"]);
assert.equal(i18n.getUiLocale(), "zh");
assert.equal(f.store.get(i18n.UI_LOCALE_STORAGE_KEY), "zh");
assert.deepEqual(f.writes, []);
assert.equal(f.text.data, "新建任务");
assert.deepEqual(f.events, [{type: i18n.UI_LOCALE_LOAD_ERROR_EVENT,
  detail: {requestedLocale: "en", code: "ui_locale_load_failed"}}]);
assert.deepEqual(attempts, [0]);
assert.equal(await i18n.setUiLocale("en", options), "en");
assert.deepEqual(attempts, [0, 1]);
assert.equal(f.store.get(i18n.UI_LOCALE_STORAGE_KEY), "en");
assert.equal(f.text.data, "New task");
''')


def test_saved_english_failure_keeps_preference_and_stale_failure_stays_silent():
    _node(r'''
const download = deferred();
let loads = 0;
i18n.__setI18nStateForTests({dictionaryLoader: () => ++loads === 1 ? download.promise : {EN_UI: entries}});
const f = fixture("en"), options = {document: f.doc, storage: f.storage};
const ready = i18n.installUiLanguage(options);
download.reject(new Error("network failure"));
assert.equal(await ready, "zh");
assert.equal(f.store.get(i18n.UI_LOCALE_STORAGE_KEY), "en");
assert.equal(f.attributes.get("lang"), "zh-CN");
assert.deepEqual(f.writes, []);
assert.equal(f.events.length, 1);
assert.equal(f.events[0].type, i18n.UI_LOCALE_LOAD_ERROR_EVENT);
assert.equal(await i18n.setUiLocale("en", options), "en");
await i18n.setUiLocale("zh", options);
const staleDownload = deferred();
i18n.__setI18nStateForTests({dictionaryLoader: () => staleDownload.promise});
const stale = i18n.setUiLocale("en", options);
await i18n.setUiLocale("zh", options);
const eventCount = f.events.length;
staleDownload.reject(new Error("obsolete network failure"));
assert.equal(await stale, "zh");
assert.equal(f.events.length, eventCount);
assert.equal(f.store.get(i18n.UI_LOCALE_STORAGE_KEY), "zh");
''')
