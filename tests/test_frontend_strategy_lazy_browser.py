"""Strategy templates stay detached on home and retain live controls after mounting."""

import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse

import pytest

from tests.test_frontend_playwright_smoke import _real_modeling_task, _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium lazy strategy checks.",
)]


@pytest.mark.parametrize("locale", ["zh", "en"])
def test_home_defers_strategy_body_and_first_selection_preserves_draft_and_deep_links(tmp_path, locale):
    from playwright.sync_api import expect, sync_playwright

    task_id = "lazy-strategy"
    task = {**_real_modeling_task(), "id": task_id, "task_type": "strategy",
            "model_name": "按需挂载策略任务", "report_available": False}
    source_id, node_id = "candidate-asset-" + "a" * 32, "node-" + "1" * 20
    tree = {
        "kind": "automatic_tree", "candidate_id": "candidate-tree",
        "detail": {"source_tree_id": source_id, "asset_id": source_id},
        "pointers": {
            "nodes": [{"node_id": node_id, "kind": "split", "feature": "score",
                       "threshold": 600, "is_visible": True, "is_frontier": False, "can_prune": True}],
            "eligible_prunes": [{"source_tree_id": source_id, "node_id": node_id, "operation": "prune_subtree"}],
            "eligible_threshold_adjustments": [{"source_tree_id": source_id, "node_id": node_id,
                                                 "operation": "adjust_split_threshold", "feature": "score",
                                                 "current_threshold": 600}],
        },
    }
    payload = {"task_id": task_id, "can_start": True, "blocked_reason": None,
               "candidates": {"automatic_tree": {"latest": None, "total": 1, "all": [tree], "truncated": False}},
               "pools": {}, "strategies": {}, "workflow": {"stages": []}}
    original_note, edited_note = "用户自己的策略范围", "保留用户输入：通过与失败"
    binding = {
        "task_id": task_id, "head_revision": 3, "history": [], "evidence_hash": "a" * 64,
        "invalidated_selections": [],
        "draft": {"schema_version": "strategy.workbench-draft.v1", "fields": [
            {"workflow": "strategy_project_context", "field": "project_context_scope",
             "kind": "narrative", "values": [original_note]},
        ], "open_workflows": ["strategy_project_context"], "scroll_top": 0},
    }
    requests, saves, errors = [], [], []
    with _serve_smoke_page("", tasks=[task], plans_by_task={task_id: []}) as address, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(8000)
            page.on("pageerror", lambda error: errors.append(str(error)))

            def route_api(route):
                path = urlparse(route.request.url).path
                requests.append((route.request.method, path))
                if path == f"/api/tasks/{task_id}/strategy-candidate-lab":
                    route.fulfill(json=payload)
                elif path == f"/api/tasks/{task_id}/strategy-workbench/draft":
                    if route.request.method == "PUT":
                        body = route.request.post_data_json
                        assert body["expected_revision"] == binding["head_revision"]
                        saves.append(body)
                        binding["head_revision"] += 1
                        binding["draft"] = body["draft"]
                    route.fulfill(json=binding)
                elif path == f"/api/tasks/{task_id}/strategy-workbench/executions":
                    route.fulfill(json={"items": [], "evidence_hash": "a" * 64, "supported_tools": []})
                elif path == f"/api/tasks/{task_id}":
                    route.fulfill(json=task)
                elif path.endswith("/data-workspace"):
                    route.fulfill(json={"schema_version": "data-workspace.v1", "task_id": task_id,
                                        "revision": 1, "analysis_generation": 0, "active_dataset_id": None,
                                        "semantic_mapping": {"field_roles": {}, "business_names": {}}})
                elif path.endswith("/strategy/history-mapping"):
                    route.fulfill(json={"head": {"revision": 0}, "mapping": {"bindings": []}})
                elif path.endswith("/strategy/history-mapping/sources"):
                    route.fulfill(json={"sources": []})
                elif path.endswith("/strategy/history-mapping/sources/candidates"):
                    route.fulfill(json={"filenames": []})
                elif path in {"/api/branding", "/api/tasks", "/api/settings/llm", "/api/health"} or path.endswith(
                    ("/agent/messages", "/plans", "/evidence", "/report-fields")
                ):
                    route.continue_()
                else:
                    route.fulfill(json={})

            page.route("**/api/**", route_api)
            page.add_init_script("if (!localStorage.getItem('lazy-strategy-fixture')) { localStorage.clear();"
                                 f"localStorage.setItem('marvis_ui_locale',{json.dumps(locale)});"
                                 "localStorage.setItem('lazy-strategy-fixture','1'); }")
            page.goto(address.replace("/smoke.html", "/"), wait_until="domcontentloaded")
            page.wait_for_selector("body:not(.app-booting)")
            expect(page.locator("#homeComposerInput")).to_be_visible()
            expect(page.locator("#strategyCandidateLabTemplate")).to_have_count(1)
            expect(page.locator("#strategyWorkbenchState, [data-candidate-lab-form]")).to_have_count(0)
            counts = page.evaluate("""() => {
              const walker = document.createTreeWalker(document, NodeFilter.SHOW_ALL);
              let allNodes = 0; while (walker.nextNode()) allNodes += 1;
              return {allNodes, elements: document.querySelectorAll('*').length,
                detachedElements: document.querySelector('#strategyCandidateLabTemplate').content.querySelectorAll('*').length};
            }""")
            assert counts["allNodes"] < 5000, counts
            assert counts["detachedElements"] > 1000, counts
            assert not any("/strategy-workbench/" in path for _, path in requests)

            # Opening unrelated settings must not bring strategy controls into the DOM.
            page.locator("#sidebarSettings > summary").click()
            page.locator("#openGovernanceSettingsButton").click()
            expect(page.locator("#governanceSettingsDialog")).to_be_visible()
            page.locator("#closeGovernanceSettingsButton").click()
            expect(page.locator("#strategyCandidateLabTemplate")).to_have_count(1)

            page.locator(f'[data-task-id="{task_id}"] .task-row').click()
            expect(page.locator("#strategyCandidateLabTemplate")).to_have_count(0)
            expect(page.locator("#strategyWorkbenchState [data-workbench-save]")).to_have_count(1)
            note = page.locator('[data-candidate-lab-field="project_context_scope"]')
            expect(note).to_have_value(original_note)
            expect(page.locator("#strategyCandidateLabBody")).to_be_hidden()
            assert any(path.endswith("/strategy-workbench/draft") for _, path in requests)
            page.locator("#strategyCandidateLabToggle").click()
            expect(note).to_be_visible()
            history_panel = page.locator("#strategyHistoryMappingPanel")
            expect(history_panel.locator("[data-hm-refresh]")).to_be_enabled()
            assert any(path.endswith("/strategy/history-mapping") for _, path in requests)
            assert any(path.endswith("/strategy/history-mapping/sources") for _, path in requests)
            page.locator("select[data-strategy-tool-stage]").select_option("history")
            history_panel.locator("summary").click()
            expect(history_panel.locator("[data-hm-source]")).to_be_visible()
            page.locator("select[data-strategy-tool-stage]").select_option("current_context")
            field_mode = page.locator('[data-candidate-lab-field="field_display_mode"]')
            if locale == "en":
                assert not re.search(r"[\u3400-\u9fff]", field_mode.get_attribute("aria-label") or "")
                assert not re.search(r"[\u3400-\u9fff]", page.locator("#strategyWorkbenchState [data-workbench-save]").inner_text())
            page.evaluate("window.firstStrategyNote = document.querySelector('[data-candidate-lab-field=project_context_scope]')")
            note.fill(edited_note)
            stages = {
                "zh": ["1. 项目现状", "2. 历史版本", "3. 样本设计", "4. 单变量 / 模型",
                       "5. 交叉组合 / 策略", "6. 影响测算", "7. 形成报告", "全部工具"],
                "en": ["1. Project status", "2. Historical versions", "3. Sample design", "4. Variables / models",
                       "5. Combinations / strategies", "6. Impact analysis", "7. Reports", "All tools"],
            }
            with page.expect_response(lambda response: response.request.method == "PUT"
                                      and urlparse(response.url).path.endswith("/strategy-workbench/draft")):
                page.locator("#strategyWorkbenchState [data-workbench-save]").click()
            matching_saves = [save for save in saves if any(
                field["field"] == "project_context_scope" and field["values"] == [edited_note]
                for field in save["draft"]["fields"]
            )]
            assert len(matching_saves) == 1
            for active_locale in (locale, "zh" if locale == "en" else "en", locale):
                page.evaluate("""async locale => {
                  const {setUiLocale} = await import('/static/js/i18n.js');
                  await setUiLocale(locale);
                }""", active_locale)
                expect(page.locator("select[data-strategy-tool-stage] option")).to_have_text(stages[active_locale])
                expect(page.locator("[data-strategy-tool-count]")).to_have_text(
                    "1 actions" if active_locale == "en" else "1 项操作")
                page.locator("[data-strategy-tool-search]").fill("strategy_project_context")
                expect(page.locator("[data-strategy-tool-count]")).to_have_text(
                    "1 actions · Searching all tools" if active_locale == "en" else "1 项操作 · 搜索全部工具")
                page.locator("[data-strategy-tool-search]").fill("")
                expect(note).to_have_value(edited_note)
                assert note.evaluate("node => node === window.firstStrategyNote")
            for _ in range(2):
                page.locator("#strategyCandidateLabToggle").click()
                page.locator("#strategyCandidateLabToggle").click()
            page.locator(f'[data-task-id="{task_id}"] .task-row').click()
            expect(note).to_have_value(edited_note)
            assert note.evaluate("node => node === window.firstStrategyNote")
            expect(page.locator("#strategyWorkbenchState")).to_have_count(1)
            expect(page.locator("select[data-strategy-tool-stage]")).to_have_count(1)

            # Reuse the actual rendered contextual action outside the folded body.
            # Its authenticated pointer must still reveal the filtered launcher.
            page.locator("[data-candidate-lab-interactive-tree-threshold]").first.evaluate("""button => {
              const shortcut = button.cloneNode(true); shortcut.id = 'lazy-strategy-shortcut';
              document.querySelector('.candidate-lab-head').append(shortcut);
            }""")
            page.locator("#strategyCandidateLabToggle").click()
            expect(page.locator("#strategyCandidateLabBody")).to_be_hidden()
            page.locator("#lazy-strategy-shortcut").click()
            expect(page.locator("#strategyCandidateLabBody")).to_be_visible()
            expect(page.locator('[data-candidate-lab-field="interactive_tree_operation"]')).to_have_value("adjust_split_threshold")
            expect(page.locator('[data-candidate-lab-field="interactive_tree_node_id"]')).to_have_value(node_id)
            expect(page.locator('[data-candidate-lab-workflow="interactive_tree_revision"]')).to_be_visible()
            expect(note).to_have_value(edited_note)
            assert page.evaluate("localStorage.getItem('marvis_strategy_candidate_lab_expanded_v1:lazy-strategy')") == "1"

            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("body:not(.app-booting)")
            expect(page.locator("#strategyCandidateLabBody")).to_be_visible()
            expect(note).to_have_value(edited_note)
            expect(page.locator("#strategyWorkbenchState")).to_have_count(1)
            assert not errors, errors
            artifacts = Path(os.environ.get("MARVIS_F8_ARTIFACTS", str(tmp_path)))
            artifacts.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(artifacts / f"strategy-lazy-{locale}.png"))
            (artifacts / f"strategy-lazy-{locale}.json").write_text(json.dumps({
                "homepage_counts": counts, "requests": requests, "saved_revisions": len(saves), "errors": errors,
            }, indent=2))
        finally:
            artifacts = Path(os.environ.get("MARVIS_F8_ARTIFACTS", str(tmp_path)))
            artifacts.mkdir(parents=True, exist_ok=True)
            (artifacts / f"strategy-lazy-{locale}-diagnostics.json").write_text(json.dumps({
                "requests": requests, "errors": errors,
                "page": page.evaluate("({url:location.href, bodyClass:document.body.className, title:document.title})"),
            }, indent=2))
            page.screenshot(path=str(artifacts / f"strategy-lazy-{locale}-final.png"))
            browser.close()
