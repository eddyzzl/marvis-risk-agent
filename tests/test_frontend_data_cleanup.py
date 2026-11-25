"""Desktop manual selections and Agent conversation reach the same cleanup tool."""
import json
import os
from pathlib import Path

import pytest

from marvis.db_schema import connect
from marvis.llm_settings import save_llm_settings
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_data_cleanup_workflow import REQUEST, _runs, setup_cleanup
from tests.test_frontend_model_diagnostic_panel import local_server, _expand_results

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable actual Chromium cleanup acceptance.",
)]


@pytest.mark.parametrize("mode", ["manual", "agent"])
def test_visible_cleanup_review_result_and_language_round_trip(tmp_path, monkeypatch, mode):
    playwright = pytest.importorskip("playwright.sync_api")
    client, task_id, registry, dataset, snapshot = setup_cleanup(tmp_path)
    settings = client.app.state.settings
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE tasks SET run_mode=? WHERE id=?", (mode, task_id))
    calls = []
    class SyntheticSemantic:
        def complete(self, **kwargs):
            caller = kwargs["caller"]
            assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
            calls.append(caller)
            return json.dumps({"intent": "dataset_transform", "evidence_quote": json.loads(kwargs["user_prompt"])["instruction"],
                "reason": "合成清理指令", "confidence": "high", "is_question": False,
                "is_conditional": False, "requests_change": False, "withholds_action": False}, ensure_ascii=False)
    llm = SyntheticSemantic()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm if mode == "agent" else None)
    def summary(self, **kwargs):
        if kwargs["caller"] == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if kwargs["caller"] == "reviewer_summary":
            return json.dumps({"summary": "合成清理验收；冲突保留。", "goal_met": None}, ensure_ascii=False)
        raise AssertionError(kwargs["caller"])
    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", summary)
    save_llm_settings(settings.workspace, {"default_model_id": "synthetic", "models": [{
        "model_id": "synthetic", "enabled": True, "display_name": "合成清理验收", "provider": "OpenAI Compatible",
        "api_base_url": "http://127.0.0.1:1/v1", "model_name": "never-invoked", "api_key": "synthetic-placeholder"}]})
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / ("cleanup-" + mode)
    directory.mkdir(parents=True, exist_ok=True)
    source = registry.resolve_verified_path(dataset.id)
    original = source.read_bytes()
    errors, bad, console = [], [], []
    with local_server(client.app) as url, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: console.append({"level": message.type, "text": message.text})
                if message.type in {"error", "warning"} else None)
        page.on("response", lambda response: bad.append({"url": response.url, "status": response.status}) if response.status >= 400 else None)
        page.add_init_script("localStorage.clear();localStorage.setItem('marvis_theme','light');localStorage.setItem('marvis_selected_task_id'," + json.dumps(task_id) + ");")
        try:
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            assert page.title() and page.url.startswith(url)
            if mode == "agent":
                page.locator("#agentComposerInput").fill(REQUEST)
                page.locator("#sendAgentMessageButton").click()
            else:
                page.locator("#taskInspectorToggle").click()
                page.locator("#dataCleanupPanel > summary").click()
                page.wait_for_function("() => document.querySelector('#dataCleanupColumns').options.length === 5")
                page.locator("#dataCleanupSubmit").click()
                playwright.expect(page.locator("#dataCleanupStatus")).to_contain_text("请选择")
                assert not _runs(client, task_id)
                page.locator("#dataCleanupMethod").select_option("strip")
                page.locator("#dataCleanupColumns").select_option("channel")
                page.locator("#dataCleanupKeys").select_option("customer_id")
                playwright.expect(page.locator("#dataCleanupStatus")).to_have_text("")
                page.screenshot(path=str(directory / "form-zh.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                playwright.expect(page.locator("#dataCleanupPanel > summary")).to_have_text("Data cleanup")
                assert page.locator("#dataCleanupColumns option:checked").inner_text() == "channel"
                page.screenshot(path=str(directory / "form-en.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                page.locator("#dataCleanupSubmit").click()
                page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('清理步骤')", timeout=60000)
                page.locator("#taskInspectorToggle").click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('清理步骤')", timeout=60000)
            assert not _runs(client, task_id)
            assert DataWorkspaceRepository(settings.db_path).get_or_default(task_id) == snapshot
            _expand_results(page)
            page.screenshot(path=str(directory / "review.png"))
            start = page.get_by_role("button", name="开始执行", exact=True)
            playwright.expect(start).to_be_enabled(timeout=30000)
            start.click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('数据加工完成')", timeout=60000)
            playwright.expect(page.get_by_text("全部完成", exact=True).first).to_be_visible(timeout=30000)
            _expand_results(page)
            body = page.locator("#agentMessages")
            assert "仍有同键冲突" in body.inner_text()
            assert "channel、amount、bad" in body.inner_text()
            assert len(_runs(client, task_id)) == 1 and source.read_bytes() == original
            page.screenshot(path=str(directory / "result-zh.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
            playwright.expect(body).to_contain_text("Text cleanup details")
            playwright.expect(body).to_contain_text("Trim surrounding whitespace")
            playwright.expect(body).to_contain_text("All retained")
            playwright.expect(body).to_contain_text("Analysis generation")
            playwright.expect(body).to_contain_text("Conflict handling")
            playwright.expect(body).to_contain_text("Renamed fields")
            assert "channel、amount、bad" in body.inner_text()
            page.get_by_role("cell", name="All retained", exact=True).scroll_into_view_if_needed()
            playwright.expect(page.get_by_role("cell", name="All retained", exact=True)).to_be_visible()
            page.screenshot(path=str(directory / "result-en.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            _expand_results(page)
            assert "仍有同键冲突" in body.inner_text() and len(_runs(client, task_id)) == 1
            assert len(calls) == (2 if mode == "agent" else 0)
            assert not errors, errors
            assert not bad, bad
            assert not console, console
            (directory / "receipt.json").write_text(json.dumps({"url": url, "viewport": [1440, 1000], "mode": mode,
                "source_unchanged": True, "runs": len(_runs(client, task_id)), "semantic_calls": calls,
                "page_errors": errors, "bad_responses": bad, "console": console}, ensure_ascii=False, indent=2))
        finally:
            (directory / "last-dom.txt").write_text(page.locator("body").inner_text())
            page.screenshot(path=str(directory / "last.png"))
            browser.close()
