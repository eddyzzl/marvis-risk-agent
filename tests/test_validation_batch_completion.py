"""Historical batch delivery is a read projection, separate from model risk."""

from pathlib import Path
import subprocess

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
import pytest

from marvis.db import TaskRepository
from marvis.domain import TaskStatus
from marvis.routers.tasks import router as tasks_router
from marvis.routers.validation_batches import router as batches_router
from marvis.validation_batch_runner import _finish_parent_task
from tests.test_validation_batch_runner import _batch_with_valid_child, _advance_child_to_succeeded
from tests.test_validation_completion import _write_outputs


def _delivered_batch(tmp_path, *, legacy_generated=False):
    settings, batches, batch = _batch_with_valid_child(tmp_path, child_count=2)
    tasks = TaskRepository(settings.db_path)
    for item in batches.list_items(batch.parent_task_id):
        _advance_child_to_succeeded(tasks, item.child_task_id)
        tasks.update_agent_report_conclusions(item.child_task_id, {
            "TEXT:pressure_test_summary": "Synthetic pressure summary",
            "TEXT:pressure_impact_recommendation": "Synthetic recommendation",
            "TEXT:final_validation_conclusion": "Model findings require business review.",
        }, 0)
        if legacy_generated:
            tasks.update_status(item.child_task_id, TaskStatus.REVIEW_REQUIRED,
                                "报告已生成，需人工复核")
            tasks.add_agent_message(item.child_task_id, role="assistant",
                                   stage="word_conclusion_generated", content="Synthetic generated narrative",
                                   metadata={"batch": True, "narrative_source": "agent_generated_with_deterministic_verdict"})
        _write_outputs(settings.tasks_dir / item.child_task_id / "outputs")
        batches.update_item(item.id, status="review_required", stage="completed",
                            report_complete=True, outcome="manual_review", finished=True)
    output = settings.tasks_dir / batch.parent_task_id / "outputs"
    output.mkdir(parents=True, exist_ok=True)
    summary = output / "validation_batch_summary.xlsx"
    Workbook().save(summary)
    batches.update_batch(batch.parent_task_id, status="completed", summary_path=str(summary), finished=True)
    _finish_parent_task(tasks, batch.parent_task_id, TaskStatus.REVIEW_REQUIRED,
                        "批次模型验证已完成，存在需人工复核的模型")
    app = FastAPI()
    app.state.settings = settings
    app.include_router(tasks_router)
    app.include_router(batches_router)
    return settings, tasks, batches, batch, TestClient(app)


@pytest.mark.parametrize("legacy_generated", [False, True])
def test_delivered_legacy_batch_reads_done_without_changing_risk_or_store(tmp_path, legacy_generated):
    _settings, tasks, batches, batch, client = _delivered_batch(tmp_path, legacy_generated=legacy_generated)
    before = (tasks.get_task(batch.parent_task_id), batches.get_batch(batch.parent_task_id),
              batches.list_items(batch.parent_task_id))
    detail = client.get(f"/api/validation-batches/{batch.parent_task_id}").json()
    parent = client.get(f"/api/tasks/{batch.parent_task_id}").json()
    listed = next(row for row in client.get("/api/tasks").json() if row["id"] == batch.parent_task_id)
    for payload in (parent, listed, detail["parent_task"]):
        assert payload["status"] == "succeeded"
        assert payload["delivery_complete"] is True
        assert payload["batch_summary"]["delivery_complete"] is True
    assert detail["batch"]["delivery_complete"] is True
    assert all(item["delivery_complete"] and item["outcome"] == "manual_review" for item in detail["items"])
    assert before == (tasks.get_task(batch.parent_task_id), batches.get_batch(batch.parent_task_id),
                      batches.list_items(batch.parent_task_id))


@pytest.mark.parametrize("incomplete", [
    "missing_report", "corrupt_report", "missing_summary", "corrupt_summary",
    "child_running", "parent_running", "child_cancelled", "pending_draft",
    "generated_without_batch", "generated_awaiting_confirmation", "failed_item", "waiting_item",
])
def test_legacy_batch_keeps_unfinished_or_failed_delivery_visible(tmp_path, incomplete):
    settings, tasks, batches, batch, client = _delivered_batch(tmp_path, legacy_generated=True)
    [item, _other] = batches.list_items(batch.parent_task_id)
    reports = settings.tasks_dir / item.child_task_id / "outputs"
    if incomplete == "missing_report":
        (reports / "validation_report.docx").unlink()
    elif incomplete == "corrupt_report":
        (reports / "validation.xlsx").write_bytes(b"unfinished")
    elif incomplete == "missing_summary":
        (settings.tasks_dir / batch.parent_task_id / "outputs/validation_batch_summary.xlsx").unlink()
    elif incomplete == "corrupt_summary":
        (settings.tasks_dir / batch.parent_task_id / "outputs/validation_batch_summary.xlsx").write_bytes(b"unfinished")
    elif incomplete in {"child_running", "parent_running"}:
        tasks.start_job(item.child_task_id if incomplete == "child_running" else batch.parent_task_id, "report")
    elif incomplete == "child_cancelled":
        tasks.update_status_message(item.child_task_id, "report cancelled", reason_code="user_cancelled")
    elif incomplete in {"pending_draft", "generated_without_batch", "generated_awaiting_confirmation"}:
        tasks.add_agent_message(item.child_task_id, role="assistant", content="Pending narrative",
                                stage="word_conclusion_draft" if incomplete == "pending_draft" else "word_conclusion_generated",
                                metadata={"batch": incomplete != "generated_without_batch",
                                          "awaiting_confirmation": incomplete != "generated_without_batch"})
    elif incomplete == "failed_item":
        batches.update_item(item.id, status="failed", stage="report", outcome="failed")
        batches.update_batch(batch.parent_task_id, status="partial_failure")
    elif incomplete == "waiting_item":
        batches.update_item(item.id, status="awaiting_confirmation", stage="input_contract")
        batches.update_batch(batch.parent_task_id, status="awaiting_confirmation")
    payload = client.get(f"/api/tasks/{batch.parent_task_id}").json()
    assert payload["status"] == "review_required"
    assert payload.get("delivery_complete") is not True
    detail = client.get(f"/api/validation-batches/{batch.parent_task_id}").json()
    assert detail["batch"].get("delivery_complete") is not True


def test_frontend_batch_delivery_status_does_not_erase_risk_or_failed_states():
    script = r'''
import assert from 'node:assert/strict';
import {resolveBatchStatus,resolveBatchItemStatus} from './marvis/static/js/task-status.js';
import {normalizeValidationBatchPayload,renderValidationBatchOverview} from './marvis/static/js/validation-batch.js';
const item={child_task_id:'model',status:'review_required',report_complete:true,
  delivery_complete:true,outcome:'manual_review',error_message:'PSI 超出预警阈值'};
const batch={status:'completed',delivery_complete:true,item_count:1};
assert.equal(resolveBatchItemStatus(item),'done');
assert.equal(resolveBatchItemStatus({...item,delivery_complete:false}),'needs_review');
assert.equal(resolveBatchItemStatus({...item,status:'succeeded',delivery_complete:false}),'needs_review');
assert.equal(resolveBatchItemStatus({...item,status:'completed',delivery_complete:false}),'needs_review');
assert.equal(resolveBatchItemStatus({...item,status:'succeeded'}),'done');
assert.equal(resolveBatchItemStatus({...item,status:'failed'}),'failed');
assert.equal(resolveBatchItemStatus({...item,status:'awaiting_confirmation'}),'awaiting_confirm');
assert.equal(resolveBatchStatus({...batch,items:[item]}),'done');
assert.equal(resolveBatchStatus({...batch,status:'partial_failure',items:[item]}),'partial_failure');
assert.equal(resolveBatchStatus({...batch,status:'awaiting_confirmation',items:[item]}),'awaiting_confirm');
const normalized=normalizeValidationBatchPayload({batch,items:[item]},'parent');
assert.equal(resolveBatchStatus(normalized),'done');
assert.equal(resolveBatchStatus(normalizeValidationBatchPayload({batch:{...batch,delivery_complete:false},items:[item]},'parent')),'needs_review');
assert.equal(normalized.items[0].outcome,'manual_review');
assert.match(renderValidationBatchOverview(normalized),/PSI 超出预警阈值/);
'''
    subprocess.run(["node", "--input-type=module", "-e", script],
                   cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=True)
