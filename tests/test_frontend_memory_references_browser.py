from copy import deepcopy
import json
import os
from pathlib import Path

import pytest

from tests.frontend_visual_contracts import visual_page
from tests.test_frontend_conversation_incremental_browser import conversation_page as conversation_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real conversation memory citation acceptance.",
)]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_memory_citations_fold_history_and_preserve_task_names(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    lines = ["同口径历史任务 0123456789abcdef0123456789abcdef（feature:target=y，medium）：已有经验。"]
    messages = [{
        "id": "memory-message", "task_id": "visual-task", "role": "assistant", "stage": "chat",
        "created_at": "2026-06-30T00:00:00Z",
        "content": "当前结果解读。\n\n**本次参考的历史记忆**\n- " + lines[0] + "\n\n后续建议保持。",
        "metadata": {"memory_context": {"lines": lines}, "memory_references": [{
            "id": "memory-visual", "kind": "raw", "memory_type": "feature_experience",
            "source_task_id": "0123456789abcdef0123456789abcdef", "confidence": "medium",
            "use_reason": "workflow_insight", "display": {"source_available": True,
                "source_task_name": "用户自己的名称_2026", "source_task_created_at": "2026-06-01T00:00:00Z"},
        }]},
    }]
    original = deepcopy(messages)
    artifacts = Path(os.environ.get("MARVIS_U10_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, theme=theme, task=True, task_messages=messages, reduced_motion="reduce") as page:
                message = page.locator('[data-agent-message-id="memory-message"]')
                details = message.locator(".agent-memory-references")
                expect(details.locator("summary")).to_have_text("引用记忆 1")
                assert not details.evaluate("node => node.open")
                expect(message).to_contain_text("当前结果解读。")
                expect(message).to_contain_text("后续建议保持。")
                assert "本次参考的历史记忆" not in message.inner_text()
                assert "feature:target=y" not in message.inner_text()
                page.screenshot(path=str(artifacts / f"memory-collapsed-{theme}.png"))
                details.locator("summary").click()
                expect(details.locator("strong")).to_have_text("用户自己的名称_2026")
                expect(details).to_contain_text("2026-06-01")
                expect(details).to_contain_text("特征经验")
                expect(details).to_contain_text("置信度 中")
                assert "0123456789abcdef" not in details.inner_text()
                assert "workflow_insight" not in details.inner_text()
                page.screenshot(path=str(artifacts / f"memory-expanded-{theme}.png"))
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('en')")
                expect(details.locator("summary")).to_have_text("Memory used 1")
                if not details.evaluate("node => node.open"):
                    details.locator("summary").click()
                expect(details.locator("strong")).to_have_text("用户自己的名称_2026")
                expect(details).to_contain_text("Feature experience")
                expect(details).to_contain_text("2026-06-01")
                page.evaluate("async () => (await import('./static/js/i18n.js')).setUiLocale('zh')")
                expect(details.locator("summary")).to_have_text("引用记忆 1")
                if not details.evaluate("node => node.open"):
                    details.locator("summary").click()
                details.locator("[data-agent-memory-inline-inspect]").click()
                expect(page.locator(".agent-memory-detail-inner")).to_be_visible()
                expect(page.locator(".agent-memory-detail-inner h3")).to_have_text("long-title-" * 30)
                (artifacts / f"acceptance-{theme}.json").write_text(json.dumps({
                    "default_collapsed": True, "legacy_appendix_hidden": True,
                    "source_name_and_date": True, "audit_detail_reachable": True,
                    "locale_roundtrip": True, "stored_fixture_unchanged": original == messages,
                }, indent=2) + "\n")
        finally:
            browser.close()
    assert messages == original


def test_memory_appendix_stays_hidden_during_in_place_body_refresh(conversation_page):
    from playwright.sync_api import expect

    page, state, errors, _artifacts = conversation_page
    line = "feature:target=y, medium"
    metadata = {"memory_context": {"lines": [line]}, "memory_references": [{"id": "mem-1", "memory_type": "feature_experience", "confidence": "medium"}]}
    message = {"id": "legacy-citation", "role": "assistant", "stage": "chat", "metadata": metadata,
               "content": "原始解读。\n\n**本次参考的历史记忆**\n- " + line}
    state["messages"] = [message]
    page.evaluate("window.__f2.load()")
    rendered = page.locator('[data-agent-message-id="legacy-citation"]')
    expect(rendered).to_contain_text("原始解读。")
    page.evaluate("window.__citationNode=document.querySelector('[data-agent-message-id=\"legacy-citation\"]')")
    message["content"] = message["content"].replace("原始解读", "更新后的解读")
    page.evaluate("window.__f2.load()")
    expect(rendered).to_contain_text("更新后的解读。")
    page.evaluate("for(let i=0;i<5;i++)window.__f2.render()")
    assert page.evaluate("window.__citationNode===document.querySelector('[data-agent-message-id=\"legacy-citation\"]')")
    assert "本次参考的历史记忆" not in rendered.inner_text() and line not in rendered.inner_text()
    assert page.evaluate("window.__f2.messages()[0].content") == message["content"]
    assert not errors, errors
