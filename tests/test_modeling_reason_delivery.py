"""Real model -> scored rows -> report and safe exports share one explanation."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import openpyxl
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marvis.db import ModelingRepository
from marvis.files import sha256_file
from marvis.packs.modeling.scoring import _ModelArtifactScorer
from marvis.plugins.manifest import ToolRef
from marvis.repositories.task_artifacts import TaskArtifactRepository
from test_modeling_pack import _runtime
from test_modeling_scoring import _linearly_separable_frame


def _train(tmp_path, recipe, *, target_type="binary"):
    runner, _, registry, backend, settings, task = _runtime(tmp_path)
    frame = _linearly_separable_frame()
    source = tmp_path / "training.parquet"
    frame.to_parquet(source, index=False)
    dataset = registry.register_existing(source, task_id=task.id, role="modeling_sample")
    trained = runner.invoke(ToolRef("modeling", "train_model"), {
        "dataset_id": dataset.id, "recipe": recipe, "features": ["x1", "x2"],
        "target_col": "y", "split_col": "split",
        "target_type": target_type,
        "split_values": {"train": "train", "test": "test", "oot": "oot"},
        "params": {"num_boost_round": 6, "max_depth": 2} if recipe == "xgb" else {},
        "seed": 23,
    }, task_id=task.id)
    assert trained.ok, trained.error
    dictionary_path = tmp_path / "dictionary.parquet"
    pd.DataFrame({
        "feature": ["x1", "x2"], "meaning": ["稳定性", "负债压力"], "importance": [1.0, 0.5],
        "reason_code": ["STABILITY", "LIABILITY"],
        "reason_text_adverse": ["=人工定义文本", "负债压力提高模型相对参考风险"],
    }).to_parquet(dictionary_path, index=False)
    dictionary = registry.register_existing(dictionary_path, task_id=task.id, role="feature_dictionary")
    return runner, registry, backend, settings, task, dataset, dictionary, trained.output, frame


@pytest.mark.parametrize("recipe", ["scorecard", "xgb"])
def test_reason_delivery_round_trips_scores_report_csv_and_xlsx(tmp_path, recipe):
    runner, registry, backend, settings, task, dataset, dictionary, trained, frame = _train(tmp_path, recipe)
    artifact = ModelingRepository(settings.db_path).get_model_artifact(trained["artifact_id"])
    scorer = _ModelArtifactScorer(artifact, base_dir=settings.tasks_dir / task.id / "modeling_artifacts")
    baseline_scores = scorer.score(frame)
    baseline_points = scorer.scorecard_points(frame)
    options = {
        "experiment_id": trained["experiment_id"], "dataset_id": dataset.id,
        "feature_dictionary_id": dictionary.id, "reason_top_n": 2,
        "require_reason_codes": True, "export_formats": ["csv", "xlsx"],
    }
    scored = runner.invoke(ToolRef("modeling", "score_dataset"), options, task_id=task.id)
    assert scored.ok, scored.error
    result = scored.output
    assert result["reason_codes"]["status"] == "available"
    assert result["reason_codes"]["dictionary_missing_count"] == 0
    assert "rows" not in result["reason_codes"]
    scored_frame = backend.read_frame(registry.resolve_path(result["result_dataset_id"]))
    np.testing.assert_allclose(scored_frame["model_score"], baseline_scores, rtol=0, atol=0)
    if baseline_points is not None:
        np.testing.assert_allclose(scored_frame["scorecard_points"], baseline_points, rtol=0, atol=0)
    outputs = {row["kind"]: row for row in result["reason_outputs"]}
    for row in outputs.values():
        assert sha256_file(Path(row["path"])) == row["content_hash"]
    _assert_reason_downloads(settings, task, result, "score_dataset")
    evidence = json.loads(Path(outputs["reason_evidence"]["path"]).read_text())
    assert len(evidence["rows"]) == len(frame)
    assert evidence["provenance"]["source_content_hash"] == dataset.content_hash
    assert evidence["provenance"]["dictionary_content_hash"] == dictionary.content_hash
    assert evidence["validation"]["max_abs_residual"] < 1e-4
    csv = pd.read_csv(outputs["csv"]["path"], encoding="utf-8-sig")
    xlsx = pd.read_excel(outputs["xlsx"]["path"])
    assert len(csv) == len(xlsx) == len(frame)
    assert csv["reason_source_row_position"].tolist() == list(range(len(frame)))
    for column in ["model_score", "reason_1_contribution", "reason_2_contribution"]:
        np.testing.assert_allclose(csv[column], scored_frame[column], equal_nan=True)
        np.testing.assert_allclose(xlsx[column], scored_frame[column], equal_nan=True)
    for exported in [csv, xlsx]:
        texts = exported["reason_1_text"].dropna().astype(str)
        assert any("人工定义文本" in value for value in texts)
        assert all(not value.startswith("=") for value in texts)

    report = runner.invoke(ToolRef("modeling", "generate_model_report"), options, task_id=task.id)
    assert report.ok, report.error
    assert report.output["reason_codes"]["status"] == "available"
    _assert_reason_downloads(settings, task, report.output, "generate_model_report")
    report_evidence_path = next(row["path"] for row in report.output["reason_outputs"] if row["kind"] == "reason_evidence")
    report_evidence = json.loads(Path(report_evidence_path).read_text())
    assert [row["reasons"] for row in report_evidence["rows"]] == [row["reasons"] for row in evidence["rows"]]
    book = openpyxl.load_workbook(report.output["report_path"], data_only=False)
    assert {"原因码说明", "逐户原因码"} <= set(book.sheetnames)
    sheet = book["逐户原因码"]
    assert sheet.max_row == len(frame) + 1
    assert all(cell.data_type != "f" for row in sheet for cell in row)
    headers = [cell.value for cell in sheet[1]]
    text_index = headers.index("reason_1_text")
    text_values = [row[text_index].value for row in list(sheet)[1:]]
    assert any("人工定义文本" in (value or "") for value in text_values)
    book.close()


def _assert_reason_downloads(settings, task, output, tool):
    from copy import deepcopy
    from marvis.app import create_app
    from marvis.agent.plan_message_composer import PlanMessageComposer
    from marvis.agent.presenters.modeling_reasons import reason_download_metadata
    from marvis.orchestrator.contracts import Plan, PlanStatus, PlanStep, StepStatus

    client = TestClient(create_app(settings.workspace))
    artifact_repo = TaskArtifactRepository(settings.db_path)
    plan_id = "reason-download-" + tool
    step = PlanStep(id=plan_id + "-step", plan_id=plan_id, index=0, title="原因码交付",
                    tool_ref=ToolRef("modeling", tool), inputs={}, depends_on=[],
                    post_checks=[], status=StepStatus.RUNNING)
    plan = Plan(id=plan_id, task_id=task.id, goal="modeling", source="template", template_id="modeling",
                steps=[step], autonomy_level=1, status=PlanStatus.DONE)
    repo = client.app.state.plan_repo
    repo.create_plan(plan)
    run_id = repo.start_step_run(plan_id=plan.id, step_id=step.id,
                                 tool_ref=step.tool_ref.label(), inputs=step.inputs)
    step.output_ref = repo.store_step_output(step.id, output, evidence={"step_run_id": run_id})
    repo.finish_step_run(run_id, status="succeeded", output_ref=step.output_ref)
    step.status = StepStatus.DONE
    repo.update_step(step)
    message = PlanMessageComposer(load_output=repo.load_step_output,
                                  load_task_artifact=artifact_repo.get_for_task,
                                  tasks_root=settings.tasks_dir).done_message(plan, run_seq=1)
    downloads = message.metadata["reason_downloads"]
    outputs = [item for report in output["reports"] for item in report["reason_outputs"]] if "reports" in output else output["reason_outputs"]
    assert len(downloads) == len(outputs)
    assert all(link["label_is_system"] is True for link in downloads)
    for link, result in zip(downloads, outputs, strict=True):
        response = client.get(link["download_url"])
        assert response.status_code == 200, response.text
        assert response.content == Path(result["path"]).read_bytes()
        bad = client.get(link["download_url"].replace(link["content_hash"], "0" * 64))
        assert bad.status_code == 409
    assert any("逐户原因码" in table["title"] for table in message.metadata["tables"])
    assert "人工定义文本" not in repr(message.metadata)
    assert str(settings.tasks_dir) not in repr(downloads)
    forged = deepcopy(output)
    source = forged["reports"][0] if "reports" in forged else forged
    source["reason_outputs"][0]["content_hash"] = "0" * 64
    assert len(reason_download_metadata(forged, task_id=task.id, tasks_root=settings.tasks_dir,
                                      load_task_artifact=artifact_repo.get_for_task)) == len(downloads) - 1


def test_explicit_reason_request_rejects_missing_dictionary_importance(tmp_path):
    runner, registry, _, _, task, dataset, _, trained, _ = _train(tmp_path, "scorecard")
    path = tmp_path / "bad_dictionary.parquet"
    pd.DataFrame({"feature": ["x1"], "meaning": ["名字"]}).to_parquet(path, index=False)
    dictionary = registry.register_existing(path, task_id=task.id, role="feature_dictionary")
    result = runner.invoke(ToolRef("modeling", "score_dataset"), {
        "experiment_id": trained["experiment_id"], "dataset_id": dataset.id,
        "feature_dictionary_id": dictionary.id, "reason_top_n": 2,
    }, task_id=task.id)
    assert not result.ok
    assert "importance" in str(result.error)
    assert not list((tmp_path / "workspace" / "tasks" / task.id / "outputs").glob("scored_*"))


def _ctx(settings, task):
    return SimpleNamespace(workspace=settings.workspace, datasets_root=settings.datasets_dir, task_id=task.id, seed=None)


def _file_bytes(root):
    return {str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("tool_name", ["score_dataset", "generate_model_report"])
def test_strict_reason_request_refuses_incomplete_and_foreign_dictionary(tmp_path, tool_name):
    from marvis.packs.modeling.monitor_tools import tool_score_dataset
    from marvis.packs.modeling.report_tools import tool_generate_model_report
    from marvis.packs.modeling.errors import ModelingError

    _, registry, _, settings, task, dataset, _, trained, _ = _train(tmp_path, "scorecard")
    tool = tool_score_dataset if tool_name == "score_dataset" else tool_generate_model_report
    options = {"experiment_id": trained["experiment_id"], "dataset_id": dataset.id,
               "reason_top_n": 2, "require_reason_codes": True}
    with pytest.raises(ModelingError, match="reason_dictionary_incomplete"):
        tool(options, _ctx(settings, task))
    path = tmp_path / "foreign.parquet"
    pd.DataFrame({"feature": ["x1"], "importance": [1], "meaning": ["外部字典"]}).to_parquet(path, index=False)
    foreign = registry.register_existing(path, task_id="another_task", role="feature_dictionary")
    with pytest.raises(ModelingError, match="active task"):
        tool({**options, "feature_dictionary_id": foreign.id}, _ctx(settings, task))
    assert not _file_bytes(settings.tasks_dir / task.id / "outputs")


def test_score_reason_column_collision_never_overwrites_source(tmp_path):
    from marvis.packs.modeling.monitor_tools import tool_score_dataset
    from marvis.packs.modeling.errors import ModelingError

    _, registry, _, settings, task, dataset, dictionary, trained, _ = _train(tmp_path, "scorecard")
    source_hash = sha256_file(registry.resolve_path(dataset.id))
    with pytest.raises(ModelingError, match="reason_output_columns_exist"):
        tool_score_dataset({"experiment_id": trained["experiment_id"], "dataset_id": dataset.id,
                            "feature_dictionary_id": dictionary.id, "reason_top_n": 2,
                            "output_col": "reason_1_text"}, _ctx(settings, task))
    assert sha256_file(registry.resolve_path(dataset.id)) == source_hash
    assert not _file_bytes(settings.tasks_dir / task.id / "outputs")


def test_report_refuses_mismatched_scores_and_keeps_filtered_source_positions(tmp_path, monkeypatch):
    from marvis.packs.modeling import report_tools
    from marvis.packs.modeling.errors import ModelingError

    _, registry, _, settings, task, _, dictionary, trained, frame = _train(tmp_path, "scorecard")
    frame["score"] = 0.25
    frame["is_inferred"] = False
    frame.loc[[1, 5, 9], "is_inferred"] = True
    frame.index = np.zeros(len(frame), dtype=int)
    source = tmp_path / "report_with_input_scores.parquet"
    frame.to_parquet(source)
    dataset = registry.register_existing(source, task_id=task.id, role="modeling_sample")
    captured = []
    def narratives(summary, **kwargs):
        captured.append(json.dumps(summary, ensure_ascii=False, default=str))
        return report_tools._fallback_report_narratives()
    monkeypatch.setattr(report_tools, "_draft_report_narratives", narratives)
    options = {"experiment_id": trained["experiment_id"], "dataset_id": dataset.id,
               "feature_dictionary_id": dictionary.id, "reason_top_n": 2, "export_formats": ["csv"]}
    result = report_tools.tool_generate_model_report(options, _ctx(settings, task))
    assert result["reason_codes"]["status"] == "unavailable"
    assert result["reason_codes"]["unavailable_reason"] == "report_score_does_not_match_model"
    paths = {item["kind"]: Path(item["path"]) for item in result["reason_outputs"]}
    evidence = json.loads(paths["reason_evidence"].read_text())
    expected = [i for i in range(len(frame)) if i not in {1, 5, 9}]
    assert [row["source_row_position"] for row in evidence["rows"]] == expected
    assert all(row["reasons"] == [] and row["model_output"] is None for row in evidence["rows"])
    exported = pd.read_csv(paths["csv"])
    assert exported["score"].eq(0.25).all()
    assert exported["reason_source_row_position"].tolist() == expected
    assert captured and all("人工定义文本" not in value and "row_position" not in value for value in captured)
    before = _file_bytes(settings.tasks_dir / task.id / "outputs")
    with pytest.raises(ModelingError, match="report_score_does_not_match_model"):
        report_tools.tool_generate_model_report({**options, "require_reason_codes": True}, _ctx(settings, task))
    assert _file_bytes(settings.tasks_dir / task.id / "outputs") == before


@pytest.mark.parametrize("tool_name", ["score_dataset", "generate_model_report"])
def test_reason_audit_failure_rolls_back_all_outputs_and_preserves_previous(tmp_path, monkeypatch, tool_name):
    import marvis.repositories.datasets as dataset_repo
    from marvis.packs.modeling.monitor_tools import tool_score_dataset
    from marvis.packs.modeling.report_tools import tool_generate_model_report

    _, _, _, settings, task, dataset, dictionary, trained, _ = _train(tmp_path, "scorecard")
    tool = tool_score_dataset if tool_name == "score_dataset" else tool_generate_model_report
    options = {"experiment_id": trained["experiment_id"], "dataset_id": dataset.id,
               "feature_dictionary_id": dictionary.id, "reason_top_n": 2, "export_formats": ["csv", "xlsx"]}
    tool(options, _ctx(settings, task))
    before_outputs = _file_bytes(settings.tasks_dir / task.id / "outputs")
    before_datasets = _file_bytes(settings.datasets_dir)
    artifact_repo = TaskArtifactRepository(settings.db_path)
    before_registry = artifact_repo.list_for_task(task.id)
    original = dataset_repo._write_audit_row
    kind = "modeling.dataset.scored" if tool_name == "score_dataset" else "modeling.report.generated"
    def fail(conn, *args, **kwargs):
        if kwargs.get("kind") == kind:
            raise RuntimeError("injected reason delivery audit failure")
        return original(conn, *args, **kwargs)
    monkeypatch.setattr(dataset_repo, "_write_audit_row", fail)
    with pytest.raises(RuntimeError, match="injected reason delivery"):
        tool(options, _ctx(settings, task))
    assert _file_bytes(settings.tasks_dir / task.id / "outputs") == before_outputs
    assert _file_bytes(settings.datasets_dir) == before_datasets
    assert artifact_repo.list_for_task(task.id) == before_registry
    assert not list(settings.tasks_dir.rglob(".staging"))
    assert not list(settings.datasets_dir.rglob(".staging"))


def test_reason_provenance_hashes_the_loaded_snapshot_even_if_source_changes(tmp_path, monkeypatch):
    from marvis.packs.modeling import scoring

    _, _, _, settings, task, _, _, trained, frame = _train(tmp_path, "scorecard")
    artifact = ModelingRepository(settings.db_path).get_model_artifact(trained["artifact_id"])
    base = settings.tasks_dir / task.id / "modeling_artifacts"
    source = base / artifact.model_path
    original_hash = sha256_file(source)
    loader = scoring.load_model
    def replace_source_after_snapshot(snapshot_artifact, *, base_dir):
        assert base_dir != base
        source.write_bytes(b"replacement after snapshot")
        return loader(snapshot_artifact, base_dir=base_dir)
    monkeypatch.setattr(scoring, "load_model", replace_source_after_snapshot)
    scorer = scoring._ModelArtifactScorer(artifact, base_dir=base, capture_model_hash=True)
    result = scorer.score_with_reasons(frame, top_n=2)
    assert result["reason_codes"]["status"] == "available"
    assert scorer.model_content_hash == original_hash != sha256_file(source)


def test_nonbinary_report_declares_reason_scope_and_strict_request_fails(tmp_path):
    runner, _, _, _, task, dataset, _, trained, _ = _train(tmp_path, "lr_regressor", target_type="continuous")
    options = {"experiment_id": trained["experiment_id"], "dataset_id": dataset.id, "reason_top_n": 2}
    result = runner.invoke(ToolRef("modeling", "generate_model_report"), options, task_id=task.id)
    assert result.ok, result.error
    assert result.output["reason_codes"]["unavailable_reason"] == "non_binary_model"
    assert result.output["reason_outputs"] == []
    book = openpyxl.load_workbook(result.output["report_path"])
    assert book["原因码说明"]["B1"].value == "不适用"
    book.close()
    strict = runner.invoke(ToolRef("modeling", "generate_model_report"), {**options, "require_reason_codes": True}, task_id=task.id)
    assert not strict.ok and "non_binary_model" in str(strict.error)


def test_calibrated_scores_keep_raw_model_attribution_and_report_matching(tmp_path):
    runner, registry, _, settings, task, dataset, dictionary, trained, frame = _train(tmp_path, "scorecard")
    calibrated = runner.invoke(ToolRef("modeling", "calibrate_model"), {
        "artifact_id": trained["artifact_id"], "dataset_id": dataset.id,
        "method": "sigmoid", "split": "test", "min_samples": 20, "n_bins": 5,
    }, task_id=task.id)
    assert calibrated.ok, calibrated.error
    artifact = ModelingRepository(settings.db_path).get_model_artifact(trained["artifact_id"])
    scorer = _ModelArtifactScorer(artifact, base_dir=settings.tasks_dir / task.id / "modeling_artifacts")
    raw = scorer.raw_score(frame)
    calibrated_scores = scorer.score(frame)
    assert not np.allclose(raw, calibrated_scores)
    options = {"experiment_id": trained["experiment_id"], "dataset_id": dataset.id,
               "feature_dictionary_id": dictionary.id, "reason_top_n": 2, "require_reason_codes": True}
    scored = runner.invoke(ToolRef("modeling", "score_dataset"), options, task_id=task.id)
    assert scored.ok, scored.error
    summary = scored.output["reason_codes"]
    assert summary["scoring_uses_calibration"] is True
    assert summary["explains_calibrated_score"] is False
    evidence = json.loads(Path(scored.output["reason_outputs"][0]["path"]).read_text())
    np.testing.assert_allclose([row["raw_pd"] for row in evidence["rows"]], raw)
    scored_frame = pd.read_parquet(registry.resolve_path(scored.output["result_dataset_id"]))
    np.testing.assert_allclose(scored_frame["model_score"], calibrated_scores)
    frame["score"] = calibrated_scores
    path = tmp_path / "calibrated_report.parquet"
    frame.to_parquet(path, index=False)
    report_dataset = registry.register_existing(path, task_id=task.id, role="modeling_sample")
    report = runner.invoke(ToolRef("modeling", "generate_model_report"), {
        **options, "dataset_id": report_dataset.id,
    }, task_id=task.id)
    assert report.ok, report.error
    assert report.output["reason_codes"]["status"] == "available"
    report_evidence = json.loads(Path(report.output["reason_outputs"][0]["path"]).read_text())
    assert [row["reasons"] for row in report_evidence["rows"]] == [row["reasons"] for row in evidence["rows"]]


def test_unsupported_binary_algorithm_retains_scores_and_explicit_unavailable(tmp_path):
    runner, registry, _, settings, task, dataset, _, trained, frame = _train(tmp_path, "lr")
    artifact = ModelingRepository(settings.db_path).get_model_artifact(trained["artifact_id"])
    baseline = _ModelArtifactScorer(artifact, base_dir=settings.tasks_dir / task.id / "modeling_artifacts").score(frame)
    options = {"experiment_id": trained["experiment_id"], "dataset_id": dataset.id, "reason_top_n": 2}
    result = runner.invoke(ToolRef("modeling", "score_dataset"), options, task_id=task.id)
    assert result.ok, result.error
    assert result.output["reason_codes"]["unavailable_reason"] == "unsupported_model"
    scored = pd.read_parquet(registry.resolve_path(result.output["result_dataset_id"]))
    np.testing.assert_allclose(scored["model_score"], baseline, rtol=0, atol=0)
    assert scored["reason_status"].eq("unavailable").all()
    strict = runner.invoke(ToolRef("modeling", "score_dataset"), {**options, "require_reason_codes": True}, task_id=task.id)
    assert not strict.ok and "unsupported_model" in str(strict.error)


@pytest.mark.parametrize("phase", ["export", "narrative"])
def test_report_reason_failure_before_promotion_cleans_staging(tmp_path, monkeypatch, phase):
    from marvis.packs.modeling import report_tools, reason_delivery

    _, _, _, settings, task, dataset, dictionary, trained, _ = _train(tmp_path, "scorecard")
    options = {"experiment_id": trained["experiment_id"], "dataset_id": dataset.id,
               "feature_dictionary_id": dictionary.id, "reason_top_n": 2, "export_formats": ["csv"]}
    output_root = settings.tasks_dir / task.id / "outputs"
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "model_report_scored.parquet").write_bytes(b"existing report data")
    before = _file_bytes(output_root)
    def fail(*args, **kwargs):
        raise RuntimeError("injected before promotion")
    if phase == "export":
        monkeypatch.setattr(reason_delivery, "export_dataset", fail)
    else:
        monkeypatch.setattr(report_tools, "_draft_report_narratives", fail)
    with pytest.raises(RuntimeError, match="injected before promotion"):
        report_tools.tool_generate_model_report(options, _ctx(settings, task))
    assert _file_bytes(output_root) == before
    assert not list(output_root.rglob(".staging"))
    assert not any(row["kind"].startswith("modeling_reason_") for row in TaskArtifactRepository(settings.db_path).list_for_task(task.id))


def test_reason_summary_localization_preserves_source_rows_and_user_download_labels():
    from copy import deepcopy
    import re
    from marvis.agent.renderers import render_tool_output
    from marvis.ui_locale import localize_payload

    summary = {"status": "available", "row_count": 2, "rows_with_reasons": 2,
               "top_n": 3, "dictionary_missing_count": 0, "method": "tree_shap",
               "scoring_uses_calibration": True}
    _, tables = render_tool_output("score_dataset", {"row_count": 2, "score_col": "我的分数",
                                                      "score_direction": "higher_is_riskier", "reason_codes": summary})
    table = next(item for item in tables if item["title"] == "逐户原因码")
    user_label = {"label": "通过", "detail_label": "我的文件", "download_url": "/api/user"}
    system_label = {"label": "下载原因码证据 JSON", "label_is_system": True}
    message = {"role": "assistant", "content": "", "metadata": {"tables": [table], "reason_downloads": [user_label, system_label]}}
    before = deepcopy(message)
    english = localize_payload(message, locale="en")
    translated = english["metadata"]["tables"][0]
    assert translated["title"] == "Per-account reason codes"
    assert translated["rows"] == before["metadata"]["tables"][0]["rows"]
    labels = [cell.get("label", "") for row in translated["presentation"]["cells"] for cell in row]
    assert not re.search(r"[\u4e00-\u9fff]", " ".join(labels))
    assert english["metadata"]["reason_downloads"] == [user_label, system_label]
    assert message == before


def test_multi_model_reports_deliver_each_models_reason_exports(tmp_path):
    runner, _, _, settings, task, dataset, dictionary, first, _ = _train(tmp_path, "scorecard")
    second = runner.invoke(ToolRef("modeling", "train_model"), {
        "dataset_id": dataset.id, "recipe": "xgb", "features": ["x1", "x2"],
        "target_col": "y", "split_col": "split",
        "split_values": {"train": "train", "test": "test", "oot": "oot"},
        "params": {"num_boost_round": 6, "max_depth": 2}, "seed": 23,
    }, task_id=task.id)
    assert second.ok, second.error
    result = runner.invoke(ToolRef("modeling", "generate_model_reports"), {
        "experiment_ids": [first["experiment_id"], second.output["experiment_id"]],
        "dataset_id": dataset.id, "feature_dictionary_id": dictionary.id,
        "reason_top_n": 2, "require_reason_codes": True, "export_formats": ["csv", "xlsx"],
    }, task_id=task.id)
    assert result.ok, result.error
    assert len(result.output["reports"]) == 2
    for report in result.output["reports"]:
        assert report["reason_codes"]["status"] == "available"
        assert len(report["reason_outputs"]) == 3
    _assert_reason_downloads(settings, task, result.output, "generate_model_reports")
