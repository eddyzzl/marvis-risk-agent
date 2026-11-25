"""Desktop form/composer -> review -> confirm -> actual calibrated model update."""
# ruff: noqa: F811 - imported fixture is intentionally injected

import json
import os
from pathlib import Path

import pytest

from marvis.llm_settings import save_llm_settings
from marvis.repositories.modeling import ModelingRepository
from tests.test_calibration_workflows import CalibrationLLM, text
from tests.test_frontend_model_diagnostic_panel import local_server, _expand_results
from tests.test_model_diagnostic_workflows import model_scenario  # noqa: F401


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable real Chromium calibration acceptance.",
)]


@pytest.mark.parametrize("model_scenario", ["manual", "agent"], indirect=True)
def test_visible_calibration_review_update_and_reopen(model_scenario, monkeypatch, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    client, task_id, registry, dataset, trained, calls = model_scenario
    settings = client.app.state.settings
    mode = client.get(f"/api/tasks/{task_id}").json()["run_mode"]
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / ("calibration-" + mode)
    directory.mkdir(parents=True, exist_ok=True)
    save_llm_settings(settings.workspace, {"default_model_id": "synthetic-local-parser", "models": [{
        "model_id": "synthetic-local-parser", "enabled": True, "display_name": "合成校准双遍验收", "provider": "OpenAI Compatible",
        "api_base_url": "http://127.0.0.1:1/v1", "model_name": "never-invoked", "api_key": "synthetic-unused-placeholder"}]})
    llm = CalibrationLLM()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm if mode == "agent" else None)
    extra = []
    def summary(self, **kwargs):
        caller = kwargs.get("caller")
        extra.append(caller)
        if caller == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if caller == "reviewer_summary":
            return json.dumps({"summary": "合成通道验收；以确定性校准指标为准。", "goal_met": None}, ensure_ascii=False)
        raise AssertionError("Unexpected model call: " + str(caller))
    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", summary)
    repo = ModelingRepository(settings.db_path)
    before = repo.get_model_artifact(trained["artifact_id"])
    base = settings.tasks_dir / task_id / "modeling_artifacts"
    original_bytes = (base / before.model_path).read_bytes()
    source_bytes = registry.resolve_path(dataset.id).read_bytes()
    errors, bad, console, requests = [], [], [], []
    with local_server(client.app) as url, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: console.append({"text": message.text, "location": message.location}) if message.type == "error" else None)
        page.on("response", lambda response: bad.append({"url": response.url, "status": response.status}) if response.status >= 400 else None)
        page.on("request", lambda request: requests.append(request.post_data_json) if request.method == "POST" and "/agent/messages" in request.url else None)
        page.add_init_script("localStorage.clear();localStorage.setItem('marvis_theme','light');localStorage.setItem('marvis_selected_task_id'," + json.dumps(task_id) + ");")
        try:
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            assert page.url.startswith(url) and "MARVIS" in page.title().upper()
            if mode == "agent":
                playwright.expect(page.locator("#agentComposerInput")).to_be_visible()
                page.locator("#agentComposerInput").fill(text(model_scenario, "isotonic", "fit_sample"))
                page.locator("#sendAgentMessageButton").click()
            else:
                page.locator("#taskInspectorToggle").click()
                page.locator("#calibrationPanel > summary").click()
                page.wait_for_function("id => Array.from(document.querySelector('#calibrationModel').options).some(o => o.value === id)", arg=trained["experiment_id"])
                page.locator("#calibrationModel").select_option(trained["experiment_id"])
                page.locator("#calibrationSubmit").click()
                playwright.expect(page.locator("#calibrationStatus")).to_contain_text("请选择")
                assert not calls and not client.get(f"/api/tasks/{task_id}/plans").json()["plans"]
                for field, value in [("Dataset", dataset.id), ("Target", "y"), ("InputSpace", "model_features"),
                                     ("MissingPolicy", "reject"), ("SplitCol", "split"), ("EvaluationMode", "separate"), ("Method", "sigmoid")]:
                    page.locator("#calibration" + field).select_option(value)
                for field, value in [("Source", "合成校准样本"), ("LabelSource", "合成观察标签"), ("FitValues", "test"),
                                     ("EvalValues", "oot"), ("MinSamples", "15"), ("Bins", "5")]:
                    page.locator("#calibration" + field).fill(value)
                for field in ("LabelObserved", "Probability", "Independence", "Mutation"):
                    page.locator("#calibration" + field).check()
                for checkbox in page.locator('#calibrationPanel input[type="checkbox"]').all():
                    box = checkbox.bounding_box()
                    assert box and box["width"] == 16 and box["height"] == 16
                page.locator("#calibrationPanel > summary").scroll_into_view_if_needed()
                page.screenshot(path=str(directory / "form-zh.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                playwright.expect(page.locator("#calibrationPanel > summary")).to_have_text("Model calibration")
                playwright.expect(page.locator("#calibrationSubmit")).to_have_text("Prepare review proposal")
                assert page.locator("#calibrationLabelSource").input_value() == "合成观察标签"
                assert page.locator("#calibrationDataset").input_value() == dataset.id
                page.screenshot(path=str(directory / "form-en.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                page.locator("#calibrationSubmit").click()
                page.wait_for_function("() => document.querySelector('#calibrationStatus').textContent.includes('待审阅')")
                page.locator("#taskInspectorToggle").click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('校准来源')", timeout=60000)
            plan = client.get(f"/api/tasks/{task_id}/plans").json()["plans"][0]
            assert plan["status"] == "validated" and plan["template_id"] == "reviewed_model_calibration"
            assert not calls and not repo.get_model_artifact(before.id).params.get("calibration")
            _expand_results(page)
            review = page.locator("#agentMessages").inner_text()
            assert "未证明评估样本与原模型训练独立" in review and "PMML" in review
            page.screenshot(path=str(directory / "review.png"))
            start = page.get_by_role("button", name="开始执行", exact=True)
            playwright.expect(start).to_be_enabled(timeout=30000)
            start.click()
            confirm = page.get_by_role("button", name="确认", exact=True)
            playwright.expect(confirm).to_be_visible(timeout=30000)
            assert not calls and not repo.get_model_artifact(before.id).params.get("calibration")
            playwright.expect(confirm).to_be_enabled(timeout=30000)
            confirm.click()
            page.wait_for_function("() => document.querySelector('#agentMessages').textContent.includes('计划已全部完成')", timeout=60000)
            _expand_results(page)
            content = page.locator("#agentMessages").inner_text()
            assert "校准结果" in content and "校准评估分箱" in content and "不证明" in content
            assert len(calls) == 1 and calls[0][0] == "modeling.calibrate_model"
            current = repo.get_model_artifact(before.id)
            calibration = current.params["calibration"]
            assert calibration["fit_sample_count"] == 40 and calibration["sample_count"] == 40
            assert calibration["evaluated_on"] == ("calibrator_disjoint_rows" if mode == "manual" else "fit_sample(in-sample)")
            assert calibration["pmml_includes_calibration"] is False
            assert (base / before.model_path).read_bytes() == original_bytes and registry.resolve_path(dataset.id).read_bytes() == source_bytes
            page.screenshot(path=str(directory / "result.png"))
            page.reload(wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            _expand_results(page)
            assert "校准结果" in page.locator("#agentMessages").inner_text() and len(calls) == 1
            assert not errors, errors
            assert all(row["status"] == 403 and row["url"].endswith("/api/production-governance/me") for row in bad), bad
            assert all(row["location"].get("url", "").endswith("/api/production-governance/me") and "403" in row["text"] for row in console), console
            assert llm.calls == (["semantic_intent_router", "semantic_intent_reviewer"] if mode == "agent" else [])
            (directory / "receipt.json").write_text(json.dumps({"url": url, "viewport": [1440, 1000], "mode": mode,
                "browser_path": "Browser plugin not available; existing Playwright workflow", "plan_id": plan["id"],
                "requests": requests, "calibration": calibration, "semantic_calls": llm.calls, "summary_calls": extra,
                "source_unchanged": True, "base_model_unchanged": True, "runs_after_reload": len(calls),
                "page_errors": errors, "console_errors": console, "bad_responses": bad}, ensure_ascii=False, indent=2))
        finally:
            (directory / "last-dom.txt").write_text(page.locator("body").inner_text())
            page.screenshot(path=str(directory / "last.png"))
            browser.close()
