import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.domain import TaskCreate
from marvis.db import DatasetRepository, PluginRepository, TaskRepository, init_db
from marvis.packs.data_ops import tools as data_ops_tools
from marvis.plugins.loader import load_builtin_packs
from marvis.plugins.manifest import ToolRef
from marvis.plugins.registry import PluginRegistry, ToolRegistry
from marvis.plugins.runner import ToolRunner
from marvis.settings import build_settings
from tests.xls_fixture import legacy_xls_bytes


def _runtime(tmp_path):
    settings = build_settings(tmp_path / "workspace")
    init_db(settings.db_path)
    # Native JOIN artifacts require a real owning task, as the HTTP entry creates.
    task = TaskRepository(settings.db_path).create_task(TaskCreate(
        model_name="JOIN test", model_version="v1", validator="test",
        source_dir=str(tmp_path), task_type="data_join",
    ))
    plugin_repo = PluginRepository(settings.db_path)
    plugin_registry = PluginRegistry(plugin_repo)
    packs_root = Path(__file__).parents[1] / "marvis" / "packs"
    load_builtin_packs(plugin_registry, packs_root)
    runner = ToolRunner(
        ToolRegistry(plugin_registry),
        plugin_repo,
        python_executable=sys.executable,
        datasets_root=settings.datasets_dir,
        workspace=settings.workspace,
    )
    data_repo = DatasetRepository(settings.db_path)
    backend = DataBackend(settings.datasets_dir)
    registry = DatasetRegistry(data_repo, backend, settings.datasets_dir)
    return runner, registry, data_repo, task.id


def _register_csv(registry, task_id, tmp_path, name: str, frame: pd.DataFrame, *, role: str):
    path = tmp_path / f"{name}.csv"
    frame.to_csv(path, index=False)
    return registry.register_from_upload(task_id, path, role=role)


def test_data_ops_ingest_excel_and_infer_schema_via_runner(tmp_path):
    runner, _registry, repo, task_id = _runtime(tmp_path)
    workbook_path = tmp_path / "workspace" / "materials" / "features.xlsx"
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "mobile": ["13800138000", "13900139000"],
        "bad_flag": [0, 1],
    }).to_excel(workbook_path, sheet_name="Sheet1", index=False)

    ingest = runner.invoke(
        ToolRef("data_ops", "ingest_excel"),
        {"path": str(workbook_path), "sheets": ["Sheet1"], "role": "sample"},
        task_id=task_id,
    )

    assert ingest.ok is True
    assert len(ingest.output["datasets"]) == 1
    dataset_id = ingest.output["datasets"][0]["id"]
    assert repo.get_dataset(dataset_id).sheet == "Sheet1"
    assert _registry.source_identity(dataset_id)["sha256"] == hashlib.sha256(workbook_path.read_bytes()).hexdigest()

    schema = runner.invoke(
        ToolRef("data_ops", "infer_schema"),
        {"dataset_id": dataset_id},
        task_id=task_id,
    )

    assert schema.ok is True
    assert schema.output["has_target"] is True
    assert schema.output["target_col"] == "bad_flag"


def test_data_ops_ingest_legacy_xls_via_runner(tmp_path):
    runner, _registry, repo, task_id = _runtime(tmp_path)
    workbook_path = tmp_path / "workspace" / "materials" / "legacy.xls"
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    workbook_path.write_bytes(legacy_xls_bytes())

    ingest = runner.invoke(
        ToolRef("data_ops", "ingest_excel"),
        {"path": str(workbook_path), "sheets": ["Sample"], "role": "sample"},
        task_id=task_id,
    )

    assert ingest.ok is True
    dataset_id = ingest.output["datasets"][0]["id"]
    dataset = repo.get_dataset(dataset_id)
    assert dataset is not None
    assert [column.name for column in dataset.columns] == [
        "mobile",
        "bad_flag",
        "loan_amount",
    ]


def test_data_ops_ingest_excel_honors_row_guardrail(tmp_path, monkeypatch):
    monkeypatch.setenv("MARVIS_MAX_EXCEL_ROWS", "1")
    runner, _registry, repo, task_id = _runtime(tmp_path)
    workbook_path = tmp_path / "workspace" / "materials" / "legacy.xls"
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    workbook_path.write_bytes(legacy_xls_bytes())

    ingest = runner.invoke(
        ToolRef("data_ops", "ingest_excel"),
        {"path": str(workbook_path), "sheets": ["Sample"], "role": "sample"},
        task_id=task_id,
    )

    assert ingest.ok is False
    assert "数据行数超过上限" in ingest.error
    assert repo.list_datasets(task_id) == []


def test_data_ops_ingest_excel_honors_byte_guardrail(tmp_path, monkeypatch):
    monkeypatch.setenv("MARVIS_MAX_EXCEL_UPLOAD_BYTES", "1024")
    runner, _registry, repo, task_id = _runtime(tmp_path)
    workbook_path = tmp_path / "workspace" / "materials" / "legacy.xls"
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    workbook_path.write_bytes(legacy_xls_bytes())

    ingest = runner.invoke(
        ToolRef("data_ops", "ingest_excel"),
        {"path": str(workbook_path), "sheets": ["Sample"], "role": "sample"},
        task_id=task_id,
    )

    assert ingest.ok is False
    assert "文件大小超过上限" in ingest.error
    assert repo.list_datasets(task_id) == []


def test_data_ops_ingest_excel_rolls_back_all_sheets_when_one_fails(tmp_path):
    runner, _registry, repo, task_id = _runtime(tmp_path)
    workbook_path = tmp_path / "workspace" / "materials" / "legacy.xls"
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    workbook_path.write_bytes(legacy_xls_bytes())

    ingest = runner.invoke(
        ToolRef("data_ops", "ingest_excel"),
        {
            "path": str(workbook_path),
            "sheets": ["Sample", "Missing"],
            "role": "sample",
        },
        task_id=task_id,
    )

    assert ingest.ok is False
    assert "Missing" in ingest.error
    assert repo.list_datasets(task_id) == []
    excel_dir = tmp_path / "workspace" / "datasets" / task_id / "excel"
    assert not list(excel_dir.glob("*.parquet"))


def test_data_ops_ingest_excel_second_db_insert_failure_rolls_back_everything(
    tmp_path,
):
    runner, _registry, repo, task_id = _runtime(tmp_path)
    workbook_path = tmp_path / "workspace" / "materials" / "two_sheets.xlsx"
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(workbook_path, engine="openpyxl") as writer:
        pd.DataFrame({"metric": [101]}).to_excel(
            writer,
            sheet_name="First",
            index=False,
        )
        pd.DataFrame({"metric": [202]}).to_excel(
            writer,
            sheet_name="Second",
            index=False,
        )
    with repo.transaction() as conn:
        conn.execute(
            """
            CREATE TRIGGER fail_second_task_dataset_insert
            BEFORE INSERT ON datasets
            WHEN (SELECT COUNT(*) FROM datasets WHERE task_id = NEW.task_id) >= 1
            BEGIN
                SELECT RAISE(ABORT, 'injected second dataset insert failure');
            END
            """
        )

    ingest = runner.invoke(
        ToolRef("data_ops", "ingest_excel"),
        {
            "path": str(workbook_path),
            "sheets": ["First", "Second"],
            "role": "feature",
        },
        task_id=task_id,
    )

    assert ingest.ok is False
    assert "injected second dataset insert failure" in ingest.error
    assert repo.list_datasets(task_id) == []
    task_dataset_dir = tmp_path / "workspace" / "datasets" / task_id
    assert not list(task_dataset_dir.rglob("*.parquet"))
    assert not list(task_dataset_dir.rglob(".staging"))
    assert not list(task_dataset_dir.rglob(".excel_ingest_*"))
    assert not list((task_dataset_dir / ".source-identities").glob("*.json"))


def test_data_ops_ingest_excel_rejects_paths_outside_material_roots(tmp_path):
    runner, _registry, _repo, task_id = _runtime(tmp_path)
    workbook_path = tmp_path / "outside_materials.xlsx"
    pd.DataFrame({"mobile": ["13800138000"], "bad_flag": [0]}).to_excel(
        workbook_path,
        sheet_name="Sheet1",
        index=False,
    )

    ingest = runner.invoke(
        ToolRef("data_ops", "ingest_excel"),
        {"path": str(workbook_path), "sheets": ["Sheet1"], "role": "sample"},
        task_id=task_id,
    )

    assert ingest.ok is False
    assert ingest.error_kind == "execution"
    assert "allowed material root" in ingest.error


@pytest.mark.slow
def test_data_ops_align_propose_and_execute_join_via_runner(tmp_path):
    runner, registry, repo, task_id = _runtime(tmp_path)
    anchor = _register_csv(
        registry,
        task_id,
        tmp_path,
        "anchor",
        pd.DataFrame({"mobile": ["13800138000", "13900139000"]}),
        role="sample",
    )
    feature = _register_csv(
        registry,
        task_id,
        tmp_path,
        "feature",
        pd.DataFrame({
            "phone_md5": [
                hashlib.md5(value.encode()).hexdigest()
                for value in ["13800138000", "13900139000"]
            ],
            "balance": [10, 20],
        }),
        role="feature",
    )

    align = runner.invoke(
        ToolRef("data_ops", "align_columns"),
        {"anchor_id": anchor.id, "feature_ids": [feature.id]},
        task_id=task_id,
    )
    propose = runner.invoke(
        ToolRef("data_ops", "propose_join"),
        {"anchor_id": anchor.id, "feature_ids": [feature.id]},
        task_id=task_id,
    )

    assert align.ok is True
    assert align.output["alignments"][0]["key_pairs"][0]["match_method"] == "hash:md5"
    assert propose.ok is True
    assert propose.output["anchor_dataset_id"] == anchor.id
    assert propose.output["joins"][0]["diagnostics"]["fan_out_detected"] is False

    unconfirmed = runner.invoke(
        ToolRef("data_ops", "execute_join"),
        {"join_plan_id": propose.output["join_plan_id"]},
        task_id=task_id,
    )

    assert unconfirmed.ok is False
    assert unconfirmed.error_kind == "execution"
    assert "confirmed" in unconfirmed.error

    plan = repo.load_join_plan(propose.output["join_plan_id"])
    spec = plan.joins[0]
    spec.confirmed = True
    repo.update_join_spec(plan.id, spec)
    executed = runner.invoke(
        ToolRef("data_ops", "execute_join"),
        {"join_plan_id": plan.id},
        task_id=task_id,
    )

    assert executed.ok is True
    assert executed.output["anchor_rows"] == 2
    assert executed.output["joined_rows"] == 2
    assert repo.get_dataset(executed.output["result_dataset_id"]) is not None


def test_data_ops_clean_format_and_dedup_rows_via_runner(tmp_path):
    runner, registry, repo, task_id = _runtime(tmp_path)
    dataset = _register_csv(
        registry,
        task_id,
        tmp_path,
        "dirty",
        pd.DataFrame({"acct": [" A1 ", "a1", "B2"], "value": ["1", "1", "2"]}),
        role="feature",
    )

    cleaned = runner.invoke(
        ToolRef("data_ops", "clean_format"),
        {
            "dataset_id": dataset.id,
            "ops": [{"col": "acct", "op": "strip"}, {"col": "acct", "op": "upper"}],
        },
        task_id=task_id,
    )

    assert cleaned.ok is True
    assert cleaned.output["changed_columns"] == ["acct", "acct"]
    cleaned_path = registry.resolve_path(cleaned.output["dataset_id"])
    assert cleaned_path.parent.name == "clean"
    assert not (cleaned_path.parent / ".staging").exists()

    deduped = runner.invoke(
        ToolRef("data_ops", "dedup_rows"),
        {
            "dataset_id": cleaned.output["dataset_id"],
            "keys": ["acct"],
            "strategy": "first",
        },
        task_id=task_id,
    )

    assert deduped.ok is True
    assert deduped.output["removed_rows"] == 1
    deduped_dataset = repo.get_dataset(deduped.output["dataset_id"])
    assert deduped_dataset is not None
    assert deduped_dataset.row_count == 2
    deduped_path = registry.resolve_path(deduped.output["dataset_id"])
    assert deduped_path.parent.name == "dedup"
    assert not (deduped_path.parent / ".staging").exists()


def test_data_ops_derived_frame_registration_failure_rolls_back_staged_file(tmp_path):
    class FailingRegistry:
        def register_existing(self, *args, **kwargs):
            raise RuntimeError("db down")

    runtime = SimpleNamespace(
        datasets_root=tmp_path / "datasets",
        registry=FailingRegistry(),
    )
    ctx = SimpleNamespace(task_id="task-1", seed=0)

    with pytest.raises(RuntimeError, match="db down"):
        data_ops_tools._register_derived_frame(
            runtime,
            ctx,
            pd.DataFrame({"acct": ["A1"], "value": [1]}),
            subdir="clean",
            filename="clean.parquet",
            role="feature",
            anchor_target="source-dataset",
        )

    output_dir = tmp_path / "datasets" / "task-1" / "clean"
    assert not list(output_dir.glob("*.parquet"))
    assert not (output_dir / ".staging").exists()


def test_data_ops_derived_frame_connection_failure_rolls_back_promoted_file(tmp_path, monkeypatch):
    _runner, registry, repo, task_id = _runtime(tmp_path)
    source = _register_csv(
        registry,
        task_id,
        tmp_path,
        "source",
        pd.DataFrame({"acct": ["A1"], "bad_flag": [0], "value": [1]}),
        role="feature",
    )

    def fail_create_dataset_on_connection(conn, dataset):
        raise RuntimeError("db commit down")

    monkeypatch.setattr(repo, "create_dataset_on_connection", fail_create_dataset_on_connection)
    runtime = SimpleNamespace(
        datasets_root=registry._root,
        registry=registry,
        repo=repo,
    )
    ctx = SimpleNamespace(task_id=task_id, seed=0)

    with pytest.raises(RuntimeError, match="db commit down"):
        data_ops_tools._register_derived_frame(
            runtime,
            ctx,
            pd.DataFrame({"acct": ["A1"], "bad_flag": [0], "value": [2]}),
            subdir="clean",
            filename="clean.parquet",
            role="feature",
            anchor_target=source.id,
        )

    output_dir = registry._root / task_id / "clean"
    assert [dataset.id for dataset in registry.list_for_task(task_id)] == [source.id]
    assert not list(output_dir.glob("*.parquet"))
    assert not (output_dir / ".staging").exists()


def test_dedup_rows_reports_same_key_conflict_without_dropping(tmp_path):
    """spec §6: a same-key value conflict is reported, never silently dropped — only an
    explicit strategy resolves it."""
    runner, registry, repo, task_id = _runtime(tmp_path)
    dataset = _register_csv(
        registry,
        task_id,
        tmp_path,
        "conflicts",
        pd.DataFrame({"acct": ["A1", "A1", "B2"], "value": ["1", "2", "9"]}),  # A1 disagrees
        role="feature",
    )

    # No strategy → the conflict is surfaced for review, nothing removed.
    reported = runner.invoke(
        ToolRef("data_ops", "dedup_rows"),
        {"dataset_id": dataset.id, "keys": ["acct"]},
        task_id=task_id,
    )
    assert reported.ok is True, reported.error
    assert reported.output["needs_conflict_review"] is True
    assert reported.output["removed_rows"] == 0
    report = reported.output["conflict_report"]
    assert report["n_conflict_keys"] == 1
    assert report["conflict_columns"] == ["value"]
    assert repo.get_dataset(reported.output["dataset_id"]).row_count == 3  # conflict kept

    # An explicit strategy resolves it deterministically.
    resolved = runner.invoke(
        ToolRef("data_ops", "dedup_rows"),
        {"dataset_id": dataset.id, "keys": ["acct"], "strategy": "first"},
        task_id=task_id,
    )
    assert resolved.ok is True, resolved.error
    assert resolved.output["needs_conflict_review"] is False
    assert resolved.output["removed_rows"] == 1
    assert repo.get_dataset(resolved.output["dataset_id"]).row_count == 2


@pytest.mark.slow
def test_data_ops_confirm_join_enables_execute(tmp_path):
    runner, registry, repo, task_id = _runtime(tmp_path)
    phones = ["13800138000", "13900139000"]
    anchor = _register_csv(registry, task_id, tmp_path, "anchor", pd.DataFrame({"mobile": phones}), role="sample")
    feature = _register_csv(
        registry,
        task_id,
        tmp_path,
        "feature",
        pd.DataFrame({
            "phone_md5": [hashlib.md5(value.encode()).hexdigest() for value in phones],
            "balance": [10, 20],
        }),
        role="feature",
    )
    propose = runner.invoke(
        ToolRef("data_ops", "propose_join"),
        {"anchor_id": anchor.id, "feature_ids": [feature.id]},
        task_id=task_id,
    )
    plan_id = propose.output["join_plan_id"]

    # execute is hard-blocked until the join is confirmed (join-safety invariant)
    blocked = runner.invoke(ToolRef("data_ops", "execute_join"), {"join_plan_id": plan_id}, task_id=task_id)
    assert blocked.ok is False
    assert "confirmed" in blocked.error

    # confirm_join confirms each feature spec via the engine (unique key => no dedup needed)
    confirm = runner.invoke(ToolRef("data_ops", "confirm_join"), {"join_plan_id": plan_id}, task_id=task_id)
    assert confirm.ok is True
    assert confirm.output["status"] == "confirmed"
    assert feature.id in confirm.output["confirmed"]

    # now execute succeeds and preserves the anchor 1:1
    executed = runner.invoke(ToolRef("data_ops", "execute_join"), {"join_plan_id": plan_id}, task_id=task_id)
    assert executed.ok is True
    assert executed.output["anchor_rows"] == executed.output["joined_rows"] == 2


@pytest.mark.slow
def test_data_ops_confirm_join_reports_needs_dedup_without_hard_failing(tmp_path):
    """A non-unique feature key no longer hard-fails confirm_join (JOIN-G2 dead-end): it
    reports needs_dedup so the flow can reach the C2 gate; execute stays blocked until a
    strategy is supplied (spec §6 — nothing silently joined)."""
    runner, registry, repo, task_id = _runtime(tmp_path)
    phones = ["13800138000", "13900139000"]
    anchor = _register_csv(registry, task_id, tmp_path, "anchor", pd.DataFrame({"mobile": phones}), role="sample")
    feature = _register_csv(
        registry,
        task_id,
        tmp_path,
        "feature",
        pd.DataFrame({"phone": ["13800138000", "13800138000", "13900139000"], "balance": [10, 11, 20]}),
        role="feature",
    )
    plan_id = runner.invoke(
        ToolRef("data_ops", "propose_join"),
        {"anchor_id": anchor.id, "feature_ids": [feature.id]},
        task_id=task_id,
    ).output["join_plan_id"]

    # No strategy → needs_dedup (NOT an exception); execute remains blocked.
    needs = runner.invoke(ToolRef("data_ops", "confirm_join"), {"join_plan_id": plan_id}, task_id=task_id)
    assert needs.ok is True
    assert needs.output["status"] == "needs_dedup"
    assert feature.id in needs.output["needs_dedup"]
    blocked = runner.invoke(ToolRef("data_ops", "execute_join"), {"join_plan_id": plan_id}, task_id=task_id)
    assert blocked.ok is False  # the engine still refuses an unconfirmed spec

    # Supplying a strategy confirms it; execute then runs 1:1.
    confirmed = runner.invoke(
        ToolRef("data_ops", "confirm_join"),
        {"join_plan_id": plan_id, "dedup_strategies": {feature.id: "first"}},
        task_id=task_id,
    )
    assert confirmed.output["status"] == "confirmed"
    executed = runner.invoke(ToolRef("data_ops", "execute_join"), {"join_plan_id": plan_id}, task_id=task_id)
    assert executed.ok is True
    assert executed.output["anchor_rows"] == executed.output["joined_rows"] == 2


def test_data_ops_confirm_join_warn_dtype_divergence_does_not_block(tmp_path):
    # T1-B8: an int<->text key-dtype divergence is lossless under the VARCHAR-cast join (WARN,
    # not RED), so confirm_join must proceed WITHOUT requiring a dtype ack.
    runner, registry, repo, task_id = _runtime(tmp_path)
    phones_int = [13800138000 + i for i in range(12)]
    anchor = _register_csv(
        registry, task_id, tmp_path, "anchor",
        pd.DataFrame({"mobile": phones_int}), role="sample",
    )
    feature = _register_csv(
        registry, task_id, tmp_path, "feature",
        pd.DataFrame({"mobile": [f"{p}" for p in phones_int], "balance": list(range(12))}),
        role="feature",
    )
    plan_id = runner.invoke(
        ToolRef("data_ops", "propose_join"),
        {"anchor_id": anchor.id, "feature_ids": [feature.id]},
        task_id=task_id,
    ).output["join_plan_id"]

    confirmed = runner.invoke(
        ToolRef("data_ops", "confirm_join"), {"join_plan_id": plan_id}, task_id=task_id
    )
    assert confirmed.output["status"] == "confirmed"
    assert not confirmed.output.get("needs_dtype_ack")
