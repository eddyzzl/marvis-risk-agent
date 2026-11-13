"""Report actions are rendered and clicked in the shipped application."""
import os
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page, _SmokeHandler


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium UI checks.",
)]


@pytest.mark.parametrize(("task_type", "tool", "label", "prefix", "stream"), [
    ("modeling", "generate_model_report", "模型开发报告", "/", False),
    ("modeling", "generate_model_reports", "模型开发报告", "/", False),
    ("feature_analysis", "generate_feature_report", "特征分析报告", "/", False),
    ("vintage", "generate_risk_analysis_report", "风险分析报告", "/", False),
    ("modeling", "generate_model_report", "模型开发报告", "/mounted/", False),
    ("modeling", "generate_model_reports", "模型开发报告", "/", True),
], ids=["model", "models", "features", "risk", "mounted", "conversation"])
def test_report_downloads_use_center_actions_and_preserve_mount_path(task_type, tool, label, prefix, stream, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    task = {**_real_modeling_task(), "task_type": task_type, "status": "succeeded"}
    report_url = f"/api/tasks/{task['id']}/driver-report/download"
    messages = []
    if stream:
        messages = [{
            "id": "reports", "role": "assistant", "content": "报告生成完成",
            "metadata": {"kind": "result", "report_downloads": [
                {"label": "下载 LightGBM 报告", "download_url": report_url.replace("driver-report/", "driver-reports/lgb/")},
                {"label": "下载 XGBoost 报告", "download_url": report_url.replace("driver-report/", "driver-reports/xgb/")},
            ]},
        }]
    plan = {"id": "plan", "status": "done", "task_id": task["id"], "steps": [
        {"id": "report", "index": 0, "phase": "报告", "title": "生成报告", "status": "done",
         "tool_ref": {"plugin": "modeling", "tool": tool}},
    ]}
    downloads = []

    class ReportHandler(_SmokeHandler):
        def do_GET(self):  # noqa: N802
            path = urlparse(self.path).path
            if "/driver-report" in path and path.endswith("/download"):
                downloads.append(path)
                body = b"synthetic report"
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="report.xlsx"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                super().do_GET()

    # Chromium's native <a download> requests bypass page-level interception.
    # The fixture server therefore owns all download responses.
    monkeypatch.setattr("tests.test_frontend_playwright_smoke._SmokeHandler", ReportHandler)
    with _serve_smoke_page("", tasks=[task], messages_by_task={task['id']: messages},
                           plans_by_task={task['id']: [plan]}) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            origin = address.rsplit("/", 1)[0]
            # Serve identical app bytes under a deployment prefix. This makes
            # a leading-slash regression in the download handler observable.
            if prefix != "/":
                page.route("**/mounted/**", lambda route: route.fulfill(
                    response=route.fetch(url=route.request.url.replace(origin + prefix, origin + "/", 1))))

            def api(route):
                original_path = urlparse(route.request.url).path
                path = original_path.removeprefix("/mounted")
                if "/driver-report" in path and path.endswith("/download"):
                    route.continue_()
                elif path in {"/api/branding", "/api/tasks", "/api/settings/llm",
                              "/api/settings/execution-environment/options", "/api/settings/memory-policy"} \
                        or path.endswith(("/agent/messages", "/plans", "/evidence", "/report-fields")):
                    if original_path != path:
                        route.fulfill(response=route.fetch(url=origin + path))
                    else:
                        route.continue_()
                else:
                    route.fulfill(json={})

            page.route("**/api/**", api)
            page.add_init_script("localStorage.setItem('marvis_ui_locale','zh');")
            page.goto(origin + prefix + "?task=" + task["id"])
            page.wait_for_selector("body:not(.app-booting)")
            if stream:
                buttons = page.locator('[data-agent-report-download]')
                buttons.first.wait_for()
                assert buttons.count() == 2
                assert page.locator('[data-driver-report-download]').count() == 0
                for index, recipe in enumerate(['lgb', 'xgb']):
                    with page.expect_download() as download:
                        buttons.nth(index).click()
                    assert download.value.suggested_filename == 'report.xlsx', (download.value.url, downloads)
                    assert downloads[-1] == report_url.replace('driver-report/', f'driver-reports/{recipe}/')
            else:
                button = page.locator('#planDriverActions [data-driver-report-download]')
                button.wait_for()
                assert label in page.locator('#planDriverActions').inner_text()
                with page.expect_download() as download:
                    button.click()
                assert download.value.suggested_filename == 'report.xlsx'
                assert downloads == [prefix.rstrip('/') + report_url]
            assert page.locator('#workflowStepper [data-driver-report-download], #workflowStepper [data-plan-report-locate]').count() == 0
            assert errors == []
        finally:
            browser.close()
