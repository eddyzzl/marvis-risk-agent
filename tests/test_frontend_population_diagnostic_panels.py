"""Desktop PSI/correlation forms and the Agent path reach one real read-only run each."""
# ruff: noqa: F811
import json
import os
from pathlib import Path

import pytest

from marvis.db_schema import connect
from marvis.llm_settings import save_llm_settings
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_population_diagnostic_workflows import NATURAL
from tests.test_preprocessing_workflows import scenario  # noqa: F401
from tests.test_frontend_model_diagnostic_panel import local_server, _expand_results

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable actual Chromium diagnostic acceptance.",
)]

KINDS = {
    "psi": {"panel": "psiDiagnostic", "review": "PSI 诊断来源", "done": "两总体 PSI 诊断完成",
            "result": ["PSI 诊断结果", "PSI 分箱明细"], "english": ("Two-population PSI", "PSI bins")},
    "correlation": {"panel": "correlationDiagnostic", "review": "相关性诊断来源", "done": "相关性诊断完成",
                    "result": ["成对相关", "特征概况与 VIF"], "english": ("Correlation diagnostic", "Pairwise correlation")},
}


def fill_manual(page, playwright, kind, dataset_id):
    prefix = KINDS[kind]["panel"]
    page.locator(f"#{prefix}Panel > summary").click()
    page.wait_for_function(f"() => document.querySelector('#{prefix}Dataset').options.length === 2")
    page.locator(f"#{prefix}Submit").click()
    playwright.expect(page.locator(f"#{prefix}Status")).to_contain_text("请")
    page.locator(f"#{prefix}Dataset").select_option(dataset_id)
    if kind == "psi":
        for name, value in [("Feature", "x"), ("BaseColumn", "split"), ("CompareColumn", "split")]:
            page.locator(f"#{prefix}{name}").select_option(value)
        for name, value in [("BaseValues", "train"), ("CompareValues", "train"), ("Bins", "2"), ("MinRows", "1")]:
            page.locator(f"#{prefix}{name}").fill(value)
        page.locator(f"#{prefix}Submit").click()
        # An identical pair of populations is refused in the form, before any request.
        playwright.expect(page.locator(f"#{prefix}Status")).to_contain_text("同一个定义")
        page.locator(f"#{prefix}CompareValues").fill("oot")
    else:
        page.locator(f"#{prefix}Features").select_option(["x", "y"])
        page.locator(f"#{prefix}Method").select_option("spearman")
        page.locator(f"#{prefix}Scope").select_option("all_rows")
        playwright.expect(page.locator(f"#{prefix}PopulationGroup")).to_be_hidden()
        for name, value in [("Threshold", "0.8"), ("MinPairs", "3")]:
            page.locator(f"#{prefix}{name}").fill(value)
    playwright.expect(page.locator(f"#{prefix}Status")).to_have_text("")


@pytest.mark.parametrize("kind", ["psi", "correlation"])
@pytest.mark.parametrize("mode", ["manual", "agent"])
def test_visible_review_result_and_language_round_trip(tmp_path, monkeypatch, mode, kind, scenario):
    playwright = pytest.importorskip("playwright.sync_api")
    client, task_id, registry, dataset, runs = scenario
    spec = KINDS[kind]
    snapshot = DataWorkspaceRepository(client.app.state.settings.db_path).get_or_default(task_id)
    settings = client.app.state.settings
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE tasks SET run_mode=? WHERE id=?", (mode, task_id))
    calls = []

    class SyntheticSemantic:
        def complete(self, **kwargs):
            assert kwargs["caller"] in {"semantic_intent_router", "semantic_intent_reviewer"}
            calls.append(kwargs["caller"])
            return json.dumps({"intent": "feature_diagnostic", "evidence_quote": json.loads(kwargs["user_prompt"])["instruction"],
                "reason": "合成诊断指令", "confidence": "high", "is_question": False,
                "is_conditional": False, "requests_change": False, "withholds_action": False}, ensure_ascii=False)
    llm = SyntheticSemantic()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm if mode == "agent" else None)

    def summary(self, **kwargs):
        if kwargs["caller"] == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if kwargs["caller"] == "reviewer_summary":
            return json.dumps({"summary": "合成诊断验收。", "goal_met": None}, ensure_ascii=False)
        raise AssertionError(kwargs["caller"])
    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", summary)
    save_llm_settings(settings.workspace, {"default_model_id": "synthetic", "models": [{
        "model_id": "synthetic", "enabled": True, "display_name": "合成诊断验收", "provider": "OpenAI Compatible",
        "api_base_url": "http://127.0.0.1:1/v1", "model_name": "never-invoked", "api_key": "synthetic-placeholder"}]})
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / f"{kind}-{mode}"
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
            if mode == "agent":
                page.locator("#agentComposerInput").fill(NATURAL[kind])
                page.locator("#sendAgentMessageButton").click()
            else:
                page.locator("#taskInspectorToggle").click()
                fill_manual(page, playwright, kind, dataset.id)
                assert not runs
                page.screenshot(path=str(directory / "form-zh.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                playwright.expect(page.locator(f"#{spec['panel']}Panel > summary")).to_have_text(spec["english"][0])
                page.screenshot(path=str(directory / "form-en.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                page.locator(f"#{spec['panel']}Submit").click()
                page.wait_for_function(f"() => document.querySelector('#agentMessages').textContent.includes({json.dumps(spec['review'])})", timeout=60000)
                page.locator("#taskInspectorToggle").click()
            page.wait_for_function(f"() => document.querySelector('#agentMessages').textContent.includes({json.dumps(spec['review'])})", timeout=60000)
            assert not runs
            _expand_results(page)
            page.screenshot(path=str(directory / "review.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
            _expand_results(page)
            playwright.expect(page.locator("#agentMessages")).to_contain_text(
                "Equal-frequency on the base population; separate missing bin" if kind == "psi" else "Spearman rank correlation")
            page.screenshot(path=str(directory / "review-en.png"), animations="disabled")
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")

            start = page.get_by_role("button", name="开始执行", exact=True)
            playwright.expect(start).to_be_enabled(timeout=30000)
            start.click()
            page.wait_for_function(f"() => document.querySelector('#agentMessages').textContent.includes({json.dumps(spec['done'])})", timeout=60000)
            playwright.expect(page.get_by_text("全部完成", exact=True).first).to_be_visible(timeout=30000)
            _expand_results(page)
            body = page.locator("#agentMessages")
            assert all(title in body.inner_text() for title in spec["result"])
            assert len(runs) == 1 and source.read_bytes() == original
            assert DataWorkspaceRepository(settings.db_path).get_or_default(task_id) == snapshot
            assert len(registry.list_for_task(task_id)) == 1
            page.screenshot(path=str(directory / "result-zh.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
            playwright.expect(body).to_contain_text(spec["english"][1])
            page.screenshot(path=str(directory / "result-en.png"))
            page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            _expand_results(page)
            assert spec["result"][0] in body.inner_text() and len(runs) == 1
            assert len(calls) == (2 if mode == "agent" else 0)
            assert not errors, errors
            assert not bad, bad
            assert not console, console
            (directory / "receipt.json").write_text(json.dumps({"url": url, "viewport": [1440, 1000], "mode": mode,
                "diagnostic": kind, "source_unchanged": True, "workspace_revision": snapshot.revision,
                "runs": len(runs), "semantic_calls": calls, "page_errors": errors, "bad_responses": bad,
                "console": console}, ensure_ascii=False, indent=2))
        finally:
            (directory / "last-dom.txt").write_text(page.locator("body").inner_text())
            page.screenshot(path=str(directory / "last.png"))
            browser.close()
