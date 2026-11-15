"""The actual workbench renders historical synthetic modeling evidence safely."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import pytest

from marvis.agent.presenters.table_presentation import present_tables
from tests.frontend_visual_contracts import visual_page

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable typed result workbench acceptance.",
)]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_historical_modeling_cells_copy_download_and_locale(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    raw = json.loads((Path(__file__).parent / "fixtures/u1_modeling_tables.json").read_text())["tables"]
    evidence = copy.deepcopy(raw)
    for table in evidence:
        for row in table["rows"]:
            for index, value in enumerate(row):
                if isinstance(value, str) and value.startswith("/synthetic-workspace/"):
                    path = tmp_path / value.removeprefix("/synthetic-workspace/")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"synthetic report contents\n")
                    row[index] = str(path)
    before = copy.deepcopy(evidence)
    tables = present_tables(evidence, workspace=tmp_path, task_id="visual-task")
    assert evidence == before
    tables.append({
        "title": "原始分组", "columns": ["status", "高"], "rows": [["failed", "低"]],
        "presentation": {"version": 1, "columns": ["status", "高"], "raw_headers": [0, 1],
                         "cells": [[{"type": "text"}, {"type": "text"}]], "summary": []},
    })
    messages = [{
        "id": "typed-evidence", "task_id": "visual-task", "role": "assistant", "stage": "chat",
        "content": "", "created_at": "2026-06-30T00:00:01Z",
        "metadata": {"kind": "result", "step_id": "post_training_action", "plan_id": "plan-real-smoke", "tables": tables},
    }]
    artifacts = Path(os.environ.get("MARVIS_U1_ARTIFACTS", str(tmp_path / "browser")))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, theme=theme, task=True, reduced_motion="reduce", task_messages=messages) as page:
                page.context.grant_permissions(["clipboard-read", "clipboard-write"])
                page.wait_for_function('() => (document.querySelector(\'[data-result-message-id="typed-evidence"]\') !== null)')
                for detail in page.locator("details.result-table-more").all():
                    if detail.get_attribute("open") is None:
                        detail.locator(":scope > summary").click()
                root = page.locator('[data-result-message-id="typed-evidence"]')
                violations = root.evaluate(r"""root => {
                  const text=root.innerText;
                  const hashes=[...root.querySelectorAll('td,dd')].filter(cell=>
                    /[a-f0-9]{32,}/i.test(cell.innerText) && !cell.querySelector('[data-result-copy]'));
                  return {dict:/\{\s*['"]/.test(text),decimal:/\d+\.\d{7,}/.test(text),
                    path:/(^|\s)\/[A-Za-z]/m.test(text),hashes:hashes.map(cell=>cell.innerText)};
                }""")
                assert violations == {"dict": False, "decimal": False, "path": False, "hashes": []}, violations
                expect(root.locator(".cell-champion")).to_have_count(1)
                expect(root.locator('.result-tag[data-tone="bad"]')).to_have_count(1)
                expect(root.get_by_text("export_pmml", exact=True)).to_have_count(0)
                params = root.locator(".workflow-data-widget").filter(has=page.get_by_text("最优超参", exact=True))
                expect(params.locator(".result-field > dd > .result-cell-values")).to_have_count(6)
                widths = params.locator(".result-field").evaluate_all("rows=>rows.map(n=>n.getBoundingClientRect().width)")
                assert min(widths) > 500, widths
                geometry = params.evaluate("""node => {
                  const selectors=['.workflow-widget-body','.workflow-widget-scroll','.result-field-list','.result-field','.result-cell-values'];
                  const result=Object.fromEntries(selectors.map(s=>{const n=node.querySelector(s);const b=n.getBoundingClientRect();return [s,{width:b.width,scroll:n.scrollWidth,client:n.clientWidth}]}));
                  result.ancestors=[];for(let p=node;p;p=p.parentElement)result.ancestors.push({class:p.className,id:p.id,width:p.getBoundingClientRect().width,display:getComputedStyle(p).display});return result;
                }""")
                (artifacts / f"typed-geometry-{theme}.json").write_text(json.dumps(geometry, indent=2))
                assert geometry[".workflow-widget-scroll"]["scroll"] <= geometry[".workflow-widget-scroll"]["client"] + 1, geometry
                assert params.bounding_box()["width"] <= root.bounding_box()["width"] + 1, geometry
                params.evaluate("node=>{const root=document.getElementById('resultScrollContent');root.scrollTop+=node.getBoundingClientRect().top-root.getBoundingClientRect().top-140;}")
                page.screenshot(path=str(artifacts / f"typed-parameters-{theme}.png"))
                copy_button = root.locator('.cell-identifier [data-result-copy]').first
                full_id = copy_button.get_attribute("data-result-copy")
                copy_button.click()
                assert page.evaluate("navigator.clipboard.readText()") == full_id
                expect(copy_button.locator("..").locator('[role="status"]')).to_have_text("已复制")
                requests = []
                page.evaluate("document.body.dataset.marvisLocalToken='fixture-download-token'")

                def download(route):
                    requests.append(route.request.headers)
                    route.fulfill(status=200, content_type="text/plain", body="verified synthetic report\n")

                page.route("**/api/artifacts/tasks/visual-task/**", download)
                link = root.locator("[data-result-file-download]").first
                with page.expect_download() as got:
                    link.click()
                assert Path(got.value.path()).read_text() == "verified synthetic report\n"
                assert got.value.suggested_filename == link.get_attribute("download")
                assert len(requests) == 1 and requests[0].get("x-marvis-token") == "fixture-download-token"
                raw_group = root.locator(".workflow-data-widget").filter(has=page.get_by_text("原始分组", exact=True))
                expect(raw_group.locator("th").nth(1)).to_have_text("高")
                page.evaluate("async()=>{ const m=await import('/static/js/i18n.js'); await m.setUiLocale('en'); }")
                root.locator('.cell-identifier [data-result-copy]').first.click()
                expect(root.get_by_text("Copied", exact=True)).to_be_visible()
                expect(root.get_by_text("Export PMML", exact=True)).to_be_visible()
                expect(raw_group.locator("th").nth(1)).to_have_text("高")
                expect(raw_group.locator("td").nth(0)).to_have_text("failed")
                expect(raw_group.locator("td").nth(1)).to_have_text("低")
                page.screenshot(path=str(artifacts / f"typed-delivery-{theme}-en.png"))
                page.evaluate("async()=>{ const m=await import('/static/js/i18n.js'); await m.setUiLocale('zh'); }")
                root.locator('.cell-identifier [data-result-copy]').first.click()
                expect(root.get_by_text("已复制", exact=True)).to_be_visible()
                expect(raw_group.locator("td").nth(1)).to_have_text("低")
                (artifacts / f"typed-results-{theme}.json").write_text(json.dumps({
                    "violations": violations, "wide_field_widths": widths,
                    "copy_matches": True, "download_count": len(requests), "locale_roundtrip": True,
                }, ensure_ascii=False, indent=2) + "\n")
        finally:
            browser.close()
