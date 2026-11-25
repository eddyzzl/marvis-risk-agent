"""Present calibration metrics without inventing independence or improvement."""


def render_calibration(output):
    context = output.get("calibration_context") or {}
    request = context.get("request") or {}
    scope = ("校准器拟合与评估行分离" if output.get("evaluated_on") == "calibrator_disjoint_rows"
             else str(output.get("evaluated_on") or "未记录"))
    tables = [{"title": "校准结果", "columns": ["项目", "值"], "rows": [
        ["模型", output.get("artifact_id")], ["方法", output.get("method")], ["评估范围", scope],
        ["拟合分区", request.get("fit_values", output.get("fit_split"))],
        ["评估分区", request.get("evaluation_values") or request.get("fit_values") or output.get("eval_split")],
        ["拟合样本量", output.get("fit_sample_count")], ["评估样本量", output.get("sample_count")],
        ["校准前 Brier", output.get("brier_raw")], ["校准后 Brier", output.get("brier_calibrated")],
        ["校准前 ECE", output.get("ece_raw")], ["校准后 ECE", output.get("ece_calibrated")],
        ["PMML 包含本次校准", "否" if output.get("pmml_includes_calibration") is False else "未核实"],
    ]}]
    curves = output.get("reliability_curve") or []
    if curves:
        tables.append({"title": "校准评估分箱", "columns": ["评分类型", "分箱", "样本量", "平均概率", "实际坏率"],
                       "rows": [[row.get("score_type"), row.get("bin"), row.get("sample_count"),
                                 row.get("avg_predicted_pd"), row.get("observed_bad_rate")] for row in curves]})
    return ("模型校准参数已更新，原模型文件和 PMML 保持不变。拟合与评估口径见表；"
            "本次结果不证明与原模型训练独立，也不代表已通过业务或生产验收。监控仍使用训练基准的原模型分数。", tables)
