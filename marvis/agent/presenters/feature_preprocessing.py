"""Deterministic preprocessing result summaries; no inferred model quality."""


def render_preprocessing(output):
    context = output.get("preprocessing_context") or {}
    scope = output.get("fit_split")
    text = "预处理完成，已保存新数据及可回放参数。"
    if scope == "full":
        text += " 本次使用全量探索拟合，不能作为独立评估的预处理证据。"
    else:
        text += " 参数仅使用已声明训练分区拟合。"
    text += " 当前活动数据未自动切换。"
    params = next((output[key] for key in ("scaler_params", "fill_values", "bounds", "woe_maps", "mapping")
                   if isinstance(output.get(key), dict)), {})
    tables = [{"title": "预处理结果", "columns": ["项目", "值"], "rows": [
        ["结果数据", output.get("result_dataset_id")], ["拟合行数", output.get("fit_rows")],
        ["拟合范围", "全量探索" if scope == "full" else "训练分区"],
        ["新增列", output.get("new_columns", output.get("indicator_columns", []))],
        ["标签统计排除行数", output.get("nan_labels_dropped", 0)],
    ]}, {"title": "已保存参数", "columns": ["特征", "参数"], "rows": [
        [name, value] for name, value in params.items()
    ]}]
    if context.get("label_declaration_status") == "unverified":
        text += " 标签来源仍是未核实的用户声明。"
    return text, tables
