"""Exercise the user paths exposed by the initial frontend static checks."""

import os

import pytest

from tests.frontend_visual_contracts import visual_page
from tests.test_frontend_result_cards import SECTIONS


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real chart readout and contract-label acceptance.",
)]


def test_chart_readouts_and_distinct_token_labels():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, reduced_motion="reduce") as page:
                await_result = page.evaluate("""async sections => {
                  const cards = await import('./static/js/result-cards.js');
                  const forms = await import('./static/js/contract-form.js');
                  const host = document.createElement('div');
                  host.id = 'lintAcceptance';
                  host.style.cssText = 'position:fixed;inset:20px;overflow:auto;z-index:50000;background:var(--surface);padding:20px';
                  host.innerHTML = cards.validationMetricCardHtml(cards.validationMetricCardModel(sections));
                  cards.attachResultCardInteractions(host);
                  document.body.append(host);
                  host.append(forms.createContractForm({schema:{type:'object', required:['token','focus'], properties:{
                    token:{type:'string'},
                    focus:{type:'object',required:['token'],properties:{token:{type:'string'}}}
                  }}}).element);
                  return host.querySelectorAll('.result-chart-plot').length;
                }""", SECTIONS)
                assert await_result == 2
                host = page.locator("#lintAcceptance")
                plot = host.locator(".result-chart-plot").first
                plot.locator('[data-bin="1"]').hover()
                readout = plot.locator(".result-chart-readout")
                expect(readout).to_be_visible()
                expect(readout).to_contain_text("第 2 箱")
                expect(readout).to_contain_text("Train 1.00%")
                expect(readout).to_contain_text("OOT 1.88%")
                # Equal train-derived intervals are shown once, beside both values.
                expect(readout.locator("small")).to_have_count(1)
                expect(readout.locator("small")).to_have_text("(0.011,0.02]")
                plot.focus()
                plot.press("Home")
                expect(readout).to_contain_text("第 1 箱")
                plot.press("ArrowRight")
                expect(readout).to_contain_text("第 2 箱")
                plot.press("Escape")
                expect(readout).to_be_hidden()
                host.locator('[data-result-bin-mode="1"]').click()
                independent = host.locator(".result-chart-plot").nth(1)
                independent.focus()
                independent.press("Home")
                split_readout = independent.locator(".result-chart-readout")
                expect(split_readout).to_be_visible()
                expect(split_readout.locator("small")).to_have_text(["[0,0.012]", "[0,0.01]"])
                expect(split_readout).to_contain_text("Train 0.20%")
                expect(split_readout).to_contain_text("OOT 0.41%")
                credential = host.locator('[data-contract-path="token"]')
                identity = host.locator('[data-contract-path="focus.token"]')
                expect(credential.locator("label")).to_have_text("服务凭据（仅本机保存）")
                expect(credential.locator("input")).to_have_attribute("type", "password")
                expect(identity.locator("label")).to_have_text("脱敏指纹")
                expect(identity.locator("input")).to_have_attribute("type", "text")
        finally:
            browser.close()
