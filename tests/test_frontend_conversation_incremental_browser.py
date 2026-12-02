"""F2: the shipped desktop conversation preserves its carrier on tail append."""
import copy
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page
from tests.test_frontend_screen_gate_browser import _gate

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium conversation checks.",
)]

BRIDGE = """
window.__f2 = {
  render: renderAgentConversation, load: loadAgentMessages,
  replace(messages) { taskSession.replaceMessages(taskRequests.capture(), messages); },
  messages: () => taskSession.messages,
  async refreshPlan() {
    planRailController.resetFetchThrottle(taskSession.taskId, {invalidate:false});
    await planRailController.maybeFetchPlan(taskSession.taskId);
    renderAgentConversation();
  },
};
"""


@pytest.fixture
def conversation_page(request):
    playwright = pytest.importorskip("playwright.sync_api")
    gate_mode = getattr(request, "param", "") == "gate"
    task = {**_real_modeling_task(), "run_mode": "agent", "report_available": False,
            "task_type": "modeling" if gate_mode else "validation",
            "status": "review_required" if gate_mode else "writing_artifacts",
            "model_name": "确认门修订验证" if gate_mode else "200条对话验证"}
    if gate_mode:
        gate, plan = _gate()
        state = {"messages": [copy.deepcopy(gate)], "plans": [copy.deepcopy(plan)]}
    else:
        messages = [{"id": f"m{i}", "task_id": task["id"],
                     "role": "assistant" if i % 2 else "user", "stage": "chat",
                     "content": f"第{i}条：head-AAA-" + "相同尾部" * 40,
                     "metadata": {"audit_context": "合成测量上下文" * 250}}
                    for i in range(199)]
        messages.append({"id": "draft", "task_id": task["id"], "role": "assistant",
                         "stage": "word_conclusion_draft", "content": "请审阅报告",
                         "metadata": {"report_revision": 0, "draft_values": {
                             "TEXT:final_validation_conclusion": "待审阅的结论",
                             "TEXT:pressure_test_summary": "压力总结",
                             "TEXT:pressure_impact_recommendation": "压力建议"}}})
        state = {"messages": messages, "plans": []}
    errors = []
    artifacts = Path(os.environ.get("MARVIS_F2_UI_ARTIFACT_DIR", "/tmp/marvis-f2-ui"))
    artifacts.mkdir(parents=True, exist_ok=True)
    with _serve_smoke_page("", tasks=[task]) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(10000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)

            def app(route):
                response = route.fetch()
                source = response.text()
                state["app_sha256"] = hashlib.sha256(source.encode()).hexdigest()
                # Expose closures only in this test response; all function bodies
                # and module dependencies remain the shipped implementation.
                route.fulfill(response=response, body=source + BRIDGE)

            page.route("**/static/app.js*", app)

            def api(route):
                path = urlparse(route.request.url).path
                if path.endswith("/agent/messages"):
                    route.fulfill(json={"messages": state["messages"], "incremental": False})
                elif path.endswith("/plans"):
                    route.fulfill(json={"plans": state["plans"]})
                elif path == "/api/production-governance/session":
                    route.fulfill(json={"principal": {"id": "fixture", "role": "maker"},
                                        "can_auto_bind": False})
                elif path == f"/api/tasks/{task['id']}":
                    route.fulfill(json=task)
                elif path.endswith("/report-draft"):
                    route.fulfill(json={"draft_edit_revision": 1})
                elif path in {"/api/branding", "/api/tasks", "/api/settings/llm",
                              "/api/settings/execution-environment/options", "/api/settings/memory-policy"}:
                    route.continue_()
                else:
                    route.fulfill(json={})

            page.route("**/api/**", api)
            page.add_init_script("localStorage.clear();localStorage.setItem('marvis_ui_locale','zh');localStorage.setItem('marvis_theme','light');")
            page.goto(address.rsplit("/", 1)[0] + "/?task=" + task["id"])
            page.wait_for_selector("body:not(.app-booting)")
            page.wait_for_selector("article[data-agent-message-id]")
            yield page, state, errors, artifacts
        finally:
            browser.close()


def test_long_conversation_append_preserves_nodes_animation_and_draft_selection(conversation_page):
    page, state, errors, artifacts = conversation_page
    assert "MARVIS" in page.title()
    assert "?task=" in page.url
    assert page.locator("article[data-agent-message-id]").count() == 200
    field = page.locator('[data-report-draft-key="TEXT:final_validation_conclusion"]')
    field.evaluate("node => node.closest('[data-report-card-row]').classList.add('is-editing')")
    field.fill("本地编辑中的模型结论")
    field.evaluate("node => {node.focus();node.setSelectionRange(2,6);}")
    page.evaluate("""() => {
      window.__oldNodes=[...document.querySelectorAll('article[data-agent-message-id]')];
      window.__oldIds=new Set(window.__oldNodes.map(n=>n.dataset.agentMessageId));
      window.__oldAnimations=window.__oldNodes.flatMap(n=>n.getAnimations({subtree:true}));
      window.__draft=document.activeElement;
      window.__restarts=[];
      document.addEventListener('animationstart',event=>{
        const id=event.target.closest('article')?.dataset.agentMessageId;
        if(window.__oldIds.has(id))window.__restarts.push(id);
      });
    }""")
    # Let initial appearance animations finish before listening to append.
    page.wait_for_timeout(350)
    page.evaluate("window.__restarts=[]")
    state["messages"].append({"id": "tail", "role": "assistant", "stage": "chat", "content": "追加消息", "metadata": {}})
    page.evaluate("window.__f2.load()")
    page.locator('[data-agent-message-id="tail"]').wait_for()
    result = page.evaluate("""() => ({
      sameNodes:window.__oldNodes.filter(n=>n===document.querySelector(`[data-agent-message-id="${n.dataset.agentMessageId}"]`)).length,
      sameDraft:window.__draft===document.querySelector('[data-report-draft-key="TEXT:final_validation_conclusion"]'),
      focused:document.activeElement===window.__draft,value:window.__draft.value,
      selection:[window.__draft.selectionStart,window.__draft.selectionEnd],
      animationsRetained:window.__oldAnimations.every(animation=>animation.playState!=='idle'),
    })""")
    page.wait_for_timeout(80)
    result["restarts"] = page.evaluate("window.__restarts")
    assert result["sameNodes"] == 200
    assert result["sameDraft"] and result["focused"]
    assert result["value"] == "本地编辑中的模型结论" and result["selection"] == [2, 6]
    assert result["animationsRetained"] and result["restarts"] == []
    assert not errors, errors
    field.evaluate("node => node.scrollIntoView({block:'center'})")
    page.screenshot(path=str(artifacts / "append-draft.png"))
    (artifacts / "append-result.json").write_text(json.dumps({**result, "app_sha256": state["app_sha256"]}, ensure_ascii=False, indent=2))


def test_middle_revision_memory_metadata_and_typing_use_cached_revisions(conversation_page):
    page, state, errors, artifacts = conversation_page
    page.evaluate("window.__unrelated=document.querySelector('[data-agent-message-id=\"m101\"]')")
    state["messages"][100]["content"] = state["messages"][100]["content"].replace("AAA", "BBB")
    page.evaluate("window.__f2.load()")
    assert "head-BBB-" in page.locator('[data-agent-message-id="m100"]').inner_text()
    assert page.evaluate("window.__unrelated===document.querySelector('[data-agent-message-id=\"m101\"]')")
    state["messages"][101]["metadata"]["memory_references"] = [{
        "id": "memory-1", "kind": "distillation", "memory_type": "field_profile",
        "source_task_id": "source-model", "confidence": 0.9, "use_reason": "核对口径",
        "source_memory_ids": ["one", "two"], "support_count": 3,
    }]
    page.evaluate("window.__f2.load()")
    reference = page.locator('[data-agent-message-id="m101"] .agent-memory-references')
    reference.locator("summary").click()
    assert "来源记忆 2" in reference.inner_text() and "支持 3" in reference.inner_text()
    state["messages"][101]["metadata"]["memory_references"][0]["support_count"] = 4
    page.evaluate("window.__f2.load()")
    reference.locator("summary").click()
    assert "支持 4" in reference.inner_text()
    state["messages"].append({"id": "stream", "role": "assistant", "stage": "chat", "content": "流式补全" * 80, "metadata": {"streaming": True}})
    page.evaluate("window.__f2.load()")
    page.evaluate("""() => {
      const stringify=JSON.stringify;
      JSON.stringify=(value,...args)=>{
        if(value?.messages || (Array.isArray(value)&&value.some(item=>item?.metadata)))throw Error('render serialized history');
        return stringify(value,...args);
      };
      for(let i=0;i<10;i++)window.__f2.render();
      window.__restoreStringify=()=>{JSON.stringify=stringify;};
    }""")
    from playwright.sync_api import expect

    stream_content = page.locator('[data-agent-message-id="stream"] .agent-message-content')
    expect(stream_content).to_contain_text("流式补全" * 80, timeout=30_000)
    page.evaluate("window.__restoreStringify()")
    assert not errors, errors
    page.screenshot(path=str(artifacts / "memory-stream.png"))


@pytest.mark.parametrize("conversation_page", ["gate"], indirect=True)
def test_gate_snapshot_metadata_alone_revokes_then_refreshes_controls(conversation_page):
    page, state, errors, artifacts = conversation_page
    confirm = page.locator('[data-screen-confirm="gate-message-1"]')
    assert confirm.is_enabled()
    # Same id, body and shape: the CAS metadata alone makes the old gate stale.
    state["messages"][0]["metadata"]["confirmation_snapshot"]["expected_plan_revision"] = 2
    page.evaluate("window.__f2.load()")
    assert confirm.count() == 0 or confirm.is_disabled()
    state["plans"][0]["steps"][0]["confirmation_snapshot"] = copy.deepcopy(state["messages"][0]["metadata"]["confirmation_snapshot"])
    page.evaluate("window.__f2.refreshPlan()")
    assert confirm.is_enabled()
    assert not errors, errors
    page.screenshot(path=str(artifacts / "gate-refreshed.png"))


def test_report_confirm_click_posts_the_draft_shown_in_the_conversation(conversation_page):
    page, state, errors, _ = conversation_page
    draft = state["messages"][-1]
    submitted = []

    def confirm(route):
        submitted.append(route.request.post_data_json)
        state["messages"] = state["messages"][:-1]
        route.fulfill(json={"messages": state["messages"]})

    endpoint = f"/api/tasks/{draft['task_id']}/agent/report-draft/confirm"
    page.route("**" + endpoint, confirm)
    with page.expect_response(lambda response: urlparse(response.url).path == endpoint):
        page.locator("#reportDraftWorkspace [data-report-draft-confirm]:visible").click()
    assert submitted == [{
        "draft_message_id": draft["id"],
        "revision": 0,
        "draft_edit_revision": 0,
        "text_values": draft["metadata"]["draft_values"],
    }]
    assert not errors
