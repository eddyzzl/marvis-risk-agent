"""Cold real-app startup and task hydration remain independent of settings reads."""
import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse

import pytest

from tests.test_frontend_error_feedback_browser import _RestartableApp
from tests.test_frontend_task_history_browser import navigation_page as navigation_page, _select
from tests.frontend_visual_contracts import visual_page
from tests.test_frontend_playwright_smoke import _real_modeling_task

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get('MARVIS_RUN_PLAYWRIGHT_SMOKE') != '1', reason='Enable Chromium startup checks.')]

SETTINGS_ONLY = {
    '/api/plugins/governance', '/api/plugins', '/api/skills', '/api/capability-tiers',
    '/api/settings/execution-environment/options', '/api/settings/execution-environment',
    '/api/institution/status',
}


def _use_agent_tasks(page):
    page.set_default_timeout(6000)
    tasks = [{**_real_modeling_task(), 'id': key, 'model_name': f'导航任务 {key}', 'run_mode': 'agent'}
             for key in ('a', 'b')]
    page.route('**/api/tasks', lambda route: route.fulfill(json=tasks))


@pytest.mark.parametrize('locale,theme', [('zh', 'light'), ('en', 'dark')])
def test_home_avoids_settings_reads_and_loads_locale_before_reveal(tmp_path, locale, theme):
    from playwright.sync_api import expect, sync_playwright

    service = _RestartableApp(tmp_path / 'workspace')
    service.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                page.set_default_timeout(6000)
                errors, paths, held_models = [], [], []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
                page.on('request', lambda request: paths.append(urlparse(request.url).path))
                page.add_init_script(f"localStorage.setItem('marvis_ui_locale',{json.dumps(locale)});"
                                     f"localStorage.setItem('marvis_theme',{json.dumps(theme)});"
                                     "localStorage.setItem('marvis_theme_preference_version','1');"
                                     "localStorage.setItem('marvis_v2_selected_tier','autonomous');")
                page.route('**/api/settings/llm', lambda route: held_models.append(route))
                page.goto(service.url, wait_until='domcontentloaded')
                page.wait_for_selector('body:not(.app-booting)')
                expect(page.locator('#homeComposerInput')).to_be_visible()
                assert held_models, 'LLM configuration is requested without gating the shell'
                assert not SETTINGS_ONLY.intersection(paths), paths
                assert paths.count('/static/js/i18n-en.js') == (1 if locale == 'en' else 0)
                assert page.locator('html').get_attribute('lang') == ('en' if locale == 'en' else 'zh-CN')
                for route in held_models:
                    route.fulfill(json={'models': [], 'enabled_models': [], 'default_model_id': ''})
                page.wait_for_load_state('networkidle')
                assert not SETTINGS_ONLY.intersection(paths), paths
                assert paths.count('/api/tasks') == 1
                page.wait_for_function("""() => {
                  const host=document.getElementById('homeExamples');
                  const bounds=host.getBoundingClientRect();
                  return [...host.querySelectorAll('button:not([hidden])')].every(button=>{
                    const rect=button.getBoundingClientRect();
                    return rect.left>=bounds.left && rect.right<=bounds.right;
                  }) && host.scrollWidth===host.clientWidth;
                }""")
                artifacts = Path(os.environ.get('MARVIS_F7_ARTIFACTS', str(tmp_path / 'screens')))
                artifacts.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(artifacts / f'cold-home-{locale}-{theme}.png'))

                # A stored creation preference must survive without visiting
                # the capability settings page or fetching its catalog.
                page.locator('#welcomeModelDevelopmentCard').click()
                page.locator('#homeComposerTemplate').press('Enter')
                page.locator('[data-home-draft-advanced]').click()
                expect(page.locator('#taskDialog')).to_be_visible()
                expect(page.locator('#createTaskTier')).to_have_value('autonomous')
                page.locator('#closeTaskDialogButton').click()
                assert '/api/capability-tiers' not in paths

                # The real settings navigation creates only the selected panel.
                page.locator('#sidebarSettings > summary').click()
                with page.expect_response(lambda response: urlparse(response.url).path == '/api/settings/execution-environment'):
                    page.locator('#openGovernanceSettingsButton').click()
                management = page.locator('#governanceManagementGroup')
                management.locator('summary').click()
                with page.expect_response(lambda response: urlparse(response.url).path == '/api/institution/status'):
                    page.locator('[data-governance-nav="institution"]').click()
                assert paths.count('/api/institution/status') == 1
                identity = page.locator('#institutionPanel [data-state]')
                expect(identity).not_to_be_empty()
                original = identity.evaluate('node => { window.firstIdentityNode=node; return true; }')
                assert original
                page.locator('[data-governance-nav="instance-sync"]').click()
                expect(page.locator('#instanceSynchronizationPanel [data-state]')).not_to_be_empty()
                with page.expect_response(lambda response: urlparse(response.url).path == '/api/institution/status'):
                    page.locator('[data-governance-nav="institution"]').click()
                assert paths.count('/api/institution/status') == 3
                assert identity.evaluate('node => node === window.firstIdentityNode')
                page.locator('#closeGovernanceSettingsButton').click()
                expect(page.locator('#governanceSettingsDialog')).to_be_hidden()
                assert not errors, errors
                page.screenshot(path=str(artifacts / f'home-{locale}-{theme}.png'))
                (artifacts / f'home-{locale}-{theme}.json').write_text(json.dumps({'paths': paths, 'errors': errors}, indent=2))
            finally:
                browser.close()
    finally:
        service.stop()


def test_shell_reveals_before_task_evidence_and_stale_startup_cannot_replace_selection(navigation_page):
    from playwright.sync_api import expect

    page, errors, _ = navigation_page
    _use_agent_tasks(page)
    held = []
    page.route('**/api/tasks/a/report-fields', lambda route: held.append(route))
    page.evaluate("localStorage.setItem('marvis_selected_task_id','a')")
    with page.expect_request('**/api/tasks/a/report-fields'):
        page.goto(page.url.split('?')[0] + '?task=a', wait_until='domcontentloaded')
    page.wait_for_selector('body:not(.app-booting)')
    expect(page.locator('#currentTaskTitle')).to_contain_text('导航任务 a')
    page.wait_for_function("() => (document.querySelector('#currentTaskTitle').textContent.includes('a'))")
    assert held, 'Startup has reached deferred evidence hydration'
    _select(page, 'b')
    page.locator('#agentComposerInput').fill('保留当前任务草稿')
    for route in held:
        route.fulfill(json={'metric_values': {'overall_conclusion': 'STALE BOOT RESPONSE'}})
    page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
    expect(page.locator('#currentTaskTitle')).to_contain_text('导航任务 b')
    expect(page.locator('#agentComposerInput')).to_have_value('保留当前任务草稿')
    assert 'STALE BOOT RESPONSE' not in page.locator('#resultScrollContent').inner_text()
    assert errors == []


def test_new_turn_during_initial_hydration_keeps_optimistic_messages(navigation_page):
    from playwright.sync_api import expect

    page, errors, _ = navigation_page
    _use_agent_tasks(page)
    held_fields, held_turns = [], []
    model = {'model_id': 'fixture', 'display_name': 'Fixture', 'model_name': 'fixture',
             'enabled': True, 'has_api_key': True, 'api_base_url': 'https://example.invalid/v1'}
    page.route('**/api/settings/llm', lambda route: route.fulfill(json={
        'models': [model], 'enabled_models': [model], 'default_model_id': 'fixture'}))
    page.route('**/api/tasks/a/report-fields', lambda route: held_fields.append(route))

    def messages(route):
        if route.request.method == 'POST':
            held_turns.append(route)
        else:
            route.fulfill(json={'messages': []})

    page.route('**/api/tasks/a/agent/messages*', messages)
    with page.expect_request('**/api/tasks/a/report-fields'):
        page.goto(page.url.split('?')[0] + '?task=a', wait_until='domcontentloaded')
    page.wait_for_selector('body:not(.app-booting)')
    expect(page.locator('#agentModelSelect')).to_have_value('fixture')
    assert held_fields
    page.locator('#agentComposerInput').fill('首屏加载期间的新指令')
    page.locator('#sendAgentMessageButton').click()
    expect(page.locator('#sendAgentMessageButton')).to_have_attribute('data-agent-send-state', 'stop')
    expect(page.locator('#resultScrollContent')).to_contain_text('首屏加载期间的新指令')
    assert held_turns
    for route in held_fields:
        route.fulfill(json={'metric_values': {}})
    page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
    expect(page.locator('#resultScrollContent')).to_contain_text('首屏加载期间的新指令')
    assert errors == []


def test_failed_english_asset_can_retry_without_reloading_page():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser) as page:
                attempts = []

                def dictionary(route):
                    attempts.append(route.request.url)
                    if len(attempts) == 1:
                        route.abort('failed')
                    else:
                        route.continue_()

                page.route(re.compile(r'/static/js/i18n-en\.js(?:\?.*)?$'), dictionary)
                change = "import('./static/js/i18n.js').then(module=>module.setUiLocale('en'))"
                assert page.evaluate(change) == 'zh'
                expect(page.locator('html')).to_have_attribute('lang', 'zh-CN')
                expect(page.locator('#applicationErrorNotice')).to_contain_text('语言资源加载失败')
                assert page.evaluate("localStorage.getItem('marvis_ui_locale')") == 'zh'
                assert page.evaluate(change) == 'en'
                assert len(attempts) == 2
                expect(page.locator('html')).to_have_attribute('lang', 'en')
                assert page.evaluate("localStorage.getItem('marvis_ui_locale')") == 'en'
        finally:
            browser.close()
