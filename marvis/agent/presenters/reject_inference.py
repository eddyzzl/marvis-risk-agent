"""Deterministic counts and explicit hypotheses; no invented model improvement."""


def render_reject_inference(output):
    diagnostics = output.get("diagnostics") or {}
    if not output.get("reject_inference_context"):
        return ("拒绝推断结果已保存。推断标签不是观察结果；后续评估仅使用真实标签样本。", [
            {"title": "拒绝推断结果", "columns": ["项目", "值"], "rows": [
                ["结果数据", output.get("result_dataset_id")], ["推断目标列", output.get("target_col")],
                ["样本权重列", output.get("sample_weight_col")], ["工具诊断", diagnostics],
            ]},
        ])
    return ("拒绝推断完成，结果保存为新数据。原标签保持不变，推断标签与权重仅用于训练；"
            "不代表偏差已纠正或模型已改善，来源声明仍未核实。当前活动数据未自动切换。", [
        {"title": "拒绝推断结果", "columns": ["项目", "值"], "rows": [
            ["结果数据", output.get("result_dataset_id")], ["推断目标列", output.get("target_col")],
            ["样本权重列", output.get("sample_weight_col")], ["方法", diagnostics.get("method")],
            ["训练观察行数", diagnostics.get("accepted_rows")], ["训练拒绝行数", diagnostics.get("rejected_rows")],
            ["保留观察评估行数", diagnostics.get("observed_holdout_rows")],
            ["排除未观察评估行数", diagnostics.get("excluded_unobserved_holdout_rows")],
            ["输出行数", diagnostics.get("output_rows")], ["拒绝坏率假设", diagnostics.get("reject_bad_rate_assumption")],
            ["实际加权推断坏率", diagnostics.get("effective_inferred_bad_rate")],
            ["拒绝样本权重", diagnostics.get("reject_weight")],
        ]},
    ])
