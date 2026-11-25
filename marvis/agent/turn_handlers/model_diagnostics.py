"""Shared natural/typed intake into fixed, reviewed diagnostic plans."""

from marvis.agent.model_diagnostic_setup import (
    ModelDiagnosticSetupRequest,
    compile_model_diagnostic_request,
    prepare_model_diagnostic,
)
from marvis.agent.plan_driver import DriverError
from marvis.data.errors import DataLayerError
from marvis.domain import TASK_TYPE_MODELING
from marvis.orchestrator.evidence import payload_hash
from marvis.packs.strategy.diagnostic_binding import diagnostic_workspace_digest
from . import responses as responses_lane
from . import shared as shared_lane


_TITLES = {"feature_csi_trend": "特征 CSI 趋势诊断", "segment_value_evaluation": "单模型分群表现诊断"}
_FIELDS = {"experiment_id": "实验", "artifact_id": "模型产物", "dataset_id": "数据", "dataset_ids": "逐月数据",
           "feature_cols": "特征", "month_col": "月份列", "months": "月份", "thresholds": "技术阈值",
           "target_col": "标签列", "split_col": "分区列", "split": "评估分区", "split_value": "原分区取值",
           "segment_col": "分群列", "min_group_rows": "最小分群样本", "max_segments": "最多分群",
           "missing_segment_policy": "缺失分群", "label_encoding": "标签编码", "label_source": "标签来源",
           "missing_label_policy": "缺失标签", "source_declaration": "数据口径"}


def _overview_tables(proposal):
    slots = proposal["slots"]
    binding = slots["diagnostic_binding"]
    return [
        {"title": "诊断输入审阅", "columns": ["字段", "值"], "rows": [
            [_FIELDS.get(key, key), value] for key, value in slots.items() if key != "diagnostic_binding"
        ]},
        {"title": "来源版本与特征空间", "columns": ["数据", "内容哈希", "空间依据"], "rows": [
            [row["dataset_id"], row["content_hash"],
             "原实验数据" if space["mode"] == "original_experiment_frame" else "相同冻结预处理的认证凭据"]
            for row, space in zip(binding["datasets"], binding["feature_spaces"], strict=True)
        ]},
        {"title": "诊断口径声明（未核实）", "columns": ["口径", "声明"], "rows": [
            [_FIELDS.get(key, key), value] for key, value in binding["declarations"].items()
        ]},
        {"title": "评估成员", "columns": ["月份/分区", "行数"], "rows": [
            [row.get("month", row.get("split")), row["row_count"]] for row in binding["members"]
        ]},
    ]


def handle_model_diagnostic_request(runtime, repo, task, *, user_text, model_diagnostic_request=None):
    if task.task_type != TASK_TYPE_MODELING:
        raise DriverError("模型诊断只能在拥有实验的建模任务中发起。")
    if (shared_lane._active_plan(runtime.plan_repo, task.id) is not None
            or shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起模型诊断。")
    workspace = diagnostic_workspace_digest(runtime.settings.db_path, task.id)
    try:
        request = (ModelDiagnosticSetupRequest.model_validate(model_diagnostic_request)
                   if model_diagnostic_request is not None else
                   compile_model_diagnostic_request(runtime.settings, task.id, str(user_text or "")))
        proposal = prepare_model_diagnostic(runtime.settings, task.id, request, expected_workspace=workspace)
    except (ValueError, KeyError, DataLayerError, OSError) as exc:
        repo.add_agent_message(task.id, role="user", stage="chat", content=str(user_text or ""),
                               metadata={"intent": "model_diagnostic"})
        repo.add_agent_message(task.id, role="assistant", stage="chat", content=str(exc), metadata={
            "intent": "model_diagnostic", "kind": "clarification", "code": "model_diagnostic_inputs_not_grounded",
        })
        return {"task_id": task.id, "status": "clarification_required", "messages": repo.list_agent_messages(task.id)}
    digest = payload_hash(proposal)

    def persist(conn, turn):
        try:
            current = prepare_model_diagnostic(runtime.settings, task.id, request, expected_workspace=workspace)
        except (ValueError, KeyError, DataLayerError, OSError) as exc:
            raise DriverError("模型诊断来源在审阅发布前已变化，请重新发起。") from exc
        if payload_hash(current) != digest:
            raise DriverError("模型诊断来源在审阅发布前已变化，请重新发起。")
        repo.add_agent_message_on_connection(conn, task.id, role="user", stage="chat", content=str(user_text or ""),
            metadata={"intent": "model_diagnostic", "request_source": "typed_user_request" if model_diagnostic_request is not None else "natural_request"})
        for message in turn.messages:
            metadata = {**message.metadata, "model_diagnostic_proposal": proposal,
                        "model_diagnostic_proposal_hash": digest}
            content = message.content
            if metadata.get("kind") == "plan_overview":
                metadata["tables"] = _overview_tables(proposal)
                content = (_TITLES[request.operation] + "：请核对输入、来源版本与口径后开始。\n"
                           "来源声明未核实，标签成熟度未知；技术阈值、小样本或分群差异均不构成业务、公平或合规验收。\n" + content)
            repo.add_agent_message_on_connection(conn, task.id, role="assistant", stage="chat", content=content, metadata=metadata)

    shared_lane._driver(runtime).start(
        task_id=task.id, template_id=proposal["template_id"], tier=runtime.tier,
        slots=proposal["slots"], _persist_start_turn=persist,
    )
    return responses_lane.join_turn_response(repo, task.id)
