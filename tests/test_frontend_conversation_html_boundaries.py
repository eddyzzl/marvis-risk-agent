"""Conversation renderer defaults preserve data as text and valid Markdown."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess

import pytest

from tests.javascript_source import slice_function


ROOT = Path(__file__).resolve().parents[1]


class Markup(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.elements = []
        self.text = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))

    def handle_data(self, text):
        self.text.append(text)


def node(body):
    result = subprocess.run(
        ["node", "--input-type=module", "-e", body],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=20,
    )
    return json.loads(result.stdout)


def assert_no_injected_markup(markup):
    assert all(tag not in {"img", "script", "svg"} for tag, _ in markup.elements)
    assert not any(
        name.startswith("on") or name == "data-injected"
        for _, attrs in markup.elements for name in attrs
    )


@pytest.mark.parametrize("expanded,expected", [
    (False, "false"), (True, "true"),
    ('"><img data-injected src=x onerror="injected()"><button aria-expanded="', "true"),
])
def test_report_draft_expansion_emits_only_boolean_attributes(expanded, expected):
    result = node("""
import {reportDraftCardHtml} from './marvis/static/js/report-draft-table.js';
const values={'TEXT:final_validation_conclusion':'!!需要复核!! 用户字段 <原始名称>'};
const before=JSON.stringify(values);
const html=reportDraftCardHtml(values,{editable:true,title:'用户模型',expanded:EXPANDED});
console.log(JSON.stringify({html,unchanged:before===JSON.stringify(values)}));
""".replace("EXPANDED", json.dumps(expanded)))
    assert result["unchanged"]
    markup = Markup(result["html"])
    assert_no_injected_markup(markup)
    assert [attrs["aria-expanded"] for _, attrs in markup.elements if "aria-expanded" in attrs] == [expected] * 2
    assert "用户模型 的报告文案" in markup.text
    assert "需要复核" in markup.text and " 用户字段 <原始名称>" in markup.text
    more = next(attrs for _, attrs in markup.elements if "data-report-card-more" in attrs)
    assert ("hidden" in more) == (expected == "false")


def test_manual_default_and_actual_app_markdown_injection_escape_message_content():
    app = (ROOT / "marvis/static/app.js").read_text(encoding="utf-8")
    wrapper = slice_function(app, "function driverManualAnalysisHtml(")
    result = node("""
import {driverManualAnalysisHtml as driverManualAnalysisHtmlController}
  from './marvis/static/js/v2/driver_manual_analysis.js';
import {renderAgentMarkdown} from './marvis/static/js/render-agent.js';
const empty=()=>'';
const agentMessageC1FormHtml=empty,agentMessageDedupPickerHtml=empty,agentMessageJoinKeyPickerHtml=empty;
const agentMessageModelingSetupHtml=empty,agentMessageScreenTableHtml=empty,agentMessageTablesHtml=empty;
const agentMessageModelDeliveryHtml=empty,agentMessageResultDatasetHtml=empty,agentMessageReportDownloadHtml=empty;
const agentMessageAdoptionGateHtml=empty,agentMessageFeatureBinningHtml=empty,agentMessageSpecialValuesHtml=empty;
const agentMessageStrategyClarificationHtml=empty,agentMessageGateButtonHtml=empty;
const driverManualMessageStepStatus=()=>'',driverGateMessageIsActionable=()=>true;
""" + wrapper + """
const text='**已完成** 用户字段 <原始名称>\\n<img data-injected src=x onerror="injected()">'
  +'\\n<script>injected()</script>\\n[说明](/api/tasks/task/reports/report/download)'
  +'\\n[危险](javascript:injected())';
const messages=[{id:'ordinary',role:'assistant',content:text,metadata:{}},
  {id:'legacy-error',role:'assistant',content:text,metadata:{error:true}}];
const before=JSON.stringify(messages);
const fallback=driverManualAnalysisHtmlController(messages);
const injected=driverManualAnalysisHtml(messages);
const custom=driverManualAnalysisHtmlController(messages,{renderAgentMarkdown:value=>
  '<aside data-custom-renderer="true">'+renderAgentMarkdown(value)+'</aside>'});
console.log(JSON.stringify({fallback,injected,custom,unchanged:before===JSON.stringify(messages)}));
""")
    assert result["unchanged"]
    assert result["fallback"] == result["injected"]
    for html in [result["fallback"], result["injected"], result["custom"]]:
        markup = Markup(html)
        assert_no_injected_markup(markup)
        assert sum(tag == "strong" for tag, _ in markup.elements) == 2
        assert markup.text.count("已完成") == 2
        assert markup.text.count(" 用户字段 <原始名称>") == 2
        links = [attrs["href"] for tag, attrs in markup.elements if tag == "a"]
        assert links == ["api/tasks/task/reports/report/download"] * 2
        assert any("<img data-injected" in text for text in markup.text)
        assert any("<script>injected()</script>" in text for text in markup.text)
    assert sum("data-custom-renderer" in attrs for _, attrs in Markup(result["custom"]).elements) == 2
