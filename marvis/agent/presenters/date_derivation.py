"""Date definitions and aggregate parse evidence; never disclose original dates."""
from marvis.agent.presenters.table_presentation import present_tables


KINDS = {"month": "公历月份", "datediff": "日期差", "tenure_months": "平均月时长"}
POLICIES = {"reject": "发现无效日期则拒绝", "missing": "无效日期转为缺失"}


def date_review_tables(binding):
    request = binding["request"]
    rows, references, rules = [], [], []
    for recipe in request["transform"]["recipe"]:
        reference = recipe.get("anchor", "")
        rule = "公历月份 1–12" if recipe["kind"] == "month" else (
            "输入日期减参考日期，取整日差" if recipe.get("unit") == "days" else
            "输入日期减参考日期，整日差 / 30.436875 后向下取整；非日历完整月差")
        rows.append([recipe["col"], recipe["output_col"], KINDS[recipe["kind"]], recipe["date_format"], POLICIES[recipe["invalid_dates"]]])
        rules.append([recipe["output_col"], rule])
        if recipe["kind"] != "month":
            references.append([recipe["output_col"], "固定日期" if recipe["anchor_kind"] == "literal" else "日期字段", reference,
                               recipe.get("anchor_format", "%Y-%m-%d"), POLICIES[recipe.get("anchor_invalid_dates", "reject")]])
    tables = [{"title": "日期衍生来源", "columns": ["项目", "值"],
               "presentation_hints": {"platform_columns": [0], "platform_cells": [[3, 1], [4, 1]]},
               "rows": [["数据", request["dataset_id"]], ["内容 SHA-256", request["content_hash"]],
                        ["时间用途声明", request["time_use_declaration"]], ["声明核实", "未核实"],
                        ["历史可知时间", "未建立证明"]]},
              {"title": "日期衍生定义", "columns": ["输入字段", "输出字段", "衍生方式", "日期格式", "无效日期处理"],
               "presentation_hints": {"raw_columns": [0, 1, 3], "platform_columns": [2, 4]}, "rows": rows},
              {"title": "参考时间定义", "columns": ["输出字段", "参考类型", "参考日期", "参考格式", "无效参考日期处理"],
               "presentation_hints": {"raw_columns": [0, 2, 3], "platform_columns": [1, 4]}, "rows": references},
              {"title": "日期计算口径", "columns": ["输出字段", "计算口径"],
               "presentation_hints": {"raw_columns": [0], "platform_columns": [1]}, "rows": rules}]
    return present_tables(tables)


def render_date_derivation(output):
    context = output.get("preprocessing_context") or {}
    tables = date_review_tables(context) if context else []
    rows = []
    for item in output.get("date_diagnostics", []):
        for role, label in (("input", "输入日期"), ("anchor", "参考日期")):
            if role in item:
                counts = item[role]
                rows.append([item["output_col"], label, counts["valid_dates"], counts["original_missing"], counts["parse_failures"],
                             item["negative_values"] if role == "input" else None])
    tables.append({"title": "日期解析结果", "columns": ["输出字段", "日期角色", "有效日期数", "原始缺失数", "解析失败数", "负差值数"],
                   "presentation_hints": {"raw_columns": [0], "platform_columns": [1], "number_columns": [2, 3, 4, 5]}, "rows": rows})
    tables.append({"title": "日期衍生产物", "columns": ["结果数据", "新增列"],
                   "presentation_hints": {"raw_columns": [0, 1]},
                   "rows": [[output.get("result_dataset_id"), "、".join(output.get("new_columns", []))]]})
    if output.get("parameter_path"):
        tables.append({"title": "日期衍生参数", "columns": ["文件"], "rows": [[output["parameter_path"]]]})
    return "日期衍生完成，已保存新数据及可回放参数。当前活动数据未自动切换；时间用途是未核实的用户声明。", tables
