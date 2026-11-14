"""U16: actual app rendering and downloads with synthetic task-owned workbooks."""

from contextlib import contextmanager
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import threading
import time
from urllib.parse import urlparse
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from marvis.app import create_app
from marvis.domain import TaskStatus
from marvis.repositories.tasks import TaskRepository
from tests.test_driver_report_bundle_api import _fixture


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium report-card checks.",
)]


@contextmanager
def _serve(app):
    import uvicorn

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline
            time.sleep(0.02)
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        listener.close()
        assert not thread.is_alive()


@pytest.mark.parametrize("count,locale,theme", [(count, locale, "light") for count in (1, 4, 5) for locale in ("zh", "en")] + [(5, "en", "dark")])
def test_report_card_alignment_names_and_guarded_downloads(tmp_path, count, locale, theme):
    from openpyxl import Workbook
    from playwright.sync_api import expect, sync_playwright

    app = create_app(tmp_path / "workspace")
    client = TestClient(app)
    task_id, paths, ids = _fixture(client, count=count)
    for index, path in enumerate(paths, start=1):
        workbook = Workbook()
        workbook.active.append(["Synthetic report", index])
        workbook.save(path)
        workbook.close()
    names = [
        "用户的模型名",
        "用户自行命名的模型-" + "保持完整名称" * 12,
        "我的模型_003",
        "已完成",
        "支用T卡 005",
    ][:count]
    repo = TaskRepository(app.state.settings.db_path)
    for status in (TaskStatus.SCANNED, TaskStatus.RUNNING, TaskStatus.EXECUTED, TaskStatus.SUCCEEDED):
        repo.update_status(task_id, status, "Synthetic reports prepared")
    repo.add_agent_message(task_id, role="assistant", stage="chat", content="Synthetic report delivery", metadata={
        "kind": "result",
        "tables": [{"title": "模型指标", "columns": ["模型", "AUC"], "rows": [[names[0], 0.75]]}],
        "report_downloads": [
            {"report_id": report_id, "model_name": name,
             "download_url": f"/api/tasks/{task_id}/driver-reports/{report_id}/download"}
            for name, report_id in zip(names, ids, strict=True)
        ],
    })
    artifacts = Path(os.environ.get("MARVIS_U16_ARTIFACTS", str(tmp_path / "screens")))
    artifacts.mkdir(parents=True, exist_ok=True)
    with _serve(app) as address, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(8000)
            # Establish the synthetic browser session through the real local
            # identity boundary before the app's normal /me background read.
            assert page.request.get(address).ok
            identity = page.request.post(f"{address}/api/production-governance/principals/bootstrap",
                data={"display_name": "下载卡测试人员"},
                headers={"x-marvis-governance-admin": app.state.plugin_admin_token})
            assert identity.ok, identity.text()
            errors = []
            loaded_source_hashes = {}
            source_paths = {
                f"/static/{name}": Path(__file__).resolve().parents[1] / "marvis/static" / name
                for name in ("app.js", "js/report-download-card.js", "css/workbench-shell.css", "js/i18n-en.js")
            }

            def record_source(request):
                path = urlparse(request.url).path
                if path in source_paths:
                    loaded_source_hashes[path] = hashlib.sha256(request.response().body()).hexdigest()

            page.on("requestfinished", record_source)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append({"message": message.text, "location": message.location}) if message.type == "error" else None)
            page.add_init_script(
                "localStorage.clear();"
                f"localStorage.setItem('marvis_ui_locale',{json.dumps(locale)});"
                f"localStorage.setItem('marvis_theme',{json.dumps(theme)});"
                "localStorage.setItem('marvis_theme_preference_version','1');"
            )
            page.goto(f"{address}/?task={task_id}")
            page.wait_for_selector("body:not(.app-booting)")
            card = page.locator(".report-result-download")
            expect(card).to_be_visible()
            assert "MARVIS" in page.title()
            assert f"task={task_id}" in page.url
            assert page.locator("vite-error-overlay, nextjs-portal").count() == 0
            buttons = card.locator("[data-agent-report-download]")
            expect(buttons).to_have_count(count)
            for index, name in enumerate(names):
                expect(buttons.nth(index)).to_have_text("Download" if locale == "en" else "下载")
                expect(card.locator(".report-result-download-item > span").nth(index)).to_have_text(name)
            all_button = card.locator("[data-agent-reports-download-all]")
            expect(all_button).to_have_count(1 if count > 4 else 0)
            if count > 4:
                expect(all_button).to_have_text("Download all" if locale == "en" else "全部下载")
            geometry = card.evaluate("""card => {
              const rect = node => { const r=node.getBoundingClientRect(); return {x:r.x,y:r.y,width:r.width,height:r.height,right:r.right}; };
              return {card:rect(card), table:rect(card.parentElement.querySelector('.result-tables-card')),
                actionRight:card.getBoundingClientRect().right - parseFloat(getComputedStyle(card).paddingRight)
                  - parseFloat(getComputedStyle(card).borderRightWidth),
                rows:[...card.querySelectorAll('.report-result-download-item')].map(row => ({
                  label:rect(row.querySelector('span')),button:rect(row.querySelector('a')),
                  whiteSpace:getComputedStyle(row.querySelector('span')).whiteSpace,
                  lineHeight:parseFloat(getComputedStyle(row.querySelector('span')).lineHeight),
                }))};
            }""")
            assert abs(geometry["card"]["width"] - geometry["table"]["width"]) <= 1, geometry
            assert abs(geometry["card"]["x"] - geometry["table"]["x"]) <= 1, geometry
            first = geometry["rows"][0]["button"]
            for row in geometry["rows"]:
                assert row["whiteSpace"] == "nowrap", geometry
                assert row["label"]["height"] <= row["lineHeight"] + 1, geometry
                assert abs(row["button"]["width"] - first["width"]) <= 1, geometry
                assert abs(row["button"]["right"] - first["right"]) <= 1, geometry
                assert abs(row["button"]["right"] - geometry["actionRight"]) <= 1, geometry
                assert abs((row["label"]["y"] + row["label"]["height"] / 2)
                           - (row["button"]["y"] + row["button"]["height"] / 2)) <= 1, geometry
            card.scroll_into_view_if_needed()
            page.screenshot(path=str(artifacts / f"report-card-{count}-{locale}-{theme}.png"))
            with page.expect_download() as single:
                buttons.first.click()
            assert single.value.suggested_filename == paths[0].name
            assert Path(single.value.path()).read_bytes() == paths[0].read_bytes()
            if count > 4:
                with page.expect_download() as all_reports:
                    all_button.click()
                assert all_reports.value.suggested_filename.endswith(".zip")
                with ZipFile(BytesIO(Path(all_reports.value.path()).read_bytes())) as bundle:
                    assert len(bundle.namelist()) == count
                    assert [bundle.read(name) for name in bundle.namelist()] == [path.read_bytes() for path in paths]
            page.evaluate("""async locale => (await import('/static/js/i18n.js')).setUiLocale(locale)""", "zh" if locale == "en" else "en")
            expect(buttons.first).to_have_text("下载" if locale == "en" else "Download")
            for index, name in enumerate(names):
                expect(card.locator(".report-result-download-item > span").nth(index)).to_have_text(name)
            page.evaluate("""async locale => (await import('/static/js/i18n.js')).setUiLocale(locale)""", locale)
            expect(buttons.first).to_have_text("Download" if locale == "en" else "下载")
            assert set(loaded_source_hashes) == set(source_paths)
            # The existing modeling surface probes an optional blind holdout;
            # this synthetic ordinary task intentionally has none. Preserve
            # that specific 404 as evidence while failing every other error.
            expected_probe = f"{address}/api/tasks/{task_id}/blind-oot"
            explained_errors = [error for error in errors if isinstance(error, dict)
                and error["location"].get("url") == expected_probe
                and error["message"] == "Failed to load resource: the server responded with a status of 404 (Not Found)"]
            assert [error for error in errors if error not in explained_errors] == []
            (artifacts / f"report-card-{count}-{locale}-{theme}.json").write_text(json.dumps({
                "url": page.url, "title": page.title(), "viewport": {"width": 1440, "height": 1000},
                "report_count": count, "initial_locale": locale, "theme": theme, "geometry": geometry,
                "individual_download_matches": True, "bundle_matches": count > 4,
                "raw_model_names_preserved": True, "locale_round_trip": True, "console_errors": errors,
                "explained_console_errors": explained_errors,
                "explained_console_reason": "Ordinary modeling task has no optional blind holdout",
                "loaded_source_sha256": loaded_source_hashes,
                "individual_download_sha256": hashlib.sha256(paths[0].read_bytes()).hexdigest(),
            }, ensure_ascii=False, indent=2) + "\n")
        finally:
            browser.close()
