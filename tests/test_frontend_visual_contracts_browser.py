"""Desktop visual contracts on the shipped document and computed cascade.

These replace source-substring proxies. HTTP responses are synthetic; styles,
renderers, modal controls and interaction listeners are the shipped application.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.frontend_visual_contracts import (
    assert_contained,
    assert_contrast,
    assert_style,
    box,
    open_create,
    open_settings,
    style,
    visual_page,
)

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium visual contracts.",
)]


@pytest.fixture(scope="module")
def visual_browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        yield browser
        browser.close()


def _settle(page):
    page.wait_for_function("() => !document.getAnimations().some(a => a.playState === 'running' && a.effect.getTiming().iterations !== Infinity)")


def _capture(page, tmp_path, name):
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path))
    directory.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(directory / f"{name}.png"))


def _assert_close_control(page, selector):
    button = page.locator(selector)
    assert button.get_attribute("aria-label") == "关闭"
    assert button.get_attribute("title") == "关闭"
    assert button.inner_text().strip() == "×"
    assert_style(page, selector, {"width": "30px", "height": "30px", "padding": "0px",
                                  "border-top-width": "0px", "box-shadow": "none"})
    button.evaluate("n=>n.blur()")
    page.mouse.move(2, 2)
    _settle(page)
    before = style(page, selector, "background-color")
    button.hover()
    _settle(page)
    assert style(page, selector, "background-color") != before
    assert_style(page, selector, {"box-shadow": "none"})


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_create_materials_modes_and_local_scrolling(visual_browser, tmp_path, theme):
    with visual_page(visual_browser, theme=theme) as page:
        open_create(page)
        _settle(page)
        dialog = box(page, "#taskDialog")
        assert 500 <= dialog["width"] <= 1000
        assert dialog["y"] >= 15 and dialog["y"] + dialog["height"] <= 985
        assert_style(page, "#taskDialog", {"overflow": "hidden"})
        assert_style(page, "#taskDialog .task-form", {"overflow-y": "auto",
                                                      "overscroll-behavior": "contain"})
        assert page.locator("#taskDialog .task-form").evaluate("n=>n.scrollWidth<=n.clientWidth+1")
        assert_style(page, "#modelName", {"border-radius": "8px"})
        page.locator("#modelName").click()
        page.locator("#modelName").press("Tab")
        assert page.locator("#validator").evaluate("n=>n===document.activeElement")
        assert float(style(page, "#validator", "outline-width")["outline-width"][:-2]) >= 2
        assert_style(page, "#createTaskMaterialSection", {"border-top-width": "0px", "background-color": "rgba(0, 0, 0, 0)"})
        # DOM order survives minification, attribute order and wrapper changes.
        order = page.evaluate("""() => ['createTaskPrimaryModelHeading','createTaskMaterialSection',
          'createTaskReportFields','createTaskButton'].map(id=>document.getElementById(id))
          .every((n,i,a)=>!i || Boolean(a[i-1].compareDocumentPosition(n)&Node.DOCUMENT_POSITION_FOLLOWING))""")
        assert order
        for label in ("验证配置", "显式材料路径", "Notebook 路径", "样本路径", "PMML 路径",
                      "数据字典路径", "起草日期", "修订版本", "修订日期", "修订人", "数据来源说明",
                      "样本划分说明", "修订说明", "报告初始内容"):
            assert page.locator("#taskDialog").get_by_text(label, exact=True).count() == 0
        assert page.locator("#sourceDir").is_visible()
        page.locator("#materialSourceUploadTab").click()
        assert page.locator("#materialSourceUploadTab").get_attribute("aria-selected") == "true"
        assert page.locator("#materialSourcePathTab").get_attribute("aria-selected") == "false"
        assert not page.locator("#materialSourcePathPanel").is_visible()
        upload = page.locator("#materialUploadInput")
        assert upload.get_attribute("type") == "file" and upload.get_attribute("multiple") is not None
        assert upload.get_attribute("webkitdirectory") is None
        dropzone = page.locator(".material-upload-dropzone")
        assert dropzone.get_attribute("role") == "button"
        assert dropzone.get_attribute("tabindex") == "0"
        assert dropzone.get_attribute("aria-describedby") == "materialUploadStatus"
        upload.set_input_files({"name": "very-long-" * 25 + ".csv", "mimeType": "text/csv", "buffer": b"x\n1\n"})
        assert "very-long" in page.locator("#materialUploadStatus").inner_text()
        assert_style(page, "#materialUploadStatus", {"text-overflow": "ellipsis", "white-space": "nowrap", "overflow": "hidden"})
        assert_contained(page, "#materialUploadStatus", "#taskDialog")
        assert box(page, "#taskDialog")["width"] == pytest.approx(dialog["width"], abs=1)
        dropzone.evaluate("n=>{const dt=new DataTransfer();dt.items.add(new File(['x'], 'sample.csv'));n.dispatchEvent(new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer:dt}));}")
        assert "is-dragover" in dropzone.get_attribute("class")
        dropzone.dispatch_event("dragleave")
        page.locator("#materialSourcePathTab").click()
        assert page.locator("#sourceDir").is_visible()

        cards = page.locator(".run-mode-card")
        assert cards.count() == 2
        assert not page.locator("#runModeAgent").is_disabled()
        for mode in ("manual", "agent"):
            card = page.locator(f'.run-mode-card:has(input[value="{mode}"])')
            card.click()
            assert card.locator("input").is_checked()
            assert_style(page, f'.run-mode-card:has(input[value="{mode}"])', {"border-radius": "14px"})
            assert card.locator("svg").count() > 0
        assert page.locator(".mode-choice").count() == 0
        assert "预留" not in cards.all_inner_texts()
        assert_contrast(page, "#createTaskButton")
        initial = box(page, "#createTaskButton")
        page.locator("#createTaskButton").hover()
        _settle(page)
        assert_contrast(page, "#createTaskButton")
        assert box(page, "#createTaskButton")["width"] == pytest.approx(initial["width"], abs=1)
        assert_style(page, "#createTaskButton", {"box-shadow": "none"})
        _assert_close_control(page, "#closeTaskDialogButton")
        _capture(page, tmp_path, f"create-{theme}")
        page.locator("#closeTaskDialogButton").click()
        page.locator("#taskDialog").wait_for(state="hidden")


@pytest.mark.parametrize("task_type", ["modeling", "feature_analysis", "strategy", "vintage"])
def test_create_workflow_fields_are_real_controls(visual_browser, task_type):
    with visual_page(visual_browser) as page:
        open_create(page, task_type)
        assert page.locator("#taskType").input_value() == task_type
        assert page.locator("#runModeAgent").is_enabled()
        assert page.locator('[data-run-mode-description="manual"]').inner_text()
        assert page.locator('[data-run-mode-description="agent"]').inner_text()
        assert page.locator("#taskDialog").get_by_text("后续开放", exact=False).count() == 0
        if task_type == "modeling":
            page.locator('.run-mode-card:has(input[value="manual"])').click()
            algorithms = page.locator('input[name="modelAlgorithm"]')
            assert {v for v in algorithms.evaluate_all("nodes=>nodes.map(n=>n.value)")} >= {"lgb", "xgb", "lr", "scorecard"}
            assert page.locator('input[name="modelAlgorithm"]:visible').count() == algorithms.count()
            assert algorithms.evaluate_all("nodes=>nodes.every(n=>!n.defaultChecked)")
        elif task_type == "feature_analysis":
            choices = page.locator('#taskDialog input[type="checkbox"]:visible')
            assert choices.count() >= 3
            choices.first.uncheck()
            assert not choices.first.is_checked()
        elif task_type == "strategy":
            for name in ("strategyEntryMode", "strategyObjective", "strategyMaxBadRate", "strategyMinApprovalRate", "strategyEadCol", "strategyPdCol"):
                assert page.locator(f"#{name}").count() == 1
        else:
            assert page.locator("#runModeManual").is_enabled()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_sidebar_menu_collapse_search_and_hover(visual_browser, tmp_path, theme):
    with visual_page(visual_browser, theme=theme, task=True) as page:
        assert_style(page, "#appShell", {"display": "grid"})
        assert_style(page, ".brand-logo h1", {"white-space": "nowrap", "word-break": "keep-all"})
        assert page.locator("#createTaskOpenButton").inner_text().strip() == "新建任务"
        assert_contrast(page, "#createTaskOpenButton")
        assert_style(page, "#createTaskOpenButton", {"background-image": "none"})
        assert box(page, "#taskSidebar")["width"] < 260
        assert_style(page, ".task-row-name-head", {"text-overflow": "ellipsis", "white-space": "nowrap", "overflow": "hidden"})
        assert_style(page, ".task-row.selected", {"outline-style": "none", "border-top-color": "rgba(0, 0, 0, 0)"})
        assert_contrast(page, ".task-row.selected .task-row-name-head")
        selected_rgb = page.locator(".task-row.selected").evaluate("n=>getComputedStyle(n).backgroundColor.match(/[\\d.]+/g).slice(0,3).map(Number)")
        assert max(selected_rgb) - min(selected_rgb) <= 8
        page.locator(".task-row").hover()
        page.locator("#taskRowPreview").wait_for(state="visible")
        assert "Visual model" in page.locator("#taskRowPreview").inner_text()
        page.locator(".task-row").click()
        page.locator("#taskRowPreview").wait_for(state="hidden")
        page.locator("#sidebarSettings > summary").click()
        assert_style(page, "#taskSidebar", {"overflow": "visible"})
        assert_contained(page, ".settings-menu", "body")
        for name in ("Sort", "Group", "Theme", "Pet"):
            selector = f"#settings{name}Select"
            assert page.locator(selector).is_visible()
            assert_style(page, selector, {"font-size": "13px", "text-overflow": "ellipsis", "border-radius": "8px"})
            assert box(page, selector)["height"] >= 30
        assert set(page.locator("#settingsThemeSelect option").evaluate_all("nodes=>nodes.map(n=>n.value)")) == {"light", "dark", "system"}
        assert {"created_month", "task_type"} <= set(page.locator("#settingsGroupSelect option").evaluate_all("nodes=>nodes.map(n=>n.value)"))
        assert page.locator("#sidebarSettings .settings-row-title svg").count() >= 4
        assert page.locator("#sidebarSettings .settings-tabs, #sidebarSettings .settings-option").count() == 0
        page.locator("#settingsGroupSelect").select_option("task_type")
        assert page.locator("#sidebarSettings").get_attribute("open") is not None
        page.locator("#currentTaskTitle").click()
        assert page.locator("#sidebarSettings").get_attribute("open") is None
        page.locator("#sidebarCollapseButton").click()
        _settle(page)
        assert not page.locator("#taskList").is_visible()
        assert page.locator("#collapsedCreateTaskButton").is_visible()
        assert box(page, "#sidebarBrandTrigger")["width"] == pytest.approx(44)
        page.locator("#taskSearchToggle").click()
        page.locator("#taskSearchInput").fill("Visual")
        _settle(page)
        assert page.locator("#taskSearchInput").is_visible()
        assert page.locator(".task-row").is_visible()
        # A hit test proves the flyout is above the scrim, not just a z-index token.
        assert page.locator("#taskSearchInput").evaluate("n=>{const r=n.getBoundingClientRect();return n===document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)}")
        page.locator("#taskSearchClose").click()
        assert page.locator("#taskSearchInput").input_value() == ""
        page.locator("#sidebarSettings > summary").click()
        assert_style(page, ".settings-menu", {"position": "fixed"})
        assert box(page, ".settings-menu")["x"] >= 65
        assert box(page, ".settings-menu")["x"] + box(page, ".settings-menu")["width"] < 1440
        _capture(page, tmp_path, f"sidebar-{theme}")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_governance_navigation_grouped_controls_and_extensions(visual_browser, tmp_path, theme):
    with visual_page(visual_browser, theme=theme) as page:
        open_settings(page)
        _settle(page)
        assert_contained(page, "#governanceSettingsNav", "#governanceSettingsDialog")
        names = page.locator("[data-governance-nav]").evaluate_all("nodes=>nodes.map(n=>n.dataset.governanceNav)")
        core_names = ["execution-environment", "llm", "capabilities", "memory-policy", "plugins", "workflows"]
        assert set(core_names) <= set(names)
        assert not {"memory-records", "memory-distillations", "drafts", "runtime-plan", "audit"} & set(names)
        assert page.locator("#v2RuntimeMount, #v2WorkspaceDialog, #draftToolsDialog, #agentMemoryDialog, #executionEnvironmentDialog, #llmSettingsDialog").count() == 0
        for nav in core_names:
            selector = f'[data-governance-nav="{nav}"]'
            page.locator(selector).click()
            assert "selected" in page.locator(selector).get_attribute("class")
            assert_style(page, selector, {"box-shadow": "none", "border-radius": "8px"})
            assert_style(page, selector + " svg", {"width": "18px", "height": "18px", "stroke-width": "1.8px"})
            assert page.locator(".governance-panel.selected").count() == 1
            if nav in {"execution-environment", "llm", "memory-policy"}:
                group = '.governance-panel.selected > .settings-group'
                assert page.locator(group).first.is_visible()
                assert_style(page, group, {"overflow": "hidden", "border-top-width": "1px", "border-radius": "18px"})
                if nav != "llm":
                    assert_style(page, group + " .settings-row-ico", {"border-radius": "8px"})
                    assert_contrast(page, group + " strong")
            if nav == "execution-environment":
                assert page.locator("#notebookMemoryLimitInput").get_attribute("placeholder") == "不限制"
                assert page.locator("#executionEnvironmentSelect, #saveExecutionEnvironmentButton").count() == 0
                assert_style(page, "#executionEnvironmentList", {"display": "flex", "gap": "0px", "overflow": "hidden"})
                assert_style(page, "#refreshExecutionEnvironmentOptionsButton", {"width": "84px", "font-size": "13px", "font-weight": "600"})
                assert_contrast(page, "#refreshExecutionEnvironmentOptionsButton")
            elif nav == "llm":
                page.locator(".llm-engine-item").first.wait_for(state="visible")
                assert_style(page, "#llmModelProfiles", {"display": "flex", "gap": "0px", "overflow": "hidden"})
                assert_style(page, ".llm-engine-item", {"border-top-width": "0px", "border-radius": "0px"})
                page.locator("#addLLMModelButton").click()
                assert page.locator("#testLLMEngineConnectionButton").is_visible()
                _assert_close_control(page, "#closeLLMEngineEditButton")
                page.locator("#closeLLMEngineEditButton").click()
            elif nav == "memory-policy":
                assert page.locator("input.memory-policy-switch[type=checkbox]").count() == 2
                assert page.locator(".memory-policy-protection-row").inner_text().endswith("平台强制")
                assert page.locator("#memoryManageSection").is_visible()
                assert page.locator("#memoryManageDetails").count() == 0
                assert_style(page, ".memory-manage", {"border-top-width": "1px", "background-color": "rgba(0, 0, 0, 0)"})
                assert set(page.locator("[data-agent-memory-view]").evaluate_all("nodes=>nodes.map(n=>n.dataset.agentMemoryView)")) == {"raw", "distillation"}
                assert page.locator("#agentMemoryList, #agentMemoryDetail, #agentMemoryStatusFilter").count() == 3
            elif nav == "capabilities":
                page.locator(".tier-row").first.wait_for(state="visible")
                assert_style(page, ".tier-settings-list", {"display": "grid", "gap": "0px"})
                assert_style(page, ".tier-row", {"padding": "9px 12px", "margin": "0px", "align-items": "center"})
                assert box(page, ".tier-row")["height"] < 150
            elif nav == "plugins":
                page.locator(".plugin-upload-button").wait_for(state="visible")
                assert_style(page, ".plugin-upload", {"display": "flex", "justify-content": "space-between"})
                assert_style(page, '.plugin-upload-button input[type="file"]', {"opacity": "0"})
                assert page.locator("#draftManageDetails").is_visible()
                page.locator("#draftManageDetails > summary").click()
                assert page.locator("#draftStatusFilter").is_visible()
                assert_style(page, ".draft-manage-summary", {"display": "flex", "list-style-type": "none", "cursor": "pointer"})
                assert_style(page, ".draft-manage-chevron", {"width": "20px", "height": "20px"})
            else:
                assert page.locator(".v2-skill-panel").is_visible()
        page.locator("#governanceSettingsSearch").fill("记忆")
        assert page.locator('[data-governance-nav="memory-policy"]').is_visible()
        assert not page.locator('[data-governance-nav="llm"]').is_visible()
        page.locator("#governanceSettingsSearch").fill("")
        _assert_close_control(page, "#closeGovernanceSettingsButton")
        _capture(page, tmp_path, f"governance-{theme}")
        page.locator("#closeGovernanceSettingsButton").click()
        page.locator("#governanceSettingsDialog").wait_for(state="hidden")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_workbench_fixed_header_local_scroll_messages_and_composer(visual_browser, tmp_path, theme):
    with visual_page(visual_browser, theme=theme, task=True) as page:
        _settle(page)
        sidebar, center, rail = [box(page, s) for s in ("#taskSidebar", "#resultWorkspace", "#progressRail")]
        assert sidebar["x"] + sidebar["width"] <= center["x"]
        assert center["x"] + center["width"] <= rail["x"]
        assert rail["x"] + rail["width"] <= 1440
        assert box(page, "#rightResizeHandle")["x"] < rail["x"]
        assert_style(page, "#resultScrollContent", {"overflow-x": "hidden", "overflow-y": "auto", "overscroll-behavior": "none", "scrollbar-width": "none"})
        assert_style(page, ".workspace-head", {"position": "relative", "background-color": "rgba(0, 0, 0, 0)"})
        for selector in ("#appShell", "#validationWorkspace", "#resultWorkspace"):
            assert_style(page, selector, {"border-top-width": "0px"})
        assert page.locator("#progressRail").get_by_text("OOT", exact=True).count() == 0
        assert page.locator("#workflowStepper .step").count() >= 3
        assert_style(page, ".step-title", {"white-space": "nowrap", "text-overflow": "ellipsis"})
        assert "blur(" in style(page, ".task-hero-title", "backdrop-filter")["backdrop-filter"]
        assert "blur(" in style(page, "#progressRail", "backdrop-filter")["backdrop-filter"]
        assert page.locator("#currentTaskTitle").inner_text().startswith("Visual model")
        assert_style(page, "#currentTaskTitle", {"white-space": "nowrap", "text-overflow": "ellipsis"})
        assert page.locator("#taskHeroToggle").get_attribute("aria-expanded") == "false"
        assert not page.locator("#taskSnapshot").is_visible()
        page.locator("#taskHeroToggle").click()
        _settle(page)
        assert page.locator("#taskHeroToggle").get_attribute("aria-expanded") == "true"
        assert page.locator("#taskSnapshot").is_visible()
        assert_style(page, ".task-snapshot-item strong", {"white-space": "nowrap", "text-overflow": "ellipsis", "overflow": "hidden"})
        page.locator("#taskHeroToggle").click()
        _settle(page)
        head_before, composer_before = box(page, ".workspace-head"), box(page, "#agentComposer")
        scroll = page.locator("#resultScrollContent")
        scroll.evaluate("n=>n.scrollTop=1000")
        page.wait_for_function("() => document.getElementById('resultScrollContent').scrollTop > 100")
        assert box(page, ".workspace-head")["y"] == pytest.approx(head_before["y"], abs=1)
        assert box(page, "#agentComposer")["y"] == pytest.approx(composer_before["y"], abs=1)
        assert page.evaluate("window.scrollY") == 0
        assert scroll.evaluate("n=>n.scrollWidth<=n.clientWidth+1")
        assert box(page, "#agentComposer")["y"] + box(page, "#agentComposer")["height"] <= 1000
        assert_style(page, ".agent-conversation", {"background-color": "rgba(0, 0, 0, 0)", "border-top-width": "0px", "box-shadow": "none"})
        assert_style(page, ".agent-messages", {"overflow-y": "visible", "max-height": "none"})
        assert_style(page, ".agent-message.assistant .agent-message-content", {"background-color": "rgba(0, 0, 0, 0)", "border-top-width": "0px"})
        user = box(page, ".agent-message.user .agent-message-content")
        assert user["width"] <= 300
        assert user["x"] > center["x"] + center["width"] / 2
        assert_style(page, ".agent-message.user .agent-message-content", {"backdrop-filter": "none"})
        assert 14 <= float(style(page, ".agent-message.user .agent-message-content", "font-size")["font-size"][:-2]) <= 15
        assert page.locator(".agent-message.assistant table th").all_inner_texts() == ["分组", "AUC"]
        assert page.locator(".agent-message.assistant pre code").inner_text().strip() == "x = 0.72"
        assert page.locator(".agent-message.assistant pre code span").count() >= 1
        assert_style(page, ".agent-finding-fail", {"font-weight": "700"})
        assert style(page, ".agent-finding-fail", "color") != style(page, ".agent-message.assistant .agent-message-content", "color")
        assert page.locator(".agent-message.assistant script, .agent-message.assistant .agent-typing-cursor").count() == 0
        assert "blur(" in style(page, ".agent-composer-bar", "backdrop-filter")["backdrop-filter"]
        assert page.locator(".agent-composer-bar #agentModelSelect, .agent-composer-bar #agentEffortSelect, .agent-composer-bar #agentAcceptanceModeSelect").count() == 3
        assert page.locator("#agentComposerInput").get_attribute("placeholder") == "输入执行步骤或问题"
        assert set(page.locator("#agentAcceptanceModeSelect option").evaluate_all("nodes=>nodes.map(n=>n.value)")) == {"normal", "auto_accept"}
        assert page.locator("#sendAgentMessageButton").is_disabled()
        assert_style(page, "#sendAgentMessageButton", {"cursor": "default"})
        page.locator("#agentComposerInput").fill("请解释结果")
        _settle(page)
        assert page.locator("#sendAgentMessageButton").is_enabled()
        assert_contrast(page, "#sendAgentMessageButton", minimum=3)
        page.locator("#sendAgentMessageButton").hover()
        _settle(page)
        assert_contrast(page, "#sendAgentMessageButton", minimum=3)
        assert page.locator("#resultWorkspace #agentMemoryPanel, #resultWorkspace #memorySummary, #resultWorkspace #memoryBlock").count() == 0
        _capture(page, tmp_path, f"workbench-{theme}")


def test_native_preview_binding_and_confirm_dialog_geometry(visual_browser):
    with visual_page(visual_browser) as page:
        # These modal shells exist before their service data arrives. Opening
        # them via native showModal exercises their real markup and close events.
        for dialog, close in (("wordPreviewDialog", "closeWordPreviewButton"),
                              ("materialBindingDialog", "closeMaterialBindingDialogButton")):
            page.locator(f"#{dialog}").evaluate("n=>n.showModal()")
            _settle(page)
            bounds = box(page, f"#{dialog}")
            assert bounds["y"] >= 0 and bounds["y"] + bounds["height"] <= 1000
            assert_style(page, f"#{dialog}", {"overflow": "hidden"})
            backdrop = style(page, f"#{dialog}", "backdrop-filter", pseudo="::backdrop")
            assert "blur(" in backdrop["backdrop-filter"]
            _assert_close_control(page, f"#{close}")
            page.locator(f"#{close}").click()
            page.locator(f"#{dialog}").wait_for(state="hidden")
        page.locator("#platformConfirmDialog").evaluate("n=>n.showModal()")
        assert page.locator("#platformConfirmDialog").get_attribute("aria-describedby") == "platformConfirmMessage"
        assert page.locator("#platformConfirmCancelButton").is_visible()
        assert page.locator("#platformConfirmConfirmButton").is_visible()
        assert_contained(page, "#platformConfirmConfirmButton", "#platformConfirmDialog")
        assert_style(page, ".platform-confirm-glyph", {"background-color": "rgba(0, 0, 0, 0)"})
        assert page.locator(".platform-confirm-glyph-warn").is_visible()
        assert not page.locator(".platform-confirm-glyph-trash").is_visible()
        page.locator("#platformConfirmDialog").evaluate("n=>n.dataset.tone='danger'")
        assert page.locator(".platform-confirm-glyph-trash").is_visible()
        assert not page.locator(".platform-confirm-glyph-warn").is_visible()
        page.locator("#platformConfirmConfirmButton").hover()
        _settle(page)
        assert_style(page, "#platformConfirmConfirmButton", {"box-shadow": "none"})
        page.locator("#platformConfirmDialog").evaluate("n=>n.close()")


def test_welcome_cards_are_equal_and_empty_evidence_is_hidden(visual_browser):
    with visual_page(visual_browser) as page:
        cards = page.locator("#welcomeTaskCards [data-task-kind]")
        assert set(cards.evaluate_all("nodes=>nodes.map(n=>n.dataset.taskKind)")) == {"data_join", "feature_analysis", "vintage", "portfolio", "modeling", "validation", "strategy"}
        dimensions = cards.evaluate_all("nodes=>nodes.map(n=>{const r=n.getBoundingClientRect(),s=getComputedStyle(n);return {w:r.width,h:r.height,bg:s.backgroundColor,border:s.border,radius:s.borderRadius,disabled:n.disabled}})")
        assert max(x["w"] for x in dimensions) - min(x["w"] for x in dimensions) < 1
        assert len({x["h"] for x in dimensions}) == 1
        assert len({(x["bg"], x["border"], x["radius"]) for x in dimensions}) == 1
        assert not any(x["disabled"] for x in dimensions)
        assert not page.locator("#notebookSection").is_visible()
        assert not page.locator("#metricSection").is_visible()
        assert page.locator("#validationContractPanel").count() == 1
        assert page.locator("#scoringSectionTitle").text_content() == "分数一致性"
        assert page.locator("#notebookSummary, #notebookStepsSummary, #contractSummary").count() == 0


@pytest.mark.parametrize("selector,fault,expected", [
    ("#resultScrollContent", "overflow-x: visible !important", {"overflow-x": "hidden"}),
    ("#currentTaskTitle", "white-space: normal !important", {"white-space": "nowrap"}),
    (".agent-messages", "max-height: 100px !important", {"max-height": "none"}),
    (".agent-message.assistant .agent-message-content", "border-top: 4px solid red !important", {"border-top-width": "0px"}),
], ids=["horizontal-leak", "title-wrap", "nested-scroll", "assistant-card-border"])
def test_visual_checks_reject_independent_cascade_faults(visual_browser, selector, fault, expected):
    """Negative controls prove faults reach assertions, without editing assets."""
    with visual_page(visual_browser, task=True) as page:
        assert_style(page, selector, expected)
        injected = page.add_style_tag(content=f"{selector} {{{fault}}}")
        with pytest.raises(AssertionError, match=selector.replace(".", r"\.")):
            assert_style(page, selector, expected)
        injected.evaluate("n=>n.remove()")
        assert_style(page, selector, expected)


def test_dialog_consumer_rejects_oversized_material_modal(visual_browser):
    with visual_page(visual_browser) as page:
        open_create(page)
        _settle(page)
        assert_contained(page, "#taskDialog", "body")
        page.add_style_tag(content="#taskDialog{width:2000px!important;max-width:none!important}")
        with pytest.raises(AssertionError):
            assert_contained(page, "#taskDialog", "body")


def test_document_consumer_rejects_removed_confirmation_host(visual_browser):
    with visual_page(visual_browser, initial_document=True) as page:
        assert page.locator("#validationContractPanel").count() == 1
        page.locator("#validationContractPanel").evaluate("n=>n.remove()")
        with pytest.raises(AssertionError):
            assert page.locator("#validationContractPanel").count() == 1


def test_download_consumer_rejects_regressed_hover_contrast(visual_browser):
    task = {"task_type": "validation", "run_mode": "manual", "status": "review_required", "report_available": True}
    with visual_page(visual_browser, task=task) as page:
        page.locator("#taskArtifactsToggle").click()
        selector = "#taskArtifacts .step-action-button.word"
        page.locator(selector).hover()
        _settle(page)
        assert_contrast(page, selector)
        page.add_style_tag(content=selector + "{color:var(--accent)!important}")
        _settle(page)
        with pytest.raises(AssertionError, match="contrast"):
            assert_contrast(page, selector)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_memory_long_text_actions_and_audit_are_separate(visual_browser, theme):
    with visual_page(visual_browser, theme=theme) as page:
        open_settings(page, "memory-policy")
        page.locator(".agent-memory-item").wait_for(state="visible")
        page.locator(".agent-memory-item").scroll_into_view_if_needed()
        assert_style(page, ".agent-memory-item-main", {"overflow-wrap": "anywhere"})
        assert_style(page, ".agent-memory-actions", {"justify-content": "flex-start"})
        text, actions = box(page, ".agent-memory-item-main"), box(page, ".agent-memory-actions")
        assert actions["y"] >= text["y"] + text["height"]
        assert_style(page, "#agentMemoryList", {"overflow": "auto", "align-content": "start"})
        assert_style(page, "#agentMemoryDetail", {"overflow": "auto"})
        assert set(page.locator("#agentMemoryStatusFilter option").evaluate_all("nodes=>nodes.map(n=>n.value)")) == {"active", "disabled", "deleted", "rejected"}
        assert {"join_experience", "strategy_experience", "risk_analysis_experience"} <= set(page.locator("#agentMemoryTypeFilter option").evaluate_all("nodes=>nodes.map(n=>n.value)"))
        page.locator('[data-agent-memory-action="inspect"]').click()
        page.locator(".agent-memory-detail-inner").wait_for(state="visible")
        assert page.locator(".agent-memory-detail-inner h3").inner_text() == "long-title-" * 30
        assert_style(page, ".agent-memory-title-block h3", {"overflow-wrap": "anywhere"})
        assert page.locator(".agent-memory-summary-card").inner_text().startswith("摘要")
        assert "visual-source" in page.locator(".agent-memory-evidence-card").inner_text()
        assert "created" in page.locator(".agent-memory-audit-event").inner_text()
        assert page.locator(".agent-memory-badges").inner_text().endswith("80%")
        assert page.locator("#agentMemoryDetail").evaluate("n=>n.scrollWidth<=n.clientWidth+1")
        assert page.locator("#agentMemoryList").evaluate("n=>n.scrollWidth<=n.clientWidth+1")
        page.locator('[data-agent-memory-view="distillation"]').click()
        assert page.locator('[data-agent-memory-view="distillation"]').get_attribute("aria-selected") == "true"
        assert not page.locator("#agentMemorySourceTaskFilterRow").is_visible()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_metric_producer_tables_kpis_and_plugin_detail_use_real_styles(visual_browser, theme):
    with visual_page(visual_browser, theme=theme, task=True) as page:
        # Feed the actual renderer a structured payload, mounting its output at
        # the production evidence host. No hand-built selector-only fixtures.
        page.evaluate("""async () => {
          const m=await import('/static/js/metric-tables.js');
          const tables=[{layout:'table',headers:['数据集','AUC','PSI'],rows:[['Train',.81,.01],['OOT',.72,.12]],
            column_specs:[{kind:'text'},{kind:'number'},{kind:'psi'}]},
            {layout:'kpi_cards',headers:['数据集','时间范围','KS','AUC','PSI','样本量','逾期率','坏样本量'],
             rows:[['OOT','2026-06',42,72,.12,1000,'10%',100]]}];
          const host=document.getElementById('agentMessages');
          host.innerHTML=['cool-blue','warm-orange','deep-purple','warning-red','heatmap'].map((theme,i)=>
            m.renderMetricTableSection({title:'Metrics '+theme,section_theme:theme,tables},i,{animate:false})).join('');
        }""")
        assert_style(page, ".metric-table-section .metric-table", {"font-variant-numeric": "tabular-nums"})
        assert_style(page, ".metric-table-section td.cell-number", {"text-align": "right", "font-variant-numeric": "tabular-nums"})
        assert_style(page, ".kpi-card-footer-cell", {"align-items": "center", "text-align": "center"})
        for theme_name in ("cool-blue", "warm-orange", "deep-purple", "warning-red", "heatmap"):
            selector = f'.metric-table-section[data-theme="{theme_name}"]'
            page.locator(selector).scroll_into_view_if_needed()
            assert_contrast(page, selector + " .metric-section-title")
            page.locator(selector + " tbody tr").first.hover()
            _settle(page)
            assert_contrast(page, selector + " td.cell-number")
            assert page.locator(selector).evaluate("n=>n.scrollWidth<=n.clientWidth+1")
        # Exercise the native settings tool renderer, including its schema table.
        open_settings(page, "plugins")
        page.evaluate("""async () => {
          const p=await import('/static/js/v2/plugin_manager.js');
          document.getElementById('governanceExtensionMount').innerHTML=p.pluginToolsHtml({module:'fixture.tools',tools:[
            {name:'inspect',summary:'Synthetic tool',entrypoint:'inspect',determinism:'deterministic',failure_policy:'fail',
             timeout_seconds:60,memory_limit_mb:256,side_effects:['read:input'],
             input_schema:{type:'object',properties:{path:{type:'string'}},required:['path']},
             output_schema:{type:'object',properties:{count:{type:'integer'}}}}]});
        }""")
        assert_style(page, ".plugin-tool-impl", {"flex-direction": "column"})
        assert_style(page, ".plugin-tool-impl dd", {"text-align": "right", "justify-self": "end"})
        assert page.locator(".plugin-tool-impl > div").count() == 7
        assert page.locator(".plugin-tool-impl svg").count() == 7
        assert page.locator(".plugin-schema-table").count() == 2
        for row in page.locator(".plugin-tool-impl > div").all():
            label, value = row.locator("dt").bounding_box(), row.locator("dd").bounding_box()
            assert label["x"] + label["width"] <= value["x"]


def test_pet_opt_in_atlas_motion_and_drag_stay_in_workspace(visual_browser):
    with visual_page(visual_browser) as page:
        assert not page.locator("#petCompanion").is_visible()
        page.locator("#sidebarSettings > summary").click()
        page.locator("#settingsPetSelect").select_option("naitang")
        page.locator("#petCompanion").wait_for(state="visible")
        page.locator("#homeComposerInput").click()
        _settle(page)
        pet = page.locator("#petCompanion")
        assert pet.get_attribute("data-pet-id") == "naitang"
        assert page.locator("#petCompanionLabel, .pet-companion-label, .pet-svg").count() == 0
        assert_style(page, ".pet-sticker", {"animation-name": "none"})
        base = box(page, "#petCompanion")
        settings = box(page, "#sidebarSettings")
        assert base["x"] >= settings["x"] + settings["width"]
        expected = {"idle": ("0%", "6", "5s"), "running-right": ("12.5%", "8", "4.4s"),
                    "running-left": ("25%", "8", "4.4s"), "complete": ("37.5%", "4", "5s"),
                    "success": ("50%", "5", "5.5s"), "failed": ("62.5%", "8", "7.5s"),
                    "review": ("100%", "6", "5s"), "running": ("87.5%", "6", "4.2s")}
        for mood, (row, frames, duration) in expected.items():
            pet.evaluate("(n,mood)=>n.dataset.petMood=mood", mood)
            assert_style(page, ".pet-sprite", {"--pet-sheet-y": row, "--pet-frame-count": frames, "animation-duration": duration})
            assert "steps(" in style(page, ".pet-sprite", "animation-timing-function")["animation-timing-function"]
            assert box(page, "#petCompanion")["y"] == pytest.approx(base["y"], abs=1)
        page.mouse.move(base["x"] + base["width"] / 2, base["y"] + base["height"] / 2)
        page.mouse.down()
        page.mouse.move(base["x"] + base["width"] / 2 + 80, base["y"] + base["height"] / 2 - 40, steps=8)
        page.mouse.up()
        assert page.evaluate("JSON.parse(localStorage.getItem('marvis_pet_position')).workspaceOffsetLeft") >= 0
        page.emulate_media(reduced_motion="reduce")
        assert_style(page, ".pet-sprite", {"animation-name": "none"})
        page.locator("#sidebarSettings > summary").click()
        page.locator("#settingsPetSelect").select_option("none")
        assert not pet.is_visible()


def test_initial_document_keeps_accessible_hosts_and_no_retired_panels(visual_browser):
    with visual_page(visual_browser, initial_document=True) as page:
        required = ["taskDialog", "wordPreviewFrame", "materialBindingRows", "materialBindingDialog",
                    "agentScanLeadMessages", "agentScanBeforeMessages", "agentScanMessages",
                    "agentReproducibilityMessages", "agentMetricMessages", "agentReportMessages",
                    "agentMessages", "agentComposer", "agentComposerInput", "riskMaterialUploadInput",
                    "riskMaterialUploadButton", "validationContractPanel", "platformConfirmPurge",
                    "draftToolsList", "draftToolDetail", "draftRunInputs", "draftPromotionTestCases",
                    "runDraftButton", "promoteDraftButton", "rejectDraftButton", "draftManageDetails"]
        for name in required:
            assert page.locator(f"#{name}").count() == 1, name
        retired = ["notebookSummary", "notebookStepsSummary", "contractSummary", "memoryPanel",
                   "memorySummary", "memoryBlock", "agentMemoryPanel", "agentMemorySummary", "agentMemoryBlock",
                   "materialFolderUploadInput", "materialUploadFileButton", "materialUploadFolderButton",
                   "executionModeJupyterKernel", "executionModeCondaEnv", "executionModePythonExecutable",
                   "kernelName", "condaEnvName", "pythonExecutable", "refreshDraftToolsButton"]
        for name in retired:
            assert page.locator(f"#{name}").count() == 0, name
        assert page.locator("#scoringSectionTitle").text_content() == "PMML打分测试"
        assert "PMML" in page.locator("#reproducibilitySummary").text_content()
        # The two toolbars now instantiate the same inert document template.
        page.evaluate("""async () => {
          const {mountComposerControls} = await import('/static/js/composer-controls.js');
          mountComposerControls(document);
        }""")
        tooltip = page.locator("#agentAcceptanceModeSelect").get_attribute("title")
        assert "自动模式仅处理低风险节点" in tooltip
        assert "强制业务决策与副作用授权始终需要人工操作" in tooltip
        body_text = page.locator("body").text_content()
        for copy in ("文件路径", "文件上传", "材料目录", "点击或拖拽上传", "暂无任务", "验证任务",
                     "创建任务或从左侧选择已有任务", "核心任务信息", "跟随系统", "模型引擎", "系统设置",
                     "选择后用于 Notebook、验证脚本和工具运行", "留空或填 0 表示不限制",
                     "Notebook 和工具运行使用的 Python 环境",
                     "复核 Agent 产出的工具草稿", "无网时请在外部产出工具后通过插件上传导入",
                     "工具代码", "输入 / 输出契约", "试运行", "转正闸门", "进化沉淀", "Notebook 内存上限",
                     "暂无 PMML 打分证据，完成 PMML 全量评分后展示结果", "暂无报错",
                     "PMML打分、效果稳定性验证，模型压力测试"):
            assert copy in body_text, copy
        for retired_copy in ("环境、模型、记忆与 Runtime", "选择或创建验证任务",
                             "配置本地会话可调用的大模型连接信息",
                             "先创建任务或从左侧选择已有任务", "选择任务后显示核心任务信息",
                             "暂无 Notebook 契约证据", "原始扫描结果", "替你确认全部关键节点"):
            assert retired_copy not in body_text, retired_copy
        assert page.locator("#actionErrorDetail").get_attribute("role") != "alert"
        assert page.locator("#actionErrorDetail").get_attribute("aria-live") != "assertive"
        assert page.locator("#taskHeroDetails #actionErrorDetail").count() == 1
        assert page.locator("#agentConversationPanel #agentComposer").count() == 0
        assert page.locator("#riskMaterialUploadInput").get_attribute("type") == "file"
        assert page.locator("#riskMaterialUploadInput").get_attribute("multiple") is not None
        assert page.locator('input[name="modelAlgorithm"]:checked').count() == 0
        assert page.locator('input[name="runMode"]:checked').count() == 0
        assert page.locator("#runModeAgent").is_enabled()
        for name in ("agentScanLeadMessages", "agentScanBeforeMessages", "agentScanMessages", "agentReportMessages"):
            assert page.locator(f"#{name}").get_attribute("aria-live") == "polite"


def test_pointer_and_keyboard_focus_have_distinct_affordances(visual_browser):
    with visual_page(visual_browser) as page:
        open_create(page)
        page.locator("label:has(#modelName) > span").click()
        page.wait_for_function("() => document.getElementById('modelName').classList.contains('suppress-pointer-focus-ring')")
        assert_style(page, "#modelName", {"outline-style": "none", "box-shadow": "none"})
        page.locator("#modelName").click()
        assert float(style(page, "#modelName", "outline-width")["outline-width"][:-2]) >= 2
        page.locator("#modelName").press("Tab")
        assert page.locator("#validator").evaluate("n=>n===document.activeElement")
        assert float(style(page, "#validator", "outline-width")["outline-width"][:-2]) >= 2


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_composer_mode_hover_and_busy_stop_are_live_states(visual_browser, theme):
    with visual_page(visual_browser, theme=theme, task=True) as page:
        selector = "#agentAcceptanceModeSelect"
        page.locator(selector).select_option("auto_accept")
        page.locator("#platformConfirmDialog").wait_for(state="visible")
        assert "低风险" in page.locator("#platformConfirmMessage").inner_text()
        page.locator("#platformConfirmConfirmButton").click()
        page.locator("#platformConfirmDialog").wait_for(state="hidden")
        _settle(page)
        assert_style(page, "#agentComposer .agent-acceptance-icon-auto", {"opacity": "1"})
        assert_style(page, "#agentComposer .agent-acceptance-icon-default", {"opacity": "0"})
        control_y = [box(page, s)["y"] for s in (selector, "#agentModelSelect", "#agentEffortSelect")]
        assert max(control_y) - min(control_y) <= 1
        assert box(page, selector)["x"] < box(page, "#agentModelSelect")["x"]
        page.locator(selector).select_option("normal")
        assert_style(page, "#agentComposer .agent-acceptance-icon-default", {"opacity": "1"})
        for chip in ("#agentComposer .agent-composer-acceptance", "#agentComposer .agent-composer-model", "#agentComposer .agent-composer-effort"):
            page.mouse.move(2, 2)
            page.locator(chip + " select").evaluate("n=>n.blur()")
            _settle(page)
            rest = style(page, chip, "background-color")
            page.locator(chip).hover()
            _settle(page)
            assert style(page, chip, "background-color") != rest
            page.locator(chip + " select").focus()
            page.mouse.move(2, 2)
            _settle(page)
            assert style(page, chip, "background-color") == rest
        pending = []
        page.route("**/api/tasks/visual-task/agent/messages", lambda route: pending.append(route))
        page.locator("#agentComposerInput").fill("请说明结果")
        page.locator("#sendAgentMessageButton").click()
        page.wait_for_function("() => document.getElementById('sendAgentMessageButton').dataset.agentSendState==='stop'")
        _settle(page)
        assert page.locator("#sendAgentMessageButton").is_enabled()
        assert page.locator("#sendAgentMessageButton").get_attribute("aria-label") == "停止当前 Agent 动作"
        assert page.locator(".agent-send-icon-stop").is_visible()
        assert not page.locator(".agent-send-icon-send").is_visible()
        assert_contrast(page, "#sendAgentMessageButton", minimum=3)
        assert pending
        for route in pending:
            route.fulfill(json={"message": {"id": "visual-response", "role": "assistant", "content": "已说明。"}})


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_validation_evidence_score_bars_scan_tones_and_downloads(visual_browser, theme):
    evidence = {
        "scan": {"artifacts": [], "checks": [
            {"id": "pass", "status": "success", "label": "检查通过", "message": "核验通过"},
            {"id": "warn", "status": "warning", "label": "需要关注", "message": "样本不足"},
            {"id": "fail", "status": "error", "label": "检查失败", "message": "材料不完整"},
        ]},
        "reproducibility": {"summary": {"status": "fail", "mismatch_count": 1, "max_abs_diff": .05}, "sample_size": 2, "seed": 42,
                            "rows": [{"row_index": 1, "score_code_model": .5, "score_submitted_pmml": .55, "abs_diff": .05, "matched": False},
                                     {"row_index": 2, "score_code_model": .6, "score_submitted_pmml": .6, "abs_diff": 0, "matched": True}]},
    }
    task = {"task_type": "validation", "run_mode": "manual", "validation_workflow_version": 1,
            "status": "review_required", "report_available": True}
    with visual_page(visual_browser, theme=theme, task=task, evidence=evidence) as page:
        page.locator(".score-compare-row.mismatched").wait_for(state="visible")
        assert page.locator(".score-precision-bar").count() >= 1
        assert page.locator(".summary-grid .summary-item").count() == 4
        assert_style(page, ".summary-grid", {"overflow-x": "auto", "overflow-y": "hidden", "overscroll-behavior-x": "contain"})
        assert box(page, ".summary-item")["width"] >= 176
        assert box(page, ".score-diff-bar")["width"] > 0
        assert style(page, ".score-compare-row.mismatched", "border-top-color") != style(page, ".score-compare-row.matched", "border-top-color")
        assert page.locator(".preflight-check-item").count() == 3
        assert page.locator(".preflight-check-item.danger .visually-hidden").text_content() == "异常"
        assert page.locator(".preflight-check-item.warning .visually-hidden").text_content() == "提示"
        assert page.locator(".preflight-check-item.success .visually-hidden").text_content() == "通过"
        page.locator("#taskArtifactsToggle").click()
        page.locator("#taskArtifacts .step-action-button.word").wait_for(state="visible")
        for kind in ("word", "excel"):
            selector = f"#taskArtifacts .step-action-button.{kind}"
            assert_contained(page, selector, "#taskArtifacts")
            assert_contrast(page, selector)
            page.locator(selector).hover()
            _settle(page)
            assert_contrast(page, selector)
            assert_style(page, selector, {"box-shadow": "none"})
        assert_style(page, "#taskArtifacts .step-download-actions", {"flex-wrap": "wrap"})


def test_artifact_metric_preview_is_numeric_and_tabular(visual_browser):
    with visual_page(visual_browser, task=True) as page:
        page.evaluate("""async () => {
          const {renderArtifact}=await import('/static/js/v2/artifact_view.js');
          await renderArtifact(document.getElementById('agentMessages'),'metrics:fixture',
             {fetchMetrics:async()=>({AUC:.72,KS:.31})});
        }""")
        assert page.locator(".metrics-preview td").all_inner_texts() == ["0.72", "0.31"]
        assert_style(page, ".metrics-preview", {"font-variant-numeric": "tabular-nums"})
        assert_style(page, ".metrics-preview td", {"text-align": "right"})


def test_failed_plan_retry_controls_are_in_center_and_error_detail_is_compact(visual_browser):
    plan = {"id": "visual-plan", "task_id": "visual-task", "status": "failed", "goal": "合成任务",
            "steps": [{"id": "step-1", "index": 0, "title": "失败步骤", "status": "failed",
                       "tool_ref": {"plugin": "data_ops", "tool": "propose_join"}, "depends_on": [],
                       "inputs": {"dataset_id": "ds-1", "strategy": "left"},
                       "failure_envelope": {"editable_input_schema": {"type": "object", "properties": {
                           "dataset_id": {"type": "string", "default": "ds-1"},
                           "strategy": {"type": "string", "default": "left"}}}, "downstream_reset_steps": []}}]}
    task = {"task_type": "data_join", "run_mode": "manual", "status": "failed",
            "status_message": "执行失败：" + "long error " * 100}
    with visual_page(visual_browser, task=task, task_plan=plan) as page:
        page.locator(".plan-retry-card").wait_for(state="visible")
        assert page.locator("#progressRail .plan-retry-card, #progressRail input, #progressRail textarea").count() == 0
        assert page.locator("#resultWorkspace .plan-retry-card").count() == 1
        assert_style(page, ".plan-retry-card", {"backdrop-filter": "none"})
        retry, workspace = box(page, ".plan-retry-card"), box(page, "#resultWorkspace")
        assert retry["x"] >= workspace["x"]
        assert retry["x"] + retry["width"] <= workspace["x"] + workspace["width"]
        assert "整体替换" in page.locator(".plan-retry-warning").inner_text()
        assert_contrast(page, ".plan-retry-warning")
        assert page.locator(".plan-retry-inputs").input_value().startswith("{")
        assert page.locator(".plan-retry-schema-fields input").count() == 2
        assert all(field.bounding_box()["width"] >= 200 for field in page.locator(".plan-retry-schema-fields input").all())
        page.locator("#taskHeroToggle").click()
        _settle(page)
        detail = page.locator("#actionErrorDetail")
        assert len(detail.inner_text()) <= 200
        assert_style(page, "#actionErrorDetail", {"-webkit-line-clamp": "2"})


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_running_native_validation_uses_status_tone_and_reduced_motion(visual_browser, motion):
    task = {"task_type": "validation", "run_mode": "manual", "status": "running", "active_job_kind": "notebook"}
    with visual_page(visual_browser, task=task, reduced_motion=motion) as page:
        page.locator(".task-pill.run").wait_for(state="visible")
        assert page.locator(".step.running").count() == 1
        assert style(page, ".step.running .step-number", "color")["color"] == "rgb(0, 113, 227)"
        animation = style(page, ".task-pill.run", "animation-name", pseudo="::before")["animation-name"]
        assert (animation == "none") is (motion == "reduce")


def test_manual_vintage_intake_hides_llm_controls(visual_browser):
    message = {"id": "risk-intake", "role": "assistant", "stage": "chat", "content": "请说明分析目标。",
               "metadata": {"risk_analysis_intake": {"phase": "ask_goal"}}, "created_at": "2026-06-30T00:00:00Z"}
    with visual_page(visual_browser, task={"task_type": "vintage", "run_mode": "manual", "status": "created"}, task_messages=[message]) as page:
        page.locator("#agentComposer").wait_for(state="visible")
        assert not page.locator("#agentModelSelect").is_visible()
        assert not page.locator("#agentEffortSelect").is_visible()
        assert not page.locator("#agentAcceptanceModeSelect").is_visible()
        assert page.locator("#agentComposerInput").is_visible()


def test_driver_result_folds_survive_locale_redraw_and_preserve_raw_cells(visual_browser):
    raw_name = '<raw-field data-value="customer">'
    message = {
        "id": "module-result", "role": "assistant", "stage": "chat", "content": "结果已生成。",
        "created_at": "2026-06-30T00:00:00Z",
        "metadata": {"tables": [
            {"title": "特征指标", "columns": ["特征", "IV"], "rows": [[raw_name, "0.0127"], ["second-field", "0.0059"]]},
            {"title": "数据质量", "columns": ["特征", "缺失率"], "rows": [[raw_name, "2.5%"]]},
        ]},
    }
    with visual_page(visual_browser, task=True, task_messages=[message]) as page:
        card = page.locator('[data-result-message-id="module-result"]')
        card.locator(".result-headline").wait_for(state="visible")
        detail = card.locator('[data-fold-key="module-result:1"]')
        assert not detail.evaluate("node => node.open")
        detail.locator(":scope > summary").click()
        assert detail.evaluate("node => node.open")
        raw_cell = detail.locator('td:first-child [translate="no"]').first
        assert raw_cell.inner_text() == raw_name
        assert card.locator("raw-field").count() == 0
        for locale in ("en", "zh"):
            page.evaluate("locale => import('./static/js/i18n.js').then(module => module.setUiLocale(locale))", locale)
            page.wait_for_function("locale => document.documentElement.lang === (locale === 'zh' ? 'zh-CN' : locale)", arg=locale)
            assert detail.evaluate("node => node.open")
            assert raw_cell.inner_text() == raw_name
        detail.locator(":scope > summary").click()
        assert not detail.evaluate("node => node.open")
        page.evaluate("() => import('./static/js/i18n.js').then(module => module.setUiLocale('en'))")
        page.wait_for_function("() => document.documentElement.lang === 'en'")
        assert not detail.evaluate("node => node.open")


def test_task_list_preferences_and_locale_keep_row_focus_and_raw_name(visual_browser):
    task = {
        "task_type": "validation", "run_mode": "manual", "status": "scanned",
        "workflow_status": None, "active_job_kind": None,
        "model_name": "用户名称_原样", "model_version": "", "validator": "用户负责人",
    }
    with visual_page(visual_browser, task=task) as page:
        row = page.locator("#taskList .task-row")
        assert "待继续" in row.get_attribute("aria-label")
        page.evaluate("window.listRowBefore = document.querySelector('#taskList .task-row')")
        page.locator("#sidebarSettings > summary").click()
        page.locator("#settingsSortSelect").select_option("name_asc")
        page.locator("#settingsGroupSelect").select_option("validator")
        assert page.locator(".task-group-title").inner_text() == "用户负责人"
        assert page.evaluate("JSON.parse(localStorage.getItem('marvis_task_list_settings'))") == {
            "sort": "name_asc", "group": "validator", "groupVersion": 2,
        }
        page.locator("#currentTaskTitle").click()
        row.focus()
        for locale, word in (("en", "Awaiting continue"), ("zh", "待继续")):
            page.evaluate("locale => import('./static/js/i18n.js').then(module => module.setUiLocale(locale))", locale)
            page.wait_for_function("word => document.querySelector('#taskList .task-row').getAttribute('aria-label').includes(word)", arg=word)
            assert row.locator(".task-row-name").text_content() == "用户名称_原样"
            assert page.locator(".task-group-title").inner_text() == "用户负责人"
            assert row.evaluate("node => node === window.listRowBefore && node === document.activeElement")

def test_create_scorecard_posts_sampling_only_when_explicit(visual_browser):
    with visual_page(visual_browser) as page:
        open_create(page, "modeling")
        page.locator('.run-mode-card:has(input[value="manual"])').click()
        page.locator('input[name="modelAlgorithm"][value="scorecard"]').check()
        page.fill("#modelName", "Weight example")
        page.fill("#validator", "Reviewer")
        page.fill("#sourceDir", "/synthetic/materials")
        page.select_option("#modelSampleWeightPolicy", "sampling")
        page.fill("#modelSampleWeightCol", "sample_w")
        page.route("**/api/tasks", lambda route: route.fulfill(status=422, json={"detail": "Fixture response"}))
        for policy in ("sampling", "explicit"):
            page.select_option("#modelSampleWeightPolicy", policy)
            with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/tasks")) as sent:
                page.click("#createTaskButton")
            payload = sent.value.post_data_json
            assert payload["sample_weight_col"] == "sample_w"
            if policy == "sampling":
                assert payload["woe_weight_mode"] == "sampling"
            else:
                assert "woe_weight_mode" not in payload


def test_desktop_search_shortcut_and_copy_preserve_the_raw_material_path(visual_browser):
    from playwright.sync_api import expect

    raw_path = "/tmp/MARVIS 合成材料/<验证 02>"
    with visual_page(visual_browser, task={"task_type": "validation", "source_dir": raw_path}) as page:
        search = page.locator("#taskSearchInput")
        mac = page.evaluate("() => /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)")
        page.keyboard.press("Meta+k" if mac else "Control+k")
        expect(search).to_be_focused()
        search.fill("合成检索")
        search.press("Escape")
        expect(search).to_have_value("")
        expect(page.locator("#taskSearchToggle")).to_be_focused()
        copy = page.locator("#taskSnapshot [data-copy]")
        if not copy.is_visible():
            page.locator("#taskHeroToggle").click()
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
        copy.click()
        assert page.evaluate("() => navigator.clipboard.readText()") == raw_path


def test_branding_defaults_after_failure_and_settings_repaint_the_current_theme(visual_browser):
    from playwright.sync_api import expect

    with visual_page(visual_browser, task=True) as page:
        defaults = page.evaluate("async () => (await import('/static/js/state.js')).defaultBranding")
        brand = {"platformName": "本地机构—风控台", "browserTitle": "合成工作台", "primaryColor": "#527380"}
        unavailable = False

        def branding(route):
            if unavailable:
                route.fulfill(status=503, json={"detail": "synthetic unavailable"})
            else:
                route.fulfill(json=brand)

        page.route("**/api/branding", branding)
        page.reload()
        expect(page).to_have_title(brand["browserTitle"])
        expect(page.locator("#platformName b")).to_have_text("本地机构")
        expect(page.locator("#platformName small")).to_have_text("风控台")
        page.locator("#sidebarSettings > summary").click()
        theme = page.locator("#settingsThemeSelect")
        for value in ("dark", "light"):
            theme.select_option(value)
            expect(page.locator("html")).to_have_attribute("data-theme", value)
            expect(theme).to_have_value(value)
        unavailable = True
        page.reload()
        page.wait_for_selector("body:not(.app-booting)")
        expect(page).to_have_title(defaults["browserTitle"])
        expect(page.locator("#brandLogo")).to_have_attribute("src", defaults["logoUrl"])
        assert page.locator("html").evaluate("el => el.style.getPropertyValue('--brand-primary')") == defaults["primaryColor"]
