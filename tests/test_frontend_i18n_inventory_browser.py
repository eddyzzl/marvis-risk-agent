"""CSS-generated platform copy follows the same reversible locale path."""
import os

import pytest

from tests.frontend_visual_contracts import visual_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable browser translation acceptance.",
)]


def test_generated_platform_copy_roundtrips_through_translated_dom_attributes():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, reduced_motion="reduce") as page:
                memory = page.locator("#agentMemoryDetail")
                result = page.locator("#resultScrollContent")
                card = page.locator(".welcome-task-card").first
                sources = [node.get_attribute("data-i18n-content") for node in (memory, result, card)]
                page.evaluate("""() => {
                  document.querySelector('#agentMemoryDetail').replaceChildren();
                  document.querySelector('.welcome-task-card').classList.add('unavailable');
                  document.querySelector('#resultWorkspace').dataset.threadFilter='results';
                }""")
                page.evaluate("async ()=>(await import('./static/js/i18n.js')).setUiLocale('en')")
                for node, source in zip((memory, result, card), sources, strict=True):
                    expect(node).not_to_have_attribute("data-i18n-content", source)
                    assert not any('\u4e00' <= char <= '\u9fff' for char in node.get_attribute("data-i18n-content"))
                assert memory.evaluate("node=>getComputedStyle(node,'::before').content") == '"' + memory.get_attribute("data-i18n-content") + '"'
                assert card.evaluate("node=>getComputedStyle(node,'::after').content") == '"' + card.get_attribute("data-i18n-content") + '"'
                page.evaluate("async ()=>(await import('./static/js/i18n.js')).setUiLocale('zh')")
                for node, source in zip((memory, result, card), sources, strict=True):
                    expect(node).to_have_attribute("data-i18n-content", source)
        finally:
            browser.close()
