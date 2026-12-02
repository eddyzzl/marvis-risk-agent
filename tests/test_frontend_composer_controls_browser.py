"""The shared home/task toolbar and whole-example layout on the shipped app."""

import os
from pathlib import Path

import pytest

from tests.frontend_visual_contracts import visual_page

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium composer acceptance.",
)]


def _locale(page, locale):
    page.evaluate("""async locale => {
      const {setUiLocale} = await import('/static/js/i18n.js'); await setUiLocale(locale);
    }""", locale)


def _assert_toolbar(page, surface):
    host = page.locator(f'[data-composer-controls="{surface}"]')
    geometry = host.evaluate("""host => {
      const rect = node => {
        const r = node.getBoundingClientRect(); return {left:r.left,right:r.right,top:r.top,bottom:r.bottom};
      };
      return {bounds:rect(host), positions:[...host.querySelectorAll('.agent-composer-chip')].map(rect)};
    }""")
    positions, bounds = geometry["positions"], geometry["bounds"]
    assert len(positions) == 3
    assert all(a["right"] <= b["left"] + 1 for a, b in zip(positions, positions[1:])), geometry
    assert max(r["top"] for r in positions) < min(r["bottom"] for r in positions), geometry
    assert positions[0]["left"] >= bounds["left"] - 1
    assert positions[-1]["right"] <= bounds["right"] + 1, geometry



@pytest.mark.parametrize("theme", ["light", "dark"])
def test_empty_model_action_and_saved_configuration_are_shared(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_U12_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, task=True, theme=theme) as page:
                models = []
                writes = []

                def settings(route):
                    if route.request.method == "PUT":
                        writes.append(route.request.post_data_json)
                        models[:] = [{**model, "model_id": "saved-model", "has_api_key": True}
                                     for model in route.request.post_data_json["models"]]
                        for model in models:
                            model.pop("api_key", None)
                    route.fulfill(json={"models": models, "enabled_models": models, "default_model_id": ""})

                page.route("**/api/settings/llm", settings)
                page.reload()
                configure = page.locator("#configureAgentModelButton")
                expect(configure).to_be_visible()
                expect(page.locator("#agentModelSelect")).to_be_hidden()
                _assert_toolbar(page, "agent")
                configure.click()
                expect(page.locator("#governanceSettingsTitle")).to_have_text("模型引擎")
                page.locator("#closeGovernanceSettingsButton").click()
                page.locator("#createTaskOpenButton").click()
                expect(page.locator("#homeComposerInput")).to_be_focused()
                expect(page.locator("#homeConfigureAgentModelButton")).to_be_visible()
                expect(page.locator("#homeModelSelect")).to_be_hidden()
                _assert_toolbar(page, "home")
                page.locator("#homeComposerInput").fill("保留我正在写的任务与材料")
                page.locator("#createTaskOpenButton").click()
                expect(page.locator("#homeComposerInput")).to_be_focused()
                expect(page.locator("#homeComposerInput")).to_have_value("保留我正在写的任务与材料")
                _locale(page, "en")
                expect(page.locator("#homeConfigureAgentModelButton")).to_have_text("Configure LLM")
                assert page.locator("#homeEffortSelect option:checked").inner_text().startswith("Effort ")
                _locale(page, "zh")
                page.screenshot(path=str(artifacts / f"home-empty-{theme}.png"), animations="disabled")
                page.locator("#homeConfigureAgentModelButton").click()
                page.locator(".llm-engine-empty button").click()
                page.locator("#llmEngineDisplayName").fill("模型开发")
                page.locator("#llmEngineModelName").fill("fixture-model")
                page.locator("#llmEngineBaseUrl").fill("https://example.invalid/v1")
                page.locator("#llmEngineApiKey").fill("fixture-only-token")
                page.locator("#saveLLMEngineEditButton").click()
                expect(page.locator("#llmEngineEditDialog")).to_be_hidden()
                page.locator("#closeGovernanceSettingsButton").click()
                expect(page.locator("#homeConfigureAgentModelButton")).to_be_hidden()
                expect(page.locator("#homeModelSelect")).to_be_visible()
                expect(page.locator("#homeModelSelect")).to_have_value("saved-model")
                page.locator("#homeEffortSelect").select_option("low")
                expect(page.locator("#agentEffortSelect")).to_have_value("low")
                # AUTO still goes through its explicit confirmation, including cancel.
                page.locator("#homeAcceptanceModeSelect").select_option("auto_accept")
                dialog = page.locator("#platformConfirmDialog")
                expect(dialog).to_be_visible()
                dialog.get_by_role("button", name="取消", exact=True).click()
                expect(page.locator("#homeAcceptanceModeSelect")).to_have_value("normal")
                _locale(page, "en")
                expect(page.locator("#homeModelSelect option:checked")).to_have_text("模型开发")
                _assert_toolbar(page, "home")
                assert len(writes) == 1
                page.screenshot(path=str(artifacts / f"home-configured-en-{theme}.png"), animations="disabled")
        finally:
            browser.close()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_examples_fit_whole_and_toolbar_survives_resize_and_locale(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_U12_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, theme=theme, reduced_motion="reduce") as page:
                for locale in ("zh", "en"):
                    _locale(page, locale)
                    for width in (768, 1024, 1280, 1440, 1920):
                        page.set_viewport_size({"width": width, "height": 1000})
                        page.wait_for_function("""() => {
                          const host = document.getElementById('homeExamples');
                          const r = host.getBoundingClientRect();
                          const buttons = [...host.querySelectorAll('button:not([hidden])')];
                          return buttons.length && buttons.every(b => {
                            const box = b.getBoundingClientRect(); return box.left >= r.left && box.right <= r.right;
                          }) && host.scrollWidth === host.clientWidth;
                        }""")
                        assert page.locator("#homeExamples button").count() == 5
                        _assert_toolbar(page, "home")
                    button = page.locator("#homeExamples button:visible").first
                    sentence = button.inner_text()
                    button.click()
                    expect(page.locator("#homeComposerInput")).to_have_value(sentence)
                page.screenshot(path=str(artifacts / f"home-examples-en-{theme}.png"))
            with visual_page(browser, theme=theme, task=True, reduced_motion="reduce") as page:
                for locale in ("zh", "en"):
                    _locale(page, locale)
                    for width in (768, 1024, 1280, 1440):
                        page.set_viewport_size({"width": width, "height": 1000})
                        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                        _assert_toolbar(page, "agent")
                page.screenshot(path=str(artifacts / f"task-controls-en-{theme}.png"))
        finally:
            browser.close()


def test_stop_pending_validation_turn_then_send_a_new_instruction():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, task={"task_type": "validation"}, task_messages=[]) as page:
                requests = []
                stops = []
                final_answer = {"id": "next-answer", "task_id": "visual-task", "role": "assistant",
                                "stage": "chat", "content": "收到新的验证指令。"}

                def messages(route):
                    if route.request.method != "POST":
                        route.fulfill(json={"messages": []})
                        return
                    requests.append(route.request.post_data_json)
                    # Keep the first response pending while the user stops the turn.
                    if len(requests) == 2:
                        route.fulfill(json={"status": "done", "messages": [final_answer]})

                def stop(route):
                    stops.append(route.request.method)
                    route.fulfill(json={"status": "stopped", "messages": []})

                page.route("**/api/tasks/visual-task/agent/messages", messages)
                page.route("**/api/tasks/visual-task/agent/stop", stop)
                composer = page.locator("#agentComposerInput")
                send = page.locator("#sendAgentMessageButton")
                composer.fill("开始验证样本")
                with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/agent/messages")):
                    send.click()
                expect(send).to_have_attribute("data-agent-send-state", "stop")
                expect(page.get_by_text("开始验证样本", exact=True)).to_be_visible()
                with page.expect_response("**/api/tasks/visual-task/agent/stop"):
                    send.click()
                expect(send).to_have_attribute("data-agent-send-state", "send")
                expect(page.get_by_text("开始验证样本", exact=True)).to_have_count(0)
                composer.fill("请解释最新验证结果")
                composer.press("Enter")
                expect(page.get_by_text("收到新的验证指令。", exact=True)).to_be_visible()
                assert stops == ["POST"]
                assert [r["content"] for r in requests] == ["开始验证样本", "请解释最新验证结果"]
                assert all(r["client_message_id"] for r in requests)
                assert requests[0]["client_message_id"] != requests[1]["client_message_id"]
        finally:
            browser.close()


def test_busy_composer_accepts_explicit_keyboard_stop_and_preserves_other_text():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, task={"task_type": "validation"}, task_messages=[]) as page:
                pending = []
                contents = []

                def messages(route):
                    if route.request.method != "POST":
                        route.fulfill(json={"messages": []})
                        return
                    contents.append(route.request.post_data_json["content"])
                    if len(contents) == 1:
                        pending.append(route)
                        return
                    route.fulfill(json={"status": "stopped", "message": "已经停止。", "messages": []})

                page.route("**/api/tasks/visual-task/agent/messages", messages)
                composer = page.locator("#agentComposerInput")
                send = page.locator("#sendAgentMessageButton")
                composer.fill("第一行")
                composer.press("Shift+Enter")
                expect(composer).to_have_value("第一行\n")
                composer.dispatch_event("keydown", {"key": "Enter", "isComposing": True})
                expect(composer).to_have_value("第一行\n")
                composer.fill("开始验证")
                with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/agent/messages")):
                    composer.press("Enter")
                expect(send).to_have_attribute("data-agent-send-state", "stop")
                composer.fill("为什么停止了？")
                composer.press("Enter")
                expect(composer).to_have_value("为什么停止了？")
                expect(page.locator("#agentComposerNotice")).to_contain_text("停止当前动作")
                composer.fill("停止当前动作")
                with page.expect_response("**/api/tasks/visual-task/agent/messages"):
                    composer.press("Enter")
                expect(composer).to_have_value("")
                pending[0].fulfill(json={"status": "done", "messages": [{"id": "late", "role": "assistant",
                                                                       "stage": "chat", "content": "过期的回复"}]})
                expect(send).to_have_attribute("data-agent-send-state", "send")
                expect(page.get_by_text("过期的回复", exact=True)).to_have_count(0)
                assert contents == ["开始验证", "停止当前动作"]
        finally:
            browser.close()
