"""Follow home drafts through the shipped app and create-dialog HTTP consumer.

Only service responses are fixtures. These checks cover outgoing task requests
and rendered intake feedback; they do not claim backend task execution.
"""

import os
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium home-to-create checks.",
)]


@pytest.fixture
def home_page():
    playwright = pytest.importorskip("playwright.sync_api")
    state = {"posts": [], "uploads": []}
    errors = []
    with _serve_smoke_page("") as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(8000)
            page.on("pageerror", lambda error: errors.append(str(error)))

            def api(route):
                path = urlparse(route.request.url).path
                if path == "/api/settings/llm":
                    model = {"model_id": "fixture-model", "display_name": "Fixture", "enabled": True}
                    route.fulfill(json={"default_model_id": "fixture-model", "models": [model],
                                        "enabled_models": [model]})
                elif path == "/api/material-uploads":
                    state["uploads"].append(route.request.post_data_buffer)
                    route.fulfill(json={"source_dir": "/uploaded/home-materials"})
                elif path == "/api/tasks" and route.request.method == "POST":
                    state["posts"].append(route.request.post_data_json)
                    # Stop at the request boundary without launching a task.
                    route.fulfill(status=422, json={"detail": "材料需要重新核对"})
                else:
                    route.continue_()

            page.route("**/api/**", api)
            page.add_init_script("""
                localStorage.clear();
                localStorage.setItem('marvis_ui_locale', 'zh');
                localStorage.setItem('marvis_theme', 'light');
                localStorage.setItem('marvis_last_validator', '王五');
            """)
            page.goto(address.rsplit("/", 1)[0] + "/")
            page.wait_for_selector("body:not(.app-booting)")
            yield page, state
            assert errors == []
        finally:
            browser.close()


def _attach_sample_and_create(page, state):
    page.locator("#homeDraft [data-home-draft-files]").set_input_files({
        "name": "sample.csv", "mimeType": "text/csv", "buffer": b"score,bad_flag\n0.2,0\n",
    })
    with page.expect_response(lambda response: urlparse(response.url).path == "/api/tasks"
                              and response.request.method == "POST"):
        page.locator("#homeDraft [data-home-draft-create]").click()
    page.locator("#homeDraft [role=alert]").filter(has_text="材料需要重新核对").wait_for()
    assert len(state["posts"]) == 1
    assert len(state["uploads"]) == 1
    assert b"sample.csv" in state["uploads"][0]
    payload = state["posts"][0]
    assert payload["source_dir"] == "/uploaded/home-materials"
    assert payload["run_mode"] == "agent"
    return payload


@pytest.mark.parametrize(("sentence", "task_type", "validator"), [
    ("做一个贷前 A 卡模型，OOT KS 不低于35%，负责人：李四。", "modeling", "李四"),
    ("这批特征哪些能用？帮我看看区分度和稳定性，bad_flag 是标签", "feature_analysis", "王五"),
], ids=["modeling-oot-explicit-owner", "feature-stability-remembered-owner"])
def test_home_sentence_fields_reach_the_create_request(home_page, sentence, task_type, validator):
    page, state = home_page
    page.locator("#homeComposerInput").fill(sentence)
    page.locator("#homeComposerSend").click()
    assert page.locator('#homeDraft [data-home-draft-field="validator"]').input_value() == validator
    payload = _attach_sample_and_create(page, state)
    assert payload["task_type"] == task_type
    assert payload["validator"] == validator
    if task_type == "modeling":
        assert payload["oot_ks_min"] == 0.35
    else:
        # Named stability metrics supplement the existing feature defaults.
        assert {"iv", "ks", "psi_month_first", "psi_month_previous"} <= set(payload["metrics"])


def test_home_template_carries_the_remembered_validator_into_the_create_request(home_page):
    page, state = home_page
    page.locator("#welcomeModelValidationCard").click()
    page.locator("#homeComposerTemplate [data-home-slot]").filter(has_text="王五").wait_for()
    page.locator("#homeComposerTemplate").press("Enter")
    assert page.locator('#homeDraft [data-home-draft-field="validator"]').input_value() == "王五"
    payload = _attach_sample_and_create(page, state)
    assert payload["task_type"] == "validation"
    assert payload["validator"] == "王五"


def test_home_duplicate_material_names_are_visible_before_any_create_request(home_page):
    page, state = home_page
    page.locator("#homeComposerInput").fill("帮我看看这批特征")
    page.locator("#homeComposerSend").click()
    page.locator("#homeDraft [data-home-draft-files]").set_input_files([
        {"name": "sample.csv", "mimeType": "text/csv", "buffer": b"x\n1\n"},
        {"name": "sample.csv", "mimeType": "text/csv", "buffer": b"x\n22\n"},
    ])
    note = page.locator("#homeDraft [role=note]").filter(has_text="同名文件上传后只会保留一份")
    note.wait_for()
    assert "sample.csv" in note.text_content()
    assert state == {"posts": [], "uploads": []}


def test_home_unsupported_request_explains_scope_and_waits_for_a_workflow(home_page):
    page, state = home_page
    page.locator("#homeComposerInput").fill("帮我订一张去上海的机票")
    page.locator("#homeComposerSend").click()
    page.get_by_text("订票、写作这类别的事情我做不了", exact=False).wait_for()
    assert page.locator("#homeDraft [data-home-draft-advanced]").is_disabled()
    page.locator("#homeDraft [data-home-draft-create]").click()
    page.locator("#homeDraft [role=alert]").filter(has_text="工作类型").wait_for()
    assert state == {"posts": [], "uploads": []}
