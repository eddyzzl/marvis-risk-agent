"""Real HTTP review and execution of two-population PSI and correlation diagnostics."""

# ruff: noqa: F811
import copy

import pytest

from marvis.data.workspace import DataWorkspaceDraft
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_preprocessing_workflows import scenario, post, plans  # noqa: F401


def psi_body(scenario, **patch):
    body = {"operation": "compute_psi", "dataset_id": scenario[3].id, "content_hash": scenario[3].content_hash,
            "workspace_revision": 0, "feature": "x", "base": {"column": "split", "values": ["train"]},
            "compare": {"column": "split", "values": ["oot"]}, "bins": 2, "min_population_rows": 1}
    body.update(patch)
    return body


def correlation_body(scenario, **patch):
    body = {"operation": "correlation_analysis", "dataset_id": scenario[3].id,
            "content_hash": scenario[3].content_hash, "workspace_revision": 0, "features": ["x", "y"],
            "method": "spearman", "threshold": 0.8, "min_pair_rows": 3,
            "all_rows_acknowledgement": "all_rows_of_this_dataset"}
    body.update(patch)
    return body


CASES = {
    "psi": ("发起两总体PSI", psi_body, "feature_diagnostic_compute_psi", "feature.compute_psi", "PSI 诊断结果"),
    "correlation": ("发起相关性诊断", correlation_body, "feature_diagnostic_correlation",
                    "feature.correlation_analysis", "成对相关"),
}


def review(scenario, kind):
    content, body, template, _tool, _title = CASES[kind]
    response = post(scenario, {"content": content, "feature_diagnostic_request": body(scenario)})
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(scenario)[0]
    assert plan["template_id"] == template
    assert not scenario[4]
    return plan


def start(scenario, plan, **patch):
    return post(scenario, {"content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
                           **plan["confirmation_snapshot"], **patch})


@pytest.mark.parametrize("scenario", [("data_join", "manual"), ("modeling", "manual"), ("feature_analysis", "manual")],
                         indirect=True)
@pytest.mark.parametrize("kind", ["psi", "correlation"])
def test_review_then_start_is_read_only(scenario, kind):
    client, task, registry, dataset, calls = scenario
    before = registry.resolve_path(dataset.id).read_bytes()
    plan = review(scenario, kind)
    response = start(scenario, plan)
    assert response.status_code == 202, response.text
    assert plans(scenario)[0]["status"] == "done", response.text
    assert [call[0] for call in calls] == [CASES[kind][3]]
    assert registry.resolve_path(dataset.id).read_bytes() == before
    assert len(registry.list_for_task(task)) == 1
    assert DataWorkspaceRepository(client.app.state.settings.db_path).get_or_default(task).revision == 0
    output = client.app.state.plan_repo.load_step_output(plan["steps"][0]["id"])
    if kind == "psi":
        assert output["base"]["rows"] == 8 and output["compare"]["rows"] == 2 and output["overlap_rows"] == 0
        assert output["status"] == "available" and output["psi"] >= 0
    else:
        assert output["method"] == "spearman" and output["members"]["rows"] == 10
        assert output["pairs"][0]["paired_rows"] == 8
    titles = [table.get("title") for message in response.json()["messages"]
              for table in message["metadata"].get("tables", [])]
    assert CASES[kind][4] in titles
    assert start(scenario, plan).status_code == 409
    assert len(calls) == 1


@pytest.mark.parametrize("kind", ["psi", "correlation"])
@pytest.mark.parametrize("damage", ["source", "workspace", "withheld"])
def test_drift_or_withholding_publishes_nothing(scenario, kind, damage):
    client, task, registry, dataset, calls = scenario
    plan = review(scenario, kind)
    patch = {}
    if damage == "source":
        registry.resolve_path(dataset.id).write_bytes(b"changed")
    elif damage == "workspace":
        DataWorkspaceRepository(client.app.state.settings.db_path).save(
            task, DataWorkspaceDraft(page="history"), expected_revision=0)
    else:
        patch["content"] = "不要执行，暂不确认"
    response = start(scenario, plan, **patch)
    assert response.status_code in {202, 409, 422}, response.text
    assert plans(scenario)[0]["status"] != "done"
    with pytest.raises(KeyError):
        client.app.state.plan_repo.load_step_output(plan["steps"][0]["id"])


@pytest.mark.parametrize("body", [
    lambda s: psi_body(s, compare={"column": "split", "values": ["train"]}),
    lambda s: psi_body(s, compare={"column": "split", "values": ["missing"]}),
    lambda s: psi_body(s, feature="cat"),
    lambda s: correlation_body(s, all_rows_acknowledgement=None),
    lambda s: correlation_body(s, features=["x", "cat"]),
    lambda s: psi_body(s, content_hash="f" * 64),
])
def test_bad_or_identical_requests_make_no_plan(scenario, body):
    payload = body(scenario)
    content = "发起两总体PSI" if payload["operation"] == "compute_psi" else "发起相关性诊断"
    response = post(scenario, {"content": content, "feature_diagnostic_request": payload})
    assert response.status_code in {202, 422}, response.text
    assert not plans(scenario) and not scenario[4]


@pytest.mark.parametrize("content", ["不要发起两总体PSI", "如何发起相关性诊断？", "发起两总体PSI；顺便训练模型"])
def test_typed_nonaction_or_mixed_rejected(scenario, content):
    response = post(scenario, {"content": content, "feature_diagnostic_request": psi_body(scenario)})
    assert response.status_code == 422, response.text
    assert not plans(scenario) and not scenario[4]


def test_typed_request_must_match_its_command(scenario):
    for content, body in (("发起两总体PSI", correlation_body), ("发起相关性诊断", psi_body),
                          ("发起单变量分箱", psi_body)):
        response = post(scenario, {"content": content, "feature_diagnostic_request": body(scenario)})
        assert response.status_code == 422, response.text
    assert not plans(scenario) and not scenario[4]


def test_parameter_tampering_rejected_by_real_tool(scenario):
    from marvis.feature.diagnostic_contracts import parse_feature_diagnostic_request
    from marvis.feature.diagnostic_review import prepare_feature_diagnostic
    from marvis.feature.errors import FeatureError
    from marvis.packs.feature.tools import tool_compute_psi, tool_correlation_analysis
    from marvis.plugins.contracts import ToolContext

    settings = scenario[0].app.state.settings
    ctx = ToolContext(workspace=settings.workspace, task_id=scenario[1], seed=0, datasets_root=settings.datasets_dir)
    for body, tool, key, value in ((psi_body(scenario), tool_compute_psi, "bins", 9),
                                   (correlation_body(scenario), tool_correlation_analysis, "method", "pearson")):
        proposal = prepare_feature_diagnostic(settings, scenario[1], parse_feature_diagnostic_request(body))
        inputs = copy.deepcopy(proposal["slots"])
        inputs[key] = value
        with pytest.raises(FeatureError, match="不一致"):
            tool(inputs, ctx)
        # A review frozen for one diagnostic cannot drive another tool.
        other = tool_correlation_analysis if tool is tool_compute_psi else tool_compute_psi
        with pytest.raises(FeatureError):
            other(copy.deepcopy(proposal["slots"]), ctx)


NATURAL = {
    "psi": "发起两总体PSI；数据：preprocessing.csv；特征：x；基准人群字段：split；基准人群取值：train；"
           "比较人群字段：split；比较人群取值：oot；分箱数：2；每个人群最少行数：1",
    "correlation": "发起相关性诊断；数据：preprocessing.csv；特征：x、y；相关方法：斯皮尔曼；相关阈值：0.8；"
                   "最少成对行数：3；样本范围：全部行",
}


@pytest.mark.parametrize("kind", ["psi", "correlation"])
def test_limited_chinese_request_compiles_to_the_same_review(scenario, kind):
    from marvis.agent.feature_diagnostic_setup import compile_feature_diagnostic_request

    settings = scenario[0].app.state.settings
    request = compile_feature_diagnostic_request(settings, scenario[1], NATURAL[kind])
    expected = (psi_body if kind == "psi" else correlation_body)(scenario)
    assert request.model_dump(exclude_none=True) == expected


@pytest.mark.parametrize("utterance", [
    NATURAL["psi"].replace("；每个人群最少行数：1", ""),
    NATURAL["psi"].replace("比较人群取值：oot", "比较人群取值：train"),
    NATURAL["correlation"].replace("；样本范围：全部行", ""),
    NATURAL["correlation"].replace("斯皮尔曼", "肯德尔"),
    NATURAL["correlation"] + "；人群字段：split",
    NATURAL["psi"] + "；然后训练模型",
    "发起两总体PSI",
])
def test_incomplete_natural_request_does_not_make_plan(scenario, monkeypatch, utterance):
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: None)
    response = post(scenario, {"content": utterance})
    assert response.status_code == 202, response.text
    assert not plans(scenario) and not scenario[4]


def test_direct_tools_refuse_reviewed_only_fields(scenario):
    from marvis.feature.errors import FeatureError
    from marvis.packs.feature.tools import tool_compute_psi, tool_correlation_analysis
    from marvis.plugins.contracts import ToolContext

    settings = scenario[0].app.state.settings
    ctx = ToolContext(workspace=settings.workspace, task_id=scenario[1], seed=0, datasets_root=settings.datasets_dir)
    with pytest.raises(FeatureError, match="reviewed"):
        tool_compute_psi({"dataset_id": scenario[3].id, "feature": "x",
                          "base_population": {"column": "split", "values": ["train"]},
                          "compare_population": {"column": "split", "values": ["oot"]}}, ctx)
    with pytest.raises(FeatureError, match="reviewed"):
        tool_correlation_analysis({"dataset_id": scenario[3].id, "features": ["x", "y"],
                                   "population": {"column": "split", "values": ["train"]}}, ctx)
