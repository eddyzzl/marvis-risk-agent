"""Review user-owned reject-inference assumptions before ordinary plan confirmation."""

from marvis.agent.plan_driver import DriverError
from marvis.agent.calibration_setup import CalibrationSetupError, compile_calibration_request
from marvis.data.errors import DataLayerError
from marvis.feature.errors import FeatureError
from marvis.orchestrator.evidence import payload_hash
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.calibration_contracts import CalibrationRequest
from marvis.packs.modeling.calibration_review import prepare_calibration
from . import responses as responses_lane
from . import shared as shared_lane


def _overview(proposal):
    binding = proposal["slots"]["calibration_review"]
    request = binding["request"]
    return [
        {"title": "校准来源", "columns": ["项目", "值"], "rows": [
            ["实验", request["experiment_id"]], ["模型版本", binding["artifact_sha256"]],
            ["数据", request["dataset_id"]], ["内容哈希", request["content_hash"]],
            ["输入空间", request["input_space"]], ["数据来源声明", request["source_declaration"]],
            ["观察标签", request["target_col"]], ["标签来源声明", request["label_source"]],
            ["标签编码", "1 坏、0 好"], ["来源状态", "用户声明，尚未核实"],
        ]},
        {"title": "拟合与评估范围", "columns": ["项目", "值"], "rows": [
            ["分区字段", request["split_col"]], ["拟合分区", request["fit_values"]],
            ["评估分区", request["evaluation_values"] if request["evaluation_mode"] == "separate" else request["fit_values"]],
            ["评估方式", "校准器拟合与评估行分离" if request["evaluation_mode"] == "separate" else "拟合同样本评估"],
            ["拟合有效样本", binding["members"]["fit"]["used_rows"]],
            ["拟合坏样本", binding["members"]["fit"]["positive_count"]],
            ["评估有效样本", binding["members"]["evaluation"]["used_rows"]],
            ["评估坏样本", binding["members"]["evaluation"]["positive_count"]],
            ["拟合排除缺失标签", binding["members"]["fit"]["excluded_missing_labels"]],
            ["评估排除缺失标签", binding["members"]["evaluation"]["excluded_missing_labels"]],
            ["缺失标签处理", "有缺失即停止" if request["missing_label_policy"] == "reject" else "排除缺失标签"],
            ["独立性", "未证明评估样本与原模型训练独立，也未核实标签成熟度"],
        ]},
        {"title": "模型更新", "columns": ["项目", "值"], "rows": [
            ["方法", request["method"]], ["最小样本量", request["min_samples"]], ["分箱数", request["n_bins"]],
            ["评分口径", "原模型输出的 1 坏概率"], ["已有校准", binding["previous_calibration"] or "无"],
            ["更新范围", "替换当前模型的校准参数；原模型文件和 PMML 保持不变"],
            ["监控基准", "仍使用原模型未校准分数，避免混用分数口径"],
        ]},
    ]


def handle_calibration_request(runtime, repo, task, *, user_text, calibration_request=None):
    if task.task_type != "modeling":
        raise DriverError("请在建模任务中发起模型校准。")
    if (shared_lane._active_plan(runtime.plan_repo, task.id) is not None
            or shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起模型校准。")
    errors = (ValueError, ModelingError, FeatureError, KeyError, DataLayerError, OSError)
    try:
        request = (CalibrationRequest.model_validate(calibration_request) if calibration_request is not None
                   else compile_calibration_request(runtime.settings, task.id, str(user_text or "")))
        proposal = prepare_calibration(runtime.settings, task.id, request)
    except errors as exc:
        repo.add_agent_message(task.id, role="user", stage="chat", content=str(user_text or ""), metadata={"intent": "calibration"})
        repo.add_agent_message(task.id, role="assistant", stage="chat",
            content=(str(exc) if isinstance(exc, CalibrationSetupError) else
                     "模型校准来源或假设未通过核验。请核对模型版本、观察标签、拟合与评估分区、输入空间及更新声明后重新发起。"),
            metadata={"intent": "calibration", "kind": "clarification", "code": "calibration_inputs_not_grounded"})
        return {"task_id": task.id, "status": "clarification_required", "messages": repo.list_agent_messages(task.id)}
    digest = payload_hash(proposal)

    def persist(conn, turn):
        try:
            current = prepare_calibration(runtime.settings, task.id, request)
        except errors as exc:
            raise DriverError("模型校准来源在发布审阅前变化，请重新发起。") from exc
        if payload_hash(current) != digest:
            raise DriverError("模型校准来源在发布审阅前变化，请重新发起。")
        repo.add_agent_message_on_connection(conn, task.id, role="user", stage="chat", content=str(user_text or ""),
                                             metadata={"intent": "calibration", "request_source": "typed_user_request" if calibration_request is not None else "natural_request"})
        for message in turn.messages:
            metadata = {**message.metadata, "calibration_proposal": proposal, "calibration_proposal_hash": digest}
            content = message.content
            if metadata.get("kind") == "plan_overview":
                metadata["tables"] = _overview(proposal)
                content = "模型校准：请审阅拟合和评估口径。本次将更新现有模型校准参数，PMML 不变；样本分离不证明原模型训练独立性。\n" + content
            repo.add_agent_message_on_connection(conn, task.id, role="assistant", stage="chat", content=content, metadata=metadata)

    shared_lane._driver(runtime).start(task_id=task.id, template_id=proposal["template_id"], tier=runtime.tier,
                                      slots=proposal["slots"], _persist_start_turn=persist)
    return responses_lane.join_turn_response(repo, task.id)
