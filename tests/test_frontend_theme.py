"""Theme preferences remain explicit while the rendered theme follows the OS."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest


STATIC = Path(__file__).resolve().parents[1] / "marvis" / "static"
MIGRATION_KEY = "marvis_theme_preference_version"


def _theme_run(storage, *, dark=True, actions="", blocked=False):
    script = f"""const values = new Map(Object.entries({json.dumps(storage)}));
const writes = [];
const elements = new Map();
const element = id => {{
  if (!elements.has(id)) elements.set(id, {{textContent: '', attributes: {{}},
    setAttribute(name, value) {{ this.attributes[name] = value; }} }});
  return elements.get(id);
}};
globalThis.document = {{body: {{dataset: {{}}}}, documentElement: {{dataset: {{}}, style: {{}}}},
  getElementById: element, querySelector: () => element('appThemeColor')}};
let dark = {json.dumps(dark)};
const listeners = [];
globalThis.window = {{matchMedia: () => ({{matches: dark, addEventListener: (_event, fn) => listeners.push(fn)}})}};
globalThis.localStorage = {{
  getItem(key) {{ if ({json.dumps(blocked)}) throw new Error('blocked'); return values.get(key) ?? null; }},
  setItem(key, value) {{ if ({json.dumps(blocked)}) throw new Error('blocked'); writes.push(['set', key, value]); values.set(key, value); }},
  removeItem(key) {{ if ({json.dumps(blocked)}) throw new Error('blocked'); writes.push(['remove', key]); values.delete(key); }},
}};
const {{createThemeController}} = await import({json.dumps((STATIC / 'js/theme.js').as_uri())});
const controller = createThemeController();
controller.restoreTheme();
controller.watchSystemTheme();
const snapshot = () => ({{preference: controller.preference, current: controller.current,
  body: document.body.dataset.theme, root: document.documentElement.dataset.theme,
  color: element('appThemeColor').attributes.content, storage: Object.fromEntries(values), writes: [...writes]}});
const initial = snapshot();
const systemChange = value => {{dark = value; for (const fn of listeners) fn({{matches: dark}});}};
{actions}
console.log(JSON.stringify({{initial, final: snapshot()}}));
"""
    result = subprocess.run(["node", "--input-type=module", "-e", script],
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize(("storage", "dark", "preference", "current"), [
    ({}, True, "system", "dark"),
    ({}, False, "system", "light"),
    ({"marvis_theme": "light"}, True, "system", "dark"),
    ({"marvis_theme": "dark"}, False, "dark", "dark"),
    ({"marvis_theme": "system"}, True, "system", "dark"),
    ({"marvis_theme": "light", MIGRATION_KEY: "1"}, True, "light", "light"),
    ({"marvis_theme": "unknown"}, True, "system", "dark"),
])
def test_theme_restore_uses_system_and_only_migrates_legacy_light(storage, dark, preference, current):
    state = _theme_run(storage, dark=dark)["initial"]
    assert state["preference"] == preference
    assert state["body"] == state["root"] == state["current"] == current
    assert state["color"] == ("#181818" if current == "dark" else "#ffffff")
    assert not any(action[:2] == ["set", "marvis_theme"] for action in state["writes"])
    if storage.get("marvis_theme") == "light" and MIGRATION_KEY not in storage:
        assert "marvis_theme" not in state["storage"]
    elif "marvis_theme" in storage:
        assert state["storage"]["marvis_theme"] == storage["marvis_theme"]


def test_system_changes_do_not_persist_a_preference_and_explicit_light_stays_locked():
    follow = _theme_run({}, actions="systemChange(false); systemChange(true);")
    assert follow["final"]["current"] == "dark"
    assert "marvis_theme" not in follow["final"]["storage"]
    locked = _theme_run({}, actions="controller.applyTheme('light'); systemChange(false); systemChange(true);")
    assert locked["final"]["current"] == "light"
    assert locked["final"]["storage"]["marvis_theme"] == "light"
    assert locked["final"]["storage"][MIGRATION_KEY] == "1"
    restored = _theme_run(locked["final"]["storage"], dark=True)
    assert restored["final"]["preference"] == restored["final"]["current"] == "light"


def test_explicit_system_choice_is_saved_but_subsequent_os_changes_do_not_rewrite_it():
    result = _theme_run({"marvis_theme": "dark"}, dark=False,
                        actions="controller.applyTheme('system'); systemChange(true); systemChange(false);")
    assert result["final"]["current"] == "light"
    assert result["final"]["preference"] == "system"
    assert [action for action in result["final"]["writes"] if action[:2] == ["set", "marvis_theme"]] == [
        ["set", "marvis_theme", "system"],
    ]


def test_blocked_storage_keeps_system_theme_and_allows_an_in_memory_choice():
    result = _theme_run({}, dark=True, blocked=True,
                        actions="controller.applyTheme('light'); systemChange(true);")
    assert result["initial"]["preference"] == "system"
    assert result["initial"]["current"] == "dark"
    assert result["final"]["preference"] == result["final"]["current"] == "light"
