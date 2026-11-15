"""F3 desktop-window acceptance on production DOM, CSS and event handlers."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page
from tests.frontend_visual_contracts import open_settings, visual_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable desktop-window layout and interaction acceptance.",
)]

WIDTHS = (768, 1024, 1100, 1280, 1440, 1920)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [768, 1024, 1280])
def test_settings_remain_usable_at_shared_component_breakpoints(width, theme):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, theme=theme, reduced_motion="reduce") as page:
                page.set_viewport_size({"width": width, "height": 1000})
                open_settings(page, "memory-policy")
                expect(page.locator("#governanceSettingsDialog")).to_be_visible()
                page.locator("#agentMemoryList .agent-memory-item").wait_for()
                page.locator('[data-agent-memory-action="inspect"]').click()
                expect(page.locator(".agent-memory-detail-inner")).to_be_visible()
                violations = page.locator("#governanceSettingsDialog").evaluate("""dialog => {
                  const bounds=dialog.getBoundingClientRect();
                  return [...dialog.querySelectorAll('input,select,button,textarea')]
                    .filter(node=>node.getClientRects().length && getComputedStyle(node).visibility !== 'hidden')
                    .flatMap(node=>{const box=node.getBoundingClientRect();
                      return box.left < bounds.left-1 || box.right > bounds.right+1 ? [node.id || node.outerHTML.slice(0,80)] : [];});
                }""")
                assert not violations, violations
                assert page.locator("#governanceSettingsDialog").evaluate("node=>node.scrollWidth<=node.clientWidth+1")
                expect(page.locator("#agentMemoryDetail")).to_contain_text("已审计的合成记忆说明。")
                page.locator("#closeGovernanceSettingsButton").click()
                expect(page.locator("#governanceSettingsDialog")).not_to_be_visible()
        finally:
            browser.close()


@contextmanager
def viewport_page(browser, *, width, theme="light"):
    base = _real_modeling_task()
    parent = {**base, "id": "viewport-batch", "task_type": "validation_batch", "run_mode": "agent",
              "model_name": "2026-11-10 模型验证批次 (3个模型)", "created_at": "2026-11-10T08:00:00Z",
              "status": "created", "item_count": 3}
    children = [{**base, "id": f"child-{i}", "task_type": "validation", "run_mode": "agent",
                 "model_name": f"模型{i} long model label", "status": "created", "report_available": False}
                for i in range(3)]
    messages = {task["id"]: [{"id": f"msg-{task['id']}", "task_id": task["id"],
                 "role": "assistant", "stage": "chat", "created_at": "2026-11-10T08:00:01Z",
                 "content": "模型材料已接收，正在核对数据范围。\n\n| 分组 | 指标 |\n| --- | --- |\n| 测试 | 0.7 |"}]
                for task in children}
    with _serve_smoke_page("", tasks=[parent], messages_by_task=messages) as address:
        with browser.new_context(viewport={"width": width, "height": 1000}, color_scheme=theme,
                                 reduced_motion="reduce") as context:
            page = context.new_page()
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
            def route_api(route):
                path = urlparse(route.request.url).path
                if path == "/api/validation-batches/viewport-batch":
                    route.fulfill(json={"batch": {"parent_task_id": parent["id"], "status": "queued", "item_count": 3},
                        "items": [{"child_task_id": t["id"], "model_name": t["model_name"], "status": t["status"]}
                                  for t in children]})
                elif path in ["/api/tasks/" + t["id"] for t in children]:
                    route.fulfill(json=next(t for t in children if path.endswith("/" + t["id"])))
                elif path == "/api/tasks/viewport-batch":
                    route.fulfill(json=parent)
                elif path == "/api/settings/llm":
                    model = {"model_id": "fixture", "display_name": "用于布局检查的很长模型名称 Long configured model label",
                             "model_name": "fixture", "api_base_url": "https://example.invalid", "enabled": True}
                    route.fulfill(json={"models": [model], "enabled_models": [model]})
                elif path in {"/api/tasks", "/api/branding", "/api/settings/execution-environment/options",
                              "/api/settings/memory-policy", "/api/plugins", "/api/skills", "/api/capability-tiers"} or path.endswith(
                                  ("/agent/messages", "/plans", "/evidence", "/report-fields")):
                    route.continue_()
                else:
                    route.fulfill(json={})
            page.route("**/api/**", route_api)
            storage = {"marvis_selected_task_id": parent["id"], "marvis_ui_locale": "zh", "marvis_theme": theme,
                       "marvis_theme_preference_version": "1", "sidebarCollapsed": "0", "marvis_rail_steps_collapsed": "0"}
            page.add_init_script("localStorage.clear();" + "".join(
                f"localStorage.setItem({json.dumps(key)}, {json.dumps(value)});" for key, value in storage.items()))
            page.goto(address.replace("/smoke.html", "/"), wait_until="domcontentloaded")
            page.wait_for_selector("body:not(.app-booting)")
            page.locator("#validationBatchSwitcher .validation-batch-switcher-item").first.wait_for()
            page.locator(".agent-message.assistant").first.wait_for()
            settle_layout(page)
            assert "MARVIS" in page.title()
            assert page.locator("vite-error-overlay, nextjs-portal").count() == 0
            yield page
            assert not errors, errors


def settle_layout(page):
    page.wait_for_function("""() => !document.body.classList.contains('sidebar-sliding') &&
      ['#appShell','#validationWorkspace','#resultScrollContent','#agentComposer'].every(selector => {
        const node=document.querySelector(selector);
        return getComputedStyle(node).opacity === '1' &&
          node.getAnimations().every(animation => animation.playState !== 'running');
      })""")


def geometry(page):
    return page.evaluate("""() => {
      const rect = selector => {const node=document.querySelector(selector), box=node.getBoundingClientRect();
        return {x:box.x,y:box.y,width:box.width,height:box.height,
          scrollWidth:node.scrollWidth,clientWidth:node.clientWidth};};
      return {window:innerWidth,document:document.documentElement.scrollWidth,
        body:document.body.scrollWidth,display:getComputedStyle(document.querySelector('#appShell')).display,
        main:rect('#resultWorkspace'),title:rect('.task-hero-title'),header:rect('#taskHero'),
        actions:rect('.task-hero-top-right'),models:rect('.validation-batch-switcher-list'),
        composer:rect('#agentComposer'),modelSelect:rect('#agentModelSelect'),
        send:rect('#sendAgentMessageButton')};
    }""")


def assert_layout(page):
    settle_layout(page)
    observed = geometry(page)
    assert observed["display"] == "grid", observed
    assert observed["document"] <= observed["window"], observed
    assert observed["body"] <= observed["window"], observed
    assert observed["main"]["width"] >= 560, observed
    assert observed["composer"]["scrollWidth"] <= observed["composer"]["clientWidth"], observed
    assert abs(observed["title"]["y"] - observed["actions"]["y"]) < 1, observed
    assert abs(observed["title"]["y"] - observed["models"]["y"]) < 1, observed
    for name in ("title", "actions", "models", "modelSelect", "send"):
        rect = observed[name]
        assert rect["width"] > 0 and rect["x"] >= 0, (name, observed)
        assert rect["x"] + rect["width"] <= observed["window"] + 1, (name, observed)
    # A clipped date/type would become indistinguishable when task names share a date.
    title = page.locator("#currentTaskTitle")
    assert "2026-11-10 模型验证批次" in title.inner_text()
    assert title.bounding_box()["width"] >= 180
    assert page.locator("#currentTaskGlyph .task-kind-icon").is_visible()
    return observed


def resize(page, width):
    page.set_viewport_size({"width": width, "height": 1000})
    page.wait_for_function("width => innerWidth === width && document.querySelector('#appShell').dataset.viewportLayout === "
                           "(width < 1024 ? 'narrow' : width <= 1280 ? 'compact' : 'wide')", arg=width)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", WIDTHS)
def test_supported_windows_keep_task_header_composer_and_columns_accessible(tmp_path, theme, width):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_F3_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with viewport_page(browser, width=width, theme=theme) as page:
                observed = assert_layout(page)
                shell = page.locator("#appShell")
                if width <= 1280:
                    expect(shell).to_have_class("app-shell sidebar-collapsed")
                else:
                    expect(shell).not_to_have_class("app-shell sidebar-collapsed")
                if width < 1024:
                    expect(page.locator("#progressRail")).not_to_be_visible()
                    expect(page.locator("#progressRailExpand")).to_be_visible()
                    assert "待开始" in page.locator("#progressRailExpand").get_attribute("aria-label")
                else:
                    expect(page.locator("#progressRail")).to_be_visible()
                page.locator("#agentComposerInput").fill("保留这段尚未发送的输入")
                page.locator("#agentEffortSelect").select_option("medium")
                expect(page.locator("#agentComposerInput")).to_have_value("保留这段尚未发送的输入")
                page.locator("#sendAgentMessageButton").click(trial=True)
                assert page.evaluate("localStorage.getItem('sidebarCollapsed')") == "0"
                assert page.evaluate("localStorage.getItem('marvis_rail_steps_collapsed')") == "0"
                page.screenshot(path=str(artifacts / f"viewport-{width}-{theme}.png"))
                (artifacts / f"viewport-{width}-{theme}.json").write_text(json.dumps(observed, indent=2) + "\n")
        finally:
            browser.close()


def test_resize_restores_manual_choices_without_discarding_input_or_focus():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with viewport_page(browser, width=1440) as page:
                entry = page.locator("#sidebarBrandTrigger")
                sidebar_toggle = page.locator("#sidebarCollapseButton")
                composer = page.locator("#agentComposerInput")
                sidebar_toggle.click()
                assert page.evaluate("localStorage.getItem('sidebarCollapsed')") == "1"
                composer.fill("调整窗口后继续输入")
                composer.focus()
                for width in (1280, 1100, 1024, 1023, 768, 1024, 1280, 1281, 1920):
                    resize(page, width)
                    expect(composer).to_be_focused()
                    expect(composer).to_have_value("调整窗口后继续输入")
                    assert page.evaluate("localStorage.getItem('sidebarCollapsed')") == "1"
                    assert_layout(page)
                entry.click()
                assert page.evaluate("localStorage.getItem('sidebarCollapsed')") == "0"
                for width in (1280, 1281, 1366, 1440):
                    resize(page, width)
                    assert_layout(page)
                # Manual compact opening changes the wide preference; only the rail floats.
                resize(page, 1100)
                entry.click()
                expect(page.locator("#progressRail")).not_to_be_visible()
                before = assert_layout(page)["main"]["width"]
                page.locator("#progressRailExpand").click()
                expect(page.locator("#progressRail")).to_be_visible()
                assert abs(assert_layout(page)["main"]["width"] - before) < 1
                page.keyboard.press("Escape")
                expect(page.locator("#progressRailExpand")).to_be_focused()
                resize(page, 1440)
                expect(page.locator("#taskList")).to_be_visible()
                expect(page.locator("#progressRail")).to_be_visible()
                assert page.evaluate("localStorage.getItem('sidebarCollapsed')") == "0"
        finally:
            browser.close()


def test_narrow_overlays_close_on_escape_outside_click_and_task_selection():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with viewport_page(browser, width=768) as page:
                entry = page.locator("#sidebarBrandTrigger")
                rail_entry = page.locator("#progressRailExpand")
                composer = page.locator("#agentComposerInput")
                main_width = assert_layout(page)["main"]["width"]
                entry.click()
                expect(page.locator("#taskList")).to_be_visible()
                expect(page.locator("#sidebarCollapseButton")).to_be_focused()
                assert abs(geometry(page)["main"]["width"] - main_width) < 1
                page.keyboard.press("Escape")
                expect(entry).to_be_focused()
                expect(page.locator("#taskList")).not_to_be_visible()
                entry.click()
                composer.click()
                expect(page.locator("#taskList")).not_to_be_visible()
                expect(composer).to_be_focused()
                entry.click()
                page.locator("#taskList .task-row").first.click()
                expect(page.locator("#taskList")).not_to_be_visible()
                expect(entry).to_be_focused()
                rail_entry.click()
                expect(page.locator("#progressRail")).to_be_visible()
                expect(page.locator("#progressRailCollapse")).to_be_focused()
                assert abs(geometry(page)["main"]["width"] - main_width) < 1
                page.keyboard.press("Escape")
                expect(rail_entry).to_be_focused()
                expect(page.locator("#progressRail")).not_to_be_visible()
                rail_entry.click()
                composer.click()
                expect(composer).to_be_focused()
                expect(page.locator("#progressRail")).not_to_be_visible()
                # Automatic closing also returns focus when a panel disappears on resize.
                rail_entry.click()
                resize(page, 1024)
                resize(page, 768)
                expect(rail_entry).to_be_focused()
                assert page.evaluate("localStorage.getItem('sidebarCollapsed')") == "0"
                assert page.evaluate("localStorage.getItem('marvis_rail_steps_collapsed')") == "0"
        finally:
            browser.close()
