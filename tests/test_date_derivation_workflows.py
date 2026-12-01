"""Ordinary HTTP review and native date tools, with source and replay evidence."""
# ruff: noqa: F811
import io

import pandas as pd
import pytest

from marvis.data.preprocessing_evidence import load_preprocessing_state
from marvis.data.workspace import DataWorkspaceDraft
from marvis.feature.preprocessing import apply_preprocessing_steps
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_preprocessing_workflows import scenario, post, plans, start, confirm  # noqa: F401
from tests.test_preprocessing_natural_workflows import PreprocessingLLM
from tests.test_reviewed_date_derivation import request_for, recipe


@pytest.fixture
def date_scenario(scenario, tmp_path):
    client, task_id, registry, _, calls = scenario
    path = tmp_path / "dates.parquet"
    pd.DataFrame({"date": ["2024-02-29", "2024-03-31", None], "ref": ["28/02/2024", "01/03/2024", "01/03/2024"],
                  "y": [0, 1, 0], "large_id": [9223372036854775807, 9223372036854775806, 9223372036854775805]}).to_parquet(path, index=False)
    dataset = registry.register_from_upload(task_id, path, role="sample")
    return client, task_id, registry, dataset, calls


def command(dataset):
    return (f"发起日期衍生；数据：{dataset.id}；衍生：日期差；日期字段：date；输出字段：elapsed；日期格式：%Y-%m-%d；"
            "无效日期：拒绝；参考类型：固定日期；参考日期：2024-03-01；单位：天；时间用途：合成日期，仅验证日期衍生")


def review_dates(scenario, *, natural=False):
    body = {"content": command(scenario[3])} if natural else {
        "content": "发起日期衍生，待审阅后执行。", "feature_preprocessing_request": request_for(scenario[3]).model_dump(exclude_none=True)}
    response = post(scenario, body)
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    assert not scenario[4]
    plan = plans(scenario)[0]
    assert plan["template_id"] == "feature_preprocessing_derive_date_features"
    assert any(m["metadata"].get("tables", [{}])[0].get("title") == "日期衍生来源" for m in response.json()["messages"])
    return plan


@pytest.mark.parametrize("scenario", [("data_join", "manual"), ("feature_analysis", "manual"), ("modeling", "agent")], indirect=True)
def test_typed_date_review_executes_once_preserves_source_and_replay(date_scenario):
    client, task_id, registry, dataset, runs = date_scenario
    source = registry.resolve_verified_path(dataset.id)
    before = source.read_bytes()
    frame = registry.read_authenticated_parquet_snapshot(dataset.id, preserve_integer_values=True)
    plan = start(date_scenario, review_dates(date_scenario))
    response = confirm(date_scenario, plan)
    assert response.status_code == 202, response.text
    assert plans(date_scenario)[0]["status"] == "done", response.text
    assert len(runs) == 1 and runs[0][0] == "feature.derive_date_features"
    output = client.app.state.plan_repo.load_step_output(plan["steps"][0]["id"])
    child = output["result_dataset_id"]
    actual = registry.read_authenticated_parquet_snapshot(child, preserve_integer_values=True)
    pd.testing.assert_frame_equal(actual[frame.columns], frame)
    pd.testing.assert_frame_equal(apply_preprocessing_steps(frame, load_preprocessing_state(registry, child).steps), actual)
    assert actual.elapsed.iloc[:2].tolist() == [-1., 30.]
    assert source.read_bytes() == before
    assert DataWorkspaceRepository(client.app.state.settings.db_path).get_or_default(task_id).active_dataset_id is None
    downloaded = client.get(f"/api/tasks/{task_id}/datasets/{child}/download")
    assert downloaded.status_code == 200, downloaded.text
    pd.testing.assert_frame_equal(pd.read_parquet(io.BytesIO(downloaded.content)), actual)
    parameters = client.get("/api/artifacts/" + output["parameter_path"])
    assert parameters.status_code == 200, parameters.text
    saved = parameters.json()
    pd.testing.assert_frame_equal(apply_preprocessing_steps(frame, saved["preprocessing_steps"]), actual)
    assert saved["date_difference_direction"] == "input_minus_reference"
    assert saved["average_month_days"] == 30.436875
    assert confirm(date_scenario, plan).status_code == 409
    assert len(runs) == 1


@pytest.mark.parametrize("reviewer", ["feature_preprocessing", "none"])
@pytest.mark.parametrize("scenario", [("feature_analysis", "agent")], indirect=True)
def test_natural_dates_require_independent_authorization(date_scenario, monkeypatch, reviewer):
    llm = PreprocessingLLM(reviewer)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    response = post(date_scenario, {"content": command(date_scenario[3])})
    assert response.status_code == 202, response.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    assert not date_scenario[4]
    if reviewer == "none":
        assert not plans(date_scenario)
    else:
        plan = start(date_scenario, plans(date_scenario)[0])
        response = confirm(date_scenario, plan)
        assert response.status_code == 202 and plans(date_scenario)[0]["status"] == "done", response.text
        assert len(date_scenario[4]) == 1


@pytest.mark.parametrize("damage", ["source", "workspace", "cancel", "foreign", "withheld", "incomplete"])
def test_dates_never_publish_after_unapproved_or_stale_input(date_scenario, damage):
    client, task_id, registry, dataset, runs = date_scenario
    request = request_for(dataset).model_dump(exclude_none=True)
    if damage in {"foreign", "withheld", "incomplete"}:
        if damage == "foreign":
            request["dataset_id"] = "foreign-dataset"
        if damage == "incomplete":
            request["transform"]["recipe"][0].pop("date_format")
        response = post(date_scenario, {"content": "不要执行日期衍生" if damage == "withheld" else "发起日期衍生",
                                        "feature_preprocessing_request": request})
        assert response.status_code in {202, 422}
        assert not plans(date_scenario) and not runs
    else:
        plan = start(date_scenario, review_dates(date_scenario))
        if damage == "source":
            registry.resolve_path(dataset.id).write_bytes(b"changed")
        elif damage == "workspace":
            DataWorkspaceRepository(client.app.state.settings.db_path).save(task_id, DataWorkspaceDraft(page="history"), expected_revision=0)
        response = confirm(date_scenario, plan, **({"content": "暂不确认，请先不要执行"} if damage == "cancel" else {}))
        assert response.status_code in {202, 409, 422}
        assert plans(date_scenario)[0]["status"] != "done"
    assert len(registry.list_for_task(task_id)) == 2


@pytest.mark.parametrize("mutation", ["no_format", "mixed", "question"])
def test_natural_date_missing_or_ambiguous_definitions_do_not_make_plan(date_scenario, monkeypatch, mutation):
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: None)
    text = command(date_scenario[3])
    if mutation == "no_format":
        text = text.replace("；日期格式：%Y-%m-%d", "")
    elif mutation == "mixed":
        text += "；另外删除原数据"
    else:
        text = "如何" + text + "？"
    response = post(date_scenario, {"content": text})
    assert response.status_code == 202, response.text
    assert not plans(date_scenario) and not date_scenario[4]


def test_multiple_recipes_use_single_source_and_no_default_clock(date_scenario):
    req = request_for(date_scenario[3], [recipe(), recipe(unit="months", output_col="months")])
    response = post(date_scenario, {"content": "发起日期衍生", "feature_preprocessing_request": req.model_dump(exclude_none=True)})
    assert response.status_code == 202, response.text
    plan = start(date_scenario, plans(date_scenario)[0])
    assert confirm(date_scenario, plan).status_code == 202
    assert plans(date_scenario)[0]["status"] == "done"
    output = date_scenario[0].app.state.plan_repo.load_step_output(plan["steps"][0]["id"])
    assert output["new_columns"] == ["elapsed", "months"]
