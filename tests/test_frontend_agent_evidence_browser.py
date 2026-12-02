"""U2/U8: actual shipped DOM, cards, controls and original message records."""
import copy
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page
from tests.test_frontend_result_cards import SECTIONS

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable real Chromium evidence checks.",
)]

BRIDGE = """
window.__evidence = {
  render: renderAgentConversation,
  pulse() {return refreshTaskPulse(workbenchTaskId());},
  messages: () => taskSession.messages,
  replace(messages) { taskSession.replaceMessages(taskRequests.capture(), messages); renderAgentConversation(); },
  prepare(scan, scoring, sections) {
    renderScanResult(scan); renderPmmlScoringEvidence(scoring); renderMetricPreview({}, null, sections);
    renderReproducibilitySectionVisibility(); renderMetricSectionVisibility(); renderAgentConversation();
  },
  scan(value) {renderScanResult(value);renderAgentConversation();},
  task(value) {taskSession.refreshTask({...taskSession.task,...value});renderAgentConversation();},
  contract(value) {renderValidationInputContract(value);renderAgentConversation();},
  async trust() {await notebookTrustController.refresh(taskSession.task,{force:true});renderAgentConversation();},
};
"""


def message(identifier, content, stage="chat", role="assistant", metadata=None):
    return {"id": identifier, "role": role, "stage": stage, "content": content, "metadata": metadata or {}}


def scan_payload(count=4):
    return {
        "artifacts": [{"role": role, "path": f"fixture-{index}"} for index, role in enumerate(
            ["notebook", "sample", "model_pmml", "data_dictionary", "sample"][:count])],
        "checks": [{"id": "files", "status": "pass", "label": "验证材料", "message": "材料齐备。"}],
    }


@pytest.fixture
def evidence_page(request):
    playwright = pytest.importorskip("playwright.sync_api")
    theme = getattr(request, "param", "light")
    task = {**_real_modeling_task(), "task_type": "validation", "run_mode": "agent",
            "model_name": "A卡证据展示", "status": "review_required", "report_available": False,
            "validation_workflow_version": 2}
    state = {"messages": [message("scan-lead", "开始材料识别。", "scan", metadata={"tool_call": {"name": "scan_materials"}}),
                          message("scan-result", "材料已齐备，可以继续验证。", "scan")],
             "writes": [], "contract": None, "confirmed": False, "evidence": {}}
    errors = []
    artifacts = Path(os.environ.get("MARVIS_U2_ARTIFACTS", "/tmp/marvis-u2-u8-ui"))
    artifacts.mkdir(parents=True, exist_ok=True)
    with _serve_smoke_page("", tasks=[task]) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(10000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda item: errors.append(item.text) if item.type == "error" else None)

            def app(route):
                response = route.fetch()
                route.fulfill(response=response, body=response.text() + BRIDGE)

            page.route("**/static/app.js*", app)

            def api(route):
                path = urlparse(route.request.url).path
                method = route.request.method
                if method not in {"GET", "HEAD"}:
                    state["writes"].append({"path": path, "method": method, "body": route.request.post_data_json})
                if path.endswith("/pulse"):
                    route.fulfill(json={"task_id": task["id"], "resource_task_id": task["id"],
                                        "versions": {"messages": str(len(state["messages"])),
                                                     "evidence": state.get("evidence_revision", "initial")}})
                elif path.endswith("/agent/messages"):
                    route.fulfill(json={"messages": state["messages"], "incremental": False})
                elif path.endswith("/evidence"):
                    route.fulfill(json=state["evidence"])
                elif path.endswith("/notebook-trust"):
                    if method == "POST":
                        state["confirmed"] = True
                    route.fulfill(json={"required": True, "confirmed": state["confirmed"], "notebook_sha256": "a" * 64,
                                        "message": "请核验并信任本机 Notebook。"})
                elif path.endswith("/validation-input-contract"):
                    if method == "PUT":
                        state["contract"] = {"status": "ready", "revision": 2}
                    route.fulfill(json=state["contract"])
                elif path == f"/api/tasks/{task['id']}":
                    route.fulfill(json=task)
                elif path.endswith("/plans"):
                    route.fulfill(json={"plans": []})
                elif path == "/api/production-governance/session":
                    route.fulfill(json={"principal": {"id": "fixture", "role": "maker"}, "can_auto_bind": False})
                elif path in {"/api/branding", "/api/tasks", "/api/settings/llm",
                              "/api/settings/execution-environment/options", "/api/settings/memory-policy"}:
                    route.continue_()
                else:
                    route.fulfill(json={})

            page.route("**/api/**", api)
            page.add_init_script(f"localStorage.clear();localStorage.setItem('marvis_ui_locale','zh');localStorage.setItem('marvis_theme','{theme}');")
            page.goto(address.rsplit("/", 1)[0] + "/?task=" + task["id"])
            page.wait_for_selector("body:not(.app-booting)")
            page.wait_for_selector('[data-agent-message-id="scan-result"]')
            page.evaluate("([scan,scoring,sections])=>window.__evidence.prepare(scan,scoring,sections)", [
                scan_payload(), {"status": "pass", "input_row_count": 12080, "success_count": 12080,
                                 "failure_count": 0, "null_count": 0, "output_field": "probability", "engine": "fixture"},
                SECTIONS,
            ])
            yield page, state, task, errors, artifacts, theme
        finally:
            browser.close()


@pytest.mark.parametrize("evidence_page", ["light", "dark"], indirect=True)
def test_live_cards_and_reruns_use_one_aligned_read_only_disclosure(evidence_page):
    from playwright.sync_api import expect

    page, state, task, errors, artifacts, theme = evidence_page
    assert "MARVIS" in page.title() and task["id"] in page.url
    assert page.locator("#scanSection > h3").inner_text() == "材料识别 · 4 个文件"
    assert not page.locator("#scanSummary > [data-scan-material-count]").is_visible()
    assert page.locator("#scanSection.result-card").count() == 1
    assert page.locator("#notebookSection.result-card").count() == 1
    page.locator("#scanSection").scroll_into_view_if_needed()
    geometry = page.evaluate("""() => {
      const box=selector=>{const r=document.querySelector(selector).getBoundingClientRect();return {left:r.left,right:r.right};};
      return {scan:box('#scanSection'),score:box('#notebookSection'),metric:box('#metricSection'),prose:box('[data-agent-message-id="scan-result"] .agent-message-content')};
    }""")
    for name in ("scan", "score", "metric"):
        assert abs(geometry[name]["left"] - geometry["prose"]["left"]) < 1
        assert abs(geometry[name]["right"] - geometry["prose"]["right"]) < 1
    page.screenshot(path=str(artifacts / f"{theme}-normal.png"))
    original = copy.deepcopy(state["messages"])
    rerun = message("rerun-one", "重新执行材料识别", role="user", metadata={"intent": "rerun_stage", "target_stage": "scan"})
    state["messages"].append(rerun)
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    history = page.locator('[data-agent-frozen-snapshot]')
    assert history.count() == 1
    assert history.locator(":scope > summary").inner_text() == "材料识别（历史） · 4 个文件"
    assert not history.evaluate("node=>node.open")
    assert not page.locator("#scanSection").is_visible()
    assert history.bounding_box()["height"] < 65
    box = history.bounding_box()
    assert abs(box["x"] - geometry["prose"]["left"]) < 1
    assert abs(box["x"] + box["width"] - geometry["prose"]["right"]) < 1
    page.screenshot(path=str(artifacts / f"{theme}-rerun-pending.png"))
    history.locator(":scope > summary").click()
    assert history.locator('[data-frozen-snapshot-content]').is_visible()
    assert history.locator("[id],button,input,select,textarea,a[href]").count() == 0
    # A structural poll rebuild preserves the disclosure's expanded state.
    state["messages"].append(message("waiting", "等待新材料扫描结果。"))
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    assert history.evaluate("node=>node.open")
    state["messages"].append(message("scan-rerun-lead", "重新调用材料识别工具。", "scan", metadata={"tool_call": {"name": "scan_materials"}}))
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    page.evaluate("scan=>window.__evidence.scan(scan)", scan_payload(5))
    state["messages"].append(message("scan-new", "新的五份材料已经识别。", "scan"))
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    assert page.locator("#scanSection").is_visible()
    page.evaluate("async ()=>(await import('./static/js/i18n.js')).setUiLocale('en')")
    expect(page.locator("#scanSection > h3")).to_have_text("Material review · 5 files")
    expect(history.nth(0).locator(":scope > summary")).to_have_text("Material review (historical) · 4 files")
    page.evaluate("async ()=>(await import('./static/js/i18n.js')).setUiLocale('zh')")
    expect(page.locator("#scanSection > h3")).to_have_text("材料识别 · 5 个文件")
    expect(history.nth(0).locator(":scope > summary")).to_have_text("材料识别（历史） · 4 个文件")
    assert page.locator("#scanSection > h3").inner_text() == "材料识别 · 5 个文件"
    assert history.locator(":scope > summary").inner_text().endswith("4 个文件")
    page.locator("#scanSection").scroll_into_view_if_needed()
    page.screenshot(path=str(artifacts / f"{theme}-new-result.png"))
    # Exactly the same command is a new rerun, not the optimistic replacement.
    state["messages"].append({**rerun, "id": "rerun-two"})
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    assert history.count() == 2
    assert history.nth(0).evaluate("node=>node.open")
    assert not history.nth(1).evaluate("node=>node.open")
    assert history.nth(1).locator(":scope > summary").inner_text().endswith("5 个文件")
    assert not page.locator("#scanSection").is_visible()
    raw = page.evaluate("window.__evidence.messages()")
    assert raw[:len(original)] == original
    assert raw[-1]["id"] == "rerun-two" and raw[-1]["content"] == rerun["content"]
    # Same-valued evidence is current after the new stage output arrives.
    state["messages"].append(message("scan-third", "再次识别完成，仍为五份材料。", "scan"))
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    assert page.locator("#scanSection").is_visible()
    # Reloading the task cannot recreate past evidence by copying its latest
    # payload. Historical prose remains; only snapshots actually seen survive
    # within the current browser session.
    page.reload()
    page.wait_for_selector('[data-agent-message-id="scan-third"]')
    assert page.locator('[data-agent-frozen-snapshot]').count() == 0
    assert not errors, errors


def test_adjacent_duplicates_merge_only_display_and_split_after_edit(evidence_page):
    from playwright.sync_api import expect

    page, state, _task, errors, artifacts, _theme = evidence_page
    repeated = message("same-one", "收到，继续核对。", metadata={"audit_context": "same-audit"})
    messages = [repeated, {**repeated, "id": "same-two"}, {**repeated, "id": "same-three"}]
    state["messages"] = messages
    page.evaluate("messages=>window.__evidence.replace(messages)", messages)
    assert page.locator('[data-agent-message-id="same-one"]').count() == 1
    assert page.locator('[data-agent-message-id="same-two"]').count() == 0
    assert page.locator('[data-agent-repeat-count="3"]').inner_text() == "相同消息 ×3"
    assert page.evaluate("window.__evidence.messages()") == messages
    # Appending one more identical record updates the grouping, not the audit list.
    messages.append({**repeated, "id": "same-four"})
    page.evaluate("messages=>window.__evidence.replace(messages)", messages)
    assert page.locator('[data-agent-repeat-count="4"]').count() == 1
    page.evaluate("async ()=>(await import('./static/js/i18n.js')).setUiLocale('en')")
    expect(page.locator('[data-agent-repeat-count="4"]')).to_have_text("Repeated message ×4")
    page.evaluate("async ()=>(await import('./static/js/i18n.js')).setUiLocale('zh')")
    expect(page.locator('[data-agent-repeat-count="4"]')).to_have_text("相同消息 ×4")
    messages.append(message("user-boundary", "继续", role="user"))
    messages.extend([{**repeated, "id": "after-user"}, {**repeated, "id": "audit-change", "metadata": {"audit_context": "changed"}}])
    page.evaluate("messages=>window.__evidence.replace(messages)", messages)
    assert page.locator('[data-agent-message-id="after-user"]').count() == 1
    assert page.locator('[data-agent-message-id="audit-change"]').count() == 1
    messages[1] = {**messages[1], "content": "已修改为另一条消息。"}
    page.evaluate("messages=>window.__evidence.replace(messages)", messages)
    assert page.locator('[data-agent-message-id="same-two"]').inner_text().find("另一条消息") >= 0
    assert page.locator('[data-agent-repeat-count="2"]').count() == 1
    assert page.evaluate("window.__evidence.messages()") == messages
    page.screenshot(path=str(artifacts / "duplicates-split.png"))
    assert not errors, errors


def test_live_field_confirmation_and_notebook_trust_are_not_copied(evidence_page):
    page, state, task, errors, artifacts, _theme = evidence_page
    candidates = {"target_col": "bad_flag", "split_col": "split", "time_col": "month",
                  "pmml_output_field": "probability", "model_params": {"n_estimators": 10},
                  "feature_metadata_selection": {"feature_col": "feature", "category_col": "category", "importance_col": "importance"}}
    state["contract"] = {"status": "pending_confirmation", "revision": 1, "contract": {
        "candidates": {key: [{"value": value}] for key, value in candidates.items()}}}
    page.evaluate("record=>window.__evidence.contract(record)", state["contract"])
    page.evaluate("window.__liveContract=document.getElementById('validationContractForm')")
    state["messages"].append(message("contract-rerun", "重新扫描", role="user", metadata={"intent": "rerun_stage", "target_stage": "scan"}))
    page.evaluate("messages=>window.__evidence.replace(messages)", state["messages"])
    assert page.locator("#validationContractForm").count() == 1
    assert page.evaluate("window.__liveContract===document.getElementById('validationContractForm')")
    assert page.locator("#validationContractForm").is_visible()
    assert page.locator('[data-agent-frozen-snapshot] form').count() == 0
    # Exercise the original form handler. The fixture records the submitted
    # field values; it does not execute a scoring job.
    page.locator('[data-validation-contract-submit]').click()
    page.wait_for_function("() => (document.getElementById('validationContractPanel').textContent.includes('验证字段已确认'))")
    contract_writes = [call for call in state["writes"] if call["method"] == "PUT"]
    assert len(contract_writes) == 1 and contract_writes[0]["body"]["importance_col"] == "importance"
    # Manual mode leaves the existing section layout and trust controls live.
    task.update({"run_mode": "manual", "validation_workflow_version": 1})
    page.evaluate("task=>window.__evidence.task(task)", task)
    page.evaluate("window.__evidence.trust()")
    assert page.locator("#scanSection.agent-evidence-card").count() == 0
    assert page.locator('[data-agent-frozen-snapshot]').count() == 0
    trust = page.locator('[data-notebook-trust-action="confirm"]')
    assert trust.is_disabled()
    page.locator('[data-notebook-trust-field="approved"]').check()
    assert trust.is_enabled()
    trust.click()
    page.wait_for_function("() => (document.getElementById('notebookTrustPanel').hidden)")
    trust_writes = [call for call in state["writes"] if call["path"].endswith("/notebook-trust")]
    assert len(trust_writes) == 1 and trust_writes[0]["body"] == {"confirmed": True, "notebook_sha256": "a" * 64}
    page.screenshot(path=str(artifacts / "manual-controls.png"))
    assert not errors, errors


def test_one_pulse_keeps_old_evidence_in_history_and_new_evidence_live(evidence_page):
    page, state, _task, errors, _artifacts, _theme = evidence_page
    state["messages"].extend([
        message("pulse-rerun", "重新识别材料", role="user", metadata={"intent": "rerun_stage", "target_stage": "scan"}),
        message("pulse-lead", "再次调用扫描工具。", "scan", metadata={"tool_call": {"name": "scan_materials"}}),
        message("pulse-result", "本轮识别五份材料。", "scan"),
    ])
    state["evidence"] = {"scan": scan_payload(5)}
    state["evidence_revision"] = "rerun"
    page.evaluate("window.__evidence.pulse()")
    history = page.locator('[data-agent-frozen-snapshot]')
    assert history.count() == 1
    assert history.locator(":scope > summary").inner_text().endswith("4 个文件")
    assert page.locator("#scanSection > h3").inner_text() == "材料识别 · 5 个文件"
    assert not errors, errors
