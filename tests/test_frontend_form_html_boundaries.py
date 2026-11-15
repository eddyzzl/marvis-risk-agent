"""Form data stays in quoted values while authored control markup survives."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = 'name" data-injected="yes" onfocus="injected()"><img src=x onerror="injected()"> &\''
PRELUDE = r"""
import * as collection from './marvis/static/js/collection-workspace-view.js';
import * as production from './marvis/static/js/production-governance-view.js';
import * as history from './marvis/static/js/historical-replay-form.js';
import {readFileSync} from 'node:fs';
// Expose the actual private helpers without copying their implementation or
// changing the production module's exports. Only import resolution is rebased.
const operationsSource = readFileSync(new URL('./marvis/static/js/operations-form.js', import.meta.url), 'utf8')
  .replace('from "./ui-utils.js"', 'from ' + JSON.stringify(new URL('./marvis/static/js/ui-utils.js', import.meta.url).href));
const operations = await import('data:text/javascript;base64,' + Buffer.from(
  operationsSource + '\nexport {field, select};\n').toString('base64'));
"""


def render(body):
    result = subprocess.run(
        ["node", "--input-type=module", "-e", PRELUDE + body],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=20,
    )
    return json.loads(result.stdout)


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

    def attributes(self, tag):
        return [attrs for element, attrs in self.elements if element == tag]


def assert_no_injected_markup(markup):
    assert all(tag not in {"img", "script", "svg"} for tag, _ in markup.elements)
    assert not any(
        name.startswith("on") or name == "data-injected"
        for _, attrs in markup.elements for name in attrs
    )


@pytest.mark.parametrize("module", ["collection", "production", "history", "operations"])
def test_field_and_select_tokens_cannot_escape_attributes(module):
    result = render("const payload = " + json.dumps(PAYLOAD) + ";\n" + r"""
const extra = 'required data-contract="preserved"';
const choices = [{id:payload, label:payload}];
const results = {
  collection: {field:collection.field(payload,payload,payload,extra,payload),
    select:collection.select(payload,payload,[[payload,payload]],extra)},
  production: {field:production.input(payload,payload,payload,extra,payload),
    select:production.select(payload,payload,choices,extra)},
  history: {field:history.field(payload,payload,payload,extra,payload),
    select:history.select(payload,payload,choices,extra,payload)},
  operations: {field:operations.field(payload,payload,payload,payload,extra),
    select:operations.select(payload,payload,choices,payload,extra)},
};
console.log(JSON.stringify(results));
""")[module]
    field = Markup(result["field"])
    assert_no_injected_markup(field)
    assert field.attributes("input") == [{
        "name": PAYLOAD, "type": PAYLOAD, "value": PAYLOAD,
        "required": None, "data-contract": "preserved",
    }]
    assert field.text == [PAYLOAD]
    select = Markup(result["select"])
    assert_no_injected_markup(select)
    assert select.attributes("select") == [{
        "name": PAYLOAD, "required": None, "data-contract": "preserved",
    }]
    assert [attrs["value"] for attrs in select.attributes("option")] == ["", PAYLOAD]
    assert select.text.count(PAYLOAD) == 2
    if module in {"history", "operations"}:
        assert "selected" in select.attributes("option")[1]


@pytest.mark.parametrize("module", ["collection", "production"])
def test_button_action_remains_one_data_attribute(module):
    result = render("const payload = " + json.dumps(PAYLOAD) + ";\n" + r"""
console.log(JSON.stringify({
  collection:collection.button(payload,payload,payload),
  production:production.button(payload,payload,payload,'disabled data-contract="preserved"'),
}));
""")
    markup = Markup(result[module])
    assert_no_injected_markup(markup)
    buttons = markup.attributes("button")
    assert len(buttons) == 1
    assert buttons[0][f"data-{module}-action"] == PAYLOAD
    assert buttons[0][f"data-{module}-id"] == PAYLOAD
    assert markup.text == [PAYLOAD]
    if module == "production":
        assert "disabled" in buttons[0]
        assert buttons[0]["data-contract"] == "preserved"


def test_case_intake_option_preserves_identifier_as_data():
    result = render("const payload = " + json.dumps(PAYLOAD) + ";\n" + r"""
import {intakeHtml} from './marvis/static/js/collection-intake-form.js';
const cases=[{case_id:payload,opening_balance_minor:123,
  unit:{currency:'CNY',minor_unit_exponent:2}}];
const before=JSON.stringify(cases);
console.log(JSON.stringify({html:intakeHtml('schedule',cases),same:before===JSON.stringify(cases)}));
""")
    assert result["same"]
    markup = Markup(result["html"])
    assert_no_injected_markup(markup)
    assert [attrs["value"] for attrs in markup.attributes("option")] == ["", PAYLOAD]
    assert any(PAYLOAD in text for text in markup.text)
    assert any(attrs.get("name") == "case_id" for attrs in markup.attributes("select"))
    assert any(attrs.get("name") == "schedule_id" for attrs in markup.attributes("input"))


def test_intake_and_channel_tokens_stay_in_single_attributes():
    result = render("const payload = " + json.dumps(PAYLOAD) + ";\n" + r"""
import {intakeHtml} from './marvis/static/js/collection-intake-form.js';
import {channelChoices} from './marvis/static/js/collection-rules-form.js';
console.log(JSON.stringify({intake:intakeHtml(payload),channels:channelChoices(payload)}));
""")
    intake = Markup(result["intake"])
    choices = Markup(result["channels"])
    assert_no_injected_markup(intake)
    assert_no_injected_markup(choices)
    assert intake.attributes("form") == [{"data-collection-form": PAYLOAD}]
    assert [item["name"] for item in choices.attributes("input")] == [PAYLOAD] * 4
    assert [item["value"] for item in choices.attributes("input")] == [
        "sms", "phone", "in_app", "letter",
    ]


def test_collection_precision_is_display_data_and_batch_controls_survive():
    result = render("const payload = " + json.dumps(PAYLOAD) + ";\n" + r"""
import {intakeHtml} from './marvis/static/js/collection-intake-form.js';
console.log(JSON.stringify(intakeHtml('batch',[{case_id:'c',unit:{currency:'CNY',
    minor_unit_exponent:payload}}])));
""")
    markup = Markup(result)
    assert_no_injected_markup(markup)
    assert any(PAYLOAD in text for text in markup.text)
    assert any(attrs.get("name") == "include_case" for attrs in markup.attributes("input"))
    assert any(attrs.get("data-collection-action") == "add-rule" for attrs in markup.attributes("button"))


@pytest.mark.parametrize("renderer", ["list", "package", "request"])
@pytest.mark.parametrize("version", [4, '<img data-injected src=x onerror="injected()">'])
def test_production_versions_are_display_text_without_changing_controls(renderer, version):
    result = render("const version = " + json.dumps(version) + ";\n" + r"""
const request={id:'p',strategy_id:'s',strategy_version:version,deployment_slot:'shadow',
  status:'pending_checker',maker_principal_id:'maker',approvals:[],reason:'reason',expires_at:'later'};
const record={manifest:{configuration:{strategy_id:'s',strategy_version:version}}};
const before=JSON.stringify([request,record]);
const outputs={list:production.requestsHtml([request]),package:production.packageHtml(record,'maker'),
  request:production.requestHtml(request,{id:'checker',role:'checker'})};
console.log(JSON.stringify({...outputs,same:before===JSON.stringify([request,record])}));
""")
    assert result["same"]
    markup = Markup(result[renderer])
    assert_no_injected_markup(markup)
    assert any(f"v{version}" in text for text in markup.text)
    if renderer == "list":
        assert markup.attributes("button")[0]["data-production-action"] == "request"
    elif renderer == "package":
        assert markup.attributes("form")[0]["data-production-form"] == "promotion"
        assert any(attrs.get("name") == "deployment_slot" for attrs in markup.attributes("select"))
    else:
        assert markup.attributes("form")[0]["data-production-form"] == "approve"
        assert [attrs["value"] for attrs in markup.attributes("option")] == ["", "approve", "reject"]
