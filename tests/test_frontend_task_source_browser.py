"""Task source paths and native reveal action on the actual local application."""

import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from marvis import desktop_actions
from marvis.domain import TaskCreate, TaskStatus
from marvis.repositories.tasks import TaskRepository
from tests.test_frontend_error_feedback_browser import _RestartableApp


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium task source acceptance.",
)]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_task_source_snapshot_and_reveal_preserve_path_and_completed_status(tmp_path, monkeypatch, theme):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_U17_ARTIFACTS", str(tmp_path / "screens")))
    artifacts.mkdir(parents=True, exist_ok=True)
    source = tmp_path / "材料目录" / "用户自己的模型名称"
    source.mkdir(parents=True)
    app = _RestartableApp(tmp_path / "workspace")
    app.start()
    commands = []
    monkeypatch.setattr(desktop_actions, "finder_available", lambda: True)
    monkeypatch.setattr("marvis.routers.tasks.finder_available", lambda: True)
    monkeypatch.setattr(desktop_actions, "subprocess", SimpleNamespace(
        run=lambda argv, **_kwargs: commands.append(argv),
        DEVNULL=subprocess.DEVNULL, SubprocessError=subprocess.SubprocessError,
    ))
    try:
        repo = TaskRepository(app.server.config.app.state.settings.db_path)
        task = repo.create_task(TaskCreate(model_name="任务信息检查", model_version="", validator="pytest",
                                          source_dir=str(source), run_mode="manual"))
        current = TaskStatus.CREATED
        for status in [TaskStatus.SCANNED, TaskStatus.RUNNING, TaskStatus.EXECUTED, TaskStatus.REVIEW_REQUIRED]:
            repo.update_status(task.id, status, "synthetic fixture state", expected=current)
            current = status
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                reveals = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: reveals.append(request.url) if request.url.endswith("/source-directory/reveal") else None)
                page.add_init_script("localStorage.setItem('marvis_selected_task_id', " + json.dumps(task.id) + ");localStorage.setItem('marvis_ui_locale','zh');localStorage.setItem('marvis_theme_preference_version','1');localStorage.setItem('marvis_theme'," + json.dumps(theme) + ");")
                page.goto(app.url)
                page.wait_for_function("() => (!document.body.classList.contains('app-booting'))")
                assert "MARVIS" in page.title()
                assert page.url.startswith(app.url)
                assert page.locator("vite-error-overlay, nextjs-portal").count() == 0
                page.locator("#taskHeroToggle").click()
                expect(page.locator("#taskHeroDetails")).to_have_attribute("aria-hidden", "false")
                expect(page.locator("#actionErrorDetail")).to_have_text("验证已完成，需复核报告。")
                path = page.locator("#taskSnapshot .task-snapshot-copy strong")
                expect(path).to_have_text("…/材料目录/用户自己的模型名称")
                expect(path).to_have_attribute("title", str(source))
                expect(path).to_have_attribute("translate", "no")
                expect(page.locator("#taskSnapshot [data-copy]")).to_have_attribute("data-copy", str(source))
                button = page.locator("[data-reveal-task-source]")
                expect(button).to_have_text("在访达中显示")
                assert path.bounding_box()["x"] < button.bounding_box()["x"]
                page.locator("#taskHeroDetails").evaluate("async node => { await Promise.allSettled(node.getAnimations().map(animation => animation.finished)); }")
                geometry = page.locator("#taskHeroDetails").evaluate("""node => {
                    const panel = node.getBoundingClientRect();
                    const button = node.querySelector('[data-reveal-task-source]').getBoundingClientRect();
                    return {panelBottom: panel.bottom, buttonBottom: button.bottom};
                }""")
                assert geometry["buttonBottom"] <= geometry["panelBottom"], geometry
                page.screenshot(path=str(artifacts / f"task-source-zh-{theme}.png"))
                with page.expect_response(lambda response: response.url.endswith("/source-directory/reveal")) as response:
                    button.click()
                assert response.value.status == 200
                assert len(reveals) == 1
                assert commands == [["/usr/bin/open", "-R", str(source.resolve())]]
                page.evaluate("""async () => { const {setUiLocale}=await import('./static/js/i18n.js');await setUiLocale('en'); }""")
                expect(button).to_have_text("Show in Finder")
                expect(path).to_have_text("…/材料目录/用户自己的模型名称")
                expect(path).to_have_attribute("title", str(source))
                expect(page.locator("#actionErrorDetail")).to_have_text("Validation complete; review the reports.")
                page.screenshot(path=str(artifacts / f"task-source-en-{theme}.png"))
                page.evaluate("""async () => { const {setUiLocale}=await import('./static/js/i18n.js');await setUiLocale('zh'); }""")
                expect(button).to_have_text("在访达中显示")
                expect(path).to_have_text("…/材料目录/用户自己的模型名称")
                assert not errors, errors
                (artifacts / f"acceptance-{theme}.json").write_text(json.dumps({
                    "native_finder": False, "native_command_asserted": True,
                    "reveal_requests": len(reveals), "raw_path_preserved": True,
                    "locale_roundtrip": True, "page_errors": errors,
                }, ensure_ascii=False, indent=2) + "\n")
            finally:
                browser.close()
    finally:
        app.stop()
