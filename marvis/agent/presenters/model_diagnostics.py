"""Display complete evidence and unavailable states in the conversation flow."""

_BOUNDARY = "本次只提供诊断证据。声明未核实、标签成熟度未知；不证明业务达标、分群建模收益或公平/合规通过。"
_STATES = {"available": "可用", "empty_month": "空月份", "all_missing": "全缺失",
           "small_sample": "小样本", "single_class": "仅一种标签", "insufficient_samples": "样本不足",
           "no_valid_labels": "无有效标签", "legacy_baseline_excludes_all_missing": "历史基准不含缺失箱"}


def _number(value):
    return "不可用" if value is None else f"{value:.4f}"


def _context(output):
    binding = output.get("diagnostic_context") or {}
    tables = []
    if binding.get("datasets"):
        tables.append({"title": "诊断来源", "columns": ["数据", "内容哈希"],
                       "rows": [[row["dataset_id"], row["content_hash"]] for row in binding["datasets"]]})
    return tables


def render_model_segments(output):
    pooled = output["pooled"]
    rows = []
    for group in [{"segment": "全部评估样本", **pooled}, *output["segments"]]:
        label = {"(missing)": "缺失分群", "__default__": "小样本分群合并"}.get(group["segment"], group["segment"])
        rows.append([label, group["sample_count"], _number(group.get("bad_rate")),
                     _number(group.get("ks")), _number(group.get("auc")),
                     "、".join(_STATES.get(reason, reason) for reason in group.get("unavailable_reasons", [])) or "可用"])
    spread = (_number(output.get("segment_ks_spread")) if pooled.get("segment_ks_spread_status") == "available"
              else "不可用：不足两个可比较分群")
    return "同一模型分群表现已计算；没有训练新的分群模型。" + _BOUNDARY, [
        {"title": "同一模型分群表现", "columns": ["分群", "有效样本数", "坏样本率", "KS", "AUC", "状态"], "rows": rows},
        {"title": "分群诊断口径", "columns": ["项", "值"], "rows": [
            ["评估分区", output["split"]], ["最小分群样本", output["min_group_rows"]],
            ["可比较分群数", pooled.get("comparable_segment_count", 0)], ["分群 KS 差值", spread],
            ["无效标签或分数排除数", pooled.get("excluded_invalid_label_or_score_count", 0)],
            ["缺失分群数", pooled.get("missing_segment_count", 0)],
            ["缺失分群排除数", pooled.get("excluded_missing_segment_count", 0)],
        ]},
        *_context(output),
    ]


def render_reviewed_csi(output):
    context = output["diagnostic_context"]
    current = context.get("baseline_distribution_mode") == "actual_training_with_missing"
    text = ("特征 CSI 趋势已计算；已保留全部请求特征，未截断。"
            + ("使用训练实际分布与独立缺失箱。" if current else "使用历史非缺失均匀分布基准，不能与新版本混为可比趋势。")
            + _BOUNDARY)
    levels = {"green": "低于预警阈值", "amber": "达到预警阈值", "red": "达到失败阈值", "n/a": "不可用"}
    rows = []
    for row in output["per_feature_trend"]:
        rows.append([row["month"], row["feature"], _number(row.get("csi")), row.get("total_sample_count"),
                     row["sample_count"], _STATES.get(row.get("sample_status"), row.get("sample_status")),
                     _STATES.get(row.get("unavailable_reason"), row.get("unavailable_reason") or "—"),
                     _number(row.get("missing_rate_expected")), _number(row.get("missing_rate_actual"))])
    tables = [
        {"title": "逐月 CSI 技术阈值", "columns": ["月份", "最大 CSI", "技术阈值状态"], "rows": [
            [row["month"], _number(row.get("metric")), levels.get(row["level"], row["level"])] for row in output["trend"]
        ]},
        {"title": "全部请求特征 CSI", "columns": ["月份", "特征", "CSI", "总样本数", "非缺失数", "样本状态", "不可用原因", "基准缺失率", "本期缺失率"], "rows": rows},
        {"title": "比较口径", "columns": ["项", "值"], "rows": [
            ["PSI 版本", context["psi_version"]], ["预警技术阈值", context["thresholds"]["warn"]],
            ["失败技术阈值", context["thresholds"]["fail"]], ["请求特征数", len(context["requested_features"])],
            ["展示特征/月记录数", context["feature_row_count"]], ["小样本提示门槛", context["small_sample_threshold"]],
        ]},
    ]
    if output.get("red_flags"):
        tables.append({"title": "月份缺口", "columns": ["提示"], "rows": [[row["message"]] for row in output["red_flags"]]})
    return text, tables + _context(output)
