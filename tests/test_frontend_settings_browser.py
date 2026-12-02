"""Settings navigation and locale boundaries on the shipped desktop document."""

import json
import os
from pathlib import Path
import re

import pytest

from tests.frontend_visual_contracts import assert_contained, open_settings, visual_page


ROOT = Path(__file__).resolve().parents[1]
pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium settings acceptance.",
)]


def _plugin_payload():
    plugins = []
    for path in sorted((ROOT / "marvis/packs").glob("*/manifest.json")):
        manifest = json.loads(path.read_text())
        plugins.append({
            **{key: manifest[key] for key in ("name", "version", "display_name", "description")},
            "builtin": True, "enabled": True, "tool_count": len(manifest["tools"]),
        })
    plugins.append({"name": "user_package", "display_name": "模型开发", "description": "确定性 <custom>",
                    "version": "0.1", "builtin": False, "enabled": False, "tool_count": 1})
    return {"plugins": plugins}


def _locale(page, locale):
    page.evaluate("""async locale => {
      const {setUiLocale} = await import('./static/js/i18n.js'); await setUiLocale(locale);
    }""", locale)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_settings_empty_model_management_search_and_builtin_locale(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_U15_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, theme=theme, reduced_motion="reduce") as page:
                console_errors = []
                page.on("console", lambda message: console_errors.append(message.text)
                        if message.type == "error" else None)
                models = []

                def llm_settings(route):
                    if route.request.method == "PUT":
                        models[:] = [{**model, "model_id": f"settings-{index}", "has_api_key": True}
                                     for index, model in enumerate(route.request.post_data_json["models"])]
                        for model in models:
                            model.pop("api_key", None)
                    route.fulfill(json={"models": models, "enabled_models": models, "default_model_id": ""})

                page.route("**/api/settings/llm", llm_settings)
                payload = _plugin_payload()
                page.route(re.compile(r"/api/plugins(?:\?.*)?$"), lambda route: route.fulfill(json=payload))
                analysis = json.loads((ROOT / "marvis/packs/analysis/manifest.json").read_text())
                page.route("**/api/plugins/analysis/tools", lambda route: route.fulfill(json=analysis))

                open_settings(page, "llm")
                expect(page.locator("#governanceSettingsTitle")).to_have_text("模型引擎")
                expect(page.locator("#governanceSettingsSubtitle")).to_have_text("配置 Agent 会话可调用的大模型连接信息。")
                assert page.locator('.governance-panel[data-governance-panel-content="llm"]').inner_text().count("模型连接") == 0
                empty = page.locator(".llm-engine-empty")
                expect(empty.locator("span")).to_have_text("还没有配置模型")
                add = empty.get_by_role("button", name="添加模型", exact=True)
                expect(add).to_be_visible()
                expect(page.locator("#addLLMModelButton")).to_be_hidden()
                text_box, button_box = empty.locator("span").bounding_box(), add.bounding_box()
                assert abs(text_box["y"] + text_box["height"] / 2 - button_box["y"] - button_box["height"] / 2) < 2
                assert 0 <= button_box["x"] - text_box["x"] - text_box["width"] <= 24
                assert_contained(page, ".llm-engine-empty", "#governanceSettingsDialog")
                page.screenshot(path=str(artifacts / f"empty-model-{theme}.png"))
                _locale(page, "en")
                expect(empty.locator("span")).to_have_text("No models configured")
                expect(empty.get_by_role("button", name="Add model", exact=True)).to_be_visible()
                _locale(page, "zh")

                # The empty-state action uses the real model editor and save
                # handler; only persistence is synthetic and no provider runs.
                add.click()
                expect(page.locator("#llmEngineEditDialog")).to_be_visible()
                page.locator("#llmEngineDisplayName").fill("模型开发")
                page.locator("#llmEngineModelName").fill("fixture-model")
                page.locator("#llmEngineBaseUrl").fill("https://example.invalid/v1")
                page.locator("#llmEngineApiKey").fill("fixture-only-token")
                page.locator("#saveLLMEngineEditButton").click()
                expect(page.locator("#llmEngineEditDialog")).to_be_hidden()
                expect(empty).to_have_count(0)
                expect(page.locator("#addLLMModelButton")).to_be_visible()
                expect(page.locator(".llm-engine-item-name")).to_have_text("模型开发")
                _locale(page, "en")
                expect(page.locator("#governanceSettingsTitle")).to_have_text("Model engine")
                expect(page.locator(".llm-engine-item-name")).to_have_text("模型开发")
                _locale(page, "zh")

                management = page.locator("#governanceManagementGroup")
                assert not management.evaluate("node => node.open")
                summary = management.locator("summary")
                assert summary.evaluate("node => getComputedStyle(node, '::before').content") == "none"
                assert abs(summary.locator("span").bounding_box()["x"] - summary.bounding_box()["x"] - 10) < 1
                expect(page.locator('[data-governance-nav="production"]')).to_be_hidden()
                search = page.locator("#governanceSettingsSearch")
                search.fill("签名")
                expect(page.locator('[data-governance-nav="signed-capabilities"]')).to_be_visible()
                assert management.evaluate("node => node.open")
                search.fill("")
                assert not management.evaluate("node => node.open")
                search.fill("签名")
                page.locator('[data-governance-nav="signed-capabilities"]').click()
                search.fill("")
                assert management.evaluate("node => node.open")
                expect(page.locator('[data-governance-nav="signed-capabilities"]')).to_be_visible()
                management.locator("summary").click()
                management.locator("summary").focus()
                page.keyboard.press("Enter")
                expect(page.locator('[data-governance-nav="signed-capabilities"]')).to_be_visible()
                page.locator('[data-governance-nav="signed-capabilities"]').click()
                expect(page.locator("#governanceSettingsTitle")).to_have_text("签名与版本")
                search.fill("no-matching-setting")
                expect(page.locator("#governanceSettingsNavEmpty")).to_be_visible()
                search.fill("")
                assert management.evaluate("node => node.open")
                page.screenshot(path=str(artifacts / f"management-{theme}.png"))

                page.locator('[data-governance-nav="plugins"]').click()
                page.locator("#governanceRefreshButton").click()
                rows = page.locator(".plugin-row")
                expect(rows).to_have_count(len(payload["plugins"]) - 1)
                assert page.locator('[data-plugin-row="_sample"]').count() == 0
                expect(page.locator('[data-plugin-row="analysis"] .plugin-row-desc')).to_contain_text("基于表现快照")
                assert all(re.search(r"[\u4e00-\u9fff]", text) for text in
                           page.locator(".plugin-builtin .plugin-row-desc").all_text_contents())
                user = page.locator('[data-plugin-row="user_package"]')
                expect(user.locator("strong")).to_have_text("模型开发")
                expect(user.locator(".plugin-row-desc")).to_have_text("确定性 <custom>")
                expect(user.get_by_role("checkbox", name="启用 模型开发", exact=True)).to_be_visible()
                page.screenshot(path=str(artifacts / f"plugins-{theme}-zh.png"))
                _locale(page, "en")
                expect(page.locator('[data-plugin-row="analysis"] .plugin-row-desc')).to_contain_text("Calculate bucket flows")
                assert not any(re.search(r"[\u4e00-\u9fff]", text) for text in
                               page.locator(".plugin-builtin .plugin-row-desc").all_text_contents())
                expect(user.locator("strong")).to_have_text("模型开发")
                expect(user.locator(".plugin-row-desc")).to_have_text("确定性 <custom>")
                expect(user.get_by_role("checkbox", name="Enable 模型开发", exact=True)).to_be_visible()
                expect(page.locator('[data-plugin-row="analysis"]').get_by_role(
                    "checkbox", name="Enable Portfolio analysis", exact=True)).to_be_visible()
                expect(management.locator("summary span")).to_have_text("Administration")
                page.screenshot(path=str(artifacts / f"plugins-{theme}-en.png"))
                _locale(page, "zh")
                expect(page.locator('[data-plugin-row="analysis"] .plugin-row-desc')).to_contain_text("基于表现快照")
                page.locator('[data-show-tools="analysis"]').click()
                expect(page.locator('[data-plugin-tools="analysis"] .plugin-tool')).to_have_count(len(analysis["tools"]))
                page.locator('[data-show-tools="analysis"]').click()
                expect(page.locator('[data-plugin-tools="analysis"] .plugin-tool')).to_have_count(0)
                for nav, endpoint, status in [
                    ("workflows", "/api/skills", "Workflow 模板已更新。"),
                    ("capabilities", "/api/capability-tiers", "能力档位已更新。"),
                ]:
                    page.locator(f'[data-governance-nav="{nav}"]').click()
                    with page.expect_response(lambda response: response.url.endswith(endpoint)) as refreshed:
                        page.locator("#governanceRefreshButton").click()
                    assert refreshed.value.ok
                    expect(page.locator("#governanceExtensionStatus")).to_have_text(status)
                assert not console_errors, console_errors
        finally:
            browser.close()
