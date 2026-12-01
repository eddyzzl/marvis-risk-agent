"""Real HTTP review and tool execution; exact-source failures cannot publish results."""

# ruff: noqa: F811
import copy

import pytest

from marvis.data.workspace import DataWorkspaceDraft
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_preprocessing_workflows import scenario, post, plans  # noqa: F401
from tests.test_reviewed_feature_binning import definition
from tests.test_preprocessing_natural_workflows import PreprocessingLLM


def request_for(scenario):
    request = definition()
    request.update(
        dataset_id=scenario[3].id,
        content_hash=scenario[3].content_hash,
        workspace_revision=0,
    )
    request["labels"]["target_col"] = "y"
    request["fit"]["holdout_values"] = ["oot"]
    return request


def command():
    return "执行单变量分箱；数据：preprocessing.csv；特征：x；拟合范围：训练；分区列：split；训练分区：train；评估分区：oot；方法：手动；手动边界：2.5；单调要求：不约束；标签列：y；标签编码：1坏0好；标签性质：观察；标签来源：合成标签；缺失标签：拒绝"


def review(scenario):
    response = post(
        scenario,
        {
            "content": "发起单变量分箱",
            "feature_diagnostic_request": request_for(scenario),
        },
    )
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(scenario)[0]
    assert plan["template_id"] == "feature_diagnostic_bin_feature"
    assert not scenario[4]
    return plan


def start(scenario, plan, **patch):
    return post(
        scenario,
        {
            "content": "开始执行当前计划",
            "ui_action": "start_plan",
            "expected_plan_id": plan["id"],
            **plan["confirmation_snapshot"],
            **patch,
        },
    )


@pytest.mark.parametrize(
    "scenario",
    [("data_join", "manual"), ("modeling", "manual"), ("feature_analysis", "manual")],
    indirect=True,
)
def test_review_start_real_binning_is_read_only(scenario):
    client, task, registry, dataset, calls = scenario
    before = registry.resolve_path(dataset.id).read_bytes()
    plan = review(scenario)
    response = start(scenario, plan)
    assert response.status_code == 202, response.text
    assert plans(scenario)[0]["status"] == "done", response.text
    assert len(calls) == 1 and calls[0][0] == "feature.bin_feature"
    assert registry.resolve_path(dataset.id).read_bytes() == before
    assert len(registry.list_for_task(task)) == 1
    assert (
        DataWorkspaceRepository(client.app.state.settings.db_path)
        .get_or_default(task)
        .revision
        == 0
    )
    output = client.app.state.plan_repo.load_step_output(plan["steps"][0]["id"])
    assert output["edges"] == ["-inf", 2.5, "+inf"]
    assert (
        output["fit"]["source_rows"] == 8
        and output["evaluations"][0]["source_rows"] == 2
    )
    assert any(
        m["metadata"].get("tables", [{}])[0].get("title") == "分箱诊断结果"
        for m in response.json()["messages"]
        if m["metadata"].get("tables")
    )
    assert start(scenario, plan).status_code == 409
    assert len(calls) == 1


@pytest.mark.parametrize(
    "damage", ["source", "workspace", "withheld", "stale_confirmation"]
)
def test_drift_or_withholding_publishes_no_diagnostic(scenario, damage):
    client, task, registry, dataset, calls = scenario
    plan = review(scenario)
    patch = {}
    if damage == "source":
        registry.resolve_path(dataset.id).write_bytes(b"changed")
    elif damage == "workspace":
        DataWorkspaceRepository(client.app.state.settings.db_path).save(
            task, DataWorkspaceDraft(page="history"), expected_revision=0
        )
    elif damage == "withheld":
        patch["content"] = "不要执行，暂不确认"
    else:
        patch["expected_plan_revision"] = -1
    response = start(scenario, plan, **patch)
    assert response.status_code in {202, 409, 422}, response.text
    assert plans(scenario)[0]["status"] != "done"
    with pytest.raises(KeyError):
        client.app.state.plan_repo.load_step_output(plan["steps"][0]["id"])


@pytest.mark.parametrize(
    "content",
    [
        "不要执行单变量分箱",
        "如何执行单变量分箱？",
        "例如：执行单变量分箱",
        "执行单变量分箱；顺便训练模型",
    ],
)
def test_typed_nonaction_or_mixed_rejected(scenario, content):
    response = post(
        scenario,
        {"content": content, "feature_diagnostic_request": request_for(scenario)},
    )
    assert response.status_code == 422, response.text
    assert not plans(scenario) and not scenario[4]


@pytest.mark.parametrize("damage", ["foreign", "hash", "extra", "missing_labels"])
def test_bad_request_cannot_make_plan(scenario, damage):
    body = request_for(scenario)
    if damage == "foreign":
        body["dataset_id"] = "other-task-data"
    elif damage == "hash":
        body["content_hash"] = "f" * 64
    elif damage == "extra":
        body["execute_now"] = True
    else:
        del body["labels"]
    response = post(
        scenario, {"content": "发起单变量分箱", "feature_diagnostic_request": body}
    )
    assert response.status_code in {202, 422}, response.text
    assert not plans(scenario) and not scenario[4]


class BinningLLM(PreprocessingLLM):
    def complete(self, **kwargs):
        return (
            super()
            .complete(**kwargs)
            .replace("feature_preprocessing", "feature_diagnostic")
        )


@pytest.mark.parametrize("scenario", [("feature_analysis", "agent")], indirect=True)
@pytest.mark.parametrize("reviewer", ["feature_diagnostic", "none"])
def test_natural_agent_needs_two_pass_agreement(scenario, monkeypatch, reviewer):
    llm = BinningLLM(reviewer)
    monkeypatch.setattr(
        "marvis.routers.validation_agent.resolve_driver_agent_client",
        lambda *a, **k: llm,
    )
    monkeypatch.setattr(
        "marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm
    )
    response = post(scenario, {"content": command()})
    assert response.status_code == 202, response.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    assert not scenario[4]
    if reviewer == "none":
        assert not plans(scenario)
    else:
        response = start(scenario, plans(scenario)[0])
        assert response.status_code == 202 and plans(scenario)[0]["status"] == "done", (
            response.text
        )


def test_parameter_tampering_rejected_by_real_tool(scenario):
    from marvis.feature.diagnostic_contracts import FeatureDiagnosticRequest
    from marvis.feature.diagnostic_review import prepare_feature_diagnostic
    from marvis.plugins.contracts import ToolContext
    from marvis.packs.feature.tools import tool_bin_feature
    from marvis.feature.errors import FeatureError

    settings = scenario[0].app.state.settings
    proposal = prepare_feature_diagnostic(
        settings,
        scenario[1],
        FeatureDiagnosticRequest.model_validate(request_for(scenario)),
    )
    inputs = copy.deepcopy(proposal["slots"])
    inputs["breakpoints"] = [999]
    ctx = ToolContext(
        workspace=settings.workspace,
        task_id=scenario[1],
        seed=0,
        datasets_root=settings.datasets_dir,
    )
    with pytest.raises(FeatureError, match="不一致"):
        tool_bin_feature(inputs, ctx)


def test_source_drift_during_review_publication_rolls_back_plan(scenario, monkeypatch):
    from marvis.agent.plan_driver import PlanDriver
    original = PlanDriver.start
    def drift(self, **kwargs):
        persist = kwargs['_persist_start_turn']
        def changed(conn, turn):
            scenario[2].resolve_verified_path(scenario[3].id).write_bytes(b'changed')
            persist(conn, turn)
        kwargs['_persist_start_turn'] = changed
        return original(self, **kwargs)
    monkeypatch.setattr(PlanDriver, 'start', drift)
    response = post(scenario, {'content': '发起单变量分箱', 'feature_diagnostic_request': request_for(scenario)})
    assert response.status_code in {202,409}, response.text
    assert not plans(scenario) and not scenario[4]


def test_actual_other_task_source_rejected(scenario, tmp_path):
    client, task, registry, dataset, _ = scenario
    # Another real task owns a separate registration of the same synthetic bytes.
    other = client.post('/api/tasks', json={'model_name': '另一任务', 'validator': 'qa',
        'source_dir': str(client.app.state.settings.workspace), 'task_type': 'feature_analysis', 'run_mode': 'manual', 'target_col': 'y'})
    assert other.status_code == 200, other.text
    foreign = registry.register_from_upload(other.json()['id'], registry.resolve_verified_path(dataset.id), role='sample')
    body = request_for(scenario)
    body.update(dataset_id=foreign.id, content_hash=foreign.content_hash)
    response = post(scenario, {'content': '发起单变量分箱', 'feature_diagnostic_request': body})
    assert response.status_code == 202 and response.json()['status'] == 'clarification_required', response.text
    assert not plans(scenario) and not scenario[4]


@pytest.mark.parametrize('utterance', [
    '执行单变量分箱', command() + '；方法：等宽', command() + '；然后训练模型',
    command().replace('执行单变量分箱', '不要执行单变量分箱'),
    command().replace('；评估分区：oot', ''),
    command().replace('标签性质：观察', '标签性质：推断'),
])
def test_incomplete_or_mixed_natural_request_does_not_make_plan(scenario, monkeypatch, utterance):
    monkeypatch.setattr('marvis.routers.validation_agent.resolve_driver_agent_client', lambda *a, **k: None)
    response = post(scenario, {'content': utterance})
    assert response.status_code == 202, response.text
    assert not plans(scenario) and not scenario[4]


def test_cancellation_prevents_old_review_from_starting(scenario):
    plan = review(scenario)
    cancelled = scenario[0].post(f"/api/plans/{plan['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert plans(scenario)[0]['status'] == 'cancelled'
    assert start(scenario, plan).status_code == 409
    assert not scenario[4]
