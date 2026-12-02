"""U7 acceptance through the shipped app, with deterministic service replies."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.test_frontend_agent_evidence_browser import (
    evidence_page as evidence_page,
    message as evidence_message,
)
from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium result-card app acceptance.",
)]


def _fold_state():
    task = {**_real_modeling_task(), "run_mode": "agent", "status": "created",
            "report_available": False, "model_name": "结果卡片折叠验收"}
    plan = {"id": "fold-plan", "task_id": task["id"], "status": "done",
            "goal": "验证已完成任务的阅读位置", "steps": []}
    messages = []
    for index, title in enumerate(["样本准备", "模型训练", "模型比较", "模型交付"]):
        step_id = f"fold-plan-step-{index}"
        plan["steps"].append({"id": step_id, "index": index, "phase": title, "title": title,
                              "status": "done", "tool_ref": {"plugin": "modeling", "tool": "train_models"}})
        messages.append({"id": f"user-{index}", "task_id": task["id"], "role": "user",
                         "stage": "chat", "content": f"第 {index + 1} 步按既定方案执行。"})
        messages.append({"id": f"fold-{index}", "task_id": task["id"], "role": "assistant",
                         "stage": "workflow", "content": (f"{title}结果解读，保留完整 Agent 正文。" * 12),
                         "metadata": {"kind": "gate" if 0 < index < 3 else "result", "plan_id": plan["id"],
                                      "step_id": step_id, "tables": [{"title": title,
                                          "columns": ["项目", "值"],
                                          "rows": [[f"指标 {row}", row] for row in range(25)],
                                          "presentation": {"summary": [{"label": "样本", "value": 480}]}},
                                          {"title": "审计明细", "columns": ["项目", "值"],
                                           "rows": [["记录", "完整证据"]]}]}})
    messages[-1]["metadata"]["report_download"] = {
        "download_url": f"/api/tasks/{task['id']}/reports/modeling/download", "label": "下载分析报告",
    }
    return {"task": task, "messages": messages, "plans": [plan]}


@contextmanager
def _fold_app_page(state, *, theme="light", baseline_static=None):
    """Serve only fixtures; no source function bodies or runtime state replaced."""
    playwright = pytest.importorskip("playwright.sync_api")
    task = state["task"]
    errors = []
    with _serve_smoke_page("", tasks=[task]) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
            page.set_default_timeout(10000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)

            def static(route):
                path = urlparse(route.request.url).path
                relative = path.removeprefix("/static/")
                if baseline_static:
                    source = Path(baseline_static) / relative
                    if not source.is_file():
                        route.fulfill(status=404, body="not found")
                        return
                    route.fulfill(path=str(source))
                else:
                    route.continue_()

            page.route("**/static/**", static)

            def app(route):
                if baseline_static:
                    source = (Path(baseline_static) / "app.js").read_text()
                else:
                    source = route.fetch().text()
                state["app_sha256"] = hashlib.sha256(source.encode()).hexdigest()
                # Expose existing entry points only; app functions and all
                # dependencies execute their shipped implementations.
                bridge = """
window.__resultFoldApp = {
  load: loadAgentMessages,
  state: () => ({status:taskResolvedStatus(taskSession.task),
    pendingRestore:taskSession.panels.scroll.pendingRestoreTaskId,
    saved:JSON.parse(localStorage.getItem(resultScrollPositionsStorageKey) || '{}')[taskSession.taskId]}),
  async refreshPlan() {
    planRailController.resetFetchThrottle(taskSession.taskId,{invalidate:false});
    await planRailController.maybeFetchPlan(taskSession.taskId);
    renderAgentConversation();
  },
};
"""
                route.fulfill(content_type="text/javascript", body=source + bridge)

            page.route("**/static/app.js*", app)

            def api(route):
                path = urlparse(route.request.url).path
                if route.request.method not in {"GET", "HEAD"}:
                    route.fulfill(status=405, json={"detail": "read-only UI fixture"})
                elif path.endswith("/agent/messages"):
                    route.fulfill(json={"messages": state["messages"], "incremental": False})
                elif path.endswith("/plans"):
                    route.fulfill(json={"plans": state["plans"]})
                elif path == f"/api/tasks/{task['id']}":
                    route.fulfill(json=task)
                elif path == "/api/production-governance/session":
                    route.fulfill(json={"principal": {"id": "fixture", "role": "maker"}, "can_auto_bind": False})
                elif path in {"/api/branding", "/api/tasks", "/api/settings/llm",
                              "/api/settings/execution-environment/options", "/api/settings/memory-policy"}:
                    route.continue_()
                else:
                    route.fulfill(json={})

            page.route("**/api/**", api)
            page.add_init_script(f"localStorage.setItem('marvis_ui_locale','zh');localStorage.setItem('marvis_theme',{json.dumps(theme)});")
            page.goto(address.rsplit("/", 1)[0] + "/?task=" + task["id"])
            page.wait_for_selector("body:not(.app-booting)")
            page.wait_for_selector("article[data-agent-message-id]" if task.get("run_mode") == "agent"
                                   else ".driver-analysis-section[data-result-owner-id]")
            page.wait_for_function('() => (window.__resultFoldApp && !window.__resultFoldApp.state().pendingRestore)')
            page.evaluate("document.fonts.ready")
            yield page, errors
        finally:
            browser.close()


def _scroll_state(page):
    return page.locator("#resultScrollContent").evaluate("e=>({top:e.scrollTop,height:e.scrollHeight,client:e.clientHeight})")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_completed_task_lands_on_delivery_and_restores_scroll_folds_and_rail(tmp_path, theme):
    from playwright.sync_api import expect

    state = _fold_state()
    original_messages = json.dumps(state["messages"], ensure_ascii=False, sort_keys=True)
    artifacts = Path(os.environ.get("MARVIS_U7_APP_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with _fold_app_page(state, theme=theme) as (page, errors):
        assert "MARVIS" in page.title() and f"?task={state['task']['id']}" in page.url
        assert page.locator("article[data-agent-message-id]").count() == 8
        assert page.evaluate("window.__resultFoldApp.state().status.key") == "done"
        old = page.locator('[data-result-fold-key="fold-0"]')
        latest = page.locator('[data-result-fold-key="fold-3"]')
        expect(old).not_to_have_attribute("open", "")
        assert latest.evaluate("e=>e.open")
        report = page.locator(".report-result-download").last
        expect(report).to_be_in_viewport()
        initial = _scroll_state(page)
        assert initial["top"] > 0
        page.screenshot(path=str(artifacts / f"completed-delivery-{theme}.png"))

        # Scroll to a deliberate reading position, then let the actual scroll
        # handler persist it. Reload must restore this rather than re-land.
        page.locator("#resultScrollContent").evaluate("e=>e.scrollTop=140")
        page.wait_for_function('() => (Math.abs((window.__resultFoldApp.state().saved||0)-140)<2)')
        page.reload()
        page.wait_for_function('() => (window.__resultFoldApp && !window.__resultFoldApp.state().pendingRestore)')
        assert abs(_scroll_state(page)["top"] - 140) < 3

        old.locator(":scope > summary").click()
        assert old.evaluate("e=>e.open")
        page.reload()
        page.wait_for_function('() => (window.__resultFoldApp && !window.__resultFoldApp.state().pendingRestore)')
        assert old.evaluate("e=>e.open")
        old.locator(":scope > summary").click()
        assert not old.evaluate("e=>e.open")
        # Exercise the real plan-rail delegated click, including its collapsed
        # parent phase, rather than calling revealTarget directly.
        step = page.locator('[data-plan-step-id="fold-plan-step-0"]')
        parent = step.locator("xpath=ancestor::details[1]")
        if not parent.evaluate("e=>e.open"):
            parent.locator(":scope > summary").click()
        step.click()
        expect(old).to_have_attribute("open", "")
        expect(old).to_be_in_viewport()
        assert old.locator(".result-table-more").evaluate("e=>e.open")
        old.locator(":scope > summary").click()
        step.focus()
        step.press("Enter" if theme == "light" else "Space")
        expect(old).to_have_attribute("open", "")
        expect(old).to_be_in_viewport()

        old.locator(":scope > summary").click()
        page.locator('[data-thread-filter="results"]').click()
        assert not old.evaluate("e=>e.open")
        expect(page.locator('[data-agent-message-id="user-0"]')).to_be_hidden()
        expect(page.locator('[data-agent-message-id="fold-0"] .agent-message-content')).to_contain_text("保留完整 Agent 正文")
        page.screenshot(path=str(artifacts / f"results-filter-{theme}.png"))
        assert not errors, errors
        assert json.dumps(state["messages"], ensure_ascii=False, sort_keys=True) == original_messages
        (artifacts / f"completed-{theme}.json").write_text(json.dumps({
            "app_sha256": state["app_sha256"], "initial_scroll": initial,
            "first_delivery_visible": True, "saved_scroll_restored": True,
            "user_expansion_restored": True, "rail_reveals_nested": True,
            "results_filter_retains_fold": True, "console_errors": errors,
        }, indent=2) + "\n")


@pytest.mark.parametrize("run_mode", ["agent", "manual"])
def test_old_structured_gate_cards_fold_without_hiding_delivery_or_prose(run_mode):
    from playwright.sync_api import expect

    state = _fold_state()
    state["task"]["run_mode"] = run_mode
    owner_attribute = "data-agent-message-id" if run_mode == "agent" else "data-result-owner-id"
    assistants = [message for message in state["messages"] if message["role"] == "assistant"]
    assistants[0]["metadata"]["model_delivery"] = {
        "source_tool": "compare_experiments", "candidates": [{"id": "candidate-lr", "recipe": "lr",
            "metrics": {"test_ks": 0.28}, "business_signals": {}, "policy_signals": {}}],
    }
    assistants[1]["metadata"].update({
        "gate_source_tool": "screen_features",
        "modeling_setup": {"target_type": "binary", "recipe": "lr", "recipes": ["lr"],
            "eligible_algorithms": ["lr"], "feature_count": 5,
            "split_summary": {"split_col": "split", "split_counts": {"train": 288, "test": 105, "oot": 87}}},
    })
    assistants[2]["metadata"].update({
        "gate_source_tool": "select_features", "screen": {"selected": ["income", "balance"],
            "leakage": [], "suspected": [], "unusable": [], "n_screened": 2,
            "scores": {"income": {"ks": 0.2, "iv": 0.1}, "balance": {"ks": 0.15, "iv": 0.08}}},
    })
    assistants[3]["metadata"]["model_delivery"] = {
        "source_tool": "post_training_action", "recipe": "lr", "artifact_id": "final-model",
        "metrics": {"test_ks": 0.28}, "business_signals": {}, "policy_signals": {},
    }
    with _fold_app_page(state) as (page, errors):
        for message_id, selector in [("fold-0", ".model-delivery-panel"),
                                     ("fold-1", ".modeling-setup-panel"),
                                     ("fold-2", ".screen-table-wrap")]:
            owner = page.locator(f'[{owner_attribute}="{message_id}"]')
            card = owner.locator(selector)
            assert card.evaluate("e=>e.parentElement.matches('details.conversation-result-fold') && !e.parentElement.open")
            assert owner.evaluate("e=>[...e.children].some(n=>!n.matches('details') && n.textContent.includes('保留完整 Agent 正文'))")
        final = page.locator('[data-model-delivery-source="post_training_action"]')
        expect(final).to_be_visible()
        assert final.evaluate("e=>!e.closest('details') || e.closest('details').open")
        expect(page.locator(".report-result-download")).to_be_visible()
        setup = page.locator(f'[{owner_attribute}="fold-1"] .modeling-setup-panel')
        setup.locator("xpath=parent::details/summary").click()
        expect(setup).to_be_visible()
        page.reload()
        page.wait_for_function('() => (window.__resultFoldApp && !window.__resultFoldApp.state().pendingRestore)')
        expect(setup).to_be_visible()
        assert not errors, errors


def test_running_task_keeps_newest_step_open_and_folds_previous_on_append():
    from playwright.sync_api import expect

    state = _fold_state()
    plan = state["plans"][0]
    plan["status"] = "executing"
    plan["steps"][-1]["status"] = "running"
    del state["messages"][-1]["metadata"]["report_download"]
    with _fold_app_page(state) as (page, errors):
        old_latest = page.locator('[data-result-fold-key="fold-3"]')
        assert old_latest.evaluate("e=>e.open")
        plan["steps"][-1]["status"] = "done"
        plan["steps"].append({"id": "fold-plan-step-4", "index": 4, "phase": "下一步", "title": "执行下一步",
                              "status": "running", "tool_ref": {"plugin": "modeling", "tool": "train_models"}})
        state["messages"].append({"id": "fold-4", "task_id": state["task"]["id"], "role": "assistant",
            "stage": "workflow", "content": "下一步执行中。", "metadata": {"plan_id": plan["id"],
                "step_id": "fold-plan-step-4", "tables": [{"title": "新结果", "columns": ["项", "值"], "rows": [["样本", 480]]}]}})
        page.evaluate("window.__resultFoldApp.refreshPlan()")
        page.evaluate("window.__resultFoldApp.load()")
        newest = page.locator('[data-result-fold-key="fold-4"]')
        expect(newest).to_have_attribute("open", "")
        expect(old_latest).not_to_have_attribute("open", "")
        assert not errors, errors


def test_validation_receipts_fold_live_cards_preserving_controls_and_timeline_carriers(evidence_page):
    from playwright.sync_api import expect

    page, state, task, errors, _artifacts, _theme = evidence_page
    state["confirmed"] = True
    page.evaluate("window.__evidence.trust()")
    page.evaluate("window.__validationCarriers=['scanSection','notebookSection','metricSection'].map(id=>document.getElementById(id))")
    # Existing evidence without an assistant result receipt is not declared
    # completed just because its section happens to have data in the DOM.
    assert page.locator("#scanSection").evaluate("e=>e.parentElement.matches('details.conversation-result-fold') && e.parentElement.open")
    assert page.locator("#notebookSection").evaluate("e=>!e.parentElement.matches('details.conversation-result-fold')")
    assert page.locator("#metricSection").evaluate("e=>!e.parentElement.matches('details.conversation-result-fold')")
    state["messages"].extend([
        evidence_message("score-tool", "执行评分。", "reproducibility", metadata={"tool_call": {"name": "execute_notebook"}}),
        evidence_message("metric-stream", "指标处理中。", "metrics", metadata={"streaming": True}),
    ])
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    assert page.locator("#notebookSection").evaluate("e=>!e.parentElement.matches('details.conversation-result-fold')")
    assert page.locator("#metricSection").evaluate("e=>!e.parentElement.matches('details.conversation-result-fold')")
    state["messages"].extend([
        evidence_message("score-result", "评分结果已核对。", "reproducibility"),
        evidence_message("metrics-result", "指标结果已核对。", "metrics"),
    ])
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    scan = page.locator("#scanSection")
    scan_fold = scan.locator("xpath=parent::details")
    score_fold = page.locator("#notebookSection").locator("xpath=parent::details")
    metric_fold = page.locator("#metricSection").locator("xpath=parent::details")
    assert not scan_fold.evaluate("e=>e.open")
    assert not score_fold.evaluate("e=>e.open")
    assert metric_fold.evaluate("e=>e.open")
    expect(page.locator(".conversation-result-fold")).to_have_count(3)
    scan_fold.locator(":scope > summary").click()
    assert scan_fold.evaluate("e=>e.open")
    # A new timeline bucket moves the very same live sections out of their old
    # wrappers. Reconciliation removes each now-empty summary row.
    state["messages"].append(evidence_message("after-metrics", "保留这轮核对说明。"))
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    expect(page.locator(".conversation-result-fold")).to_have_count(3)
    assert scan_fold.evaluate("e=>e.open")
    assert page.evaluate("window.__validationCarriers.every(e=>document.getElementById(e.id)===e)")
    assert page.locator(".conversation-result-fold").evaluate_all("items=>items.every(e=>[...e.children].some(n=>n.tagName!=='SUMMARY'))")

    state["messages"].append(evidence_message("validation-draft", "请审阅报告文案。", "word_conclusion_draft", metadata={
        "report_revision": 0, "draft_values": {"TEXT:final_validation_conclusion": "本轮验证的结论",
            "TEXT:pressure_test_summary": "压力测试说明", "TEXT:pressure_impact_recommendation": "后续建议"},
    }))
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    assert not metric_fold.evaluate("e=>e.open")
    draft = page.locator("[data-report-draft-table]")
    expect(draft).to_be_visible()
    assert draft.evaluate("e=>!e.closest('.conversation-result-fold')")

    scan_fold.locator(":scope > summary").click()
    assert not scan_fold.evaluate("e=>e.open")
    candidates = {"target_col": "bad_flag", "split_col": "split", "time_col": "month",
                  "pmml_output_field": "probability", "model_params": {"n_estimators": 10},
                  "feature_metadata_selection": {"feature_col": "feature", "category_col": "category", "importance_col": "importance"}}
    state["contract"] = {"status": "pending_confirmation", "revision": 1, "contract": {
        "candidates": {key: [{"value": value}] for key, value in candidates.items()}}}
    page.evaluate("record=>window.__evidence.contract(record)", state["contract"])
    assert scan_fold.evaluate("e=>e.open")
    expect(page.locator("#validationContractForm")).to_be_visible()

    task["run_mode"] = "manual"
    page.evaluate("task=>window.__evidence.task(task)", task)
    expect(page.locator(".conversation-result-fold")).to_have_count(0)
    assert page.evaluate("window.__validationCarriers.every(e=>document.getElementById(e.id)===e)")
    assert not errors, errors
