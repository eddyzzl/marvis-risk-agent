"""Error presentation and real local-service stop/restart in the shipped app."""

import json
import os
from pathlib import Path
import socket
import threading
import time

import pytest

from marvis.app import create_app


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium error and connection acceptance.",
)]


class _RestartableApp:
    def __init__(self, workspace):
        self.workspace = workspace
        self.port = 0
        self.server = None

    def start(self):
        import uvicorn

        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", self.port))
        self.port = self.sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.server = uvicorn.Server(uvicorn.Config(create_app(self.workspace), log_level="error", access_log=False))
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            assert self.thread.is_alive() and time.monotonic() < deadline
            time.sleep(0.02)

    def stop(self):
        if self.server is None:
            return
        self.server.should_exit = True
        self.thread.join(timeout=15)
        self.sock.close()
        assert not self.thread.is_alive()
        self.server = None


def test_real_service_disconnect_recovers_without_reload_and_errors_are_readable(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_F4_ARTIFACTS", str(tmp_path / "screens")))
    artifacts.mkdir(parents=True, exist_ok=True)
    app = _RestartableApp(tmp_path / "workspace")
    app.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page_errors = []
                requests = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.on("request", lambda request: requests.append({"url": request.url, "method": request.method}))
                page.goto(app.url)
                page.wait_for_function("() => (!document.body.classList.contains('app-booting'))")
                page.locator("#operationsOpenButton").click()
                expect(page.locator("[data-ops-body]")).to_contain_text("暂无已投递通知")
                page.locator('[data-ops-action="close"]').click()

                await_state = page.evaluate("""async () => {
                  const api = await import('./static/js/api.js');
                  window.feedbackApi = api;
                  window.pageIdentityBeforeReconnect = Math.random();
                  return window.pageIdentityBeforeReconnect;
                }""")
                app.stop()
                requests.clear()
                start = time.monotonic()
                page.locator("#operationsOpenButton").click()
                notice = page.locator("#connectionNotice")
                expect(notice).to_be_visible(timeout=2000)
                elapsed = time.monotonic() - start
                assert elapsed < 2
                expect(notice).to_have_text("连接已断开，正在重试")
                page.screenshot(path=str(artifacts / "service-stopped.png"))
                assert all(row["method"] == "GET" for row in requests)

                app.start()
                expect(notice).to_be_hidden(timeout=7000)
                assert page.evaluate("window.pageIdentityBeforeReconnect") == await_state
                page.locator('[data-ops-action="refresh"]').click()
                expect(page.locator("[data-ops-body]")).to_contain_text("暂无已投递通知")
                page.locator('[data-ops-action="close"]').click()

                # Use a real installed form consumer; its rejected submission
                # preserves the filled input and keeps diagnostics collapsed.
                page.evaluate("""async () => {
                  const { createContractForm } = await import('./static/js/contract-form.js');
                  const { ApiError } = window.feedbackApi;
                  const form = createContractForm({document, schema:{type:'object',required:['name'],properties:{name:{type:'string'}}},
                    onSubmit:async()=>{throw new ApiError('raw response',{status:409,detail:{code:'future_unknown_code',secret:'never-display'}});}});
                  form.element.id = 'feedbackContract';
                  document.querySelector('#workspaceWelcome').append(form.element);
                }""")
                form = page.locator("#feedbackContract")
                form.locator("input[type=text], input:not([type])").first.fill("用户的名称_001")
                form.locator("button[type=submit]").click()
                expect(form).to_contain_text("操作没有完成，请核对当前状态后重试。")
                expect(form.locator("details")).not_to_have_attribute("open", "")
                assert "future_unknown_code" not in form.inner_text()
                form.locator("summary").click()
                expect(form.locator("code")).to_have_text("future_unknown_code · HTTP 409")
                assert "never-display" not in form.inner_text()
                expect(form.locator("input[type=text], input:not([type])").first).to_have_value("用户的名称_001")

                page.evaluate("""async () => {
                  await (await import('./static/js/i18n.js')).setUiLocale('en');
                  window.dispatchEvent(new PromiseRejectionEvent('unhandledrejection',{promise:Promise.resolve(),reason:new DOMException('cancelled','AbortError')}));
                }""")
                expect(page.locator("#applicationErrorNotice")).to_be_hidden()
                page.evaluate("window.dispatchEvent(new PromiseRejectionEvent('unhandledrejection',{promise:Promise.resolve(),reason:new Error('never-display-auth-body')}))")
                global_error = page.locator("#applicationErrorNotice")
                expect(global_error).to_be_visible()
                expect(global_error).to_contain_text("The operation did not finish")
                assert "never-display" not in global_error.inner_text()
                page.screenshot(path=str(artifacts / "readable-error-en.png"))
                # Submit while already English, then restore Chinese on the
                # same DOM nodes. The user's own value stays unchanged.
                form.locator("button[type=submit]").click()
                expect(form.locator("summary")).to_have_text("Error details")
                page.evaluate("import('./static/js/i18n.js').then(m=>m.setUiLocale('zh'))")
                expect(form.locator("summary")).to_have_text("错误详情")
                expect(form).to_contain_text("操作没有完成，请核对当前状态后重试。")
                expect(page.locator(".ui-feedback")).to_have_attribute("aria-label", "应用状态")
                expect(form.locator("input[type=text], input:not([type])").first).to_have_value("用户的名称_001")
                assert not page_errors
                (artifacts / "acceptance.json").write_text(json.dumps({
                    "disconnect_notice_seconds": elapsed,
                    "recovered_without_reload": True,
                    "failed_actions_replayed": False,
                    "page_errors": page_errors,
                }, indent=2) + "\n")
            finally:
                browser.close()
    finally:
        app.stop()
