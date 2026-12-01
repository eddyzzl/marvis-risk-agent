"""The manual SQL panel only discovers the visible, selected source."""
import json
import os
from pathlib import Path
import sqlite3
import threading

import pytest

from marvis.app import create_app
from marvis.data import sql_sources
from marvis.db import TaskRepository
from marvis.domain import TaskCreate
from marvis.settings import build_settings
from tests.test_frontend_model_diagnostic_panel import local_server


@pytest.mark.e2e
@pytest.mark.skipif(os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable desktop SQL smoke.")
def test_schema_selection_ignores_stale_discovery_and_refreshes_current_choice(tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    settings = build_settings(tmp_path / "workspace")
    app = create_app(settings, operations_scheduler="external")
    names = ["January", "February"]
    config = {}
    for name in names:
        path = tmp_path / (name + ".sqlite")
        with sqlite3.connect(path) as conn:
            conn.execute(f"CREATE TABLE {name} (amount INTEGER)")
        config[name] = {"backend": "sqlite", "path": str(path)}
    (settings.workspace / "sql_sources.json").write_text(json.dumps(config))
    task = TaskRepository(settings.db_path).create_task(TaskCreate(
        model_name="SQL source catalog", model_version="v1", validator="Reviewer",
        source_dir=str(tmp_path), task_type="data_join", run_mode="manual"))
    calls, first_started, release_first = [], threading.Event(), threading.Event()
    connect_source = sql_sources.read_only_connect

    def connect_tracked(spec):
        calls.append(spec.name)
        if spec.name == names[0]:
            first_started.set()
            assert release_first.wait(20), "first discovery stayed blocked"
        return connect_source(spec)
    monkeypatch.setattr(sql_sources, "read_only_connect", connect_tracked)

    with local_server(app) as url, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url + "/?task=" + task.id, wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            page.locator("#taskInspectorToggle").click()
            source = page.locator("[data-sql-source]")
            playwright.expect(source.locator("option")).to_have_count(2)
            assert calls == []
            page.locator("#sqlImportPanel summary").click()
            assert first_started.wait(5)
            february = sql_sources.source_identity("February")
            source.select_option(february)
            schema = page.locator("[data-sql-schema]")
            playwright.expect(schema).to_contain_text("February")
            with page.expect_response(lambda response: response.url.endswith(sql_sources.source_identity("January"))):
                release_first.set()
            playwright.expect(schema).to_contain_text("February")
            page.locator("[data-sql-refresh]").click()
            playwright.expect(schema).to_contain_text("February")
            playwright.expect(source).to_have_value(february)
            playwright.expect(page.locator("[data-sql-propose]")).to_be_enabled()
            assert calls == ["January", "February", "February"]
            assert not errors
            if directory := os.getenv("MARVIS_VISUAL_ARTIFACT_DIR"):
                Path(directory).mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(Path(directory) / "sql-source-selection.png"))
        finally:
            release_first.set()
            browser.close()
