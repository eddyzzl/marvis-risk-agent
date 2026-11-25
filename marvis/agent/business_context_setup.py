"""Explicit business declarations resolved to a single authenticated sample."""
from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from marvis.business_context import SampleBusinessDeclaration
from marvis.data.errors import DataLayerError

from marvis.packs.strategy.sample_design_v2_native_tools import (
    SAMPLE_DESIGN_V2_NATIVE_ORIGIN_TOOL,
    load_native_strategy_sample_design_v2_artifacts,
)
from marvis.packs.strategy.sample_design_v2_tools import SAMPLE_DESIGN_V2_BUNDLE_ARTIFACT_KIND
from marvis.repositories.task_artifacts import TaskArtifactRepository

BUSINESS_CONTEXT_ERRORS = (ValueError, KeyError, OSError, DataLayerError)


class BusinessContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    bundle_artifact_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    bundle_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    declaration: SampleBusinessDeclaration
    acknowledgement: Literal["declaration_does_not_certify_labels_or_effects"]
    labeling_evidence_ref: dict[str, str] | None = None

    @model_validator(mode="after")
    def explicit_declaration_and_receipt(self):
        if "declared_label_origin" not in self.declaration.model_fields_set:
            raise ValueError("label origin must be explicitly declared")
        reference = self.labeling_evidence_ref
        if reference is not None and (set(reference) != {"artifact_id", "content_hash"}
                or not reference["artifact_id"].strip() or len(reference["artifact_id"]) > 200
                or re.fullmatch(r"[0-9a-f]{64}", reference["content_hash"]) is None):
            raise ValueError("label receipt requires an exact artifact and content hash")
        if reference is not None and self.declaration.declared_label_origin != "observed":
            raise ValueError("label receipt contradicts the declared origin")
        return self



def business_context_intent(text):
    # Later fields may describe business context within a different workflow.
    # Only the command clause can select this dedicated binding entry.
    command = re.split(r"[；;\n]", str(text or ""))[0]
    return bool(re.search(r"业务上下文|bind_business_context", command))


def _runtime(settings):
    from marvis.packs.strategy.tools import _runtime as runtime
    return runtime(SimpleNamespace(workspace=settings.workspace, datasets_root=settings.datasets_dir))


def sample_reference(record):
    provenance = record["provenance"]
    return {
        "membership_artifact_id": provenance.get("membership_artifact_id"),
        "expected_membership_artifact_content_hash": provenance.get("membership_artifact_content_hash"),
        "bundle_artifact_id": record["id"],
        "expected_bundle_artifact_content_hash": record["content_hash"],
        "expected_bundle_id": provenance.get("bundle_id"),
        "expected_sample_design_id": provenance.get("sample_design_id"),
        "expected_sample_design_content_hash": provenance.get("sample_design_content_hash"),
    }


def prepare_business_context(settings, task_id, inputs):
    request = BusinessContextRequest.model_validate(inputs)
    if "declared_label_origin" not in request.declaration.model_fields_set:
        raise ValueError("请明确声明标签来源；无法核实时请选择未知。")
    record = TaskArtifactRepository(settings.db_path).get_for_task(task_id, request.bundle_artifact_id)
    if (not record or record["content_hash"] != request.bundle_content_hash
            or record["kind"] != SAMPLE_DESIGN_V2_BUNDLE_ARTIFACT_KIND
            or record["origin_tool"] != SAMPLE_DESIGN_V2_NATIVE_ORIGIN_TOOL):
        raise ValueError("样本包不属于本任务、不是原生样本或版本已变化。")
    reference = sample_reference(record)
    runtime = _runtime(settings)
    sample = load_native_strategy_sample_design_v2_artifacts(runtime, task_id=task_id, **reference)
    declaration = request.declaration.model_dump()
    mask = sample.membership["masks"][f"risk/{declaration['partition']}"]
    if not any(mask):
        raise ValueError("所选风险样本分区为空，请重新选择。")
    slots = {"sample_design_ref": reference, "declaration": declaration}
    if request.labeling_evidence_ref is not None:
        from marvis.business_context import _sample_measurement
        if declaration["declared_label_origin"] != "observed":
            raise ValueError("标签生产收据与声明来源不一致。")
        slots["labeling_evidence_ref"] = request.labeling_evidence_ref
        _sample_measurement(runtime, {**slots, "task_id": task_id}, sample)
    return slots


FIELDS = {"样本产物": "bundle_artifact_id", "样本版本": "bundle_content_hash",
          "业务线": "business_line", "决策环节": "decision_node", "总体": "population",
          "责任来源": "responsibility_source", "分区": "partition", "币种": "currency",
          "声明标签来源": "declared_label_origin", "用途确认": "acknowledgement",
          "标签收据": "receipt_id", "标签收据版本": "receipt_hash"}


def compile_business_context(text):
    from marvis.agent.strategy_request_compiler import contracts
    from marvis.agent.strategy_request_compiler.core import validate_strategy_request
    clauses = [part.strip() for part in re.split(r"[；;\n]", text) if part.strip()]
    values = {}
    try:
        if not clauses or not re.fullmatch(r"(?:请)?(?:绑定|发起)业务上下文[。]?", clauses[0]):
            raise ValueError("请明确发起业务上下文绑定；讨论、否定或提问不会执行。")
        for clause in clauses[1:]:
            match = re.fullmatch(r"([^：:=]+)\s*[:：=]\s*(.+)", clause)
            key = FIELDS.get(match[1].strip()) if match else None
            if not key or key in values:
                raise ValueError("业务上下文含未知或重复字段，请逐项填写。")
            values[key] = match[2].strip()
        for key, aliases in {
            "partition": {"开发": "development", "验证": "validation", "时间外": "oot"},
            "declared_label_origin": {"观察": "observed", "拒绝推断": "reject_inferred", "假设": "assumed", "合成": "synthetic", "未知": "unknown"},
            "acknowledgement": {"声明不证明标签来源或业务效果": "declaration_does_not_certify_labels_or_effects"},
        }.items():
            if key in values:
                values[key] = aliases.get(values[key], values[key])
        declaration = {key: values.pop(key) for key in SampleBusinessDeclaration.model_fields if key in values}
        if "receipt_id" in values or "receipt_hash" in values:
            values["labeling_evidence_ref"] = {"artifact_id": values.pop("receipt_id", ""), "content_hash": values.pop("receipt_hash", "")}
        request = BusinessContextRequest.model_validate({**values, "declaration": declaration})
        if "declared_label_origin" not in declaration:
            raise ValueError("请明确声明标签来源。")
        return validate_strategy_request({"request_kind": "standard_workflow", "workflow": "bind_business_context",
            "workflow_inputs": request.model_dump(exclude_none=True)}, allowed_columns=(), target_col=None)
    except (ValueError, TypeError):
        return contracts._clarification("请明确样本产物和版本、业务线、决策环节、总体、责任来源、分区、声明标签来源及用途确认；否定或混合指令不会创建绑定。",
            code="business_context_inputs_required", fields=("workflow_inputs",))


def validate_business_context_slots(settings, task_id, slots, *, conn=None):
    from marvis.packs.strategy.sample_design_v2_native_tools import require_native_strategy_sample_design_v2_artifact_binding_on_connection
    runtime = _runtime(settings)
    sample = load_native_strategy_sample_design_v2_artifacts(runtime, task_id=task_id, **slots["sample_design_ref"])
    if conn is not None:
        require_native_strategy_sample_design_v2_artifact_binding_on_connection(conn, sample)
    if not any(sample.membership["masks"][f"risk/{slots['declaration']['partition']}"]):
        raise ValueError("业务上下文分区为空。")
    if "labeling_evidence_ref" in slots:
        from marvis.business_context import _sample_measurement
        _sample_measurement(runtime, {**slots, "task_id": task_id}, sample)


def business_context_options(settings, task_id):
    runtime = _runtime(settings)
    samples, receipts, unavailable = [], [], 0
    for record in TaskArtifactRepository(settings.db_path).list_for_task(task_id):
        if (record["origin_tool"] == "labeling.define_label"
                and record["kind"] == "labeling_quality_evidence_json"):
            receipts.append({"artifact_id": record["id"], "content_hash": record["content_hash"],
                             "created_at": record["created_at"]})
        if (record["origin_tool"] != SAMPLE_DESIGN_V2_NATIVE_ORIGIN_TOOL
                or record["kind"] != SAMPLE_DESIGN_V2_BUNDLE_ARTIFACT_KIND):
            continue
        reference = sample_reference(record)
        try:
            sample = load_native_strategy_sample_design_v2_artifacts(runtime, task_id=task_id, **reference)
        except BUSINESS_CONTEXT_ERRORS:
            unavailable += 1
            continue
        samples.append({"bundle_artifact_id": record["id"], "bundle_content_hash": record["content_hash"],
            "sample_design_id": reference["expected_sample_design_id"], "created_at": record["created_at"],
            "partitions": {name: int(sum(sample.membership["masks"][f"risk/{name}"]))
                           for name in ("development", "validation", "oot")}})
    return {"task_id": task_id, "samples": samples, "label_receipts": receipts, "unavailable_samples": unavailable}
