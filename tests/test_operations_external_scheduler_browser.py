"""External scheduler mode is visible on its actual desktop application carrier."""
import json
import os
from pathlib import Path

import pytest

from test_operations_identity_browser import _server

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get('MARVIS_RUN_PLAYWRIGHT_SMOKE') != '1', reason='Enable real Chromium acceptance.',
)]


def test_external_scheduler_status_does_not_claim_the_embedded_loop_is_running(tmp_path):
    from playwright.sync_api import sync_playwright, expect

    artifacts = Path(os.environ.get('MARVIS_P4_TICK_ARTIFACTS', str(tmp_path / 'screens')))
    artifacts.mkdir(parents=True, exist_ok=True)
    with _server(tmp_path / 'workspace', operations_scheduler='external') as (app, base), sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            page.add_init_script("localStorage.setItem('marvis_last_validator','巡检负责人')")
            errors = []
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.goto(base)
            page.locator('#operationsOpenButton').click()
            status = page.locator('#operationsDialog [data-ops-runtime]')
            expect(status).to_contain_text('由外部调度器运行')
            expect(status).not_to_contain_text('后台未运行')
            expect(status.locator('.ops-error')).to_have_count(0)
            assert not app.state.operations_runtime.loop.status()['alive']
            page.screenshot(path=str(artifacts / 'external-scheduler-zh.png'))
            page.evaluate("import('/static/js/i18n.js').then(module => module.setUiLocale('en'))")
            expect(status).to_contain_text('Managed by an external scheduler')
            expect(status).to_contain_text('巡检负责人')
            page.screenshot(path=str(artifacts / 'external-scheduler-en.png'))
            page.evaluate("import('/static/js/i18n.js').then(module => module.setUiLocale('zh'))")
            expect(status).to_contain_text('由外部调度器运行')
            assert errors == []
            (artifacts / 'acceptance.json').write_text(json.dumps({'embedded_loop_alive': False, 'locales': ['zh','en','zh'], 'page_errors': errors}, indent=2))
        finally:
            browser.close()
