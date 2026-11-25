"""Desktop source selection/composer and actual read-only ToolRunner result."""
# ruff: noqa: F811 - imported fixtures are intentional

import json
import os
from pathlib import Path

import pytest

from marvis.llm_settings import save_llm_settings
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_bad_definition_workflows import SuggestionLLM, plans, scenario, text  # noqa: F401
from tests.test_reviewed_bad_definition import source  # noqa: F401
from tests.test_frontend_model_diagnostic_panel import local_server, _expand_results


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable real Chromium bad-definition acceptance.",
)]


@pytest.mark.parametrize("scenario", ["manual", "agent"], indirect=True)
def test_visible_source_review_result_and_reopen(scenario, monkeypatch, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    client, task_id, registry, dataset, request, calls, _ = scenario
    settings = client.app.state.settings
    mode = client.get(f"/api/tasks/{task_id}").json()["run_mode"]
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / ("bad-definition-" + mode)
    directory.mkdir(parents=True, exist_ok=True)
    save_llm_settings(settings.workspace, {"default_model_id": "synthetic-local-parser", "models": [{
        "model_id": "synthetic-local-parser", "enabled": True, "display_name": "合成建议双遍验收", "provider": "OpenAI Compatible",
        "api_base_url": "http://127.0.0.1:1/v1", "model_name": "never-invoked", "api_key": "synthetic-unused-placeholder"}]})
    llm, extra = SuggestionLLM(), []
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm if mode == "agent" else None)

    def summary(self, **kwargs):
        caller = kwargs.get("caller")
        extra.append(caller)
        if caller == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if caller == "reviewer_summary":
            return json.dumps({"summary": "合成通道验收；以确定性转移矩阵为准。", "goal_met": None}, ensure_ascii=False)
        raise AssertionError("Unexpected model call: " + str(caller))

    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", summary)
    original = registry.resolve_path(dataset.id).read_bytes()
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
            if mode == "agent":
                page.locator("#agentComposerInput").fill(text(scenario))
                page.locator("#sendAgentMessageButton").click()
            else:
                page.locator("#taskInspectorToggle").click()
                page.locator("#badDefinitionPanel > summary").click()
                page.wait_for_function("() => document.querySelector('#badDefinitionSource').options.length > 1")
                page.locator("#badDefinitionSource").select_option(request.source_step_id)
                page.wait_for_function("() => document.querySelector('#badDefinitionMob').options.length > 1")
                page.locator("#badDefinitionSubmit").click()
                playwright.expect(page.locator("#badDefinitionStatus")).to_contain_text("请选择")
                assert not calls and not plans(scenario)
                page.locator("#badDefinitionMob").select_option("mob")
                for field, value in [("AtMob", "2"), ("Threshold", "0.4"), ("MinTransitions", "2"), ("MobSource", "合成放款账龄")]:
                    page.locator("#badDefinition" + field).fill(value)
                for field in ("Semantics", "Use"):
                    page.locator("#badDefinition" + field).check()
                for checkbox in page.locator('#badDefinitionPanel input[type="checkbox"]').all():
                    box = checkbox.bounding_box()
                    assert box and box["width"] == 16 and box["height"] == 16
                page.locator("#badDefinitionPanel > summary").scroll_into_view_if_needed()
                page.screenshot(path=str(directory / "form-zh.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                playwright.expect(page.locator("#badDefinitionPanel > summary")).to_have_text("Bad-definition suggestion")
                assert page.locator("#badDefinitionMobSource").input_value() == "合成放款账龄"
                assert page.locator("#badDefinitionStates").inner_text() == "好 → M1 → M2 → M3"
                page.screenshot(path=str(directory / "form-en.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                page.locator("#badDefinitionSubmit").click()
                page.wait_for_function("() => document.querySelector('#badDefinitionStatus').textContent.includes('待审阅')")
                page.locator("#taskInspectorToggle").click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('坏定义建议来源')", timeout=60000)
            plan = plans(scenario)[0]
            assert plan["status"] == "validated" and not calls
            _expand_results(page)
            page.screenshot(path=str(directory / "review.png"))
            start = page.get_by_role("button", name="开始执行", exact=True)
            playwright.expect(start).to_be_enabled(timeout=30000)
            start.click()
            confirm = page.get_by_role("button", name="确认", exact=True)
            playwright.expect(confirm).to_be_visible(timeout=30000)
            assert not calls
            playwright.expect(confirm).to_be_enabled(timeout=30000)
            confirm.click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('计划已全部完成')", timeout=60000)
            playwright.expect(page.get_by_text("全部完成", exact=True).first).to_be_visible(timeout=30000)
            assert plans(scenario)[0]["status"] == "done"
            _expand_results(page)
            content = page.locator("#agentMessages").inner_text()
            assert "坏定义候选评估" in content and "准确账龄转移矩阵" in content and "未采用定坏口径" in content
            assert len(calls) == 1 and calls[0][0] == "labeling.suggest_bad_definition"
            output = client.get(f"/api/step-outputs/{plans(scenario)[0]['steps'][0]['id']}").json()
            measured = output["suggestion_context"]["measurement"]
            assert measured["matrix"][1] == [.5, .5, 0, 0] and measured["suggestion"]["state"] == "M2"
            assert measured["counts"]["paired_subjects"] == 4
            assert registry.resolve_path(dataset.id).read_bytes() == original
            assert DataWorkspaceRepository(settings.db_path).get_or_default(task_id).revision == 0
            page.screenshot(path=str(directory / "result.png"))
            page.reload(wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            _expand_results(page)
            assert "坏定义候选评估" in page.locator("#agentMessages").inner_text() and len(calls) == 1
            assert not errors, errors
            assert all(row["status"] == 403 and row["url"].endswith("/api/production-governance/me") for row in bad), bad
            assert llm.calls == (["semantic_intent_router", "semantic_intent_reviewer"] if mode == "agent" else [])
            (directory / "receipt.json").write_text(json.dumps({"url": url, "viewport": [1440, 1000], "mode": mode,
                "plan_id": plan["id"], "requests": requests, "measurement": measured, "semantic_calls": llm.calls,
                "summary_calls": extra, "source_unchanged": True, "workspace_revision": 0,
                "runs_after_reload": len(calls), "page_errors": errors, "bad_responses": bad}, ensure_ascii=False, indent=2))
        finally:
            (directory / "last-dom.txt").write_text(page.locator("body").inner_text())
            page.screenshot(path=str(directory / "last.png"))
            browser.close()
