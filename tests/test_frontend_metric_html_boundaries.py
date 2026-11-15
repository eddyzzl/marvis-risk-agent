"""Actual metric renderers keep JSON data separate from locally generated HTML."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


def render(body: str) -> dict:
    script = """
import {renderEnhancedTable, renderMetricTableSection, renderTrendTable}
  from './marvis/static/js/metric-tables.js';
""" + body
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=20,
    )
    return json.loads(result.stdout)


class ParsedMarkup(HTMLParser):
    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.elements: list[tuple[str, dict[str, str | None]]] = []
        self.text: list[str] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)

    def attributes(self, name: str) -> list[str | None]:
        return [attrs[name] for _, attrs in self.elements if name in attrs]


@pytest.mark.parametrize("kind", ["databar", "databar-primary"])
def test_databar_color_is_a_fixed_palette_without_changing_cell_values(kind):
    output = render("""
const colors = ['primary', 'neutral', 'accent', 'red',
  'accent" onclick="injected()',
  'accent"><img data-f10-injected src=x onerror="injected()"><span data-color="accent'];
const tables = colors.map(color => ({headers:['样本量'],rows:[['12.5'],['4.25']],
  column_specs:[{kind: KIND, color}]}));
const before = JSON.stringify(tables);
const results=tables.map(table=>({table:renderEnhancedTable(table),
  section:renderMetricTableSection({title:'样本情况',tables:[table]})}));
console.log(JSON.stringify({same:before===JSON.stringify(tables),results}));
""".replace("KIND", json.dumps(kind)))
    assert output["same"]
    for index, result in enumerate(output["results"]):
        for html in result.values():
            parsed = ParsedMarkup(html)
            expected = ["primary", "neutral", "accent"][index] if index < 3 else "primary"
            assert parsed.attributes("data-color") == [expected, expected]
            assert "12.5" in parsed.text and "4.25" in parsed.text
            assert all(tag not in {"img", "script", "svg"} for tag, _ in parsed.elements)
            assert not any(name.startswith("on") for _, attrs in parsed.elements for name in attrs)
            assert not parsed.attributes("data-f10-injected")


def test_json_marker_cannot_create_nodes_in_real_table_or_trend_renderers():
    output = render("""
const payload='<svg data-f10-injected onload="injected()"><foreignObject><img src=x onerror="injected()"></foreignObject></svg>';
const table=JSON.parse(JSON.stringify({headers:['月份','KS','外部内容'],
  rows:[['2026-01',0.1,payload],['2026-02',0.5,payload]],
  column_specs:[{kind:'text'},{kind:'number'},{kind:'trend-spark',__localHtml:true}]}));
const before=JSON.stringify(table);
const results={table:renderEnhancedTable(table),trend:renderTrendTable(table),
  section:renderMetricTableSection({title:'趋势',tables:[{...table,layout:'trend_table'}]})};
console.log(JSON.stringify({same:before===JSON.stringify(table),payload,results}));
""")
    assert output["same"]
    for name, html in output["results"].items():
        parsed = ParsedMarkup(html)
        assert not parsed.attributes("data-f10-injected")
        assert all(tag not in {"foreignobject", "img", "script"} for tag, _ in parsed.elements)
        assert not any(attr.startswith("on") for _, attrs in parsed.elements for attr in attrs)
        assert parsed.text.count(output["payload"]) == 2
        local_svgs = [attrs for tag, attrs in parsed.elements if tag == "svg"]
        assert len(local_svgs) == (0 if name == "table" else 2)
        assert all(attrs.get("class") == "metric-sparkline" for attrs in local_svgs)
        assert ("metric-sparkline-line" in parsed.attributes("class")) == (name != "table")


def test_typed_results_still_render_with_untrusted_legacy_column_specs():
    output = render("""
const payload='<img data-f10-injected src=x onerror="injected()">';
const table={headers:['状态','标识','值'],rows:[['failed','a'.repeat(64),payload]],
  column_specs:Array.from({length:3},()=>({kind:'trend-spark',__localHtml:true})),
  presentation:{version:1,cells:[[{type:'status',tone:'bad',label:'未通过'},
    {type:'identifier'},{type:'text'}]]}};
const before=JSON.stringify(table);
const html=renderEnhancedTable(table);
console.log(JSON.stringify({same:before===JSON.stringify(table),html,payload}));
""")
    assert output["same"]
    parsed = ParsedMarkup(output["html"])
    assert parsed.attributes("data-tone") == ["bad"]
    assert parsed.attributes("data-result-copy") == ["a" * 64]
    assert "未通过" in parsed.text and output["payload"] in parsed.text
    assert all(tag not in {"img", "svg", "script"} for tag, _ in parsed.elements)
