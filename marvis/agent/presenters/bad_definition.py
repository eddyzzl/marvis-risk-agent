"""Show measured denominators and candidate limitations in the conversation."""


REASONS = {"good_state": "好状态，不作候选", "no_denominator": "无有效分母",
           "insufficient_transitions": "实际转移样本不足", "threshold_not_met": "未严格低于阈值", "eligible": "满足候选条件"}


def bad_definition_tables(review):
    request, result, source = review["request"], review["measurement"], review["source_assumptions"]
    return [
        {"title": "坏定义建议来源", "columns": ["项目", "值"], "rows": [
            ["来源计划", request["source_plan_id"]], ["来源步骤", request["source_step_id"]],
            ["输出版本", request["source_output_ref"]], ["数据", source["dataset_id"]],
            ["内容哈希", review["source_dataset"]["content_hash"]],
            ["原矩阵范围", "全期相邻观测，可能混合账龄或跨缺月"],
            ["本次计算范围", f"MOB {result['from_mob']} → {result['to_mob']}"],
            ["账龄字段", request["mob_col"]], ["账龄来源声明", request["mob_source"]],
            ["状态顺序", source["states"]], ["状态语义声明", "首桶为好，其余为逾期且从轻到重"],
            ["声明状态", "用户声明，尚未核实"],
            ["加权口径", "起始期余额" if result["weight_basis"] == "start_balance" else "实际转移次数"],
            ["回滚阈值（严格小于）", request["roll_back_threshold"]], ["最小实际转移数", request["min_transitions"]],
        ]},
        {"title": "账龄配对范围", "columns": ["项目", "数量"], "rows": [
            ["输入行数", result["counts"]["input_rows"]], ["窗口外行数", result["counts"]["outside_window_rows"]],
            ["缺主体或账龄行数", result["counts"]["missing_id_or_mob_rows"]],
            ["窗口主体数", result["counts"]["window_subjects"]], ["有效配对数", result["counts"]["paired_subjects"]],
            ["缺一期主体数", result["counts"]["missing_endpoint_subjects"]],
            ["缺状态主体数", result["counts"]["missing_status_subjects"]],
        ]},
        {"title": "坏定义候选评估", "columns": ["起始状态", "实际转移数", "加权分母", "回到更好状态比例", "候选资格"],
         "rows": [[r["state"], r["transition_count"], r["weighted_denominator"], r["roll_back_rate"], REASONS[r["eligibility"]]]
                  for r in result["state_assessment"]]},
        {"title": "准确账龄转移矩阵", "columns": ["起始状态", *result["states"]],
         "rows": [[state, *row] for state, row in zip(result["states"], result["matrix"], strict=True)]},
    ]


def render_bad_definition(output):
    review = output.get("suggestion_context")
    if not review:
        return str(output.get("message") or ""), []
    return output["message"], bad_definition_tables(review)
