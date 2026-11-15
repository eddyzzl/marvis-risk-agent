"""First-use notifications through the real app, local sessions and SQLite."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import threading
import time

import pytest

from marvis.app import create_app
from marvis.db_schema import connect


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium monitoring identity acceptance.",
)]


@contextmanager
def _server(workspace, **app_options):
    import uvicorn

    app = create_app(workspace, **app_options)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline, "local app did not start"
            time.sleep(0.02)
        yield app, base
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        sock.close()
        assert not thread.is_alive(), "local acceptance app did not stop"


def test_notifications_bootstrap_only_first_browser_session_and_preserve_roles(tmp_path):
    from playwright.sync_api import sync_playwright, expect

    artifacts = Path(os.environ.get("MARVIS_U13_ARTIFACTS", str(tmp_path / "screens")))
    artifacts.mkdir(parents=True, exist_ok=True)
    with _server(tmp_path / "workspace") as (app, base), sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            first = browser.new_context(viewport={"width": 1440, "height": 1000})
            first.add_init_script("localStorage.setItem('marvis_last_validator','界面验收负责人')")
            page = first.new_page()
            errors = []
            identity_responses = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("response", lambda response: identity_responses.append(response.status)
                    if "/api/production-governance/" in response.url else None)
            page.goto(base)
            page.locator("#operationsOpenButton").click()
            dialog = page.locator("#operationsDialog")
            expect(dialog.locator("[data-ops-body]")).to_contain_text("暂无已投递通知")
            expect(dialog.locator('[data-ops-form="claim"]')).to_have_count(0)
            expect(dialog.locator("[data-ops-runtime]")).to_contain_text("界面验收负责人")
            expect(dialog.locator("[data-ops-runtime]")).to_contain_text("配置人员")
            geometry = dialog.bounding_box()
            assert geometry["height"] < 650
            assert geometry["width"] <= 1000
            page.screenshot(path=str(artifacts / "first-use-notifications.png"))
            assert 403 not in identity_responses
            with connect(app.state.settings.db_path) as conn:
                identities = conn.execute("SELECT role,display_name FROM production_principals").fetchall()
                events = conn.execute("SELECT payload_json FROM production_governance_events WHERE event_type='principal.claimed'").fetchall()
            assert [(row["role"], row["display_name"]) for row in identities] == [("maker", "界面验收负责人")]
            assert json.loads(events[0]["payload_json"])["source"] == "first_use_auto"

            # The same session keeps its identity after refresh and reopening.
            page.reload()
            page.locator("#operationsOpenButton").click()
            expect(dialog.locator("[data-ops-body]")).to_contain_text("暂无已投递通知")
            dialog.locator('[data-ops-tab="schedules"]').click()
            dialog.locator('[data-ops-action="identity"]').click()
            expect(dialog.locator("[data-ops-body]")).to_contain_text("另一个浏览器会话")

            second = browser.new_context(viewport={"width": 1440, "height": 1000})
            other = second.new_page()
            other.on("pageerror", lambda error: errors.append(str(error)))
            other.goto(base)
            other.locator("#operationsOpenButton").click()
            claim = other.locator('[data-ops-form="claim"]')
            expect(claim).to_be_visible()
            expect(other.locator("[data-ops-runtime]")).to_be_hidden()
            expect(other.locator("#operationsDialog")).not_to_contain_text("后台状态未知")
            expect(claim.locator("select")).to_have_count(0)
            other.screenshot(path=str(artifacts / "second-session-bind.png"))
            claim.locator('[name="display_name"]').fill("独立复核人员")
            claim.locator('[name="role"][value="checker"]').check()
            claim.locator('button[type="submit"]').click()
            expect(other.locator("[data-ops-runtime]")).to_contain_text("独立复核人员")
            expect(other.locator("[data-ops-runtime]")).to_contain_text("复核人员")
            expect(other.locator('[data-ops-action="new"]')).to_be_hidden()
            other.evaluate("import('/static/js/i18n.js').then(module => module.setUiLocale('en'))")
            expect(other.locator("[data-ops-runtime]")).to_contain_text("Reviewer")
            expect(other.locator("[data-ops-runtime]")).to_contain_text("独立复核人员")
            other.evaluate("import('/static/js/i18n.js').then(module => module.setUiLocale('zh'))")
            expect(other.locator("[data-ops-runtime]")).to_contain_text("复核人员")
            other.screenshot(path=str(artifacts / "second-session-checker.png"))
            with connect(app.state.settings.db_path) as conn:
                roles = [row[0] for row in conn.execute("SELECT role FROM production_principals ORDER BY created_at")]
            assert roles == ["maker", "checker"]
            assert errors == []
            (artifacts / "acceptance.json").write_text(json.dumps({
                "roles": roles, "first_dialog_geometry": geometry,
                "page_errors": errors, "carrier": "real Chromium + local app + SQLite",
                "identity_http_statuses": identity_responses,
            }, ensure_ascii=False, indent=2))
        finally:
            browser.close()
