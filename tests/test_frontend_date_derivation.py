"""Desktop dates: explicit form/Agent intake, real tools and saved data selection."""
# ruff: noqa: F811
import json
import os
from pathlib import Path

import pandas as pd
import pytest

from marvis.db_schema import connect
from marvis.llm_settings import save_llm_settings
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_date_derivation_workflows import date_scenario, command  # noqa: F401
from tests.test_preprocessing_workflows import scenario  # noqa: F401
from tests.test_preprocessing_natural_workflows import PreprocessingLLM
from tests.test_frontend_model_diagnostic_panel import local_server, _expand_results


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
                                               reason="Enable real Chromium date derivation acceptance.")]


@pytest.mark.parametrize("mode", ["manual", "agent"])
def test_date_form_and_agent_replay_download_and_saved_selection(date_scenario, mode, tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    client, task_id, registry, dataset, runs = date_scenario
    settings = client.app.state.settings
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE tasks SET run_mode=? WHERE id=?", (mode, task_id))
    llm = PreprocessingLLM()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm if mode == "agent" else None)
    def summary(self, **kwargs):
        if kwargs["caller"] == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if kwargs["caller"] == "reviewer_summary":
            return json.dumps({"summary": "合成日期流程验收。", "goal_met": None}, ensure_ascii=False)
        raise AssertionError(kwargs["caller"])
    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", summary)
    save_llm_settings(settings.workspace, {"default_model_id": "synthetic", "models": [{"model_id": "synthetic",
        "enabled": True, "display_name": "合成日期验收", "provider": "OpenAI Compatible", "api_base_url": "http://127.0.0.1:1/v1",
        "model_name": "never-invoked", "api_key": "synthetic-placeholder"}]})
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / ("dates-" + mode)
    directory.mkdir(parents=True, exist_ok=True)
    source = registry.resolve_verified_path(dataset.id)
    original = source.read_bytes()
    workspace = DataWorkspaceRepository(settings.db_path)
    snapshot = workspace.get_or_default(task_id)
    errors, bad, console = [], [], []
    with local_server(client.app) as url, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: console.append(message.text) if message.type in {"error", "warning"} else None)
        page.on("response", lambda response: bad.append({"url": response.url, "status": response.status}) if response.status >= 400 else None)
        page.add_init_script("localStorage.clear();localStorage.setItem('marvis_theme','light');localStorage.setItem('marvis_selected_task_id'," + json.dumps(task_id) + ");")
        try:
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            assert page.title() and page.url.startswith(url)
            assert page.locator("body").inner_text().strip()
            page.screenshot(path=str(directory / "initial.png"))
            if mode == "agent":
                page.locator("#agentComposerInput").fill(command(dataset))
                page.locator("#sendAgentMessageButton").click()
            else:
                page.locator("#taskInspectorToggle").click()
                page.locator("#preprocessingPanel > summary").click()
                page.wait_for_function("() => document.querySelector('#preprocessingDataset').options.length === 3")
                page.locator("#preprocessingDataset").select_option(dataset.id)
                page.locator("#preprocessingOperation").select_option("derive_date_features")
                page.locator("#preprocessingSubmit").click()
                playwright.expect(page.locator("#preprocessingStatus")).to_contain_text("请添加")
                assert not runs
                for name, value in (("Kind", "month"), ("Column", "date"), ("Format", "%Y-%m-%d"), ("Invalid", "reject")):
                    page.locator("#preprocessingDate" + name).select_option(value)
                page.locator("#preprocessingDateOutput").fill("月份原名")
                page.locator("#preprocessingDateAdd").click()
                playwright.expect(page.locator("#preprocessingDateRows")).to_contain_text("date → 月份原名")
                for name, value in (("Kind", "datediff"), ("Column", "date"), ("Format", "%Y-%m-%d"), ("Invalid", "reject"),
                                    ("AnchorKind", "literal"), ("Unit", "days")):
                    page.locator("#preprocessingDate" + name).select_option(value)
                page.locator("#preprocessingDateOutput").fill("elapsed")
                page.locator("#preprocessingDateLiteral").fill("2024-03-01")
                page.locator("#preprocessingDateUse").fill("合成日期，仅验证日期衍生")
                page.locator("#preprocessingDateGroup").scroll_into_view_if_needed()
                page.screenshot(path=str(directory / "form-zh.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                playwright.expect(page.locator("#preprocessingOperation option:checked")).to_have_text("Date derivation")
                assert page.locator("#preprocessingDateUse").input_value() == "合成日期，仅验证日期衍生"
                assert "月份原名" in page.locator("#preprocessingDateRows").inner_text()
                page.screenshot(path=str(directory / "form-en.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                page.locator("#preprocessingSubmit").click()
                page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('日期衍生来源')", timeout=60000)
                page.locator("#taskInspectorToggle").click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('日期衍生来源')", timeout=60000)
            assert not runs and workspace.get_or_default(task_id) == snapshot
            _expand_results(page)
            page.screenshot(path=str(directory / "review-zh.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
            _expand_results(page)
            playwright.expect(page.locator("#agentMessages")).to_contain_text("Date derivation definition")
            assert "合成日期，仅验证日期衍生" in page.locator("#agentMessages").inner_text()
            page.screenshot(path=str(directory / "review-en.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
            page.get_by_role("button", name="开始执行", exact=True).click()
            confirm = page.get_by_role("button", name="确认", exact=True)
            playwright.expect(confirm).to_be_enabled(timeout=30000)
            assert not runs
            confirm.click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('日期衍生完成')", timeout=60000)
            playwright.expect(page.get_by_text("全部完成", exact=True).first).to_be_visible(timeout=30000)
            _expand_results(page)
            assert len(runs) == 1 and source.read_bytes() == original and workspace.get_or_default(task_id) == snapshot
            plan = client.get(f"/api/tasks/{task_id}/plans").json()["plans"][0]
            output = client.app.state.plan_repo.load_step_output(plan["steps"][0]["id"])
            child = output["result_dataset_id"]
            expected = registry.read_authenticated_parquet_snapshot(child, preserve_integer_values=True)
            assert expected.elapsed.iloc[:2].tolist() == [-1., 30.]
            assert expected.large_id.tolist() == [9223372036854775807, 9223372036854775806, 9223372036854775805]
            if mode == "manual":
                assert expected["月份原名"].iloc[:2].tolist() == [2., 3.]
            page.screenshot(path=str(directory / "result-zh.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
            _expand_results(page)
            playwright.expect(page.locator("#agentMessages")).to_contain_text("Date parsing results")
            page.screenshot(path=str(directory / "result-en.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
            # The conversation's native dataset download is the actual HTTP artifact.
            link = page.locator(f'a[href*="/datasets/{child}/download"]').first
            playwright.expect(link).to_be_visible(timeout=10000)
            with page.expect_download() as download_info:
                link.click()
            downloaded = directory / "derived.parquet"
            download_info.value.save_as(downloaded)
            pd.testing.assert_frame_equal(pd.read_parquet(downloaded), expected)
            parameter_link = page.locator('a[href*="_parameters.json"]').first
            playwright.expect(parameter_link).to_be_visible()
            with page.expect_download() as parameter_download:
                parameter_link.click()
            parameter_file = directory / "parameters.json"
            parameter_download.value.save_as(parameter_file)
            from marvis.feature.preprocessing import apply_preprocessing_steps
            pd.testing.assert_frame_equal(apply_preprocessing_steps(
                registry.read_authenticated_parquet_snapshot(dataset.id, preserve_integer_values=True),
                json.loads(parameter_file.read_text())["preprocessing_steps"]), expected)
            page.reload(wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            _expand_results(page)
            assert "日期解析结果" in page.locator("#agentMessages").inner_text() and len(runs) == 1
            page.locator("#taskInspectorToggle").click()
            page.locator("#preprocessingPanel > summary").click()
            page.wait_for_function("() => document.querySelector('#preprocessingDataset').options.length === 4")
            page.locator("#preprocessingDataset").select_option(child)
            page.locator("#preprocessingUseDataset").click()
            playwright.expect(page.locator("#dataWorkspaceSaveButton")).to_be_enabled(timeout=10000)
            assert workspace.get_or_default(task_id) == snapshot
            with page.expect_response(lambda response: response.request.method == "PUT" and response.url.endswith("/data-workspace")) as saved:
                page.locator("#dataWorkspaceSaveButton").click()
            assert saved.value.status == 200
            playwright.expect(page.locator("#dataWorkspaceSaveButton")).to_be_disabled(timeout=10000)
            assert workspace.get_or_default(task_id).active_dataset_id == child
            assert not errors and not bad and not console, (errors, bad, console)
            assert llm.calls == (["semantic_intent_router", "semantic_intent_reviewer"] if mode == "agent" else [])
            (directory / "receipt.json").write_text(json.dumps({"url": url, "mode": mode, "viewport": [1440, 1000],
                "browser_path": "Browser plugin not available; existing Playwright workflow", "runs_after_reload": len(runs),
                "source_unchanged": True, "download_matches_registered": True, "selection_requires_save": True,
                "console": console, "page_errors": errors, "bad_responses": bad}, ensure_ascii=False, indent=2))
        finally:
            page.screenshot(path=str(directory / "final.png"))
            browser.close()
