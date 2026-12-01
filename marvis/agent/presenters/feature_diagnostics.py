"""Readable frozen-boundary diagnostics with explicit evidence limitations."""

METHODS = {"equal_frequency": "等频", "quantile": "等频", "equal_width": "等宽", "manual": "手动边界", "chimerge": "卡方合并", "tree": "决策树"}
DIRECTIONS = {"none": "不约束", "auto": "自动方向", "increasing": "递增", "decreasing": "递减", None: "不约束"}
REASONS = {"no_observed_labels": "无有效观察标签", "single_label_class": "标签仅一类", "no_observed_feature_variation": "有效标签样本仅落入一个箱", None: "可计算"}


def render_binning(output):
    # Legacy direct calls keep the original generic presentation.
    if output.get("schema_version") != "reviewed-feature-binning.v1":
        from marvis.agent.renderers import _render_generic
        return _render_generic(output)
    text = "单变量分箱诊断完成。边界仅由拟合样本确定，评估分区使用相同冻结边界；WOE 和 IV 在各样本内重新统计，仅作描述。未修改编码、训练参数或活动数据。标签来源声明未核实，成员分离不证明历史独立性或标签成熟。"
    if output["degraded_binning"]:
        text += " 实际箱数少于请求箱数，请结合常量、重复切点和单调合并检查。"
    tables = [{"title": "分箱诊断结果", "columns": ["项目", "值"],
        "presentation_hints": {"platform_columns": [0], "platform_cells": [[1, 1], [5, 1], [6, 1], [8, 1], [9, 1]]}, "rows": [
            ["特征", output["feature"]], ["方法", METHODS[output["method"]]],
            ["请求箱数", output["requested_bins"]], ["初始箱数", output["initial_bins"]], ["最终箱数", output["actual_bins"]],
            ["单调要求", DIRECTIONS[output["monotonic_requested"]]], ["拟合单调方向", DIRECTIONS[output["monotonic_resolved"]]],
            ["冻结边界", output["edges"]], ["区间约定", "左闭右开，缺失独立成箱"],
            ["WOE 平滑", "每箱好坏计数分别加 0.5；ln(好分布/坏分布)"],
    ]}]
    samples = [("拟合样本", "", output["fit"]), *[("分离评估样本", item["partition"], item) for item in output["evaluations"]]]
    tables.append({"title": "分箱样本诊断", "columns": ["样本用途", "分区", "总行数", "有效标签数", "缺失标签数", "特征缺失数", "特殊值数", "空数值箱数", "IV", "计算状态"],
        "presentation_hints": {"platform_columns": [0, 9], "raw_columns": [1], "number_columns": [2, 3, 4, 5, 6, 7, 8]},
        "rows": [[scope, partition, row["source_rows"], row["label_rows"], row["missing_label_rows"], row["feature_missing_rows"], row["sentinel_rows"], row["empty_numeric_bins"], row["total_iv"], REASONS[row["unavailable_reason"]]] for scope, partition, row in samples]})
    tables.append({"title": "各样本分箱明细", "columns": ["样本用途", "分区", "箱", "下界", "上界", "有效标签数", "坏样本数", "好样本数", "坏率", "WOE", "IV 贡献"],
        "presentation_hints": {"platform_columns": [0, 2], "raw_columns": [1, 3, 4], "number_columns": [5, 6, 7, 9, 10], "percent_columns": [8]},
        "rows": [[scope, partition, "缺失箱" if item["missing"] else str(item["bin_index"] + 1), item["lower"], item["upper"], item["count"], item["bad_count"], item["good_count"], item["bad_rate"], item["woe"], item["iv_contribution"]] for scope, partition, row in samples for item in row["bins"]]})
    return text, tables


PSI_REASONS = {"insufficient_rows": "至少一个人群行数低于约定下限", "base_not_binnable": "基准人群取值不足两类，无法分箱", None: "可计算"}
CORRELATION_REASONS = {"insufficient_pairs": "成对样本少于约定下限", "constant_on_paired_rows": "成对样本上有一侧为常量",
                       "not_computable": "无法计算", None: "可计算"}
VIF_REASONS = {"excluded_all_missing": "字段全部缺失", "excluded_constant": "字段为常量",
               "constant_on_complete_rows": "完整行上为常量", "fewer_than_two_usable_features": "可用字段不足两个",
               "insufficient_complete_rows": "完整行不足", None: "可计算"}


def render_psi(output):
    if output.get("schema_version") != "reviewed-feature-psi.v1":
        from marvis.agent.renderers import _render_generic
        return _render_generic(output)
    text = ("两总体 PSI 诊断完成。分箱边界只由基准人群确定，缺失独立成箱。PSI 只描述两组分布差异，"
            "单凭它不能证明稳定，也不说明原因；未修改数据或参数。")
    if output["status"] != "available":
        text = "两总体 PSI 未计算：" + PSI_REASONS[output["unavailable_reason"]] + "。" + text
    if output["overlap_rows"]:
        text += f" 两个人群有 {output['overlap_rows']} 行重叠，不能据此视为独立总体。"
    populations = [["基准人群", output["base"]], ["比较人群", output["compare"]]]
    tables = [
        {"title": "PSI 诊断结果", "columns": ["项目", "值"], "presentation_hints": {"platform_columns": [0], "platform_cells": [[2, 1]]}, "rows": [
            ["特征", output["feature"]], ["PSI", output["psi"]], ["计算状态", PSI_REASONS[output["unavailable_reason"]]],
            ["请求箱数", output["requested_bins"]], ["实际箱数", output["actual_bins"]], ["冻结边界", output["edges"]],
            ["缺失率（基准）", output["missing_rate_expected"]], ["缺失率（比较）", output["missing_rate_actual"]],
            ["两人群重叠行数", output["overlap_rows"]]]},
        {"title": "PSI 比较人群", "columns": ["人群", "字段", "取值", "行数", "数值行数", "缺失行数", "特殊值行数"],
         "presentation_hints": {"platform_columns": [0], "raw_columns": [1, 2], "number_columns": [3, 4, 5, 6]},
         "rows": [[label, row["column"], "、".join(row["values"]), row["rows"], row["finite_rows"], row["missing_rows"],
                   row["sentinel_rows"]] for label, row in populations]},
        {"title": "PSI 分箱明细", "columns": ["箱", "下界", "上界", "基准行数", "基准占比", "比较行数", "比较占比", "PSI 贡献"],
         "presentation_hints": {"platform_columns": [0], "raw_columns": [1, 2], "number_columns": [3, 5, 7],
                                "percent_columns": [4, 6]},
         "rows": [["缺失箱" if row["missing"] else str(row["bin_index"] + 1), row["lower"], row["upper"], row["base_count"],
                   row["base_share"], row["compare_count"], row["compare_share"], row["psi_contribution"]]
                  for row in output["bins"]]},
    ]
    return text, tables


def render_correlation(output):
    if output.get("schema_version") != "reviewed-feature-correlation.v1":
        from marvis.agent.renderers import _render_generic
        return _render_generic(output)
    method = "Spearman 秩相关" if output["method"] == "spearman" else "Pearson 线性相关"
    high = output["high_correlation_pairs"]
    text = (f"相关性诊断完成（{method}，阈值 {output['threshold']}）。{len(high)} 对达到阈值。"
            "无法计算的相关显示为空，不当作不相关；VIF 始终是线性回归口径。未删除任何字段，相关不代表因果。")
    tables = [
        {"title": "成对相关", "columns": ["特征 A", "特征 B", "相关系数", "成对行数", "达到阈值", "计算状态"],
         "presentation_hints": {"raw_columns": [0, 1], "number_columns": [2, 3], "platform_columns": [4, 5]},
         "rows": [[row["left"], row["right"], row["correlation"], row["paired_rows"],
                   None if row["exceeds_threshold"] is None else ("是" if row["exceeds_threshold"] else "否"),
                   CORRELATION_REASONS[row["unavailable_reason"]]] for row in output["pairs"]]},
        {"title": "特征概况与 VIF", "columns": ["特征", "非缺失行数", "不同取值数", "VIF", "VIF 状态"],
         "presentation_hints": {"raw_columns": [0], "number_columns": [1, 2, 3], "platform_columns": [4]},
         "rows": [[profile["feature"], profile["non_missing_rows"], profile["distinct_values"], vif["vif"],
                   VIF_REASONS[vif["unavailable_reason"]]] for profile, vif in zip(output["feature_profiles"], output["vif"])]},
        {"title": "相关性诊断口径", "columns": ["项目", "值"], "presentation_hints": {"platform_columns": [0], "platform_cells": [[0, 1]] if output["members"]["scope"] == "all_rows" else []}, "rows": [
            ["样本范围", "本数据全部行" if output["members"]["scope"] == "all_rows" else
             f"{output['members']['column']} = {'、'.join(output['members']['values'])}"],
            ["成员行数", output["members"]["rows"]], ["最少成对行数", output["min_pair_rows"]],
            ["VIF 使用的完整行数", output["vif_complete_rows"]]]},
    ]
    return text, tables
