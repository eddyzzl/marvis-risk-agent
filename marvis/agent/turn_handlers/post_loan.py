"""Review a local servicing analysis before any account-level computation."""
import json

from marvis.agent.plan_driver import DriverError
from marvis.agent.post_loan_setup import PostLoanSetupError, TITLES, compile_post_loan_request
from marvis.agent.presenters.table_presentation import present_tables
from marvis.data.errors import DataLayerError
from marvis.risk_context.post_loan_review import (
    PostLoanAssessmentRequest, prepare_post_loan_assessment, validate_post_loan_review,
)
from . import responses, shared


_LABELS = {
    "account_col": "账户字段", "observation_at_col": "观察时间列", "known_at_col": "可知时间列",
    "availability_basis": "时点依据", "score_col": "行为分数列", "score_source": "评分来源",
    "score_direction": "分数方向", "threshold": "预警阈值", "evaluation": "评估口径", "rules": "规则",
    "observation_at": "观察时点", "currency_col": "币种列", "current_limit_col": "当前额度列",
    "used_balance_col": "已用余额列", "amount_unit": "金额单位", "currency_units": "币种定义",
    "balance_floor_policy": "余额下限处理", "risk_scenario": "风险情景",
    "rule_id": "规则名称", "condition": "条件", "currency": "币种", "target_limit_minor": "目标额度（最小单位）",
    "target_limit_col": "目标额度列", "minor_unit_exponent": "金额小数位", "definition_source": "定义来源",
    "split_col": "评估分区列", "evaluation_value": "评估分区值", "label_col": "标签列", "bad_value": "坏标签值",
    "label_source": "标签来源", "mature_at_col": "成熟时间列", "label_known_at_col": "标签可知时间列",
    "as_of": "评估截止", "pd_horizon_months": "PD 期限（月）", "basis": "情景依据", "utilization": "使用率",
    "pd": "PD", "lgd": "LGD",
}
_CHOICES = {"score_direction": {"higher_is_riskier": "高分高风险", "higher_is_better": "高分低风险"},
            "amount_unit": {"minor": "最小货币单位", "major": "主货币单位"},
            "balance_floor_policy": {"exclude": "排除", "floor_at_balance": "以已用余额为下限"}}


def _review_tables(review):
    request = review["request"]
    rows = [["数据", request["dataset_id"]], ["内容 SHA-256", request["content_hash"]], ["来源行数", review["source_rows"]]]
    tables = []
    def fields(items):
        result = []
        for key, value in items.items():
            if value is None:
                continue
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
            else:
                value = _CHOICES.get(key, {}).get(value, value)
            result.append([_LABELS.get(key, key), value])
        return result

    def table(title, entries):
        choices = {_LABELS[key] for key in _CHOICES}
        return {"title": title, "columns": ["项目", "值"], "rows": entries,
                "presentation_hints": {
                    "platform_columns": [0],
                    "platform_cells": [[i, 1] for i, (name, _) in enumerate(entries) if name in choices],
                    "raw_cells": [[i, 1] for i, (name, _) in enumerate(entries) if name not in choices],
                }}

    for key, value in request["declaration"].items():
        if isinstance(value, list):
            for idx, item in enumerate(value, 1):
                tables.append(table(f"{_LABELS[key]} {idx}", fields(item)))
        elif isinstance(value, dict):
            tables.append(table(_LABELS[key], fields(value)))
        elif key != "schema_version":
            rows.extend(fields({key: value}))
    return present_tables([table("来源与口径", rows), *tables])


def handle_post_loan_request(runtime, repo, task, *, user_text, post_loan_request=None):
    if task.task_type != "strategy":
        raise DriverError("请在策略任务中发起贷后测算。")
    if shared._active_plan(runtime.plan_repo, task.id) is not None or shared.latest_open_gate(repo.list_agent_messages(task.id)):
        raise DriverError("请完成或取消当前计划后，再发起贷后测算。")
    from marvis.agent.post_loan_setup import is_collection_scorecard_start
    collection = ((post_loan_request or {}).get("operation") == "collection_scorecard"
                  or (post_loan_request is None and is_collection_scorecard_start(user_text)))
    try:
        if collection:
            from marvis.collection.scorecard_intake import from_named_recipe
            from marvis.collection.scorecard_review import (
                CollectionScorecardRequest, prepare_collection_scorecard, verify_scorecard_on_connection,
            )
            from marvis.collection.service import CollectionService

            actor = getattr(runtime.local_principal, "id", None)
            service = CollectionService(runtime.settings)
            request = (CollectionScorecardRequest.model_validate(post_loan_request) if post_loan_request is not None
                       else from_named_recipe(service, task.id, actor, user_text))
            proposal = prepare_collection_scorecard(runtime.settings, task.id, request, actor)
        else:
            request = (PostLoanAssessmentRequest.model_validate(post_loan_request) if post_loan_request is not None
                       else compile_post_loan_request(runtime.settings, task.id, str(user_text or "")))
            proposal = prepare_post_loan_assessment(runtime.settings, task.id, request)
    except (DataLayerError, ValueError, KeyError, OSError) as exc:
        repo.add_agent_message(task.id, role="user", stage="chat", content=user_text, metadata={"intent": "post_loan"})
        repo.add_agent_message(task.id, role="assistant", stage="chat",
            content=("请选择自己的催收队列和特征材料，或指定已登记的评分口径材料。" if collection else
                     str(exc) if isinstance(exc, PostLoanSetupError) else "请核对数据版本、字段、时点及规则，再发起贷后测算。"),
            metadata={"intent": "post_loan", "kind": "clarification", "code": "post_loan_review_unavailable"})
        return {"task_id": task.id, "status": "clarification_required", "messages": repo.list_agent_messages(task.id)}
    review = proposal["slots"]["post_loan_review"]

    def persist(conn, turn):
        try:
            if collection:
                verify_scorecard_on_connection(service, conn, task.id, review, actor)
            else:
                validate_post_loan_review(runtime.settings, task.id, review)
        except (DataLayerError, ValueError, KeyError, OSError) as exc:
            raise DriverError("贷后测算来源已变化，请刷新后重新审阅。") from exc
        repo.add_agent_message_on_connection(conn, task.id, role="user", stage="chat", content=user_text, metadata={"intent": "post_loan"})
        for message in turn.messages:
            content, metadata = message.content, dict(message.metadata)
            if metadata.get("kind") == "plan_overview":
                if collection:
                    from marvis.agent.presenters.collection_scorecard import collection_review_tables
                    metadata["tables"] = collection_review_tables(review)
                else:
                    metadata["tables"] = _review_tables(review)
                content = f"{TITLES[request.operation]}：请审阅数据来源、时点及测算口径。\n{content}"
            repo.add_agent_message_on_connection(conn, task.id, role="assistant", stage="chat", content=content, metadata=metadata)
    shared._driver(runtime).start(task_id=task.id, template_id=proposal["template_id"], tier=runtime.tier,
                                  slots=proposal["slots"], _persist_start_turn=persist)
    return responses.join_turn_response(repo, task.id)
