"""Real Chromium checks for first paint, appearance choices and control names."""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests.test_frontend_playwright_smoke import _serve_smoke_page


pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
                       reason="Set MARVIS_RUN_PLAYWRIGHT_SMOKE=1 to run browser checks."),
]


@pytest.fixture(scope="module")
def theme_browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture(scope="module")
def theme_url():
    with _serve_smoke_page("") as url:
        yield url.replace("/smoke.html", "/")


def _context(browser, url, *, scheme="dark", storage=None):
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    state = {"cookies": [], "origins": [{"origin": origin, "localStorage": [
        {"name": key, "value": value} for key, value in (storage or {}).items()
    ]}]}
    return browser.new_context(viewport={"width": 1440, "height": 1000},
                               color_scheme=scheme, storage_state=state)


def _screenshot(page, tmp_path, name):
    directory = Path(os.environ.get("MARVIS_THEME_ARTIFACT_DIR", tmp_path))
    directory.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(directory / name), full_page=False)


@pytest.mark.parametrize(("name", "scheme", "storage", "expected", "stored"), [
    ("new-dark", "dark", {}, "dark", None),
    ("old-light", "dark", {"marvis_theme": "light"}, "dark", None),
    ("old-dark", "light", {"marvis_theme": "dark"}, "dark", "dark"),
    ("old-system", "dark", {"marvis_theme": "system"}, "dark", "system"),
    ("chosen-light", "dark", {"marvis_theme": "light", "marvis_theme_preference_version": "1"}, "light", "light"),
])
def test_theme_first_frames_are_correct_before_the_application_module(
    theme_browser, theme_url, tmp_path, name, scheme, storage, expected, stored,
):
    with _context(theme_browser, theme_url, scheme=scheme, storage=storage) as context:
        page = context.new_page()
        errors = []
        console_messages = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: console_messages.append((message.type, message.text, message.location))
                if message.type in {"error", "warning"} else None)
        # The actual document and styles must choose the right theme even if
        # the large application module has not executed yet.
        page.route("**/static/app.js*", lambda route: route.fulfill(
            status=200, content_type="text/javascript", body="",
        ))
        page.add_init_script("""window.themeFrames = [];
          requestAnimationFrame(function sample() {
            if (document.body) window.themeFrames.push({
              root: document.documentElement.dataset.theme,
              body: document.body.dataset.theme,
              background: getComputedStyle(document.body).backgroundColor,
            });
            if (window.themeFrames.length < 4) requestAnimationFrame(sample);
            else document.documentElement.dataset.themeFramesReady = "true";
          });""")
        page.goto(theme_url, wait_until="domcontentloaded")
        page.locator('html[data-theme-frames-ready="true"]').wait_for(state="attached")
        frames = page.evaluate("window.themeFrames")
        assert frames and all(frame["root"] == frame["body"] == expected for frame in frames)
        expected_color = "rgb(24, 24, 24)" if expected == "dark" else "rgb(255, 255, 255)"
        assert all(frame["background"] == expected_color for frame in frames)
        assert page.locator("#appThemeColor").get_attribute("content") == ("#181818" if expected == "dark" else "#ffffff")
        assert page.evaluate("localStorage.getItem('marvis_theme')") == stored
        assert page.evaluate("localStorage.getItem('marvis_theme_preference_version')") == "1"
        assert not errors
        assert not console_messages
        _screenshot(page, tmp_path, f"first-paint-{name}.png")


def test_actual_appearance_selector_follows_os_until_user_locks_a_theme(theme_browser, theme_url, tmp_path):
    expect = pytest.importorskip("playwright.sync_api").expect
    with _context(theme_browser, theme_url) as context:
        page = context.new_page()
        errors = []
        console_messages = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: console_messages.append((message.type, message.text, message.location))
                if message.type in {"error", "warning"} else None)
        page.goto(theme_url, wait_until="domcontentloaded")
        page.wait_for_function("!document.body.classList.contains('app-booting')")
        assert "MARVIS" in page.title()
        assert page.url == theme_url
        assert page.locator("#homeComposerInput").is_visible()
        assert page.locator("vite-error-overlay, nextjs-portal").count() == 0
        expect(page.locator("body")).to_have_attribute("data-theme", "dark")
        expect(page.locator("#settingsThemeSelect")).to_have_value("system")
        assert page.evaluate("localStorage.getItem('marvis_theme')") is None
        _screenshot(page, tmp_path, "system-dark.png")
        page.emulate_media(color_scheme="light")
        expect(page.locator("body")).to_have_attribute("data-theme", "light")
        page.emulate_media(color_scheme="dark")
        expect(page.locator("body")).to_have_attribute("data-theme", "dark")
        assert page.evaluate("localStorage.getItem('marvis_theme')") is None

        page.locator("#sidebarSettings > summary").click()
        page.locator("#settingsThemeSelect").select_option("light")
        expect(page.locator("body")).to_have_attribute("data-theme", "light")
        assert page.evaluate("localStorage.getItem('marvis_theme')") == "light"
        page.emulate_media(color_scheme="light")
        page.emulate_media(color_scheme="dark")
        expect(page.locator("body")).to_have_attribute("data-theme", "light")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("!document.body.classList.contains('app-booting')")
        expect(page.locator("body")).to_have_attribute("data-theme", "light")
        expect(page.locator("#settingsThemeSelect")).to_have_value("light")
        _screenshot(page, tmp_path, "chosen-light-on-dark-os.png")

        page.locator("#sidebarSettings > summary").click()
        page.locator("#settingsThemeSelect").select_option("system")
        expect(page.locator("body")).to_have_attribute("data-theme", "dark")
        page.emulate_media(color_scheme="light")
        expect(page.locator("body")).to_have_attribute("data-theme", "light")
        assert page.evaluate("localStorage.getItem('marvis_theme')") == "system"
        assert not errors
        # This read-only UI fixture deliberately has no production principal.
        assert not [message for message in console_messages if not (
            message[2].get("url", "").endswith("/api/production-governance/me") and "403" in message[1]
        )]


def test_ten_listed_controls_have_translatable_names_in_the_real_document(theme_browser, theme_url):
    expect = pytest.importorskip("playwright.sync_api").expect
    names = {
        "#agentComposerInput": ("输入执行步骤或问题", "Enter a step or a question"),
        "#materialUploadInput": ("上传任务材料", "Upload task materials"),
        "#riskMaterialUploadInput": ("上传风险分析材料", "Upload risk analysis materials"),
        "#homeComposerRoleFileInput": ("选择材料文件", "Choose material files"),
        "#modelSampleWeightCol": ("样本权重列", "Sample weight column"),
        "#modelOotKsMin": ("最低 OOT KS", "Minimum OOT KS"),
        "#createTaskTier": ("能力档位", "Capability tiers"),
        '[data-capability-field="mode"]': ("安装模式", "Install mode"),
        '[data-capability-field="kind"]': ("能力类型", "Capability type"),
        '[data-capability-field="target"]': ("安装目标", "Installation target"),
    }
    with _context(theme_browser, theme_url) as context:
        page = context.new_page()
        page.goto(theme_url, wait_until="domcontentloaded")
        page.locator("body:not(.app-booting)").wait_for()
        page.locator("#sidebarSettings > summary").click()
        page.locator("#openGovernanceSettingsButton").click()
        page.locator("#governanceManagementGroup > summary").click()
        page.locator('[data-governance-panel="signed-capabilities"]').click()
        expect(page.locator('[data-capability-field="mode"]')).to_be_visible()
        page.locator("#closeGovernanceSettingsButton").click()
        for selector, (chinese, _) in names.items():
            expect(page.locator(selector)).to_have_attribute("aria-label", chinese)
        page.locator("#sidebarSettings > summary").click()
        page.locator('[data-ui-locale-option="en"]').click()
        for selector, (_, english) in names.items():
            expect(page.locator(selector)).to_have_attribute("aria-label", english)
        page.locator('[data-ui-locale-option="zh"]').click()
        for selector, (chinese, _) in names.items():
            expect(page.locator(selector)).to_have_attribute("aria-label", chinese)
