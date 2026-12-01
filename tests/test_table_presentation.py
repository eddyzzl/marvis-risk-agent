"""Display contracts preserve evidence and never grant new artifact access."""

from copy import deepcopy
from fastapi.testclient import TestClient
import pytest

from marvis.agent import renderers
from marvis.agent.presenters.table_presentation import (
    enrich_message_tables,
    present_table,
)
from marvis.app import create_app
from marvis.db import TaskRepository


def _table(columns, rows, title="证据"):
    return {"title": title, "columns": columns, "rows": rows}


def test_all_types_preserve_raw_evidence_and_use_business_labels(tmp_path):
    report = tmp_path / "tasks" / "task-1" / "reports" / "report.csv"
    report.parent.mkdir(parents=True)
    report.write_text("evidence", encoding="utf-8")
    table = _table(
        ["动作", "status", "产物", "rule_id", "参数", "test_auc"],
        [["export_pmml", "succeeded", str(report), "candidate-rule-" + "a" * 40,
          "{'max_iter': 1000, 'train_auc': 0.7474226804123711}", 0.7474226804123711]],
    )
    original = deepcopy(table)

    projected = present_table(table, workspace=tmp_path, task_id="task-1")

    assert table == original
    assert projected["rows"] is table["rows"]
    assert projected["columns"] is table["columns"]
    presentation = projected["presentation"]
    assert presentation["version"] == 1
    assert presentation["columns"] == ["动作", "状态", "产物", "规则编号", "参数", "测试集 AUC"]
    specs = presentation["cells"][0]
    assert [item["type"] for item in specs] == ["text", "status", "file", "identifier", "key_values", "number"]
    assert specs[0]["label"] == "导出 PMML"
    assert specs[1] == {"type": "status", "label": "已完成", "tone": "good"}
    assert specs[2] == {"type": "file", "label": "report.csv", "download_url": "/api/artifacts/tasks/task-1/reports/report.csv"}
    assert specs[3] == {"type": "identifier"}
    assert specs[4]["entries"][1] == {
        "label": "训练集 AUC", "value": 0.7474226804123711,
        "spec": {"type": "number", "decimals": 4},
    }
    assert specs[5] == {"type": "number", "decimals": 4}
    assert presentation["summary"] == []


@pytest.mark.parametrize("value,role,expected", [
    ("train_auc", "特征", {"type": "text"}),
    ("00001234", "名称", {"type": "text"}),
    ("custom_code", "字段", {"type": "text"}),
    ("unknown_platform_tool", "工具", {"type": "text", "detail": True}),
    ("custom_plugin.tool", "动作", {"type": "text", "detail": True}),
    ("failed", "状态", {"type": "status", "label": "失败", "tone": "bad"}),
    ("失败", "状态", {"type": "status", "label": "失败", "tone": "bad"}),
    ("unknown-status", "状态", {"type": "status", "label": "unknown-status", "tone": "muted", "raw_label": True}),
    ("1,234", "行数", {"type": "number", "decimals": 0}),
    ("2.5544332211%", "缺失率", {"type": "number", "decimals": 4}),
    ("a" * 64, "值", {"type": "identifier"}),
    (True, "值", {"type": "text"}),
    ("nan", "值", {"type": "text"}),
    ("1e999", "值", {"type": "text"}),
    (10 ** 400, "值", {"type": "text"}),
])
def test_cell_roles_do_not_guess_user_field_names(value, role, expected):
    projected = present_table(_table([role], [[value]]))
    assert projected["presentation"]["cells"][0][0] == expected


def test_historical_delivery_row_roles_map_tools_without_editing_names():
    table = _table(["项目", "状态", "产物"], [
        ["export_pmml", "succeeded", "a" * 32],
        ["new_internal_delivery_tool", "skipped", ""],
        ["用户模型文件", "missing", ""],
    ], title="模型交付")
    cells = present_table(table)["presentation"]["cells"]
    assert cells[0][0] == {"type": "text", "label": "导出 PMML"}
    assert cells[1][0] == {"type": "text", "detail": True}
    assert cells[2][0] == {"type": "text"}


@pytest.mark.parametrize("header", ["特征A", "特征B", "变量", "feature", "field", "column", "FEATURE"])
def test_feature_names_are_raw_before_number_hash_or_literal_parsing(header):
    values = ["12345678.12345678", "a" * 32, "{'x':1}", "/a/user/name", "failed"]
    table = _table([header, "相关系数"], [[value, 0.152356] for value in values])
    projected = present_table(table)
    assert all(row[0] == {"type": "text"} for row in projected["presentation"]["cells"])
    assert all(row[1] == {"type": "number", "decimals": 4} for row in projected["presentation"]["cells"])
    assert projected["rows"] == table["rows"]


@pytest.mark.parametrize("header", ["区间", "band 区间", "分箱区间", "分数区间", "interval", "bin interval", "score range", "Range"])
def test_interval_roles_remain_visible_before_array_or_detail_inference(header):
    values = ["[0,0.012]", "[0, 1)", "(-inf, 0]"]
    table = _table([header], [[value] for value in values])
    projected = present_table(table)
    assert projected["presentation"]["cells"] == [[{"type": "text"}]] * len(values)
    assert projected["rows"] == table["rows"]


@pytest.mark.parametrize("role", ["target_col", "split_col", "time_col", "sample_weight_col", "score_col", "points_col", "feature_col", "category_col", "importance_col", "pmml_output_field", "目标字段", "样本划分字段", "时间字段"])
def test_field_reference_values_keep_numeric_and_bracketed_names(role):
    values = ["0.123456789", "[field]", "{'field':1}", "a" * 32]
    table = _table(["参数", "值"], [[role, value] for value in values])
    cells = present_table(table)["presentation"]["cells"]
    assert [row[1] for row in cells] == [{"type": "text"}] * len(values)
    nested = _table(["参数"], [[{role: value}] for value in values])
    entries = [row[0]["entries"][0] for row in present_table(nested)["presentation"]["cells"]]
    assert [entry["value"] for entry in entries] == values
    assert [entry["spec"] for entry in entries] == [{"type": "text"}] * len(values)


def test_aggregate_producer_keeps_user_columns_and_group_values_raw():
    output = {
        "columns": ["status", "rule_id", "train_auc", "count"],
        "rows": [{"status": "failed", "rule_id": "custom-segment", "train_auc": 9.123456789, "count": 12}],
        "spec_echo": {"group_by": ["status", "rule_id", "train_auc"], "metrics": [{"op": "count"}]},
    }
    original = deepcopy(output)
    _, tables = renderers.render_tool_output("slice_aggregate", output)
    table = tables[0]
    presentation = table["presentation"]
    assert presentation["columns"] == output["columns"]
    assert presentation["raw_headers"] == [0, 1, 2, 3]
    assert presentation["cells"][0] == [
        {"type": "text"}, {"type": "text"}, {"type": "text"}, {"type": "number", "decimals": 4},
    ]
    assert table["rows"][0][:3] == ["failed", "custom-segment", "9.123456789"]
    assert output == original
    # Re-reading a newly stored table must retain producer provenance.
    assert present_table(table)["presentation"] == presentation


def test_historical_aggregate_without_provenance_never_guesses_group_semantics():
    table = _table(["status", "rule_id", "train_auc"], [["failed", "a" * 32, "9.123456789"]], "聚合结果")
    projected = present_table(table)
    assert projected["presentation"]["columns"] == table["columns"]
    assert projected["presentation"]["raw_headers"] == [0, 1, 2]
    assert projected["presentation"]["cells"][0] == [{"type": "text"}] * 3


def test_dynamic_split_headers_are_raw_but_counts_keep_numeric_role():
    _, tables = renderers.render_tool_output("make_split", {"sample_analysis": {
        "total_rows": 4, "split_counts": {"train": 4},
        "group_distributions": {"segment": {"train": {"status": 1, "rule_id": 2, "train_auc": 1}}},
    }})
    presentation = tables[1]["presentation"]
    assert presentation["columns"] == tables[1]["columns"]
    assert presentation["raw_headers"] == [1, 2, 3]
    assert all(spec["type"] == "number" for spec in presentation["cells"][0][1:])
    assert presentation["cells"][0][0] == {"type": "text", "label": "训练"}


def test_correlation_producer_preserves_raw_dynamic_feature_headers():
    names = ["status", "rule_id", "train_auc"]
    _, tables = renderers.render_tool_output("profile_dataset", {
        "options_echo": {"sections": ["correlation"]},
        "result": {"correlations": {
            "columns": names, "values": [[1, 0.1, 0.2], [0.1, 1, 0.3], [0.2, 0.3, 1]],
            "pair_counts": [[20] * 3 for _ in range(3)], "reasons": [["ok"] * 3 for _ in range(3)],
        }},
    })
    presentation = tables[0]["presentation"]
    assert presentation["columns"] == ["字段", *names]
    assert presentation["raw_headers"] == [1, 2, 3]
    assert all(row[0] == {"type": "text"} for row in presentation["cells"])
    assert all(spec["type"] == "number" for row in presentation["cells"] for spec in row[1:])


def test_roll_rate_producer_preserves_user_state_names_and_numeric_values():
    names = ["status", "rule_id", "train_auc"]
    _, tables = renderers.render_tool_output("roll_rate_matrix", {
        "states": names, "matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        "base_counts": dict.fromkeys(names, 10),
    })
    presentation = tables[0]["presentation"]
    assert presentation["columns"] == ["期初状态", "基数", *names]
    assert presentation["raw_headers"] == [2, 3, 4]
    assert all(row[0] == {"type": "text"} for row in presentation["cells"])
    assert all(spec["type"] == "number" for row in presentation["cells"] for spec in row[1:])


def test_model_comparison_producer_preserves_raw_model_identifiers_as_headers():
    names = ["status", "rule_id", "train_auc"]
    _, tables = renderers.render_tool_output("materialize_model_score_comparison_v2", {
        "comparison": {"selection": {"status": "no_selection"}, "metrics": [{
            "metric_key": "auc", "unit": "ratio", "delta": 0.1,
            "model_values": [{"model_evidence_ref": {"evidence_id": name}, "value": 0.7} for name in names],
        }]},
        "governance": {"selection_status": "no_selection", "winner_selected": False,
                       "not_adopted": True, "not_deployed": True},
        "artifact": {},
    })
    presentation = tables[0]["presentation"]
    assert presentation["columns"][3:6] == names
    assert presentation["raw_headers"] == [3, 4, 5]
    assert all(spec["type"] == "number" for spec in presentation["cells"][0][3:])


def test_mixed_delivery_artifacts_keep_basename_files_and_task_ids_distinct():
    filename = "artifact_" + "a" * 32 + ".joblib"
    table = _table(["动作", "状态", "产物/任务", "说明"], [
        ["原生模型", "succeeded", filename, ""],
        ["handoff_to_validation", "succeeded", "b" * 32, ""],
        ["create_challenger_backtest", "succeeded", "已创建挑战者回测任务", ""],
    ], "训练后交付状态")
    cells = present_table(table)["presentation"]["cells"]
    assert cells[0][2] == {"type": "file", "label": filename}
    assert cells[1][2] == {"type": "identifier"}
    assert cells[2][2] == {"type": "text"}


@pytest.mark.parametrize("value,label,tone", [
    ("high", "高", "muted"), ("medium", "中", "muted"), ("low", "低", "muted"),
    ("watch", "关注", "warn"), ("caution", "慎用", "warn"),
    ("not_evaluated", "未评估", "muted"), ("leakage", "泄漏", "bad"),
    ("candidate", "候选", "info"), ("recommended", "推荐", "good"),
    ("not_recommended", "不推荐", "muted"), ("suspected", "疑似", "warn"),
    ("deteriorating", "恶化", "bad"), ("improving", "改善", "good"),
    ("stable", "稳定", "good"), ("monotonic", "单调", "good"),
])
def test_known_result_and_risk_roles_keep_existing_enum_presentation(value, label, tone):
    table = _table(["风险等级", "Agent建议", "结论", "结果", "特征"], [[value] * 5])
    cells = present_table(table)["presentation"]["cells"][0]
    assert cells[:4] == [{"type": "status", "label": label, "tone": tone}] * 4
    assert cells[4] == {"type": "text"}


def test_custom_key_value_labels_and_unknown_status_labels_are_raw():
    table = _table(["参数", "状态"], [[{"高": 12, "max_iter": 1000}, "用户自己的状态"]])
    specs = present_table(table)["presentation"]["cells"][0]
    entries = specs[0]["entries"]
    assert entries[0]["raw_label"] is True
    assert "raw_label" not in entries[1]
    assert specs[1]["raw_label"] is True


def test_nested_details_are_bounded_and_expressions_are_never_executed(tmp_path):
    marker = tmp_path / "should-not-exist"
    malicious = "{'x': __import__('pathlib').Path(" + repr(str(marker)) + ").touch()}"
    nested = {"params": {"nested": {"deep": {"deeper": "value"}}}}
    table = _table(["值"], [[malicious], [nested], [{str(i): i for i in range(100)}], ["{" * 1000 + "}" * 1000]])

    cells = present_table(table)["presentation"]["cells"]

    assert cells[0][0] == {"type": "text", "detail": True}
    assert not marker.exists()
    spec = cells[1][0]
    for _ in range(3):
        assert spec["type"] == "key_values"
        spec = spec["entries"][0]["spec"]
    assert spec == {"type": "text", "detail": True}
    assert len(cells[2][0]["entries"]) == 40
    assert cells[2][0]["truncated"] is True
    assert cells[3][0] == {"type": "text", "detail": True}


def test_paths_outside_current_task_or_through_symlinks_never_get_links(tmp_path):
    task_dir = tmp_path / "tasks" / "task-1"
    task_dir.mkdir(parents=True)
    other = tmp_path / "tasks" / "task-2" / "private.csv"
    other.parent.mkdir(parents=True)
    other.write_text("private", encoding="utf-8")
    external = tmp_path / "external.csv"
    external.write_text("external", encoding="utf-8")
    (task_dir / "alias.csv").symlink_to(external)
    values = [str(other), str(external), str(task_dir / "alias.csv"),
              str(task_dir / ".." / "task-2" / "private.csv"),
              str(task_dir / "missing.csv"), "https://example.invalid/file.csv",
              r"C:\private\windows.csv"]
    cells = present_table(_table(["文件"], [[value] for value in values]), workspace=tmp_path, task_id="task-1")["presentation"]["cells"]
    for row in cells:
        assert row[0]["type"] == "file"
        assert "download_url" not in row[0]
        assert "/" not in row[0]["label"] and "\\" not in row[0]["label"]
    assert cells[-1][0]["label"] == "windows.csv"


def test_only_known_table_families_have_summary_and_original_values_survive():
    rows = [["train", 288, "0.6"], ["test", 105, "0.22"], ["oot", 87, "0.18"]]
    split = _table(["划分", "行数", "占比"], rows, "切分计数（train/test/oot）")
    assert present_table(split)["presentation"]["summary"] == [
        {"label": "训练", "value": 288}, {"label": "测试", "value": 105}, {"label": "OOT", "value": 87},
    ]
    metrics = _table(["指标", "值"], [["test_auc", "0.7474226804123711"], ["oot_ks", 0.234567891], ["train_auc", 0.81], ["test_ks", "—（未计算）"]], "模型指标")
    projected = present_table(metrics)
    assert projected["presentation"]["summary"] == [
        {"label": "测试集 AUC", "value": "0.7474"},
        {"label": "OOT KS", "value": "0.2346"},
        {"label": "训练集 AUC", "value": "0.8100"},
    ]
    assert metrics["rows"][0][1] == "0.7474226804123711"
    assert present_table({**metrics, "title": "用户自己的表格"})["presentation"]["summary"] == []
    percentage = _table(["指标", "值"], [["test_auc", "74.742268%"]], "模型指标")
    assert present_table(percentage)["presentation"]["summary"] == [
        {"label": "测试集 AUC", "value": "74.7423%"},
    ]


def test_read_projection_preserves_metadata_objects_and_skips_user_messages():
    metadata = {"tables": [_table(["status"], [["succeeded"]])], "other": {"keep": True}}
    messages = [{"role": "assistant", "metadata": metadata}, {"role": "user", "metadata": metadata}]
    enrich_message_tables(messages, workspace=None, task_id="task-1")
    assert "presentation" not in metadata["tables"][0]
    assert "presentation" in messages[0]["metadata"]["tables"][0]
    assert messages[0]["metadata"]["other"] == {"keep": True}
    assert messages[1]["metadata"] is metadata


def test_render_dispatch_adds_contract_after_authentication_without_metric_changes():
    output = {"metrics": {"test_auc": 0.7474226804123711}}
    original = deepcopy(output)
    text, tables = renderers.render_tool_output("train_model", output)
    assert "训练完成" in text
    assert output == original
    assert tables[0]["rows"] == [["测试集 AUC", "0.7474"]]
    assert tables[0]["presentation"]["cells"][0][1]["type"] == "number"
    text, tables = renderers.render_tool_output("train_model_with_evidence_v2", output)
    assert "完整性校验失败" in text
    assert tables == []


def test_messages_api_adds_contract_without_db_write_and_download_uses_existing_route(tmp_path):
    client = TestClient(create_app(tmp_path))
    created = client.post("/api/tasks", json={
        "model_name": "Typed table", "validator": "qa", "source_dir": str(tmp_path), "run_mode": "agent",
    })
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    artifact = tmp_path / "tasks" / task_id / "result.csv"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_bytes(b"measured,value\nAUC,0.7474226804123711\n")
    metadata = {"tables": [_table(["文件", "状态"], [[str(artifact), "succeeded"]])]}
    repo = TaskRepository(tmp_path / "marvis.sqlite")
    message = repo.add_agent_message(task_id, role="assistant", stage="chat", content="已完成", metadata=metadata)
    stored_before = deepcopy(repo.list_agent_messages(task_id))

    response = client.get(f"/api/tasks/{task_id}/agent/messages")

    assert response.status_code == 200, response.text
    returned = next(item for item in response.json()["messages"] if item["id"] == message["id"])
    spec = returned["metadata"]["tables"][0]["presentation"]["cells"][0][0]
    assert spec["label"] == "result.csv"
    assert client.get(spec["download_url"]).content == artifact.read_bytes()
    assert repo.list_agent_messages(task_id) == stored_before
    english = client.get(f"/api/tasks/{task_id}/agent/messages", headers={"X-MARVIS-UI-Locale": "en"})
    assert english.status_code == 200, english.text
    translated = next(item for item in english.json()["messages"] if item["id"] == message["id"])
    translated_table = translated["metadata"]["tables"][0]
    assert translated_table["rows"] == metadata["tables"][0]["rows"]
    assert translated_table["columns"] == metadata["tables"][0]["columns"]
    assert translated_table["presentation"]["cells"][0][0]["label"] == "result.csv"
    paged = client.get(f"/api/tasks/{task_id}/agent/messages", params={"after_id": message["id"], "limit": 1})
    assert paged.status_code == 200
    assert paged.json()["messages"] == []


def test_mixed_summary_cell_hints_translate_only_owned_platform_values():
    table = {"title": "分箱诊断结果", "columns": ["项目", "值"],
             "rows": [["特征", "手动边界"], ["方法", "手动边界"], ["标签来源", "不约束"]],
             "presentation_hints": {"platform_columns": [0], "platform_cells": [[1, 1]]}}
    from marvis.agent.presenters.table_presentation import present_table
    result = present_table(table)
    assert result['rows'] == table['rows']
    specs = result['presentation']['cells']
    assert specs[1][1]['label'] == '手动边界'
    assert 'label' not in specs[0][1] and 'label' not in specs[2][1]


def test_invalid_cell_hints_cannot_capture_other_rows_or_override_raw_columns():
    from marvis.agent.presenters.table_presentation import present_table
    table = {"title": "分箱诊断结果", "columns": ["项目", "值"], "rows": [["特征", "手动边界"]],
             "presentation_hints": {"raw_columns": [1], "platform_cells": [[0, 1], [-1, 0], [True, 0], [0, 99], 'bad']}}
    result = present_table(table)
    assert 'label' not in result['presentation']['cells'][0][1]


def test_diagnostic_review_applies_cell_provenance_before_delivery():
    from marvis.agent.turn_handlers.feature_diagnostics import _overview
    from tests.test_reviewed_feature_binning import definition
    request = definition()
    request['feature'] = '手动边界'
    request['labels']['source_declaration'] = '不约束'
    context = {'request': request, 'parent_preprocessing_assurance': 'unknown',
               'members': {'fit': {'rows': 8, 'label_rows': 8, 'membership_sha256': 'fit'},
                           'evaluations': {'test': {'rows': 3, 'label_rows': 2, 'membership_sha256': 'test'}}}}
    tables = _overview({'slots': {'diagnostic_review': context}})
    source, members, labels = tables
    feature_index = next(i for i, row in enumerate(source['rows']) if row[0] == '特征')
    method_index = next(i for i, row in enumerate(source['rows']) if row[0] == '方法')
    label_index = next(i for i, row in enumerate(labels['rows']) if row[0] == '标签来源')
    assert 'label' not in source['presentation']['cells'][feature_index][1]
    assert source['presentation']['cells'][method_index][1]['label'] == '手动边界'
    assert members['presentation']['cells'][0][0]['label'] == '拟合样本'
    assert 'label' not in labels['presentation']['cells'][label_index][1]
