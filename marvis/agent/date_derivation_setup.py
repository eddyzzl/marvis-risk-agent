"""Compile explicit date instructions without guessing format or reference time."""
import re

from marvis.agent.feature_preprocessing_setup import PreprocessingSetupError
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.feature.date_contracts import DateDerivationRequest
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.datasets import DatasetRepository


FIELDS = {"数据": "dataset", "日期字段": "col", "输出字段": "output_col", "日期格式": "date_format",
          "无效日期": "invalid_dates", "衍生": "kind", "单位": "unit", "参考类型": "anchor_kind",
          "参考日期": "anchor", "参考格式": "anchor_format", "无效参考日期": "anchor_invalid_dates",
          "时间用途": "time_use_declaration"}


def compile_date_derivation_request(settings, task_id, text):
    clauses = [part.strip() for part in re.split(r"[；;\n]", str(text or "")) if part.strip()]
    if (not clauses or not re.fullmatch(r"(?:请)?(?:帮我)?(?:发起|执行|运行|做)\s*日期衍生", clauses[0].rstrip("。"))
            or re.search(r"[?？]|假如|比如|例如|只(?:想|要)?(?:了解|解释|讨论)", str(text))):
        raise PreprocessingSetupError("请明确发起日期衍生；讨论、否定和提问不会创建计划。")
    values = {}
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = FIELDS.get(match[1].strip()) if match else None
        if not key or key in values:
            raise PreprocessingSetupError("日期衍生口径含未识别或重复字段，请在预处理面板补齐。")
        values[key] = match[2].strip()
    if not all(key in values for key in ("dataset", "time_use_declaration", "kind", "col", "output_col", "date_format", "invalid_dates")):
        raise PreprocessingSetupError("请明确数据、日期字段、输出字段、衍生方式、格式、无效日期处理及时间用途。")
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    name = values.pop("dataset").strip('“”「」`"')
    matches = [item for item in registry.list_for_task(task_id) if
               (item.id == workspace.active_dataset_id if name == "当前数据" else
                name in {item.id, (registry.source_identity(item.id) or {}).get("original_name")})]
    if len(matches) != 1:
        raise PreprocessingSetupError("数据名称不唯一或不属于当前任务，请在面板选择数据。")
    declaration = values.pop("time_use_declaration")
    mappings = {"kind": {"月份": "month", "日期差": "datediff", "平均月时长": "tenure_months"},
                "invalid_dates": {"拒绝": "reject", "转为缺失": "missing"},
                "anchor_invalid_dates": {"拒绝": "reject", "转为缺失": "missing"},
                "date_format": {"原生日期": "native"}, "anchor_format": {"原生日期": "native"},
                "anchor_kind": {"固定日期": "literal", "日期字段": "column"}, "unit": {"天": "days", "平均月": "months"}}
    for key, mapping in mappings.items():
        if key in values:
            values[key] = mapping.get(values[key], values[key])
    try:
        return DateDerivationRequest.model_validate({"dataset_id": matches[0].id, "content_hash": matches[0].content_hash,
            "workspace_revision": workspace.revision, "time_use_declaration": declaration,
            "transform": {"operation": "derive_date_features", "recipe": [values]}})
    except ValueError:
        raise PreprocessingSetupError("日期口径不完整或不适用。日期差须明确参考类型、参考日期与单位；参考字段须单独声明格式和无效值处理。") from None
