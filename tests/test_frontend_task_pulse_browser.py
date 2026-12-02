"""Measure selected-task polling through the shipped app in real Chromium.

The API is a deterministic running two-model batch fixture. Default visibility
checks synthesize document.hidden and visibilitychange. The separately enabled
headful cases switch two native tabs and leave document.hidden untouched.
"""

import copy
import hashlib
import json
import os
import subprocess
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium task-pulse measurements.",
)]


def _wait_until(page, predicate, *, timeout_ms=8000):
    deadline = time.monotonic() + timeout_ms / 1000
    while not predicate():
        assert time.monotonic() < deadline, "Browser fixture condition did not arrive before the deadline"
        page.wait_for_timeout(20)


def _pulse_count(state):
    return sum(row["path"].endswith("/pulse") for row in state["requests"])


@contextmanager
def _pulse_browser(playwright, *, headful, artifacts, test_name):
    from playwright.sync_api import Error as PlaywrightError

    if not headful:
        browser = playwright.chromium.launch()
        try:
            yield browser, browser.new_context(viewport={"width": 1440, "height": 1000})
        finally:
            browser.close()
        return

    # launch() enables focus emulation in its own CDP session, which makes every
    # tab appear visible. A fresh owned Chromium process plus no_defaults leaves
    # native visibility intact; its profile and process never belong to a user.
    with tempfile.TemporaryDirectory(prefix="marvis-f1-native-chromium-") as directory:
        log_path = artifacts / f"{test_name}.chromium.log"
        with log_path.open("wb") as output:
            process = subprocess.Popen([
                playwright.chromium.executable_path,
                f"--user-data-dir={directory}", "--remote-debugging-port=0",
                "--remote-debugging-address=127.0.0.1", "--no-first-run",
                "--no-default-browser-check", "--password-store=basic", "--use-mock-keychain",
                "--disable-search-engine-choice-screen", "--disable-sync",
                "--disable-background-networking", "--disable-component-update",
                "--window-size=1440,1000", "about:blank",
            ], stdout=output, stderr=subprocess.STDOUT)
            browser = None
            try:
                try:
                    endpoint = Path(directory) / "DevToolsActivePort"
                    deadline = time.monotonic() + 10
                    while not endpoint.exists():
                        if process.poll() is not None or time.monotonic() >= deadline:
                            raise RuntimeError(f"Chromium did not expose a local CDP endpoint; exit={process.poll()}; log={log_path}")
                        time.sleep(0.05)
                    port = int(endpoint.read_text().splitlines()[0])
                    browser = playwright.chromium.connect_over_cdp(
                        f"http://127.0.0.1:{port}", no_defaults=True, timeout=10_000,
                    )
                except (PlaywrightError, OSError, RuntimeError, ValueError) as error:
                    (artifacts / f"{test_name}.json").write_text(json.dumps({
                        "status": "blocked", "visibility_method": "native headful Chromium tab switch",
                        "blocker": str(error), "chromium_log": str(log_path),
                    }, ensure_ascii=False, indent=2))
                    pytest.skip(f"Native headful Chromium cannot be controlled: {error}")
                yield browser, browser.contexts[0]
            finally:
                try:
                    if browser is not None:
                        browser.close()
                finally:
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=5)


@pytest.fixture
def pulse_page(request):
    playwright = pytest.importorskip("playwright.sync_api")
    fixture_options = getattr(request, "param", {})
    headful = bool(fixture_options.get("headful"))
    idle_children = bool(fixture_options.get("idle_children"))
    visibility_method = "native headful Chromium tab switch" if headful else "synthetic document.hidden + visibilitychange"
    base = {**_real_modeling_task(), "task_type": "validation", "run_mode": "agent",
            "validation_workflow_version": 2, "status": "validating",
            "active_job_kind": "agent", "report_available": False}
    parent = {**base, "id": "pulse-batch", "model_name": "轮询模型验证批次",
              "task_type": "validation_batch", "item_count": 2,
              "active_job_kind": "validation_batch"}
    children = {
        "pulse-one": {**base, "id": "pulse-one", "model_name": "轮询模型一"},
        "pulse-two": {**base, "id": "pulse-two", "model_name": "轮询模型二"},
    }
    if idle_children:
        parent.update(status="scanned", active_job_kind=None)
        for child in children.values():
            child.update(status="scanned", active_job_kind=None)
    solo = {**base, "id": "pulse-solo", "model_name": "独立轮询任务"}
    contents = {"pulse-one": "模型一进展：检查样本甲。", "pulse-two": "模型二进展：等待校验。",
                "pulse-solo": "独立任务：等待样本检查。"}
    state = {
        "parent": parent, "children": children, "solo": solo, "contents": contents,
        "versions": {key: 0 for key in contents}, "batch_revision": 0, "list_revision": 0,
        "requests": [], "hold_resource": None, "held": [], "measurements": {},
        "loaded_source_hashes": {},
    }
    errors = []
    artifacts = Path(os.environ.get("MARVIS_F1_UI_ARTIFACT_DIR", "/tmp/marvis-f1-ui"))
    artifacts.mkdir(parents=True, exist_ok=True)
    source_files = {
        f"/static/{name}": Path(__file__).resolve().parents[1] / "marvis/static" / name
        for name in ("app.js", "js/polling.js", "js/agent-message-reader.js", "js/workbench-task-pulse.js",
                     "js/operations-controller.js",
                     "js/validation-batch.js", "js/v2/plan_rail_controller.js")
    }
    state["source_files"] = source_files

    def pulse_payload(task_id, resource_id):
        revision = state["versions"].get(resource_id, 0)
        return {
            "task_id": task_id, "resource_task_id": resource_id,
            "versions": {
                "task": "parent-0" if task_id == "pulse-batch" else f"{task_id}-{revision}",
                "model_task": f"{resource_id}-{revision}",
                "messages": f"{resource_id}-{revision}",
                "evidence": f"{resource_id}-0", "report_fields": f"{resource_id}-0",
                "contract": f"{resource_id}-0", "plans": f"{resource_id}-0",
                "batch": f"batch-{state['batch_revision']}",
                "task_list": f"list-{state['list_revision']}",
            },
        }

    with (_serve_smoke_page("") as address, playwright.sync_playwright() as pw,
          _pulse_browser(pw, headful=headful, artifacts=artifacts, test_name=request.node.name) as (browser, context)):
        page = context.pages[0] if headful and context.pages else context.new_page()
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.set_default_timeout(8000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            if headful:
                blank = page.context.new_page()
                blank.goto(address)
                state["blank_page"] = blank
                page.bring_to_front()

            def capture_source(browser_request):
                path = urlparse(browser_request.url).path
                if path in source_files:
                    response = browser_request.response()
                    if response and response.status == 200:
                        state["loaded_source_hashes"][path] = hashlib.sha256(response.body()).hexdigest()

            page.on("requestfinished", capture_source)

            def api(route):
                parsed = urlparse(route.request.url)
                path = parsed.path
                state["requests"].append({"time": time.monotonic(), "path": path,
                                          "query": parsed.query, "method": route.request.method})
                if path.endswith("/pulse"):
                    task_id = path.split("/")[3]
                    resource_id = parse_qs(parsed.query).get("child_task_id", [task_id])[0]
                    payload = pulse_payload(task_id, resource_id)
                    if state["hold_resource"] == resource_id:
                        state["hold_resource"] = None
                        state["held"].append((route, copy.deepcopy(payload)))
                    else:
                        route.fulfill(json=payload)
                elif path == "/api/production-governance/session":
                    route.fulfill(json={"principal": {"id": "fixture-maker", "role": "maker"}, "can_auto_bind": False})
                elif path == "/api/operations/inbox":
                    route.fulfill(json={"notifications": []})
                elif path == "/api/tasks":
                    route.fulfill(json=[state["parent"], state["solo"]])
                elif path == "/api/validation-batches/pulse-batch":
                    route.fulfill(json={
                        "batch": {"parent_task_id": "pulse-batch", "item_count": 2,
                                  "status": "awaiting_confirmation" if idle_children else "running"},
                        "items": [{"child_task_id": key, "model_name": child["model_name"],
                                   "status": "failed" if child["status"] == "failed" else
                                             "running" if child["active_job_kind"] else "awaiting_confirmation"}
                                  for key, child in state["children"].items()],
                    })
                elif path in {f"/api/tasks/{key}" for key in state["children"]}:
                    route.fulfill(json=state["children"][path.split("/")[-1]])
                elif path == "/api/tasks/pulse-solo":
                    route.fulfill(json=state["solo"])
                elif path.endswith("/agent/messages"):
                    task_id = path.split("/")[3]
                    content = state["contents"].get(task_id)
                    messages = [] if content is None else [{
                        "id": f"{task_id}-message", "task_id": task_id, "role": "assistant",
                        "content": content, "stage": "done", "metadata": {},
                        "created_at": "2026-11-13T00:00:00Z",
                    }]
                    route.fulfill(json={"messages": messages, "incremental": False})
                elif path.endswith("/plans"):
                    route.fulfill(json={"plans": []})
                elif path.endswith("/report-fields"):
                    route.fulfill(json={"metric_values": {}, "metric_table_sections": []})
                elif path in {"/api/branding", "/api/settings/execution-environment/options",
                              "/api/settings/llm", "/api/settings/memory-policy"}:
                    route.continue_()
                else:
                    route.fulfill(json={})

            page.route("**/api/**", api)
            page.add_init_script("""
                localStorage.clear();
                localStorage.setItem('marvis_ui_locale', 'zh');
                localStorage.setItem('marvis_theme', 'light');
                window.__pulseVisibilityEvents = [];
                document.addEventListener('visibilitychange', () => {
                    window.__pulseVisibilityEvents.push({ hidden: document.hidden, time: performance.now() });
                });
            """)
            if not headful:
                page.add_init_script("""
                    window.__pulseTestHidden = false;
                    Object.defineProperty(document, 'hidden', { configurable: true,
                        get: () => window.__pulseTestHidden });
                """)
            page.goto(address.rsplit("/", 1)[0] + "/?task=pulse-batch&item=pulse-one")
            page.wait_for_selector("body:not(.app-booting)")
            page.get_by_text(contents["pulse-one"], exact=True).wait_for()
            page.locator('#validationBatchSwitcher [data-batch-switch-child="pulse-one"][aria-checked="true"]').wait_for()
            _wait_until(page, lambda: _pulse_count(state) >= 3)
            page.wait_for_timeout(200)
            assert "MARVIS" in page.title()
            assert set(state["loaded_source_hashes"]) == set(source_files)
            yield page, state
            assert errors == []
        finally:
            for route, payload in state["held"]:
                route.fulfill(json=payload)
            page.mouse.move(1400, 950)
            page.screenshot(path=str(artifacts / f"{request.node.name}.png"))
            (artifacts / f"{request.node.name}.json").write_text(json.dumps({
                "measurements": state["measurements"], "requests": state["requests"],
                "page_errors": errors, "visibility_method": visibility_method,
                "principal_fixture": {"id": "fixture-maker", "role": "maker"},
                "selected_child_has_active_job": bool(state["children"]["pulse-one"]["active_job_kind"]),
                "browser_version": browser.version,
                "playwright_no_defaults": headful,
                "loaded_source_hashes": state["loaded_source_hashes"],
                "disk_source_hashes_at_finish": {
                    name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in source_files.items()
                },
                "visibility_events": page.evaluate("window.__pulseVisibilityEvents || []"),
            }, ensure_ascii=False, indent=2))


def test_running_batch_poll_budget_and_visibility_resume(pulse_page):
    page, state = pulse_page
    start = time.monotonic()
    cursor = len(state["requests"])
    page.wait_for_timeout(60_000)
    visible = state["requests"][cursor:]
    state["measurements"]["visible"] = {
        "duration_seconds": time.monotonic() - start, "api_requests": len(visible),
        "paths": dict(Counter(row["path"] for row in visible)),
    }
    assert 1 <= len(visible) <= 60, state["measurements"]["visible"]
    pulses = [row for row in visible if row["path"].endswith("/pulse")]
    assert pulses
    assert all(row["path"] == "/api/tasks/pulse-batch/pulse" for row in pulses), pulses
    assert all(parse_qs(row["query"]) == {"child_task_id": ["pulse-one"]} for row in pulses), pulses

    page.evaluate("window.__pulseTestHidden = true; document.dispatchEvent(new Event('visibilitychange'))")
    start = time.monotonic()
    cursor = len(state["requests"])
    page.wait_for_timeout(60_000)
    hidden = state["requests"][cursor:]
    state["measurements"]["hidden"] = {
        "duration_seconds": time.monotonic() - start, "api_requests": len(hidden),
    }
    assert hidden == []

    pulse_before = _pulse_count(state)
    start = time.monotonic()
    page.evaluate("window.__pulseTestHidden = false; document.dispatchEvent(new Event('visibilitychange'))")
    _wait_until(page, lambda: _pulse_count(state) > pulse_before, timeout_ms=1000)
    elapsed = time.monotonic() - start
    state["measurements"]["resume_seconds"] = elapsed
    assert elapsed <= 1


def test_child_same_length_message_status_and_switches_keep_current_view(pulse_page):
    page, state = pulse_page
    old = state["contents"]["pulse-one"]
    new = "模型一进展：检查样本乙。"
    assert len(new) == len(old)
    state["contents"]["pulse-one"] = new
    state["children"]["pulse-one"].update(status="failed", active_job_kind=None)
    state["versions"]["pulse-one"] += 1
    state["batch_revision"] += 1
    start = time.monotonic()
    page.wait_for_function("text => document.getElementById('agentMessages')?.textContent.includes(text)"
                           " && document.querySelector('[data-batch-switch-child=\"pulse-one\"]')?.dataset.tone === 'fail'",
                           arg=new, timeout=2000, polling=20)
    elapsed = time.monotonic() - start
    state["measurements"]["same_length_message_and_status_seconds"] = elapsed
    assert elapsed <= 2
    assert page.get_by_text(old, exact=True).count() == 0
    artifacts = Path(os.environ.get("MARVIS_F1_UI_ARTIFACT_DIR", "/tmp/marvis-f1-ui"))
    page.screenshot(path=str(artifacts / "same_length_message_status.png"))

    # Hold a real pulse response across each navigation boundary. The late
    # resource must not repaint the newly selected model or independent task.
    late_one = "模型一迟到：旧视图的新消息。"
    state["contents"]["pulse-one"] = late_one
    state["versions"]["pulse-one"] += 1
    state["hold_resource"] = "pulse-one"
    _wait_until(page, lambda: len(state["held"]) == 1)
    page.locator('[data-batch-switch-child="pulse-two"]').click()
    page.get_by_text(state["contents"]["pulse-two"], exact=True).wait_for()
    route, payload = state["held"].pop()
    cursor = len(state["requests"])
    route.fulfill(json=payload)
    page.wait_for_timeout(200)
    assert page.locator('[data-batch-switch-child="pulse-two"]').get_attribute("aria-checked") == "true"
    assert page.get_by_text(new, exact=True).count() == 0
    assert page.get_by_text(late_one, exact=True).count() == 0
    assert page.get_by_text(state["contents"]["pulse-two"], exact=True).is_visible()
    assert not any(row["path"].startswith("/api/tasks/pulse-one/")
                   for row in state["requests"][cursor:])

    previous_two = state["contents"]["pulse-two"]
    late_two = "模型二迟到：旧任务的新消息。"
    state["contents"]["pulse-two"] = late_two
    state["versions"]["pulse-two"] += 1
    state["hold_resource"] = "pulse-two"
    _wait_until(page, lambda: len(state["held"]) == 1)
    page.locator('[data-task-id="pulse-solo"] .task-row').click()
    page.get_by_text(state["contents"]["pulse-solo"], exact=True).wait_for()
    route, payload = state["held"].pop()
    cursor = len(state["requests"])
    route.fulfill(json=payload)
    page.wait_for_timeout(200)
    assert page.locator('[data-task-id="pulse-solo"] .task-row').get_attribute("aria-current") == "true"
    assert page.get_by_text(previous_two, exact=True).count() == 0
    assert page.get_by_text(late_two, exact=True).count() == 0
    assert page.get_by_text(state["contents"]["pulse-solo"], exact=True).is_visible()
    assert not any(row["path"].startswith("/api/tasks/pulse-two/")
                   for row in state["requests"][cursor:])


@pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_HEADFUL_VISIBILITY") != "1",
    reason="Set MARVIS_RUN_PLAYWRIGHT_HEADFUL_VISIBILITY=1 for native two-tab visibility checks.",
)
@pytest.mark.parametrize(("pulse_page", "hidden_duration_ms"), [
    ({"headful": True}, 60_000),
    ({"headful": True, "idle_children": True}, 100),
], indirect=["pulse_page"], ids=["background-60s", "background-100ms"])
def test_headful_tabs_pause_requests_and_resume_pulse(pulse_page, hidden_duration_ms):
    page, state = pulse_page
    blank = state["blank_page"]
    assert page.evaluate("document.hidden") is False
    assert page.evaluate("Object.hasOwn(document, 'hidden')") is False
    assert page.evaluate("typeof window.__pulseTestHidden") == "undefined"
    state["measurements"]["milliseconds_since_previous_pulse_before_hiding"] = (
        time.monotonic() - max(row["time"] for row in state["requests"] if row["path"].endswith("/pulse"))
    ) * 1000
    cursor = len(state["requests"])
    blank.bring_to_front()
    try:
        _wait_until(page, lambda: page.evaluate("document.hidden"), timeout_ms=3000)
    except AssertionError:
        blocker = {"app_hidden": page.evaluate("document.hidden"),
                   "blank_hidden": blank.evaluate("document.hidden"), "blank_url": blank.url}
        state["measurements"]["blocker"] = blocker
        pytest.fail(f"Headful Chromium did not expose native document.hidden=true: {blocker}")
    assert blank.evaluate("document.hidden") is False
    start = time.monotonic()
    page.wait_for_timeout(hidden_duration_ms)
    assert page.evaluate("document.hidden") is True
    hidden_requests = state["requests"][cursor:]
    state["measurements"]["native_hidden"] = {
        "requested_duration_ms": hidden_duration_ms,
        "duration_seconds": time.monotonic() - start,
        "document_hidden": True, "api_requests": len(hidden_requests),
    }
    assert hidden_requests == []

    before = _pulse_count(state)
    start = time.monotonic()
    page.bring_to_front()
    assert page.evaluate("document.hidden") is False
    _wait_until(page, lambda: _pulse_count(state) > before, timeout_ms=1000)
    elapsed = time.monotonic() - start
    state["measurements"]["native_resume_seconds"] = elapsed
    assert elapsed <= 1
    transitions = page.evaluate("window.__pulseVisibilityEvents")
    assert [event["hidden"] for event in transitions[-2:]] == [True, False]
    state["measurements"]["native_hidden_event_duration_ms"] = transitions[-1]["time"] - transitions[-2]["time"]

    # A concurrently edited asset would make the brief-resume evidence stale.
    # Compare the bytes actually loaded by Chromium with the current files.
    disk_hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest()
                   for name, path in state["source_files"].items()}
    state["measurements"]["loaded_sources_match_current_files"] = state["loaded_source_hashes"] == disk_hashes
    assert state["loaded_source_hashes"] == disk_hashes
