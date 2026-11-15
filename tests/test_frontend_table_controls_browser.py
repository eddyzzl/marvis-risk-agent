"""Table controls are proportionate to actual evidence and preserve row identity."""

import json
import os
from pathlib import Path

import pytest

from tests.frontend_visual_contracts import visual_page


pytestmark = [pytest.mark.e2e, pytest.mark.skipif(
    os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
    reason="Enable desktop table interaction acceptance.",
)]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_table_filter_threshold_scroll_and_plain_columns(tmp_path, theme):
    from playwright.sync_api import expect, sync_playwright

    headers = ["客户标识", *[f"审核意见完整字段{column}" for column in range(1, 10)]]
    messages = [{
        "id": f"table-{count}", "task_id": "visual-task", "role": "assistant", "stage": "chat",
        "content": "", "created_at": f"2026-06-30T00:00:{index:02}Z",
        "metadata": {"kind": "result", "tables": [{
            "title": f"风险列表 {count}", "columns": headers,
            "rows": [[f"记录{row:03}", *["等待业务复核" for _ in range(9)]] for row in range(count)],
        }]},
    } for index, count in enumerate((19, 20, 21))]
    messages.append({
        "id": "fields", "task_id": "visual-task", "role": "assistant", "stage": "chat",
        "content": "", "created_at": "2026-06-30T00:00:04Z",
        "metadata": {"kind": "result", "tables": [{"title": "风险字段", "columns": ["字段", "值"],
            "rows": [[f"字段{row:03}", "原始值"] for row in range(21)]}]},
    })
    artifacts = Path(os.environ.get("MARVIS_U6_ARTIFACTS", str(tmp_path)))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            with visual_page(browser, theme=theme, task=True, reduced_motion="reduce", task_messages=messages) as page:
                assert "MARVIS" in page.title()
                assert page.url.startswith("http://127.0.0.1:")
                expect(page.locator("#currentTaskTitle")).not_to_be_empty()
                assert page.locator("vite-error-overlay, nextjs-portal").count() == 0
                for count in (19, 20):
                    widget = page.locator(".workflow-data-widget").filter(has=page.get_by_text(f"风险列表 {count}", exact=True))
                    expect(widget).to_have_count(1)
                    expect(widget.locator("[data-workflow-widget-filter-toggle], input")).to_have_count(0)
                    expect(widget.locator(".workflow-widget-head small")).to_have_count(0)
                    expect(widget.locator(".workflow-widget-head button")).to_have_count(1)
                widget = page.locator(".workflow-data-widget").filter(has=page.get_by_text("风险列表 21", exact=True))
                widget.scroll_into_view_if_needed()
                toggle = widget.locator("[data-workflow-widget-filter-toggle]")
                field = widget.locator("[data-workflow-widget-filter]")
                expect(toggle).to_have_attribute("aria-expanded", "false")
                expect(field).to_be_hidden()
                toggle.click()
                expect(field).to_be_focused()
                field.fill("记录009")
                expect(widget.locator("tbody tr:visible")).to_have_count(1)
                expect(widget.locator("tbody tr:visible td").first).to_have_text("记录009")
                toggle.click()
                expect(field).to_be_hidden()
                expect(widget.locator("tbody tr:visible")).to_have_count(21)
                # Move the pointer across columns: only row hover is meaningful.
                widget.locator("tbody tr").first.locator("td").nth(1).hover()
                colors = widget.locator("tbody tr").first.evaluate("node => [...node.children].slice(1,4).map(cell => getComputedStyle(cell).backgroundColor)")
                assert len(set(colors)) == 1, colors
                scroll = widget.locator(".workflow-widget-scroll")
                scroll.evaluate("node => node.scrollLeft=0")
                before = widget.locator("tbody tr").first.locator("td").first.bounding_box()
                geometry = scroll.evaluate("""node => {
                  const edge = node.getBoundingClientRect().right;
                  const cells = [...node.querySelectorAll('thead th')].map(cell => cell.getBoundingClientRect());
                  const partial = cells.find(cell => cell.left < edge-1 && cell.right > edge+1);
                  return {width:node.clientWidth, scrollWidth:node.scrollWidth,
                    partial: partial ? (edge-partial.left)/partial.width : null};
                }""")
                assert geometry["scrollWidth"] > geometry["width"] + 100, geometry
                assert geometry["partial"] is not None and 0.1 < geometry["partial"] < 0.9, geometry
                scroll.evaluate("node => node.scrollLeft=250")
                after = widget.locator("tbody tr").first.locator("td").first.bounding_box()
                assert abs(after["x"] - before["x"]) < 1, (before, after)
                assert scroll.evaluate("node => node.scrollLeft") > 200
                widget.locator(".workflow-widget-head").evaluate("""head => {
                    for (let parent=head.parentElement;parent;parent=parent.parentElement) {
                        if (/(auto|scroll)/.test(getComputedStyle(parent).overflowY) && parent.scrollHeight > parent.clientHeight) {
                            parent.scrollTop += head.getBoundingClientRect().top-parent.getBoundingClientRect().top-140;
                            break;
                        }
                    }
                }""")
                page.screenshot(path=str(artifacts / f"table-controls-{theme}.png"))
                toggle.click()
                expect(field).to_be_focused()
                page.screenshot(path=str(artifacts / f"table-filter-{theme}.png"))
                fields = page.locator(".workflow-data-widget").filter(has=page.get_by_text("风险字段", exact=True))
                fields.locator("[data-workflow-widget-filter-toggle]").click()
                fields.locator("[data-workflow-widget-filter]").fill("字段009")
                expect(fields.locator(".result-field:visible")).to_have_count(1)
                expect(fields.locator(".result-field:visible dt")).to_have_text("字段009")
                fields.locator("[data-workflow-widget-filter-toggle]").click()
                expect(fields.locator(".result-field:visible")).to_have_count(21)
                (artifacts / f"table-controls-{theme}.json").write_text(json.dumps({
                    "theme": theme, "geometry": geometry, "first_column_x": [before["x"], after["x"]],
                    "column_colors": colors, "filtered_rows": 1, "restored_rows": 21,
                }, indent=2) + "\n")
        finally:
            browser.close()
