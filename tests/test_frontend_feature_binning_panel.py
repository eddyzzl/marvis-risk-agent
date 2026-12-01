"""Desktop form and independently authorized Agent request reach one real binning run."""
# ruff: noqa: F811
import json
import os
from pathlib import Path

import pytest

from marvis.db_schema import connect
from marvis.llm_settings import save_llm_settings
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_feature_binning_workflows import command
from tests.test_preprocessing_workflows import scenario  # noqa: F401
from tests.test_frontend_model_diagnostic_panel import local_server, _expand_results

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable actual Chromium binning acceptance.",
)]


@pytest.mark.parametrize("mode", ["manual", "agent"])
def test_visible_binning_review_result_and_language_round_trip(tmp_path, monkeypatch, mode, scenario):
    playwright = pytest.importorskip("playwright.sync_api")
    client, task_id, registry, dataset, runs = scenario
    snapshot = DataWorkspaceRepository(client.app.state.settings.db_path).get_or_default(task_id)
    settings = client.app.state.settings
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE tasks SET run_mode=? WHERE id=?", (mode, task_id))
    calls = []
    class SyntheticSemantic:
        def complete(self, **kwargs):
            caller = kwargs["caller"]
            assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
            calls.append(caller)
            return json.dumps({"intent": "feature_diagnostic", "evidence_quote": json.loads(kwargs["user_prompt"])["instruction"],
                "reason": "合成分箱指令", "confidence": "high", "is_question": False,
                "is_conditional": False, "requests_change": False, "withholds_action": False}, ensure_ascii=False)
    llm = SyntheticSemantic()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm if mode == "agent" else None)
    def summary(self, **kwargs):
        if kwargs["caller"] == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if kwargs["caller"] == "reviewer_summary":
            return json.dumps({"summary": "合成分箱验收；冻结拟合边界。", "goal_met": None}, ensure_ascii=False)
        raise AssertionError(kwargs["caller"])
    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", summary)
    save_llm_settings(settings.workspace, {"default_model_id": "synthetic", "models": [{
        "model_id": "synthetic", "enabled": True, "display_name": "合成分箱验收", "provider": "OpenAI Compatible",
        "api_base_url": "http://127.0.0.1:1/v1", "model_name": "never-invoked", "api_key": "synthetic-placeholder"}]})
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / ("binning-" + mode)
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
                page.locator("#agentComposerInput").fill(command())
                page.locator("#sendAgentMessageButton").click()
            else:
                page.locator("#taskInspectorToggle").click()
                page.locator("#featureDiagnosticPanel > summary").click()
                page.wait_for_function("() => document.querySelector('#featureDiagnosticDataset').options.length === 2")
                page.locator("#featureDiagnosticSubmit").click()
                playwright.expect(page.locator("#featureDiagnosticStatus")).to_contain_text("请选择")
                assert not runs
                page.locator("#featureDiagnosticDataset").select_option(dataset.id)
                for name, value in [("Feature", "x"), ("SplitCol", "split"), ("Method", "manual"), ("Monotonic", "none"), ("Target", "y"), ("MissingLabels", "reject")]:
                    page.locator("#featureDiagnostic" + name).select_option(value)
                for name, value in [("TrainValues", "train"), ("HoldoutValues", "oot"), ("Breakpoints", "2.5"), ("LabelSource", "合成标签")]:
                    page.locator("#featureDiagnostic" + name).fill(value)
                page.locator("#featureDiagnosticLabelObserved").check()
                playwright.expect(page.locator("#featureDiagnosticStatus")).to_have_text("")
                checkbox = page.locator("#featureDiagnosticLabelObserved").bounding_box()
                assert checkbox["width"] == 16 and checkbox["height"] == 16
                page.locator("#featureDiagnosticPanel > summary").scroll_into_view_if_needed()
                page.screenshot(path=str(directory / "form-zh.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                playwright.expect(page.locator("#featureDiagnosticPanel > summary")).to_have_text("Univariate binning")
                assert page.locator("#featureDiagnosticFeature option:checked").inner_text() == "x"
                assert page.locator("#featureDiagnosticLabelSource").input_value() == "合成标签"
                page.screenshot(path=str(directory / "form-en.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                page.locator("#featureDiagnosticSubmit").click()
                page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('分箱诊断来源')", timeout=60000)
                page.locator("#taskInspectorToggle").click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('分箱诊断来源')", timeout=60000)
            assert not runs
            assert DataWorkspaceRepository(settings.db_path).get_or_default(task_id) == snapshot
            _expand_results(page)
            page.screenshot(path=str(directory / "review.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
            _expand_results(page)
            playwright.expect(page.locator("#agentMessages").get_by_text("Unconstrained", exact=True)).to_be_visible()
            playwright.expect(page.locator("#agentMessages").get_by_text("Fit sample", exact=True)).to_be_visible()
            assert page.locator("#agentMessages").inner_text().count("合成标签") >= 1
            independence = page.locator("#agentMessages").get_by_text("Not established", exact=True)
            playwright.expect(independence).to_be_visible()
            assert independence.bounding_box()["width"] >= 70
            playwright.expect(page.locator("#agentMessages").get_by_text("Unverified", exact=True)).to_be_visible()
            page.screenshot(path=str(directory / "review-en.png"), animations="disabled")
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")

            start = page.get_by_role("button", name="开始执行", exact=True)
            playwright.expect(start).to_be_enabled(timeout=30000)
            start.click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('单变量分箱诊断完成')", timeout=60000)
            playwright.expect(page.get_by_text("全部完成", exact=True).first).to_be_visible(timeout=30000)
            _expand_results(page)
            body = page.locator("#agentMessages")
            assert "分箱诊断结果" in body.inner_text() and "各样本分箱明细" in body.inner_text()
            assert len(runs) == 1 and source.read_bytes() == original
            assert DataWorkspaceRepository(settings.db_path).get_or_default(task_id) == snapshot
            assert len(registry.list_for_task(task_id)) == 1
            page.screenshot(path=str(directory / "result-zh.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
            playwright.expect(body).to_contain_text("Binning diagnostic results")
            playwright.expect(body).to_contain_text("Bins by sample")
            playwright.expect(body).to_contain_text("Unconstrained")
            playwright.expect(body).to_contain_text("Fit sample")
            playwright.expect(body).to_contain_text("Valid label rows")
            _expand_results(page)
            page.locator("#agentMessages .result-grow").filter(has_text="Bins by sample").scroll_into_view_if_needed()
            (directory / "result-en-dom.txt").write_text(body.inner_text())
            assert "0.2609" in body.inner_text() and "0.8789" in body.inner_text()
            page.screenshot(path=str(directory / "result-en.png"), animations="disabled")
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            _expand_results(page)
            assert "分箱诊断结果" in body.inner_text() and len(runs) == 1
            assert len(calls) == (2 if mode == "agent" else 0)
            assert not errors, errors
            assert not bad, bad
            assert not console, console
            (directory / "receipt.json").write_text(json.dumps({"url": url, "viewport": [1440, 1000], "mode": mode,
                "source_unchanged": True, "workspace_revision": snapshot.revision, "runs": len(runs), "semantic_calls": calls,
                "page_errors": errors, "bad_responses": bad, "console": console}, ensure_ascii=False, indent=2))
        finally:
            (directory / "last-dom.txt").write_text(page.locator("body").inner_text())
            page.screenshot(path=str(directory / "last.png"))
            browser.close()
