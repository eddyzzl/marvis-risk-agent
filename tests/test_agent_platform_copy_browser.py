"""U9 copy and quick replies on the real CSP-protected app and HTTP routes.

All records and files are synthetic. Only the execution driver is replaced by a
small RetryDriver; this proves rendering, download integrity and HTTP dispatch,
not model-training execution or business acceptance.
"""

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from marvis.agent.auto_drive import _apply_safety_policy
from marvis.agent.driver_turn import DriverMessage, DriverTurn
from marvis.agent.plan_message_composer import PlanMessageComposer
from marvis.agent.renderers import render_tool_output
from marvis.agent.turn_handlers.typed_ui import _auto_decision_content
from marvis.orchestrator.contracts import Plan, PlanStatus, PlanStep, StepStatus
from marvis.plugins.manifest import ToolRef
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.repositories.tasks import TaskRepository
from tests.test_agent_platform_copy import _assert_platform_body
from tests.test_frontend_error_feedback_browser import _RestartableApp
from tests.test_strategy_pool_renderer import _mutation_output
from tests.test_workflow_material_recovery import _GateLLM, _single_sample_source, _task_payload


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium platform-copy and real HTTP acceptance.",
)]


class _RetryDriver:
    """Keep the real recovery endpoint while avoiding any workflow execution."""

    def __init__(self):
        self.calls = []

    def retry_failed_step(self, plan_id, step_id, **kwargs):
        self.calls.append({"plan_id": plan_id, "step_id": step_id, **kwargs})
        return DriverTurn(plan_id, PlanStatus.RUNNING.value, [DriverMessage(
            "chat", "已从停止的拼接方案步骤继续。", {"plan_id": plan_id, "step_id": step_id},
        )])


def _seed_messages(app, task_id):
    settings = app.state.settings
    repo = TaskRepository(settings.db_path)
    output = _mutation_output()
    artifact_bytes = json.dumps(output, ensure_ascii=False).encode("utf-8")
    artifact_hash = hashlib.sha256(artifact_bytes).hexdigest()
    path = settings.tasks_dir / task_id / "outputs" / ("pool_" + artifact_hash + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(artifact_bytes)
    record = TaskArtifactRepository(settings.db_path).register(
        task_id=task_id, kind="strategy_candidate_pool_json", path=str(path),
        content_hash=artifact_hash, origin_tool="strategy.reorder_strategy_pool",
        provenance={"synthetic_fixture": True, "revision": output["revision"]},
    )
    download_url = f"/api/tasks/{task_id}/task-artifacts/{record['id']}/download"
    output["artifacts"] = [{
        "artifact_id": record["id"], "kind": record["kind"], "filename": path.name,
        "content_hash": artifact_hash, "download_url": download_url,
    }]
    body, tables = render_tool_output("reorder_strategy_pool", output)
    _assert_platform_body(body)
    pool_message = repo.add_agent_message(
        task_id, role="assistant", stage="chat", content=body, metadata={"tables": tables},
    )

    decision = _apply_safety_policy(
        {"action": "confirm", "reason": "模型自己的依据", "confidence": 0.9},
        SimpleNamespace(risk_flags=["production_deploy_champion_model"]),
    )
    auto_message = repo.add_agent_message(
        task_id, role="assistant", stage="chat", content=_auto_decision_content(decision),
        metadata={"intent": "agent_decision", "auto_action": "halt",
                  "platform_policy_reason": decision["platform_policy_reason"]},
    )
    plan = Plan(
        id="synthetic-cancelled-plan", task_id=task_id, goal="join",
        source="template", template_id="data_join", autonomy_level=1,
        status=PlanStatus.CANCELLED, steps=[PlanStep(
            id="synthetic-cancelled-join", plan_id="synthetic-cancelled-plan", index=0,
            title="拼接方案", tool_ref=ToolRef("data_ops", "propose_join"),
            inputs={}, depends_on=[], post_checks=[], needs_confirmation=True,
            status=StepStatus.FAILED, error="用户已停止当前动作",
        )],
    )
    app.state.plan_repo.create_plan(plan)
    cancelled = PlanMessageComposer(load_output=lambda _ref: None).cancelled_message(plan, run_seq=4)
    repo.add_agent_message(task_id, role="assistant", stage=cancelled.stage,
                           content=cancelled.content, metadata=cancelled.metadata)
    return pool_message, auto_message, decision, download_url, artifact_bytes, plan


def test_platform_copy_and_cancelled_quick_reply_use_real_http_under_csp(tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright

    service = _RestartableApp(tmp_path / "workspace")
    service.start()
    retry = _RetryDriver()
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client",
                        lambda request, task, payload: _GateLLM())
    monkeypatch.setattr("marvis.agent.turn_handlers.shared._driver", lambda runtime: retry)
    artifacts = Path(os.environ.get("MARVIS_U9_ARTIFACTS", str(tmp_path / "screens")))
    artifacts.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.set_default_timeout(8000)
                # Establish the normal local identity for this isolated browser
                # context so the workbench's /me probe has a real session.
                identity = page.request.post(service.url + "/api/production-governance/principals/bootstrap",
                    headers={"x-marvis-governance-admin": service.server.config.app.state.plugin_admin_token},
                    data={"display_name": "合成浏览器验收用户"})
                assert identity.status == 200, identity.text()
                configured = page.request.put(service.url + "/api/settings/llm", data={
                    "default_model_id": "synthetic-offline",
                    "models": [{"model_id": "synthetic-offline", "enabled": True,
                                "display_name": "合成离线模型", "model_name": "synthetic-offline",
                                "api_base_url": "https://example.invalid/v1",
                                "api_key": "synthetic-test-token-never-used"}],
                })
                assert configured.status == 200, configured.text()
                source = _single_sample_source(service.workspace)
                created = page.request.post(service.url + "/api/tasks", data=_task_payload(
                    source=source, task_type="data_join", run_mode="agent",
                ))
                assert created.status == 200, created.text()
                task_id = created.json()["id"]
                pool, auto, decision, download_url, artifact_bytes, plan = _seed_messages(
                    service.server.config.app, task_id,
                )
                errors, console_errors, posts, failed_responses = [], [], [], []
                message_url = f"{service.url}/api/tasks/{task_id}/agent/messages"
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("console", lambda message: console_errors.append({
                    "text": message.text, "location": message.location,
                })
                        if message.type == "error" else None)
                page.on("response", lambda value: failed_responses.append({
                    "url": value.url, "status": value.status,
                }) if value.status >= 400 else None)
                page.on("request", lambda request: posts.append(request.post_data_json)
                        if request.method == "POST" and request.url == message_url else None)
                page.add_init_script("""localStorage.clear();
                  localStorage.setItem('marvis_ui_locale','zh');
                  localStorage.setItem('marvis_theme','light');
                  localStorage.setItem('marvis_theme_preference_version','1');
                  window.cspViolations=[];
                  document.addEventListener('securitypolicyviolation', event => {
                    window.cspViolations.push({directive:event.effectiveDirective, blocked:event.blockedURI});
                  });""")
                response = page.goto(service.url + "/?task=" + task_id)
                assert response is not None and response.status == 200
                assert "script-src 'self' 'nonce-" in response.headers["content-security-policy"]
                page.wait_for_selector("body:not(.app-booting)")
                auto_card = page.locator(f'[data-agent-message-id="{auto["id"]}"] .agent-message-content')
                expect(auto_card).to_be_visible()
                expect(auto_card.locator("pre code")).to_have_text(
                    json.dumps({"reason": decision["reason"]}, ensure_ascii=False),
                )
                ordinary = auto_card.evaluate("""node => {
                  const copy=node.cloneNode(true); copy.querySelectorAll('pre').forEach(el=>el.remove());
                  return copy.textContent;
                }""")
                _assert_platform_body(ordinary)
                assert decision["platform_policy_reason"]["summary"] in ordinary
                assert "production_deploy_champion_model" not in ordinary
                pool_card = page.locator(f'[data-agent-message-id="{pool["id"]}"] .agent-message-content')
                download = pool_card.get_by_role("link", name="下载版本文件", exact=True)
                expect(download).to_have_attribute("href", download_url.lstrip("/"))
                _assert_platform_body(pool_card.inner_text())
                downloaded = page.request.get(service.url + download_url)
                assert downloaded.status == 200, downloaded.text()
                assert downloaded.body() == artifact_bytes
                button = page.locator('#agentQuickReplies [data-agent-quick-reply="继续当前步骤"]')
                expect(button).to_be_visible()
                expect(button).to_have_text("继续当前步骤")
                page.screenshot(path=str(artifacts / "platform-copy-before-resume.png"), full_page=True)
                with page.expect_response(lambda value: value.url == message_url
                                          and value.request.method == "POST") as sent:
                    button.click()
                assert sent.value.status == 202, sent.value.text()
                expect(page.get_by_text("已从停止的拼接方案步骤继续。", exact=True)).to_be_visible(timeout=15000)
                history = page.request.get(message_url)
                assert history.status == 200
                messages = history.json()["messages"]
                resumed = [message for message in messages
                           if message.get("metadata", {}).get("intent") == "workflow_cancelled_resume"]
                assert len(resumed) == 1
                assert resumed[0]["content"] == "继续当前步骤"
                assert len(posts) == 1 and posts[0]["content"] == "继续当前步骤"
                assert retry.calls == [{"plan_id": plan.id, "step_id": plan.steps[0].id,
                                       "run_seq": 5, "preserve_target_confirmation": True}]
                assert not errors and not console_errors, (errors, console_errors, failed_responses)
                assert page.evaluate("window.cspViolations") == []
                page.screenshot(path=str(artifacts / "platform-copy-after-resume.png"), full_page=True)
                (artifacts / "platform-copy-acceptance.json").write_text(json.dumps({
                    "url": service.url, "viewport": {"width": 1440, "height": 1000},
                    "normal_flow_csp_violations": [], "page_errors": errors, "console_errors": console_errors,
                    "post_count": len(posts), "post_content": posts[0]["content"],
                    "post_status": sent.value.status, "resume_intent": resumed[0]["metadata"]["intent"],
                    "download_bytes_verified": True, "execution_driver": "synthetic RetryDriver",
                }, ensure_ascii=False, indent=2))
            finally:
                browser.close()
    finally:
        service.stop()
