"""Compile declared servicing analysis settings; leave unspecified business inputs unresolved."""
from __future__ import annotations

import re

from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.packs.strategy.legacy_adapter import legacy_condition_to_expression
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.datasets import DatasetRepository

COMMANDS = {"发起催收评分卡": "collection_scorecard", "发起贷后预警": "early_warning", "发起额度调整测算": "limit_adjustment"}
TITLES = {"collection_scorecard": "催收评分卡", "early_warning": "贷后预警", "limit_adjustment": "额度调整测算"}
_COMMON = {"账户字段": "account_col", "观察时间列": "observation_at_col", "可知时间列": "known_at_col",
           "时点依据": "availability_basis"}
_WARNING = {"分数列": "score_col", "评分来源": "score_source", "分数方向": "score_direction", "阈值": "threshold"}
_LIMIT = {"观察时点": "observation_at", "币种列": "currency_col", "当前额度列": "current_limit_col",
          "已用余额列": "used_balance_col", "金额单位": "amount_unit", "余额下限处理": "balance_floor_policy"}
_EVALUATION = {"评估分区列": "split_col", "评估分区值": "evaluation_value", "标签列": "label_col",
               "坏标签值": "bad_value", "标签来源": "label_source", "成熟时间列": "mature_at_col",
               "标签可知时间列": "label_known_at_col", "评估截止": "as_of"}
_SCENARIO = {"情景依据": "basis", "PD期限月数": "pd_horizon_months", "PD": "pd", "LGD": "lgd",
             "使用率": "utilization"}
_CHOICES = {"score_direction": {"高分高风险": "higher_is_riskier", "高分低风险": "higher_is_better"},
            "balance_floor_policy": {"排除": "exclude", "以已用余额为下限": "floor_at_balance"},
            "amount_unit": {"最小单位": "minor", "主单位": "major"}}


class PostLoanSetupError(ValueError):
    pass


def post_loan_command(text):
    return COMMANDS.get(str(text or "").strip().removesuffix("。").removeprefix("请"))


def is_post_loan_start(text):
    first = re.split(r"[；;\n]", str(text or ""), maxsplit=1)[0]
    return post_loan_command(first) is not None


def is_collection_scorecard_start(text):
    first = re.split(r"[；;\n]", str(text or ""), maxsplit=1)[0]
    return post_loan_command(first) == "collection_scorecard"


def _parts(value, count, field):
    parts = [part.strip() for part in value.split("|")]
    if len(parts) != count or not all(parts):
        raise PostLoanSetupError(f"请核对{field}的名称、条件及参数。")
    return parts


def _value(key, value):
    if key in _CHOICES:
        return _CHOICES[key].get(value, value)
    if key in {"pd", "lgd", "utilization"}:
        return {"column": value[2:]} if value.startswith("列/") else float(value)
    if key in {"pd_horizon_months", "bad_value"}:
        return int(value)
    return float(value) if key == "threshold" else value


def parse_post_loan_text(text):
    clauses = [part.strip() for part in re.split(r"[；;\n]", str(text or "")) if part.strip()]
    op = post_loan_command(clauses[0]) if clauses else None
    if not op or "？" in text or "?" in text:
        raise PostLoanSetupError("请明确发起贷后预警或额度调整测算，并填写观察口径。")
    main = {**_COMMON, **(_WARNING if op == "early_warning" else _LIMIT)}
    extra = _EVALUATION if op == "early_warning" else _SCENARIO
    declarations, optional = {}, {}
    dataset = None
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:]+)[：:]\s*(.+)", clause)
        if not match:
            raise PostLoanSetupError("请用字段名和取值声明贷后测算口径。")
        key, value = (s.strip() for s in match.groups())
        if key == "数据" and dataset is None:
            dataset = value
        elif key == "行为规则" and op == "early_warning":
            name, condition = _parts(value, 2, key)
            declarations.setdefault("rules", []).append({"rule_id": name, "condition": legacy_condition_to_expression(condition)})
        elif key == "调额规则" and op == "limit_adjustment":
            name, currency, condition, target = _parts(value, 4, key)
            amount = {"target_limit_col": target[2:]} if target.startswith("列/") else {"target_limit_minor": int(target)}
            declarations.setdefault("rules", []).append({"rule_id": name, "currency": currency,
                "condition": legacy_condition_to_expression(condition), **amount})
        elif key == "币种定义" and op == "limit_adjustment":
            currency, exponent, basis = _parts(value, 3, key)
            declarations.setdefault("currency_units", []).append({"currency": currency,
                "minor_unit_exponent": int(exponent), "definition_source": basis})
        elif key in main and main[key] not in declarations:
            declarations[main[key]] = _value(main[key], value)
        elif key in extra and extra[key] not in optional:
            optional[extra[key]] = _value(extra[key], value)
        else:
            raise PostLoanSetupError("贷后请求中有重复或不支持的字段，请核对后重新发起。")
    if not dataset:
        raise PostLoanSetupError("请选择本任务的已登记数据。")
    if optional:
        declarations["evaluation" if op == "early_warning" else "risk_scenario"] = optional
    return op, dataset, declarations


def compile_post_loan_request(settings, task_id, text):
    from marvis.risk_context.post_loan_review import PostLoanAssessmentRequest

    operation, dataset, declaration = parse_post_loan_text(text)
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    matches = [item for item in registry.list_for_task(task_id) if
               (item.id == workspace.active_dataset_id if dataset == "当前数据" else
                dataset in {item.id, (registry.source_identity(item.id) or {}).get("original_name")})]
    if len(matches) != 1:
        raise PostLoanSetupError("数据来源缺失或重名，请选择本任务的已登记数据。")
    return PostLoanAssessmentRequest.model_validate({"operation": operation, "dataset_id": matches[0].id,
        "content_hash": matches[0].content_hash, "workspace_revision": workspace.revision, "declaration": declaration})
