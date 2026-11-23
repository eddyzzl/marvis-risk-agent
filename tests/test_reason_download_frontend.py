"""Reason evidence remains a distinct, directly downloadable conversation delivery."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
from urllib.parse import parse_qs, urlparse

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _node(source):
    result = subprocess.run(
        ["node", "--input-type=module", "-e", "import assert from 'node:assert/strict';\n" + source],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_reason_only_and_mixed_deliveries_keep_distinct_labels_and_hash_urls():
    _node(r"""
import {renderReportDownloadCard} from './marvis/static/js/report-download-card.js';
const hash='a'.repeat(64);
const downloads=['JSON 证据','CSV','Excel'].map((detail_label,index)=>({
  label:'下载逐户原因码',detail_label,content_hash:hash,
  download_url:`/api/tasks/task-A/task-artifacts/opaque-${index}/download?expected_content_hash=${hash}`,
}));
const message={id:'reason-message',metadata:{reason_downloads:downloads}};
const only=renderReportDownloadCard(message);
assert.equal((only.match(/data-agent-reason-download /g)||[]).length,3);
assert.equal((only.match(/ download>下载<\/a>/g)||[]).length,3);
assert.ok(only.includes('<strong>逐户原因码</strong>'));
assert.equal(only.includes('分析报告'),false);
assert.equal(only.includes('Agent 建议'),false);
for(const [index,item] of downloads.entries()) {
  assert.ok(only.includes(`>${item.detail_label}</span>`));
  const href=/href="([^"]+)"/.exec(only.split('data-agent-reason-download')[index+1])[1];
  const url=new URL(href,'https://local.test/mounted/');
  assert.equal(url.pathname,`/mounted/api/tasks/task-A/task-artifacts/opaque-${index}/download`);
  assert.equal(url.searchParams.get('expected_content_hash'),hash);
}
const mixed=renderReportDownloadCard({...message,metadata:{...message.metadata,
  report_download:{label:'下载模型开发报告',download_url:'/api/tasks/task-A/driver-report/download'},
}});
assert.equal((mixed.match(/data-agent-report-download /g)||[]).length,1);
assert.equal((mixed.match(/data-agent-reason-download /g)||[]).length,3);
assert.ok(mixed.indexOf('分析报告已生成')<mixed.indexOf('<strong>逐户原因码</strong>'));
assert.equal(mixed.includes('已生成 4 份分析报告'),false);
""")


def test_reason_links_reject_unsafe_urls_and_escape_labels_without_row_prose():
    _node(r"""
import {renderReportDownloadCard} from './marvis/static/js/report-download-card.js';
import {renderReasonDownloadCard} from './marvis/static/js/reason-download-card.js';
const render=reason_downloads=>renderReportDownloadCard({id:'" onmouseover="bad',metadata:{
  reason_downloads,rows:[{customer:'private-customer',reason:'private-row-reason'}],
}});
for(const value of [undefined,null,{},'not-an-array',[],[
  {download_url:'https://outside.test/api/tasks/task/file'},
  {download_url:'//outside.test/api/tasks/task/file'},
  {download_url:'javascript:alert(1)'},
  {download_url:'/api/tasks/../../settings'},
  {download_url:'/api/tasks/task/file\\escape'},
]]) assert.equal(render(value),'');
const html=render([{detail_label:'<img src=x onerror="bad">',download_url:'/api/tasks/t/task-artifacts/a/download?expected_content_hash='+'b'.repeat(64)}]);
assert.ok(html.includes('&lt;img'));
assert.equal(html.includes('<img'),false);
assert.equal(html.includes('private-customer'),false);
assert.equal(html.includes('private-row-reason'),false);
assert.equal(html.includes('id="reason-download-"'),false);
const fallback=renderReasonDownloadCard({metadata:{reason_downloads:[{label:'下载 CSV',label_is_system:true,download_url:'/api/tasks/t/task-artifacts/a/download'}]}});
assert.ok(fallback.includes('>CSV</span>'));
""")


def test_reason_system_labels_translate_without_touching_user_labels_or_filenames():
    _node(r"""
import {renderReasonDownloadCard} from './marvis/static/js/reason-download-card.js';
import {__setI18nStateForTests} from './marvis/static/js/i18n.js';
import {EN_UI} from './marvis/static/js/i18n-en.js';
__setI18nStateForTests({locale:'en',entries:EN_UI});
const href='/api/tasks/t/task-artifacts/a/download?expected_content_hash='+'a'.repeat(64);
const render=item=>renderReasonDownloadCard({metadata:{reason_downloads:[{download_url:href,...item}]}});
assert.ok(render({detail_label:'原因码证据 JSON',label_is_system:true}).includes('>Reason code evidence JSON</span>'));
assert.ok(render({detail_label:'实验 2 · 评分与原因码 Excel',label_is_system:true}).includes('>Experiment 2 · Scores and reason codes Excel</span>'));
for(const value of ['通过','逐户原因码','下载用户文件.csv']) {
  const html=render({detail_label:value});
  assert.ok(html.includes(`translate="no">${value}</span>`));
  assert.ok(html.includes(`title="${value}"`));
}
assert.ok(render({}).includes('>Reason code attachment</span>'));
__setI18nStateForTests({locale:'zh'});
assert.ok(render({detail_label:'原因码证据 JSON',label_is_system:true}).includes('>原因码证据 JSON</span>'));
""")


def test_reason_deliveries_are_not_deduplicated_and_update_receipt_revision():
    _node(r"""
import {createAgentMessageDisplay} from './marvis/static/js/agent-message-display.js';
import {createTaskSession} from './marvis/static/js/task-session.js';
import {conversationResultFoldModels} from './marvis/static/js/conversation-result-folds.js';
const first={id:'reason',role:'assistant',stage:'chat',content:'已完成',metadata:{reason_downloads:[
  {label:'JSON 证据',download_url:'/api/tasks/t/task-artifacts/a/download?expected_content_hash='+'a'.repeat(64)},
]}};
assert.equal(createAgentMessageDisplay().project([first,{...first,id:'another'}]).length,2);
const session=createTaskSession();session.selectTask({id:'t'});
const receive=message=>session.replaceMessages(session.requests.capture(),[message]);
receive(first);const original=session.messages[0],revision=session.messageRevision(original);
receive(first);assert.equal(session.messages[0],original);
receive({...first,metadata:{reason_downloads:[{...first.metadata.reason_downloads[0],
  download_url:'/api/tasks/t/task-artifacts/a/download?expected_content_hash='+'b'.repeat(64),
}]}});
assert.notEqual(session.messageRevision(session.messages[0]).presentation,revision.presentation);
const older={id:'old',role:'assistant',metadata:{tables:[{title:'指标',rows:[[1]]}]}};
const models=conversationResultFoldModels([older,{...first,content:''}],{stepStatus:()=> 'done'});
assert.equal(models.get('old').keepOpen,false);
assert.equal(models.has('reason'),false); // Download siblings stay outside table disclosures.
""")


@pytest.mark.e2e
@pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable real Chromium reason-download checks.",
)
@pytest.mark.parametrize(("prefix", "with_report", "run_mode"), [
    ("/", False, "manual"), ("/mounted/", True, "manual"), ("/", False, "agent"),
])
def test_shipped_conversation_downloads_reason_files_with_expected_hash(
    tmp_path, monkeypatch, prefix, with_report, run_mode,
):
    from tests.test_frontend_playwright_smoke import (
        _real_modeling_task, _serve_smoke_page, _SmokeHandler,
    )

    playwright = pytest.importorskip("playwright.sync_api")
    task = {**_real_modeling_task(), "status": "succeeded", "run_mode": run_mode}
    digest = "a" * 64
    attachments = [("原因码证据 JSON", "reasons.json"), ("评分与原因码 CSV", "reasons.csv"), ("评分与原因码 Excel", "reasons.xlsx")]
    if run_mode == "agent":
        attachments[0] = ("实验 2 · 原因码证据 JSON", "reasons.json")
        attachments[2] = ("通过.xlsx", "reasons.xlsx")
    metadata = {"kind": "result", "plan_id": "reason-plan", "step_id": "score", "reason_downloads": [
        {"label": f"下载{label}", "detail_label": label, "content_hash": digest,
         "label_is_system": run_mode != "agent" or index != 2,
         "download_url": f"/api/tasks/{task['id']}/task-artifacts/opaque-{index}/download?expected_content_hash={digest}"}
        for index, (label, _) in enumerate(attachments)
    ]}
    if with_report:
        metadata["report_download"] = {
            "label": "下载模型开发报告",
            "download_url": f"/api/tasks/{task['id']}/driver-report/download",
        }
    # No prose or table may be needed to keep this result message visible.
    messages = [{"id": "reasons", "role": "assistant", "content": "", "metadata": metadata}]
    plan = {"id": "reason-plan", "status": "done", "task_id": task["id"], "steps": [
        {"id": "score", "index": 0, "phase": "评分", "title": "生成逐户原因码", "status": "done",
         "tool_ref": {"plugin": "modeling", "tool": "score_dataset"}},
    ]}
    requests = []

    class ReasonHandler(_SmokeHandler):
        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if "/task-artifacts/opaque-" not in parsed.path or not parsed.path.endswith("/download"):
                return super().do_GET()
            assert parse_qs(parsed.query) == {"expected_content_hash": [digest]}
            index = int(parsed.path.split("/opaque-", 1)[1].split("/", 1)[0])
            requests.append(self.path)
            body = b"synthetic reason evidence"
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{attachments[index][1]}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    monkeypatch.setattr("tests.test_frontend_playwright_smoke._SmokeHandler", ReasonHandler)
    with _serve_smoke_page("", tasks=[task], messages_by_task={task["id"]: messages},
                           plans_by_task={task["id"]: [plan]}) as address, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            origin = address.rsplit("/", 1)[0]
            if prefix != "/":
                page.route("**/mounted/**", lambda route: route.fulfill(
                    response=route.fetch(url=route.request.url.replace(origin + prefix, origin + "/", 1)),
                ))

            def api(route):
                original_path = urlparse(route.request.url).path
                path = original_path.removeprefix("/mounted")
                if "/task-artifacts/" in path and path.endswith("/download"):
                    route.continue_()
                elif path in {"/api/branding", "/api/tasks", "/api/settings/llm",
                              "/api/settings/execution-environment/options", "/api/settings/memory-policy"} \
                        or path.endswith(("/agent/messages", "/plans", "/evidence", "/report-fields")):
                    if original_path != path:
                        route.fulfill(response=route.fetch(url=origin + path))
                    else:
                        route.continue_()
                else:
                    route.fulfill(json={})

            page.route("**/api/**", api)
            page.add_init_script("localStorage.setItem('marvis_ui_locale','zh');")
            page.goto(origin + prefix + "?task=" + task["id"])
            page.wait_for_selector("body:not(.app-booting)")
            card = page.locator(".reason-result-download")
            try:
                card.wait_for(state="visible")
            except playwright.TimeoutError:
                pytest.fail(f"Reason card missing: {errors}; page: {page.locator('body').inner_text()[:2500]}")
            assert page.url.startswith(origin + prefix)
            assert "MARVIS" in page.title()
            assert card.locator("strong").inner_text() == "逐户原因码"
            assert "分析报告" not in card.inner_text()
            assert card.locator("xpath=ancestor::details").count() == 0
            assert page.locator("[data-agent-report-download]").count() == int(with_report)
            if run_mode == "agent":
                page.locator('[data-thread-filter="results"]').click()
                assert card.is_visible()
                assert card.locator('xpath=ancestor::article[@data-agent-result="true"]').count() == 1
            buttons = card.locator("[data-agent-reason-download]")
            assert buttons.count() == 3
            for index, (label, filename) in enumerate(attachments):
                assert label in card.locator(".report-result-download-item").nth(index).inner_text()
                with page.expect_download() as download:
                    buttons.nth(index).click()
                assert download.value.suggested_filename == filename
                assert download.value.failure() is None
                assert urlparse(download.value.url).path.startswith(prefix + "api/tasks/")
                assert parse_qs(urlparse(download.value.url).query) == {"expected_content_hash": [digest]}
            assert len(requests) == 3
            if run_mode == "agent":
                from tests.test_frontend_ui_language_browser import _set_locale

                original_hrefs = buttons.evaluate_all("nodes=>nodes.map(node=>node.getAttribute('href'))")
                _set_locale(page, "en")
                page.wait_for_function("() => document.querySelector('.reason-result-download strong')?.textContent === 'Per-account reason codes'")
                page.wait_for_function("() => document.querySelector('.reason-result-download .report-result-download-item span')?.textContent === 'Experiment 2 · Reason code evidence JSON'")
                labels = card.locator(".report-result-download-item > span")
                assert labels.all_text_contents() == [
                    "Experiment 2 · Reason code evidence JSON", "Scores and reason codes CSV", "通过.xlsx",
                ]
                assert labels.nth(2).get_attribute("title") == "通过.xlsx"
                assert labels.nth(2).get_attribute("translate") == "no"
                assert buttons.all_text_contents() == ["Download"] * 3
                _set_locale(page, "zh")
                page.wait_for_function("() => document.querySelector('.reason-result-download strong')?.textContent === '逐户原因码'")
                page.wait_for_function("() => document.querySelector('.reason-result-download .report-result-download-item span')?.textContent === '实验 2 · 原因码证据 JSON'")
                assert labels.all_text_contents() == [label for label, _ in attachments]
                assert buttons.evaluate_all("nodes=>nodes.map(node=>node.getAttribute('href'))") == original_hrefs
            screenshot_dir = Path(os.environ.get("MARVIS_REASON_DOWNLOAD_ARTIFACTS", str(tmp_path)))
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            screenshot = f"reason-download-{run_mode}-{'mixed' if with_report else 'only'}.png"
            page.screenshot(path=str(screenshot_dir / screenshot))
            assert not page.locator("vite-error-overlay, nextjs-portal, webpack-dev-server-client-overlay").count()
            assert errors == []
        finally:
            browser.close()
