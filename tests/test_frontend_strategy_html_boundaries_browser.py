"""Real asset stability panel preserves data and API downloads under workbench CSP."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.static_stylesheets import browser_stylesheet_hrefs
from tests.test_frontend_playwright_smoke import ROOT, _serve_smoke_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable Chromium strategy HTML boundary check.",
)]


def _html():
    styles = "\n".join(
        f'<link rel="stylesheet" href="/{urlparse(href).path}">'
        for href in browser_stylesheet_hrefs(ROOT / "marvis/static")
    )
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<base href="/proxy/8877/"><title>MARVIS strategy HTML boundary acceptance</title>
<link rel="icon" href="data:,">__STYLES__
<style>body{padding:24px;overflow:auto}main{max-width:1320px;margin:auto;display:grid;gap:20px}
section{padding:16px;border:1px solid var(--border);border-radius:12px;overflow-wrap:anywhere}
label{display:grid;gap:6px;margin:12px 0}select{max-width:100%}td{padding:8px}h1{font-size:22px}</style>
</head><body data-theme="light"><main id="root"><h1>独立候选证据</h1>
<section id="safe-panel"></section><section id="blocked-panel"></section></main>
<script type="module">
import {mountStrategyAssetStabilityPanel} from '/marvis/static/js/v2/strategy_asset_stability_panel.js';
mountStrategyAssetStabilityPanel(document.getElementById('safe-panel'),'safe-task');
mountStrategyAssetStabilityPanel(document.getElementById('blocked-panel'),'blocked-task');
</script></body></html>""".replace("__STYLES__", styles)


def test_strategy_asset_mount_filters_download_urls_and_keeps_counts_as_text(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    artifacts = Path(os.environ.get("MARVIS_F10_STRATEGY_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    attack = '"><img data-f10-injected src=x onerror="window.__injected=1"> &'
    requests, errors, console_errors = [], [], []

    def respond(route):
        request = route.request
        parsed = urlparse(request.url)
        path = parsed.path
        requests.append({"path": path, "method": request.method})
        task = path.split("/api/tasks/", 1)[1].split("/", 1)[0]
        safe_url = f"/api/tasks/{task}/task-artifacts/art/download?expected_content_hash=hash&preview=1"
        if path.endswith("/download"):
            route.fulfill(status=200, body='{"synthetic_evidence":true}', headers={
                "Content-Type": "application/json",
                "Content-Disposition": 'attachment; filename="synthetic-evidence.json"',
            })
            return
        if path.endswith("/freeze"):
            assert request.post_data_json == {
                "source_ref": {"asset_id": "source"},
                "sample_design_ref": {"expected_sample_design_id": "sample"},
                "partitions": ["validation", "oot"],
            }
            payload = {"ref": {"stability_id": "frozen"}}
        elif path.endswith("/measure"):
            payload = {
                "ref": {"stability_id": "measured"},
                "evidence": {"baseline": {"sample_count": 10}, "partitions": [{
                    "partition": "validation", "psi_vs_development": 0.125,
                    "small_sample": False, "buckets": [{
                        "bucket_id": "b1", "count": attack, "share": 0.2, "bad_rate": 0.04,
                    }],
                }]},
                "artifacts": [{"url": safe_url if task == "safe-task" else "javascript:window.__injected=1"}],
            }
        elif path.endswith("/report-proposal"):
            payload = {"proposal": "exact"}
        elif path.endswith("/report"):
            payload = {"artifacts": [
                {"format": "JSON", "download_url": safe_url},
                {"format": "Markdown", "url": "javascript:window.__injected=1"},
                {"format": "Excel", "url": "/api/tasks/../../admin"},
                {"format": "Word", "url": "https://evil.invalid/api/tasks/x"},
            ]}
        else:
            payload = {
                "sources": [{"source_kind": "complete_tree", "ref": {"asset_id": "source"}}],
                "samples": [{"ref": {"expected_sample_design_id": "sample"}, "counts": {
                    "development": attack, "validation": attack, "oot": attack,
                }}],
                "evidence": [{"kind": "strategy_asset_independent_stability_json",
                              "ref": {"artifact_id": "catalogue", "artifact_content_hash": "hash", "stability_id": "existing"},
                              "evidence": {"freeze": {"source_kind": "complete_tree"}}}],
            }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))

    with _serve_smoke_page(_html()) as address, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
            page.add_init_script("""window.cspViolations=[];
              document.addEventListener('securitypolicyviolation', event => {
                window.cspViolations.push({directive:event.effectiveDirective,blocked:event.blockedURI});
              });""")
            page.route("**/proxy/8877/api/tasks/**", respond)
            response = page.goto(address)
            assert response is not None
            assert "script-src 'self' 'nonce-" in response.headers["content-security-policy"]
            expect(page).to_have_title("MARVIS strategy HTML boundary acceptance")
            for panel_id, task in [("safe-panel", "safe-task"), ("blocked-panel", "blocked-task")]:
                panel = page.locator("#" + panel_id)
                panel.locator("summary").first.click()
                sample = panel.locator("[data-asset-sample]")
                expect(sample.locator("option")).to_have_count(2)
                assert attack in sample.locator("option").nth(1).text_content()
                panel.locator("[data-asset-source]").select_option("0")
                sample.select_option("0")
                panel.locator("[data-asset-freeze]").click()
                expect(panel.locator("[data-asset-measure]")).to_be_enabled()
                panel.locator("[data-asset-measure]").click()
                result = panel.locator("[data-asset-results]")
                expect(result.locator("tbody td").nth(2)).to_have_text(attack)
                expect(result.locator("tbody td").nth(3)).to_have_text("20.00%")
                expect(result.locator("tbody td").nth(5)).to_have_text("0.125000")
                if task == "safe-task":
                    download = result.locator("a")
                    expected = f"api/tasks/{task}/task-artifacts/art/download?expected_content_hash=hash&preview=1"
                    expect(download).to_have_attribute("href", expected)
                    assert urlparse(download.evaluate("node => node.href")).path.startswith("/proxy/8877/api/tasks/")
                    with page.expect_download() as pending:
                        download.click()
                    assert pending.value.suggested_filename == "synthetic-evidence.json"
                else:
                    expect(result.locator("a")).to_have_count(0)
                    expect(result).to_contain_text("确切证据不可下载")
                panel.locator("[data-asset-report]").click()
                report = result.locator("p").last
                expect(report).to_contain_text("JSON · Markdown · Excel · Word")
                expect(report.locator("a")).to_have_count(1)
                expect(report.locator("span")).to_have_count(3)
            state = page.evaluate("""() => {
              const root=document.querySelector('#root');
              return {
                injectedElements:root.querySelectorAll('img,svg,script,[data-f10-injected]').length,
                eventAttributes:[...root.querySelectorAll('*')].flatMap(node=>[...node.attributes]
                  .filter(attr=>attr.name.startsWith('on')).map(attr=>attr.name)),
                untrustedScriptExecuted:window.__injected===1,
                cspViolations:window.cspViolations,
                hrefs:[...root.querySelectorAll('a')].map(node=>({raw:node.getAttribute('href'),resolved:node.href})),
              };
            }""")
            assert state["injectedElements"] == 0
            assert state["eventAttributes"] == []
            assert state["untrustedScriptExecuted"] is False
            assert state["cspViolations"] == []
            assert all(item["raw"].startswith("api/tasks/") for item in state["hrefs"])
            assert all(urlparse(item["resolved"]).path.startswith("/proxy/8877/api/tasks/") for item in state["hrefs"])
            assert any(item["path"].endswith("/download") for item in requests)
            assert not errors and not console_errors, {"page": errors, "console": console_errors}
            page.screenshot(path=str(artifacts / "strategy-asset-boundaries.png"), full_page=True, animations="disabled")
            (artifacts / "acceptance.json").write_text(json.dumps({
                "carrier": "Actual mountStrategyAssetStabilityPanel under workbench CSP with synthetic HTTP responses",
                "url": address, "viewport": {"width": 1440, "height": 1000},
                "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in [
                    "marvis/static/js/v2/strategy_asset_stability_panel.js", "marvis/static/js/url-safety.js",
                ]},
                "page_errors": errors, "console_errors": console_errors, "requests": requests, **state,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            browser.close()
