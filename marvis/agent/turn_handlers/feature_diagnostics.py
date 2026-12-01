"""User-declared feature diagnostics enter the existing plan review boundary."""
from marvis.agent.feature_diagnostic_setup import (
    FEATURE_DIAGNOSTIC_TASK_TYPES, FeatureDiagnosticSetupError, compile_feature_diagnostic_request,
)
from marvis.agent.plan_driver import DriverError
from marvis.agent.presenters.feature_diagnostics import METHODS, DIRECTIONS
from marvis.data.errors import DataLayerError
from marvis.feature.diagnostic_contracts import parse_feature_diagnostic_request
from marvis.feature.diagnostic_review import prepare_feature_diagnostic
from marvis.feature.errors import FeatureError
from marvis.orchestrator.evidence import payload_hash
from . import responses as responses_lane
from . import shared as shared_lane


_INTRO = {
    "bin_feature": "请审阅单变量分箱的来源、拟合与评估成员及方法。仅输出诊断，不修改编码、训练参数或活动数据。",
    "compute_psi": "请审阅两总体 PSI 的来源、两个人群的成员与分箱口径。仅输出诊断，PSI 本身不证明稳定，不修改数据或参数。",
    "correlation_analysis": "请审阅相关性诊断的来源、成员、方法和阈值。仅输出诊断，不删除字段，相关不代表因果。",
}


def _source_rows(context, request):
    return [["数据", request["dataset_id"]], ["内容 SHA-256", request["content_hash"]],
            ["上游参数保证", context["parent_preprocessing_assurance"]]]


def _psi_overview(context):
    request, members = context["request"], context["members"]
    rows = [*_source_rows(context, request), ["特征", request["feature"]], ["分箱数", request["bins"]],
            ["基准分箱", "按基准人群等频切分，缺失独立成箱"], ["每个人群最少行数", request["min_population_rows"]],
            ["特殊值", request.get("sentinel_values") or "无"], ["两人群重叠行数", members["overlap_rows"]],
            ["产物用途", "仅诊断；PSI 不单独证明稳定，不修改数据或参数"]]
    population_rows = [[label, request[key]["column"], "、".join(request[key]["values"]), members[key]["rows"],
                        members[key]["membership_sha256"]] for label, key in (("基准人群", "base"), ("比较人群", "compare"))]
    return [{"title": "PSI 诊断来源", "columns": ["项目", "值"], "presentation_hints": {"platform_columns": [0]}, "rows": rows},
            {"title": "PSI 比较人群", "columns": ["人群", "字段", "取值", "行数", "成员摘要"],
             "presentation_hints": {"platform_columns": [0], "raw_columns": [1, 2, 4], "number_columns": [3]},
             "rows": population_rows}]


def _correlation_overview(context):
    request, members = context["request"], context["members"]
    population = request.get("population")
    scope = (f"{population['column']} = {'、'.join(population['values'])}" if population else "本数据全部行")
    rows = [*_source_rows(context, request), ["特征", "、".join(request["features"])],
            ["相关方法", "Spearman 秩相关" if request["method"] == "spearman" else "Pearson 线性相关"],
            ["相关阈值", request["threshold"]], ["最少成对行数", request["min_pair_rows"]], ["样本范围", scope],
            ["成员行数", members["members"]["rows"]], ["成员摘要", members["members"]["membership_sha256"]],
            ["特殊值", request.get("sentinel_values") or "无"],
            ["VIF 口径", "线性回归；排除全缺失和常量字段后使用共同完整行，不随相关方法改变"],
            ["产物用途", "仅诊断；不删除字段，无法计算的相关显示为空而不是 0"]]
    return [{"title": "相关性诊断来源", "columns": ["项目", "值"], "presentation_hints": {"platform_columns": [0]}, "rows": rows}]


def _overview_tables(proposal):
    context = proposal["slots"]["diagnostic_review"]
    operation = context["request"]["operation"]
    if operation == "compute_psi":
        return _psi_overview(context)
    if operation == "correlation_analysis":
        return _correlation_overview(context)
    request, members = context["request"], context["members"]
    binning, labels, fit = request["binning"], request["labels"], request["fit"]
    parameters = [["方法", METHODS[binning["method"]]], ["单调要求", DIRECTIONS[binning["monotonic"]]]]
    for key, label in (("max_bins", "最多分箱"), ("breakpoints", "手动边界"), ("min_bin_pct", "最小分箱占比"), ("seed", "随机种子")):
        if key in binning:
            parameters.append([label, binning[key]])
    constants = [["WOE 平滑系数", 0.5], ["缺失特征处理", "缺失独立成箱"]]
    if binning["method"] == "tree":
        constants.append(["树最小叶占比", 0.05])
    if binning["method"] == "chimerge":
        constants.extend([["卡方合并概率门槛", 0.05], ["卡方初始箱数上限", 100]])
    return [
        {"title": "分箱诊断来源", "columns": ["项目", "值"], "presentation_hints": {"platform_columns": [0]}, "rows": [
            ["数据", request["dataset_id"]], ["内容 SHA-256", request["content_hash"]], ["特征", request["feature"]],
            *parameters, ["特殊值", request.get("sentinel_values") or "无"],
            *constants, ["上游参数保证", context["parent_preprocessing_assurance"]],
        ]},
        {"title": "分箱拟合与评估成员", "columns": ["样本用途", "分区", "总行数", "有效标签数", "成员摘要"],
         "presentation_hints": {"platform_columns": [0], "raw_columns": [1, 4], "number_columns": [2, 3]},
         "rows": [["拟合样本", "、".join(request["fit"].get("train_values") or []), members["fit"]["rows"],
                   members["fit"]["label_rows"], members["fit"]["membership_sha256"]],
                  *[["分离评估样本", name, row["rows"], row["label_rows"], row["membership_sha256"]] for name, row in members["evaluations"].items()]]},
        {"title": "分箱标签与用途", "columns": ["项目", "值"], "presentation_hints": {"platform_columns": [0]}, "rows": [
            ["标签列", labels["target_col"]], ["标签编码", "1 坏、0 好"],
            ["标签来源", labels["source_declaration"]],
            ["缺失标签", "发现缺失则拒绝" if labels["missing_policy"] == "reject" else "仅排除标签统计"],
            ["拟合范围", "训练分区" if fit["scope"] == "training" else "全量探索"],
            ["分区列", fit.get("split_col")],
            ["标签来源声明", "未核实"], ["独立性与历史可知时间", "未建立证明"],
            ["产物用途", "仅诊断；不修改编码、训练参数或活动数据"],
        ]},
    ]


def _overview(proposal):
    tables = _overview_tables(proposal)
    request = proposal["slots"]["diagnostic_review"]["request"]
    owned = {"方法", "单调要求", "缺失特征处理", "标签编码", "缺失标签", "拟合范围",
             "标签来源声明", "独立性与历史可知时间", "产物用途", "基准分箱", "相关方法", "VIF 口径"}
    for table in tables:
        if table["columns"] != ["项目", "值"]:
            continue
        table["presentation_hints"]["platform_cells"] = [
            [index, 1] for index, row in enumerate(table["rows"])
            if row[0] in owned or (row[0] == "样本范围" and request.get("population") is None)
        ]
    from marvis.agent.presenters.table_presentation import present_tables
    return present_tables(tables)


def handle_feature_diagnostic_request(runtime, repo, task, *, user_text, feature_diagnostic_request=None):
    if task.task_type not in FEATURE_DIAGNOSTIC_TASK_TYPES:
        raise DriverError("请在数据处理、特征分析或建模任务中发起特征诊断。")
    if (shared_lane._active_plan(runtime.plan_repo, task.id) is not None
            or shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起特征诊断。")
    try:
        request = (parse_feature_diagnostic_request(feature_diagnostic_request) if feature_diagnostic_request is not None
                   else compile_feature_diagnostic_request(runtime.settings, task.id, str(user_text or "")))
        proposal = prepare_feature_diagnostic(runtime.settings, task.id, request)
    except (ValueError, FeatureError, KeyError, DataLayerError, OSError) as exc:
        repo.add_agent_message(task.id, role="user", stage="chat", content=str(user_text or ""), metadata={"intent": "feature_diagnostic"})
        repo.add_agent_message(task.id, role="assistant", stage="chat",
            content=(str(exc) if isinstance(exc, (FeatureDiagnosticSetupError, FeatureError)) else
                     "诊断来源或口径未通过核验。请刷新数据，核对字段、人群、分区、标签与参数后重新发起。"),
            metadata={"intent": "feature_diagnostic", "kind": "clarification", "code": "feature_diagnostic_not_grounded"})
        return {"task_id": task.id, "status": "clarification_required", "messages": repo.list_agent_messages(task.id)}
    digest = payload_hash(proposal)
    def persist(conn, turn):
        try:
            current = prepare_feature_diagnostic(runtime.settings, task.id, request)
        except (ValueError, FeatureError, KeyError, DataLayerError, OSError) as exc:
            raise DriverError("诊断来源在发布审阅前变化，请重新发起。") from exc
        if payload_hash(current) != digest:
            raise DriverError("诊断来源在发布审阅前变化，请重新发起。")
        repo.add_agent_message_on_connection(conn, task.id, role="user", stage="chat", content=str(user_text or ""),
                                            metadata={"intent": "feature_diagnostic"})
        for message in turn.messages:
            metadata, content = dict(message.metadata), message.content
            if metadata.get("kind") == "plan_overview":
                metadata["tables"] = _overview(proposal)
                content = _INTRO[request.operation] + "\n" + content
            repo.add_agent_message_on_connection(conn, task.id, role="assistant", stage="chat", content=content, metadata=metadata)
    shared_lane._driver(runtime).start(task_id=task.id, template_id=proposal["template_id"], tier=runtime.tier,
                                      slots=proposal["slots"], _persist_start_turn=persist)
    return responses_lane.join_turn_response(repo, task.id)
