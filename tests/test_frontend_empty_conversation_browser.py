"""Real shipped app transitions out of an empty task through existing controls."""
import os
from pathlib import Path

import pytest

from tests.frontend_visual_contracts import visual_page

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get('MARVIS_RUN_PLAYWRIGHT_SMOKE') != '1', reason='Enable Chromium empty-task acceptance.')]


@pytest.mark.parametrize('blocker,theme', [('configure', 'light'), ('materials', 'dark')])
def test_empty_task_action_resolves_and_continues(tmp_path, blocker, theme):
    from playwright.sync_api import expect, sync_playwright

    roles = {'notebook':'notebook_path','sample':'sample_path','model_pmml':'pmml_path','data_dictionary':'dictionary_path'}
    selection = {field: role + '.file' for role, field in roles.items()}
    task = {'id':'visual-task','task_type':'validation','run_mode':'agent','status':'created',
            'model_name':'空任务验收', 'model_version':'v1', 'created_at':'2026-11-15T00:00:00Z',
            'report_available':False, **(selection if blocker == 'configure' else dict.fromkeys(selection))}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, task=task, task_messages=[], theme=theme, reduced_motion='reduce') as page:
                models = [] if blocker == 'configure' else [{'model_id':'existing','enabled':True,
                    'model_name':'fixture','display_name':'Fixture','api_base_url':'https://example.invalid/v1','has_api_key':True}]
                messages, submitted = [], []

                def settings(route):
                    if route.request.method == 'PUT':
                        models[:] = [{**model,'model_id':'configured','has_api_key':True}
                                     for model in route.request.post_data_json['models']]
                        for model in models:
                            model.pop('api_key', None)
                    route.fulfill(json={'models':models,'enabled_models':models,'default_model_id':''})

                def agent_messages(route):
                    if route.request.method == 'POST':
                        submitted.append(route.request.post_data_json['content'])
                        messages[:] = [{'id':'accepted','task_id':'visual-task','role':'assistant','stage':'chat',
                                        'content':'已开始处理。','metadata':{}}]
                    route.fulfill(json={'messages':messages,'status':'completed'})

                def materials(route):
                    if route.request.method == 'PUT':
                        task.update(route.request.post_data_json)
                        route.fulfill(json={'task':task})
                    else:
                        route.fulfill(json={'selection':{},'candidates':{role:[{'role':role,
                          'relative_path':selection[field], 'recommended':True, 'metadata_compatibility':{'status':'compatible'}}]
                          for role,field in roles.items()}})

                page.route('**/api/settings/llm', settings)
                page.route('**/api/tasks/visual-task/agent/messages', agent_messages)
                page.route('**/api/tasks/visual-task/materials', materials)
                page.route('**/api/tasks/visual-task', lambda route: route.fulfill(json=task))
                page.route('**/api/tasks', lambda route: route.fulfill(json=[task]))
                page.reload()
                card = page.locator('#emptyConversationAction')
                expect(card).to_be_visible()
                button = card.locator(f'[data-empty-conversation-action="{blocker}"]')
                expect(button).to_have_count(1)
                assert button.bounding_box()["width"] < 200
                artifacts = Path(os.environ.get('MARVIS_F6_ARTIFACTS', str(tmp_path)))
                artifacts.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(artifacts / f'{blocker}-{theme}.png'))
                button.click()
                if blocker == 'configure':
                    expect(page.locator('#governanceSettingsTitle')).to_have_text('模型引擎')
                    page.locator('[data-add-llm-model]').click()
                    page.locator('#llmEngineDisplayName').fill('Fixture')
                    page.locator('#llmEngineModelName').fill('fixture-model')
                    page.locator('#llmEngineBaseUrl').fill('https://example.invalid/v1')
                    page.locator('#llmEngineApiKey').fill('fixture-only-token')
                    page.locator('#saveLLMEngineEditButton').click()
                    expect(page.locator('#llmEngineEditDialog')).to_be_hidden()
                    page.locator('#closeGovernanceSettingsButton').click()
                else:
                    expect(page.locator('#materialBindingDialog')).to_be_visible()
                    page.locator('#materialBindingConfirmButton').click()
                    expect(page.locator('#materialBindingDialog')).to_be_hidden()
                expect(card).to_be_hidden()
                expect(page.locator('#resultScrollContent')).to_contain_text('已开始处理。')
                assert len(submitted) == 1, submitted
        finally:
            browser.close()


def test_queued_batch_offers_one_resume_after_automatic_attempt_settles(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    parent = {'id':'visual-task','task_type':'validation_batch','run_mode':'agent','status':'created',
              'model_name':'等待中的验证批次','model_version':'v1','item_count':1,'created_at':'2026-11-15T00:00:00Z'}
    child = {**parent,'id':'empty-child','task_type':'validation','notebook_path':'n','sample_path':'s',
             'pmml_path':'p','dictionary_path':'d'}
    batch = {'batch':{'parent_task_id':'visual-task','status':'created','item_count':1},
             'items':[{'id':'item','child_task_id':'empty-child','ordinal':1,'status':'queued','model_name':'待运行模型'}]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser,task=parent,task_messages=[],reduced_motion='reduce') as page:
                starts, messages = [], []

                def start(route):
                    starts.append(route.request.method)
                    if len(starts) > 1:
                        messages[:] = [{'id':'started','task_id':'empty-child','role':'assistant','stage':'chat',
                                        'content':'批次已开始处理。','metadata':{}}]
                    route.fulfill(json={'status':'completed' if messages else 'no_progress','messages':messages})

                page.route('**/api/validation-batches/visual-task',lambda route:route.fulfill(json=batch))
                page.route('**/api/tasks/empty-child',lambda route:route.fulfill(json=child))
                page.route('**/api/tasks/empty-child/agent/messages*',lambda route:route.fulfill(json={'messages':messages}))
                page.route('**/api/tasks/empty-child/agent/start',start)
                page.reload()
                button = page.locator('[data-empty-conversation-action="queue"]')
                expect(button).to_be_visible()
                assert starts == ['POST']
                artifacts = Path(os.environ.get('MARVIS_F6_ARTIFACTS',str(tmp_path)))
                artifacts.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(artifacts/'queued-batch.png'))
                button.click()
                expect(page.locator('#emptyConversationAction')).to_be_hidden()
                expect(page.locator('#resultScrollContent')).to_contain_text('批次已开始处理。')
                assert starts == ['POST','POST']
        finally:
            browser.close()
