"""Explicit detail-feature intake; no inferred timestamps or source semantics."""

import re

from pydantic import ValidationError

from marvis.domain import (
    TASK_TYPE_DATA_JOIN, TASK_TYPE_FEATURE_ANALYSIS, TASK_TYPE_MODELING,
    TASK_TYPE_PORTFOLIO, TASK_TYPE_STRATEGY, TASK_TYPE_VINTAGE,
)
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.risk_context.feature_factory_service import FeatureFactoryRequest


FEATURE_FACTORY_TASK_TYPES = frozenset({TASK_TYPE_DATA_JOIN, TASK_TYPE_FEATURE_ANALYSIS, TASK_TYPE_MODELING,
                                      TASK_TYPE_PORTFOLIO, TASK_TYPE_STRATEGY, TASK_TYPE_VINTAGE})
_COMMAND = re.compile(r"(?:请)?(?:帮我)?(?:发起|执行|运行|构建|生成|做)\s*(?:明细特征工厂|明细特征|流水特征|征信明细特征)(?:宽表)?")
_FIELDS = {
    "观察表": "observations", "明细表": "details", "观察ID": "observation.observation_id",
    "观察实体": "observation.entity", "观察时点": "observation.observation_at",
    "事件ID": "detail.event_id", "明细实体": "detail.entity", "发生时间": "detail.event_at",
    "可知时间": "detail.known_at", "金额列": "detail.amount", "去重列": "detail.distinct_value",
    "实体口径": "entity_namespace", "时区": "timezone", "金额单位": "amount_unit",
    "金额小数位": "amount_scale", "覆盖起点": "coverage_start", "覆盖终点": "coverage_end",
    "覆盖依据": "coverage_basis", "可知时间依据": "known_at_basis", "窗口": "windows_days", "特征前缀": "prefix",
}


class FeatureFactorySetupError(ValueError):
    pass


def is_feature_factory_text(text):
    return any(subject in str(text or "") for subject in ("明细特征", "流水特征"))


def is_feature_factory_start(text):
    first = re.split(r"[；;\n]", str(text or ""))[0].strip().rstrip("。")
    return bool(_COMMAND.fullmatch(first))


def compile_feature_factory_request(settings, task_id, text, registry):
    clauses = [part.strip() for part in re.split(r"[；;\n]", str(text or "")) if part.strip()]
    if (not clauses or not _COMMAND.fullmatch(clauses[0].rstrip("。"))
            or re.search(r"[?？]|假如|比如|例如|只(?:想|要)?(?:了解|解释|讨论)", str(text))):
        raise FeatureFactorySetupError("请明确发起明细特征工厂，并在口径表单中选定两张来源表及时间、金额和覆盖口径；讨论、否定和提问不会创建计划。")
    values = {}
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = _FIELDS.get(match[1].strip()) if match else None
        if not key or key in values:
            raise FeatureFactorySetupError("明细特征口径含未识别或重复字段，请在口径表单中逐项填写唯一值。")
        values[key] = match[2].strip().strip('“”「」`"')
    missing = [label for label, key in _FIELDS.items() if key not in {"windows_days", "prefix"} and key not in values]
    if missing:
        raise FeatureFactorySetupError("生成前还需明确：" + "、".join(missing) + "。可在明细特征口径表单中补齐；不会自动推断。")
    datasets = registry.list_for_task(task_id)
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)

    def resolve(name):
        if name == "当前数据":
            hits = [item for item in datasets if item.id == workspace.active_dataset_id]
        else:
            hits = [item for item in datasets if name in {
                item.id, (registry.source_identity(item.id) or {}).get("original_name"),
            }]
        if len(hits) != 1:
            raise FeatureFactorySetupError("来源名称不唯一或不属于当前任务，请在口径表单中选择已登记的数据表。")
        return hits[0]

    observations, details = resolve(values.pop("observations")), resolve(values.pop("details"))
    if not re.fullmatch(r"[0-9]+", values["amount_scale"]):
        raise FeatureFactorySetupError("金额小数位必须是 0 至 18 的整数；不会自动转换金额单位。")
    values["amount_scale"] = int(values["amount_scale"])
    if "windows_days" in values:
        parts = [part.strip() for part in re.split(r"[/,，、]", values["windows_days"])]
        if not parts or not all(re.fullmatch(r"[0-9]+", part) for part in parts):
            raise FeatureFactorySetupError("窗口请从 7/30/90/180/360 天中按递增顺序选择。")
        values["windows_days"] = tuple(int(part) for part in parts)
    contract = {"observation": {}, "detail": {}}
    for key, value in values.items():
        if "." in key:
            group, field = key.split(".")
            contract[group][field] = value
        else:
            contract[key] = value
    try:
        return FeatureFactoryRequest(
            observation_dataset_id=observations.id, observation_content_hash=observations.content_hash,
            detail_dataset_id=details.id, detail_content_hash=details.content_hash,
            workspace_revision=workspace.revision, contract=contract,
        )
    except ValidationError:
        raise FeatureFactorySetupError("请检查时区、完整日期时间、覆盖范围、金额精度与窗口；来源可知时间和覆盖依据必须明确。") from None


def feature_factory_overview(proposal):
    contract = proposal["request"]["contract"]
    labels = {value: key for key, value in _FIELDS.items()}
    rows = []
    for key, value in contract.items():
        if key in {"observation", "detail"}:
            rows.extend([labels[f"{key}.{field}"], field_value] for field, field_value in value.items())
        elif key in labels:
            rows.append([labels[key], value])
    return [
        {"title": "来源版本", "columns": ["用途", "数据", "行数", "内容哈希"], "rows": [
            ["观察表" if name == "observations" else "明细表", item["dataset_id"], item["row_count"], item["content_hash"]]
            for name, item in proposal["bindings"].items()
        ]},
        {"title": "明细特征口径", "columns": ["口径", "值"], "rows": rows},
        {"title": "计算定义", "columns": ["统计", "定义"], "rows": [
            ["窗口", "(观察时点−窗口, 观察时点]；来源可知时间不得晚于观察时点"],
            ["次数／金额和／最大金额／最近间隔／去重数", "按每个观察行的实体与时点计算；保留全部观察行与原列"],
            ["次数占比", f"当前窗口次数 ÷ 最大所选窗口（{max(contract['windows_days'])} 天）次数"],
            ["次数增长率", "当前窗口次数 ÷ 前一相邻等长窗口次数 − 1；需要两个窗口的覆盖"],
            ["缺失与覆盖", "覆盖不足或缺必要值时返回不可用状态；零分母不填零，重复事件 ID 拒绝计算"],
            ["历史可用性", "来源声明，未经平台历史证明"],
            ["结果使用", "生成非活动宽表与口径证据；不自动训练或切换活动数据"],
        ]},
        {"title": "本次执行预算", "columns": ["项目", "值"], "rows": [
            [{"batch_rows": "每批行数", "memory_mb": "聚合缓冲 MB",
              "temporary_bytes": "暂存字节", "output_bytes": "结果字节", "max_columns": "最多结果列",
              "timeout_seconds": "计算秒数"}.get(key, key), value] for key, value in proposal["budget"].items()
        ] + [["来源副本字节预算", proposal["source_bytes"]], ["确认到期时间（Unix 秒）", proposal["expires_at"]]]},
    ]
