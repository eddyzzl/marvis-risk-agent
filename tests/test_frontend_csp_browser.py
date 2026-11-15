"""A real workbench response boots under CSP and rejects untrusted scripts."""

import json
import os
from pathlib import Path

import pytest

from tests.test_frontend_error_feedback_browser import _RestartableApp
from tests.test_frontend_ui_language_browser import _set_locale


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1", reason="Enable Chromium CSP checks.",
)]


def test_real_workbench_csp_allows_shipped_modules_and_blocks_untrusted_markup(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    service = _RestartableApp(tmp_path / "workspace")
    service.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.set_default_timeout(6000)
                errors, console_errors = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
                page.add_init_script("""localStorage.clear();
                  window.cspViolations=[];
                  document.addEventListener('securitypolicyviolation', event => {
                    window.cspViolations.push({directive:event.effectiveDirective, blocked:event.blockedURI});
                  });""")
                response = page.goto(service.url)
                assert response is not None
                assert "script-src 'self' 'nonce-" in response.headers["content-security-policy"]
                assert page.url == service.url + "/"
                assert "MARVIS" in page.title()
                page.wait_for_selector("body:not(.app-booting)")
                expect(page.locator("#homeComposerInput")).to_be_visible()
                assert page.locator("vite-error-overlay, nextjs-portal").count() == 0
                # Dynamic dictionary import and newly constructed settings use
                # the same policy as the app's static module/import-map startup.
                _set_locale(page, "en")
                expect(page.locator("html")).to_have_attribute("lang", "en")
                page.locator("#sidebarSettings > summary").click()
                page.locator("#openGovernanceSettingsButton").click()
                expect(page.locator("#governanceSettingsDialog")).to_be_visible()
                page.locator("#closeGovernanceSettingsButton").click()
                _set_locale(page, "zh")
                expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
                assert page.evaluate("window.cspViolations") == []
                assert not errors and not console_errors
                artifacts = Path(os.environ.get("MARVIS_F10_ARTIFACTS", str(tmp_path / "screens")))
                artifacts.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(artifacts / "csp-workbench.png"))

                original_base = page.evaluate("document.baseURI")
                page.evaluate("""() => {
                  for (const nonce of [null, 'untrusted-nonce']) {
                    const script=document.createElement('script');
                    if (nonce) script.nonce=nonce;
                    script.textContent='window.untrustedCspScript=true';
                    document.body.append(script);
                  }
                  const button=document.createElement('button');
                  button.setAttribute('onclick','window.untrustedCspHandler=true');
                  document.body.append(button); button.click(); button.remove();
                  const base=document.createElement('base');
                  base.href='https://example.invalid/'; document.head.append(base);
                }""")
                page.wait_for_function('() => (window.cspViolations.length >= 4)')
                violations = page.evaluate("window.cspViolations")
                assert sum(item["directive"] == "script-src-elem" for item in violations) == 2
                assert sum(item["directive"] == "script-src-attr" for item in violations) == 1
                assert sum(item["directive"] == "base-uri" for item in violations) == 1
                assert page.evaluate("window.untrustedCspScript === undefined && window.untrustedCspHandler === undefined")
                assert page.evaluate("document.baseURI") == original_base
                assert not errors
                assert console_errors and all("Content Security Policy" in entry for entry in console_errors)
                expect(page.locator("#homeComposerInput")).to_be_visible()
                (artifacts / "csp-acceptance.json").write_text(json.dumps({
                    "url": service.url, "viewport": {"width": 1440, "height": 1000},
                    "normal_flow_violations": [], "intentional_negative_controls": violations,
                    "untrusted_scripts_executed": False, "page_errors": errors,
                }, ensure_ascii=False, indent=2))
            finally:
                browser.close()
    finally:
        service.stop()
