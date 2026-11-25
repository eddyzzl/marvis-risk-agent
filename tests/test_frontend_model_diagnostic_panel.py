"""Real desktop form/composer -> localhost HTTP -> reviewed diagnostic tools."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import threading
import time

import pytest
import uvicorn

from marvis.llm_settings import save_llm_settings
from tests.test_model_diagnostic_workflows import (
    ModelDiagnosticLLM,
    model_scenario,  # noqa: F401 - shared real-model pytest fixture
    natural_text,
)


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium model diagnostic workflow acceptance.",
)]


@contextmanager
def local_server(app):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(.05)
    assert server.started
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive()


def _expand_results(page):
    for _ in range(12):
        closed = page.locator("#agentMessages details:not([open]) > summary")
        visible = next((item for item in closed.all() if item.is_visible()), None)
        if visible is None:
            break
        visible.click()


@pytest.mark.parametrize("model_scenario", ["manual", "agent"], indirect=True)
@pytest.mark.parametrize("operation", ["feature_csi_trend", "segment_value_evaluation"])
def test_visible_model_diagnostic_intake_review_execution_and_reopen(model_scenario, monkeypatch, tmp_path, operation):  # noqa: F811 - pytest fixture import
    playwright = pytest.importorskip("playwright.sync_api")
    client, task_id, registry, dataset, trained, calls = model_scenario
    settings = client.app.state.settings
    mode = client.get(f"/api/tasks/{task_id}").json()["run_mode"]
    artifact_dir = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / (operation + "-" + mode)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    save_llm_settings(settings.workspace, {
        "default_model_id": "synthetic-local-parser", "models": [{
            "model_id": "synthetic-local-parser", "enabled": True, "display_name": "合成本地双遍验收",
            "provider": "OpenAI Compatible", "api_base_url": "http://127.0.0.1:1/v1",
            "model_name": "never-invoked", "api_key": "synthetic-unused-placeholder",
        }],
    })
    llm = ModelDiagnosticLLM()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda request, task: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: llm if mode == "agent" else None)
    extra_llm = []

    def synthetic_summary(self, **kwargs):
        caller = kwargs.get("caller")
        extra_llm.append(caller)
        if caller == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if caller == "reviewer_summary":
            return json.dumps({"summary": "合成通道验收；以确定性模型诊断证据为准。", "goal_met": None}, ensure_ascii=False)
        raise AssertionError("Unexpected model call: " + str(caller))

    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", synthetic_summary)
    unproven = None
    if mode == "manual" and operation == "feature_csi_trend":
        raw_path = tmp_path / "unproven-space.parquet"
        registry.read_authenticated_parquet_snapshot(dataset.id).to_parquet(raw_path, index=False)
        unproven = registry.register_existing(raw_path, task_id=task_id, role="sample")
    errors, requests, bad_responses, console_errors = [], [], [], []
    with local_server(client.app) as url, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: console_errors.append({"text": message.text, "location": message.location})
                if message.type == "error" else None)
        page.on("request", lambda request: requests.append(request.post_data_json)
                if request.method == "POST" and "/agent/messages" in request.url else None)
        page.on("response", lambda response: bad_responses.append({"url": response.url, "status": response.status})
                if response.status >= 400 else None)
        page.add_init_script("localStorage.clear();localStorage.setItem('marvis_theme','light');"
                             + "localStorage.setItem('marvis_selected_task_id'," + json.dumps(task_id) + ");")
        try:
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            if mode == "agent":
                page.locator("#agentComposerInput").fill(natural_text(operation))
                page.locator("#sendAgentMessageButton").click()
            else:
                page.locator("#taskInspectorToggle").click()
                page.locator("#modelDiagnosticPanel > summary").click()
                model = page.locator("#modelDiagnosticModel")
                page.wait_for_function("id => Array.from(document.querySelector('#modelDiagnosticModel').options).some(o => o.value === id)", arg=trained["experiment_id"])
                model.select_option(trained["experiment_id"])
                page.locator("#modelDiagnosticOperation").select_option(operation)
                if operation == "feature_csi_trend":
                    page.locator("#modelDiagnosticDataset").select_option(unproven.id)
                    page.locator("#modelDiagnosticMonthCol").select_option("month")
                    page.locator("#modelDiagnosticSource").fill("合成申请样本按已记录月份比较")
                    page.locator("#modelDiagnosticSubmit").click()
                    page.wait_for_function("() => document.querySelector('#modelDiagnosticStatus').textContent.includes('需要补充')")
                    assert not client.get(f"/api/tasks/{task_id}/plans").json()["plans"]
                    assert not calls
                    page.screenshot(path=str(artifact_dir / "source-error.png"))
                    page.locator("#modelDiagnosticDataset").select_option(dataset.id)
                    page.locator("#modelDiagnosticMonthCol").select_option("month")
                    selected_data = page.locator("#modelDiagnosticDataset").input_value()
                    page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                    playwright.expect(page.locator("#modelDiagnosticSubmit")).to_have_text("Prepare diagnostic plan")
                    playwright.expect(page.locator("#modelDiagnosticPanel > summary")).to_have_text("Model diagnostics")
                    assert page.locator("#modelDiagnosticDataset").input_value() == selected_data
                    assert page.locator("#modelDiagnosticSource").input_value() == "合成申请样本按已记录月份比较"
                    assert page.locator("#modelDiagnosticFeatures option").all_text_contents() == ["x1", "x2"]
                    page.screenshot(path=str(artifact_dir / "form-english.png"))
                    page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                    playwright.expect(page.locator("#modelDiagnosticSubmit")).to_have_text("生成诊断计划")
                else:
                    page.locator("#modelDiagnosticSegment").select_option("channel")
                    page.locator("#modelDiagnosticSplit").select_option("test")
                    page.locator("#modelDiagnosticMinRows").fill("2")
                    page.locator("#modelDiagnosticLabelSource").fill("合成观察标签")
                    page.locator("#modelDiagnosticLabelEncoding").check()
                page.screenshot(path=str(artifact_dir / "visible-form-before-plan.png"))
                page.locator("#modelDiagnosticSubmit").click()
                page.wait_for_function("() => document.querySelector('#modelDiagnosticStatus').textContent.includes('待审阅')")
                page.locator("#taskInspectorToggle").click()
            page.wait_for_function("() => document.querySelector('#agentMessages')?.textContent.includes('诊断输入审阅')", timeout=60000)
            plans = client.get(f"/api/tasks/{task_id}/plans").json()["plans"]
            assert len(plans) == 1 and plans[0]["status"] == "validated", plans
            plan = plans[0]
            assert plan["template_id"] == "model_diagnostic_" + operation
            assert not calls
            _expand_results(page)
            review = page.locator("#agentMessages").inner_text()
            assert "来源版本与特征空间" in review and "未核实" in review
            start = page.get_by_role("button", name="开始执行", exact=True)
            playwright.expect(start).to_have_count(1)
            playwright.expect(start).to_be_enabled(timeout=30000)
            assert start.get_attribute("data-driver-conversation-start") == "1"
            page.screenshot(path=str(artifact_dir / "review.png"))
            (artifact_dir / "review-dom.txt").write_text(review)
            start.click()
            page.wait_for_function("() => document.querySelector('#agentMessages')?.textContent.includes('计划已全部完成')", timeout=60000)
            completed = client.app.state.plan_repo.load_plan(plan["id"])
            assert completed.status.value == "done"
            output = client.app.state.plan_repo.load_step_output(completed.steps[0].id)
            _expand_results(page)
            result_text = page.locator("#agentMessages").inner_text()
            assert "诊断证据" in result_text and "成熟度未知" in result_text
            assert page.locator("#agentMessages table").count() >= 4
            assert len(calls) == 1
            assert requests[-1]["ui_action"] == "start_plan"
            for key, value in plan["confirmation_snapshot"].items():
                assert requests[-1][key] == value
            if mode == "agent":
                assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
                assert "model_diagnostic_request" not in requests[0]
            else:
                assert not llm.calls
                assert requests[-2]["model_diagnostic_request"]["operation"] == operation
            page.screenshot(path=str(artifact_dir / "result.png"))
            (artifact_dir / "result-dom.txt").write_text(result_text)
            page.reload(wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            _expand_results(page)
            assert "诊断证据" in page.locator("#agentMessages").inner_text()
            assert len(calls) == 1
            assert not errors, errors
            # This deliberately unconfigured synthetic local identity cannot
            # open the unrelated production-governance principal surface.
            # Retain those ambient responses verbatim; every other HTTP error
            # (including any diagnostic/action request) remains a failure.
            assert all(row["status"] == 403 and row["url"].endswith("/api/production-governance/me")
                       for row in bad_responses), bad_responses
            assert all(row["location"].get("url", "").endswith("/api/production-governance/me")
                       and "403" in row["text"] for row in console_errors), console_errors
            (artifact_dir / "receipt.json").write_text(json.dumps({
                "task_id": task_id, "plan_id": plan["id"], "mode": mode, "operation": operation,
                "transport": "real_localhost_http_browser", "synthetic_data": True,
                "synthetic_semantic_passes": llm.calls, "synthetic_summary_calls": extra_llm,
                "requests": requests, "output": output, "page_errors": errors,
                "console_errors": console_errors,
                "failed_responses": bad_responses, "reopen_kept_same_evidence": True,
                "ambient_permission_boundary": "synthetic identity has no production-governance principal",
            }, ensure_ascii=False, indent=2))
        finally:
            (artifact_dir / "last-dom.txt").write_text(page.locator("body").inner_text())
            page.screenshot(path=str(artifact_dir / "last.png"))
            browser.close()
