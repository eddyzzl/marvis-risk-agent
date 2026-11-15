"""English display contracts preserve their independent raw evidence values."""

from copy import deepcopy
import re

from marvis.agent.presenters import table_presentation
from marvis.agent.presenters.table_presentation import present_table
from marvis.agent.renderers import render_tool_output
from marvis.ui_locale import localize_payload, ui_label


def _message(table):
    return {"role": "assistant", "content": "", "metadata": {"tables": [table]}}


def test_english_typed_table_localizes_display_only_and_preserves_raw_evidence():
    table = present_table({
        "title": "Agent 特征建议", "columns": ["特征", "状态", "值"],
        "rows": [["通过", "通过", 0.123456789]],
    })
    table["presentation"]["summary"] = [{"label": "样本数", "value": 12}]
    original = deepcopy(table)

    english = localize_payload(_message(table), locale="en")["metadata"]["tables"][0]

    assert english["title"] == "Agent feature suggestions"
    assert english["rows"] == table["rows"]
    assert english["columns"] == table["columns"]
    assert english["presentation"]["columns"] == [ui_label(value, locale="en") for value in table["columns"]]
    assert english["presentation"]["cells"][0][1]["label"] == "Pass"
    assert english["presentation"]["summary"] == [{"label": ui_label("样本数", locale="en"), "value": 12}]
    assert table == original


def test_english_dynamic_group_headers_and_values_never_become_platform_labels():
    _, tables = render_tool_output("slice_aggregate", {
        "columns": ["状态", "rule_id", "train_auc"],
        "rows": [{"状态": "失败", "rule_id": "推荐", "train_auc": "高"}],
        "spec_echo": {"group_by": ["状态", "rule_id", "train_auc"], "metrics": []},
    })
    english = localize_payload(_message(tables[0]), locale="en")["metadata"]["tables"][0]
    assert english["columns"] == ["状态", "rule_id", "train_auc"]
    assert english["rows"] == [["失败", "推荐", "高"]]
    assert english["presentation"]["columns"] == english["columns"]
    assert english["presentation"]["cells"][0] == [{"type": "text"}] * 3


def test_english_nested_key_values_unknown_labels_and_filenames_remain_raw():
    raw_value = {"高": {"label": "通过", "title": "状态", "columns": ["推荐"]}, "train_auc": 0.7}
    table = present_table({
        "title": "参数", "columns": ["参数", "状态", "文件"],
        "rows": [[raw_value, "特征", "/task/通过"]],
    })
    original = deepcopy(table)
    english = localize_payload(_message(table), locale="en")["metadata"]["tables"][0]
    cells = english["presentation"]["cells"][0]
    assert cells[0]["entries"][0]["label"] == "高"
    assert cells[0]["entries"][0]["value"] == raw_value["高"]
    assert cells[0]["entries"][1]["label"] == ui_label("训练集 AUC", locale="en")
    assert cells[1]["label"] == "特征"  # unknown status, not the platform Field label
    assert cells[2]["label"] == "通过"  # filename, not the Pass verdict
    assert english["rows"] == table["rows"]
    assert table == original


def test_untyped_table_keeps_existing_localization_behavior():
    table = {"title": "Agent 特征建议", "columns": ["特征", "状态"], "rows": [["通过", "通过"]]}
    english = localize_payload(_message(table), locale="en")["metadata"]["tables"][0]
    assert english["columns"] == ["Feature", "Status"]
    assert english["rows"] == [["通过", "Pass"]]


def test_every_finite_typed_platform_label_has_actual_english_coverage():
    # Exercise the served display projection, not a catalog lookup compared to
    # itself: a missing entry returns Chinese and must fail this assertion.
    header_codes = list(table_presentation._LABELS)
    tool_codes = list(table_presentation._TOOLS)
    status_codes = list(table_presentation._STATUS)
    tables = [
        present_table({"title": "参数", "columns": header_codes, "rows": []}),
        present_table({"title": "参数", "columns": ["动作"], "rows": [[code] for code in tool_codes]}),
        present_table({"title": "参数", "columns": ["状态"], "rows": [[code] for code in status_codes]}),
    ]
    payload = {"role": "assistant", "content": "", "metadata": {"tables": tables}}
    english = localize_payload(payload, locale="en")["metadata"]["tables"]
    labels = english[0]["presentation"]["columns"]
    labels += [row[0]["label"] for table in english[1:] for row in table["presentation"]["cells"]]
    assert not [label for label in labels if re.search(r"[\u3400-\u9fff]", label)]
    assert english[0]["presentation"]["columns"][header_codes.index("C")] == "Inverse regularization strength"
    assert english[1]["presentation"]["cells"][tool_codes.index("tune_hyperparameters")][0]["label"] == "Tune hyperparameters"
    assert english[2]["presentation"]["cells"][status_codes.index("pending")][0]["label"] == "Pending"
    assert [table["columns"] for table in english] == [table["columns"] for table in tables]
    assert [table["rows"] for table in english] == [table["rows"] for table in tables]
