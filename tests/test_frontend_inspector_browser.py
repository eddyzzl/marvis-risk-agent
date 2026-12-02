"""Named task actions on the shipped desktop document and production controller."""

import os
from pathlib import Path

import pytest

from tests.frontend_visual_contracts import visual_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium task action acceptance.",
)]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_inspector_names_single_action_opens_it_and_tracks_visible_actions(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_U14_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, theme=theme, task=True, reduced_motion="reduce") as page:
                assert "MARVIS" in page.title().upper()
                assert page.url.startswith("http://127.0.0.1:")
                expect(page.locator("#currentTaskTitle")).not_to_be_empty()
                # Vary applicable panels, preserving the real document and all
                # event listeners. No operation or approval request is submitted.
                page.evaluate("""() => {
                  for (const panel of document.querySelectorAll('[data-inspector-item]')) {
                    // Async task refreshes can change panel visibility during a locale switch.
                    // Register only the actions this fixture makes applicable in each phase.
                    if (panel.id !== 'operationsExtensionsPanel') panel.removeAttribute('data-inspector-item');
                    panel.hidden = true;
                  }
                }""")
                visible_actions = page.locator("#taskInspector [data-inspector-item]:not([hidden]):not(.hidden)")
                toggle = page.locator("#taskInspectorToggle")
                expect(visible_actions).to_have_count(0)
                expect(toggle).to_be_hidden()
                page.evaluate("document.getElementById('operationsExtensionsPanel').hidden=false")
                expect(toggle).to_have_text("定时分析与反馈处置")
                toggle.click()
                expect(page.locator("#taskInspector")).to_be_visible()
                details = page.locator("#operationsExtensionsPanel > details")
                expect(details).to_have_attribute("open", "")
                expect(details.get_by_role("button", name="准备与刷新")).to_be_visible()
                assert page.evaluate("document.activeElement===document.querySelector('#operationsExtensionsPanel summary')")
                assert page.locator("#taskInspector .task-inspector-head small").count() == 0
                page.screenshot(path=str(artifacts / f"single-{theme}.png"))
                # Locale changes must preserve this open panel and its focus.
                with page.expect_response(lambda response: "/agent/messages" in response.url), \
                     page.expect_response(lambda response: response.url.split("?")[0].endswith("/api/tasks")):
                    page.evaluate("""async () => {
                      const {setUiLocale} = await import('./static/js/i18n.js'); await setUiLocale('en');
                    }""")
                expect(visible_actions).to_have_count(1)
                expect(visible_actions).to_have_attribute("id", "operationsExtensionsPanel")
                expect(toggle).to_have_text("Scheduled analysis & feedback handling")
                expect(page.locator("#taskInspector")).to_have_attribute("aria-label", "Scheduled analysis & feedback handling")
                expect(details).to_have_attribute("open", "")
                page.keyboard.press("Escape")
                expect(page.locator("#taskInspector")).to_be_hidden()
                expect(toggle).to_be_focused()
                toggle.click()
                page.locator("#currentTaskTitle").click()
                expect(page.locator("#taskInspector")).to_be_hidden()
                page.locator("#businessAcceptancePanel").evaluate("""panel => {
                  panel.hidden = true;
                  panel.setAttribute('data-inspector-item', '');
                  panel.hidden = false;
                }""")
                expect(visible_actions).to_have_count(2)
                expect(page.locator("#taskInspectorLabel")).to_have_text("More actions")
                toggle.click()
                expect(page.locator("#taskInspectorTitle")).to_have_text("More actions")
                page.screenshot(path=str(artifacts / f"multiple-{theme}-en.png"))
                with page.expect_response(lambda response: "/agent/messages" in response.url), \
                     page.expect_response(lambda response: response.url.split("?")[0].endswith("/api/tasks")):
                    page.evaluate("""async () => {
                      const {setUiLocale} = await import('./static/js/i18n.js'); await setUiLocale('zh');
                    }""")
                page.evaluate("""() => {
                  for (const panel of document.querySelectorAll('[data-inspector-item]')) {
                    panel.removeAttribute('data-inspector-item');
                    panel.hidden = true;
                  }
                }""")
                expect(visible_actions).to_have_count(0)
                expect(toggle).to_be_hidden()
                expect(page.locator("#taskInspector")).to_be_hidden()
        finally:
            browser.close()
