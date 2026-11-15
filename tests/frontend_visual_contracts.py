"""Browser-only observation helpers; never inspect HTML or stylesheet source.

The app, DOM templates, event handlers and renderers are production assets.
Only HTTP service data is synthetic, so no kernels or model providers run.
"""
from __future__ import annotations

import contextlib
import json
from urllib.parse import urlparse

from marvis.local_execution import notebook_execution_disclosure
from tests.test_frontend_playwright_smoke import (
    _real_modeling_plan,
    _real_modeling_task,
    _serve_smoke_page,
)


def style(page, selector, *properties, pseudo=None):
    # Resolve and inspect in one browser turn: a settings refresh can replace a
    # node between Playwright's locator resolution and element evaluation.
    return page.evaluate(
        "args => { const node = document.querySelector(args.selector); "
        "if (!node) throw new Error('Missing style target: ' + args.selector); "
        "const s = getComputedStyle(node, args.pseudo); "
        "return Object.fromEntries(args.properties.map(p => [p, s.getPropertyValue(p).trim()])); }",
        {"selector": selector, "properties": properties, "pseudo": pseudo},
    )


def box(page, selector):
    result = page.locator(selector).first.bounding_box()
    assert result is not None, f"{selector} must be visible"
    return result


def assert_style(page, selector, expected, *, pseudo=None):
    actual = style(page, selector, *expected, pseudo=pseudo)
    assert actual == expected, f"{selector} {pseudo or ''}: {actual}"


def assert_contained(page, inner, outer, *, slack=1):
    child, parent = box(page, inner), box(page, outer)
    assert child["x"] >= parent["x"] - slack
    assert child["y"] >= parent["y"] - slack
    assert child["x"] + child["width"] <= parent["x"] + parent["width"] + slack
    assert child["y"] + child["height"] <= parent["y"] + parent["height"] + slack


def contrast_ratio(page, selector):
    return page.locator(selector).first.evaluate("""node => {
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 1;
      const ctx = canvas.getContext('2d');
      function rgba(color) { ctx.clearRect(0,0,1,1); ctx.fillStyle=color;
        ctx.fillRect(0,0,1,1); return [...ctx.getImageData(0,0,1,1).data]; }
      function blend(a,b) { const t=a[3]/255; return a.slice(0,3).map((x,i)=>x*t+b[i]*(1-t)); }
      const layers=[]; for(let n=node;n;n=n.parentElement) layers.push(rgba(getComputedStyle(n).backgroundColor));
      let bg=[255,255,255]; for(const layer of layers.reverse()) bg=blend(layer,bg);
      const fg=blend(rgba(getComputedStyle(node).color),bg);
      const luminance=c=>c.map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
        .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
      const a=luminance(fg), b=luminance(bg); return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    }""")


def assert_contrast(page, selector, *, minimum=4.5):
    ratio = contrast_ratio(page, selector)
    assert ratio >= minimum, f"{selector}: contrast {ratio:.2f} < {minimum}"


def open_create(page, task_type="validation"):
    page.locator(f'[data-task-kind="{task_type}"]').click()
    page.locator("#homeComposerTemplate").press("Enter")
    page.locator("#homeDraft [data-home-draft-advanced]").click()
    page.locator("#taskDialog").wait_for(state="visible")


def open_settings(page, panel="execution-environment"):
    page.locator("#sidebarSettings > summary").click()
    page.locator("#openGovernanceSettingsButton").click()
    page.locator("#governanceSettingsDialog").wait_for(state="visible")
    page.locator(f'[data-governance-nav="{panel}"]').click()


@contextlib.contextmanager
def visual_page(browser, *, theme="light", task=False, reduced_motion="no-preference", evidence=None,
                initial_document=False, task_messages=None, task_plan=None):
    fixture_task = {**_real_modeling_task(), "id": "visual-task", "run_mode": "agent",
                    "model_name": "Visual model " + "long-name-" * 10}
    if isinstance(task, dict):
        fixture_task.update(task)
    messages = [
        {"id": "visual-user", "task_id": "visual-task", "role": "user", "stage": "chat",
         "content": "请解释结果 " + "long-name-" * 30, "created_at": "2026-06-30T00:01:00Z"},
        {"id": "visual-answer", "task_id": "visual-task", "role": "assistant", "stage": "chat",
         "content": "## 验证结果\n\n**结果解读**\n\n| 分组 | AUC |\n| --- | --- |\n| OOT | 0.72 |\n\n```python\nx = 0.72\n```\n\n!!需要复核!!\n\n" + "报告说明。\n\n" * 70,
         "created_at": "2026-06-30T00:02:00Z"},
    ]
    if task_messages is not None:
        messages = task_messages
    plan = {**_real_modeling_plan(), "task_id": "visual-task"}
    if task_plan is not None:
        plan = task_plan
    with _serve_smoke_page("", tasks=[fixture_task] if task else [],
                           messages_by_task={"visual-task": messages},
                           plans_by_task={"visual-task": [plan]}) as address:
        with browser.new_context(viewport={"width": 1440, "height": 1000}, color_scheme=theme,
                                 reduced_motion=reduced_motion) as context:
            page = context.new_page()
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
            page.on("console", lambda message: errors.append(message.text)
                    if "Content Security Policy" in message.text else None)
            model = {"model_id": "visual-model", "display_name": "Visual model", "enabled": True,
                     "provider": "openai", "model": "fixture", "base_url": "https://example.invalid/v1"}
            memory = {"id": "memory-visual", "memory_type": "strategy_experience", "status": "active",
                      "title": "long-title-" * 30, "summary": "已审计的合成记忆说明。" * 20,
                      "source_task_id": "visual-source", "confidence": 0.8,
                      "created_at": "2026-06-30T00:01:00Z"}
            def route_api(route):
                path = urlparse(route.request.url).path
                if path == "/api/health":
                    route.fulfill(json={"notebook_execution": notebook_execution_disclosure()})
                elif path == "/api/settings/llm":
                    route.fulfill(json={"default_model_id": "visual-model", "models": [model], "enabled_models": [model]})
                elif path == "/api/tasks/visual-task":
                    route.fulfill(json=fixture_task)
                elif path.endswith("/pulse"):
                    route.fulfill(json={"task_version": 1, "messages_version": 1, "plans_version": 1})
                elif path == "/api/tasks/visual-task/evidence" and evidence is not None:
                    route.fulfill(json=evidence)
                elif path.endswith("/strategy/history-mapping"):
                    route.fulfill(json={"head": {"revision": 0, "artifact_id": None, "content_hash": None},
                                        "mapping": {"bindings": []}})
                elif path.endswith("/strategy/history-mapping/sources"):
                    route.fulfill(json={"sources": []})
                elif path.endswith("/strategy/history-mapping/sources/candidates"):
                    route.fulfill(json={"filenames": []})
                elif path == "/api/agent-memory/memory-visual":
                    route.fulfill(json={"memory": memory, "events": [{"action": "created", "memory_id": memory["id"], "task_id": "visual-source", "created_at": memory["created_at"]}]})
                elif path.startswith("/api/agent-memory"):
                    route.fulfill(json={"items": [memory], "offset": 0, "has_more": False})
                elif path in {"/api/drafts", "/api/draft-tools"}:
                    route.fulfill(json={"drafts": []})
                elif path.startswith("/api/tasks/") and not path.endswith(("/agent/messages", "/plans", "/evidence", "/report-fields")):
                    route.fulfill(json={})
                else:
                    route.continue_()
            page.route("**/api/**", route_api)
            if initial_document:
                page.route("**/static/app.js*", lambda route: route.fulfill(content_type="text/javascript", body=""))
            storage = {"marvis_theme": theme, "marvis_theme_preference_version": "1", "marvis_ui_locale": "zh"}
            if task:
                storage["marvis_selected_task_id"] = "visual-task"
            page.add_init_script("localStorage.clear();" + "".join(
                f"localStorage.setItem({json.dumps(key)}, {json.dumps(value)});" for key, value in storage.items()
            ))
            page.goto(address.replace("/smoke.html", "/"), wait_until="domcontentloaded")
            if not initial_document:
                page.wait_for_selector("body:not(.app-booting)")
            assert "MARVIS" in page.title()
            assert page.locator("vite-error-overlay, nextjs-portal").count() == 0
            if initial_document:
                pass
            elif task and messages and fixture_task["run_mode"] == "agent":
                page.locator(".agent-message.assistant").first.wait_for(state="visible")
            elif task:
                page.locator("#currentTaskTitle").wait_for(state="visible")
            else:
                page.locator("#homeComposerInput").wait_for(state="visible")
            yield page
            assert not errors, errors
