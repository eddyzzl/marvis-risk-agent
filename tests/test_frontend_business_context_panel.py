"""Actual desktop selection, review, human decision and persisted declaration."""
# ruff: noqa: F811 - imported fixture is intentional
import json
import os
from pathlib import Path

import pytest

from marvis.llm_settings import save_llm_settings
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_business_context_workflows import scenario, natural, plans, contexts  # noqa: F401
from tests.test_frontend_model_diagnostic_panel import local_server, _expand_results

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable actual Chromium business-context acceptance.",
)]


@pytest.mark.parametrize("scenario", ["manual", "agent"], indirect=True)
def test_visible_business_declaration_review_and_result(scenario, monkeypatch, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    fx = scenario
    settings, client, task_id = fx["settings"], fx["client"], fx["task"].id
    mode = client.get(f"/api/tasks/{task_id}").json()["run_mode"]
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / ("business-context-" + mode)
    directory.mkdir(parents=True, exist_ok=True)
    save_llm_settings(settings.workspace, {"default_model_id": "synthetic-local-parser", "models": [{
        "model_id": "synthetic-local-parser", "enabled": True, "display_name": "合成业务声明验收", "provider": "OpenAI Compatible",
        "api_base_url": "http://127.0.0.1:1/v1", "model_name": "never-invoked", "api_key": "synthetic-unused-placeholder"}]})
    extra = []
    def summary(self, **kwargs):
        caller = kwargs.get("caller")
        extra.append(caller)
        if caller == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if caller == "reviewer_summary":
            return json.dumps({"summary": "合成通道验收；仅保存独立业务声明。", "goal_met": None}, ensure_ascii=False)
        raise AssertionError("Unexpected model call: " + str(caller))
    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", summary)
    source = fx["registry"].resolve_path(fx["dataset"].id)
    original, revision = source.read_bytes(), DataWorkspaceRepository(settings.db_path).get_or_default(task_id).revision
    errors, bad, requests = [], [], []
    with local_server(client.app) as url, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("response", lambda response: bad.append({"url": response.url, "status": response.status}) if response.status >= 400 else None)
        page.on("request", lambda req: requests.append(req.post_data_json) if req.method == "POST" and "/agent/messages" in req.url else None)
        page.add_init_script("localStorage.clear();localStorage.setItem('marvis_theme','light');localStorage.setItem('marvis_selected_task_id'," + json.dumps(task_id) + ");")
        try:
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            assert page.title() and page.url.startswith(url)
            if mode == "agent":
                page.locator("#agentComposerInput").fill(natural(fx))
                page.locator("#sendAgentMessageButton").click()
            else:
                page.locator("#taskInspectorToggle").click()
                page.locator("#businessContextPanel > summary").click()
                page.wait_for_function("() => document.querySelector('#businessContextSample').options.length > 1")
                page.locator("#businessContextSample").select_option(fx["sample_ref"]["bundle_artifact_id"])
                page.locator("#businessContextSubmit").click()
                playwright.expect(page.locator("#businessContextStatus")).to_contain_text("请选择")
                assert not fx["calls"] and not plans(fx)
                page.locator("#businessContextPartition").select_option("oot")
                for field, value in [("BusinessLine", "合成消费贷"), ("DecisionNode", "支用"), ("Population", "合成存量客户"), ("Responsibility", "合成数据负责人")]:
                    page.locator("#businessContext" + field).fill(value)
                page.locator("#businessContextOrigin").select_option("observed")
                page.locator("#businessContextUse").check()
                playwright.expect(page.locator("#businessContextStatus")).to_have_text("")
                box = page.locator("#businessContextUse").bounding_box()
                assert box and box["width"] == 16 and box["height"] == 16
                page.locator("#businessContextPanel > summary").evaluate("el => el.scrollIntoView({block: 'start'})")
                page.screenshot(path=str(directory / "form-zh.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                playwright.expect(page.locator("#businessContextPanel > summary")).to_have_text("Business context")
                assert page.locator("#businessContextPopulation").input_value() == "合成存量客户"
                playwright.expect(page.locator("#businessContextPartition option:checked")).to_have_text("Out of time")
                page.screenshot(path=str(directory / "form-en.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                page.locator("#businessContextSubmit").click()
                page.wait_for_function("() => document.querySelector('#businessContextStatus').textContent.includes('待审阅')")
                page.locator("#taskInspectorToggle").click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('独立业务声明（未核实）')", timeout=60000)
            plan = plans(fx)[0]
            assert plan["status"] == "validated" and not fx["calls"] and not contexts(fx)
            _expand_results(page)
            page.screenshot(path=str(directory / "review.png"))
            start = page.get_by_role("button", name="开始执行", exact=True)
            playwright.expect(start).to_be_enabled(timeout=30000)
            start.click()
            confirm = page.get_by_role("button", name="确认", exact=True)
            playwright.expect(confirm).to_be_visible(timeout=30000)
            assert not fx["calls"] and not contexts(fx)
            playwright.expect(confirm).to_be_enabled(timeout=30000)
            confirm.click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('计划已全部完成')", timeout=60000)
            playwright.expect(page.get_by_text("全部完成", exact=True).first).to_be_visible(timeout=30000)
            assert plans(fx)[0]["status"] == "done"
            _expand_results(page)
            content = page.locator("#agentMessages").inner_text()
            assert "业务声明产物" in content and "观察标签来源未获认证" in content
            assert len(fx["calls"]) == 1 and fx["calls"][0][0] == "strategy.bind_business_context"
            assert len(contexts(fx)) == 1 and source.read_bytes() == original
            assert DataWorkspaceRepository(settings.db_path).get_or_default(task_id).revision == revision
            page.screenshot(path=str(directory / "result.png"))
            page.reload(wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            _expand_results(page)
            assert "业务声明产物" in page.locator("#agentMessages").inner_text() and len(fx["calls"]) == 1
            assert not errors, errors
            assert all(row["status"] == 403 and row["url"].endswith("/api/production-governance/me") for row in bad), bad
            (directory / "receipt.json").write_text(json.dumps({"url": url, "viewport": [1440, 1000], "mode": mode,
                "plan_id": plan["id"], "requests": requests, "context_ref": contexts(fx)[0]["id"], "semantic_calls": fx["llm"].calls,
                "summary_calls": extra, "source_unchanged": True, "workspace_revision": revision,
                "runs_after_reload": len(fx["calls"]), "page_errors": errors, "bad_responses": bad}, ensure_ascii=False, indent=2))
        finally:
            (directory / "last-dom.txt").write_text(page.locator("body").inner_text())
            page.screenshot(path=str(directory / "last.png"))
            browser.close()
