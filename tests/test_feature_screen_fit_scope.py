import numpy as np
import pandas as pd
import pytest

from marvis.feature.errors import FitRequiresSplitError
from marvis.feature.screen import _dev_mask, _fit_mask, screen_features, screen_features_non_binary
from marvis.plugins.manifest import ToolRef
from tests.test_feature_pack import _runtime


@pytest.mark.parametrize("split", [None, "missing", "split"])
def test_screen_without_usable_holdout_rejects_implicit_full_pool(split):
    frame = pd.DataFrame({"y": [0, 1] * 4, "split": ["development"] * 8})
    with pytest.raises(FitRequiresSplitError):
        _dev_mask(frame, split, ("oot",))
    with pytest.raises(FitRequiresSplitError):
        _fit_mask(frame, split, ("oot",))


@pytest.mark.parametrize(("labels", "holdout"), [
    (["development", "development"], ("oot",)),
    (["test", "test"], ("oot",)),
    (["oot", "oot"], ("oot",)),
    (["development", "oot"], ()),
    (["unknown", "other"], ("test", "oot")),
])
def test_unverified_split_cannot_fall_back_to_full_pool(labels, holdout):
    frame = pd.DataFrame({"split": labels})
    with pytest.raises(FitRequiresSplitError):
        _fit_mask(frame, "split", holdout)


def test_custom_development_split_still_excludes_actual_holdout():
    frame = pd.DataFrame({"split": ["development", "development", "oot"]})
    assert _fit_mask(frame, "split", ("oot",)).tolist() == [True, True, False]


@pytest.mark.parametrize("binary", [True, False])
@pytest.mark.parametrize("train_rows", [40, 60])
def test_explicit_full_pool_screen_is_labelled_and_normal_split_is_unchanged(tmp_path, binary, train_rows):
    _, registry, _, backend = _runtime(tmp_path)
    frame = pd.DataFrame({"x": np.sin(np.arange(60)), "y": [0, 1] * 30,
                          "split": ["train"] * train_rows + ["test"] * (60 - train_rows)})
    path = tmp_path / "screen_scope.parquet"
    frame.to_parquet(path, index=False)
    dataset = registry.register_existing(path, task_id="task-feature", role="sample")
    path = registry.resolve_path(dataset.id)
    function = screen_features if binary else screen_features_non_binary
    with pytest.raises(FitRequiresSplitError):
        function(backend, path, features=["x"], target_col="y")
    result = function(backend, path, features=["x"], target_col="y", allow_full_fit=True)
    assert result.fit_split == "full"
    assert result.fit_rows == 60
    assert "偏乐观" in result.fit_warning
    train = function(backend, path, features=["x"], target_col="y", split_col="split")
    assert train.fit_split == "train"
    assert train.fit_rows == train_rows
    assert train.fit_warning == ""


@pytest.mark.parametrize("plugin", ["feature", "modeling"])
def test_screen_runner_reports_typed_scope_error_and_cannot_bypass_human_gate(tmp_path, plugin):
    runner, registry, _, _ = _runtime(tmp_path)
    path = tmp_path / "screen_no_split.parquet"
    pd.DataFrame({"x": np.sin(np.arange(60)), "y": [0, 1] * 30}).to_parquet(path, index=False)
    dataset = registry.register_existing(path, task_id="task-feature", role="sample")
    inputs = {"dataset_id": dataset.id, "features": ["x"], "target_col": "y"}
    dispatched = []
    blocked = runner.invoke(ToolRef(plugin, "screen_features"), inputs, task_id="task-feature",
                            on_dispatch=lambda: dispatched.append(True))
    assert not blocked.ok
    assert blocked.error_kind == "fit_requires_split"
    assert dispatched == []
    bypass = runner.invoke(ToolRef(plugin, "screen_features"), {**inputs, "allow_full_fit": True},
                           task_id="task-feature")
    assert not bypass.ok
    assert bypass.error_kind == "authorization"


@pytest.mark.parametrize("plugin", ["feature", "modeling"])
@pytest.mark.parametrize("target_type", ["binary", "continuous"])
def test_runner_and_worker_share_empty_holdout_default_without_full_pool_fit(tmp_path, plugin, target_type):
    runner, registry, _, _ = _runtime(tmp_path)
    path = tmp_path / "custom_split.parquet"
    pd.DataFrame({"x": np.sin(np.arange(60)), "y": [0, 1] * 30,
                  "split": ["development"] * 40 + ["oot"] * 20}).to_parquet(path, index=False)
    dataset = registry.register_existing(path, task_id="task-feature", role="sample")
    result = runner.invoke(ToolRef(plugin, "screen_features"), {
        "dataset_id": dataset.id, "features": ["x"], "target_col": "y",
        "target_type": target_type, "split_col": "split", "holdout_values": [],
    }, task_id="task-feature")
    assert result.ok, result.error
    assert result.output["fit_rows"] == 40
    assert result.output["fit_split"] == "train"
    assert result.output["fit_warning"] == ""


@pytest.mark.parametrize("plugin", ["feature", "modeling"])
@pytest.mark.parametrize("preselected_full_fit", [False, True])
def test_unsplit_screen_becomes_human_gate_and_only_executes_after_review(
    tmp_path, plugin, preselected_full_fit,
):
    from marvis.agent.auto_drive import decide_gate
    from marvis.agent.plan_driver import DriverError, PlanDriver
    from marvis.db import PlanRepository
    from marvis.governance.repository import GovernanceRepository
    from marvis.governance.service import GovernanceService
    from marvis.orchestrator.contracts import Plan, PlanStatus, PlanStep, StepStatus
    from marvis.orchestrator.executor import PlanExecutor
    from marvis.orchestrator.harness_state import HarnessState
    from marvis.orchestrator.reviewer import Reviewer
    from marvis.orchestrator.validator import PlanValidator
    from marvis.plugins.runner import ToolRunner
    from tests.test_modeling_special_value_gate import _Hooks, _ReviewerLLM

    original_runner, registry, _, _ = _runtime(tmp_path)
    path = tmp_path / "screen_no_split.parquet"
    pd.DataFrame({"x": np.sin(np.arange(60)), "y": [0, 1] * 30}).to_parquet(path, index=False)
    dataset = registry.register_existing(path, task_id="task-feature", role="sample")
    plans = PlanRepository(original_runner._repo.db_path)
    governance = GovernanceRepository(plans.db_path, runtime_generation="screen-fit-test")
    service = GovernanceService(plan_repo=plans, tool_registry=original_runner._tools,
        strategy_repo=None, governance_repo=governance)
    runner = ToolRunner(original_runner._tools, original_runner._repo,
        python_executable=original_runner._python_executable, datasets_root=original_runner._datasets_root,
        workspace=original_runner._workspace, governance=governance, binding_resolver=service)
    inputs = {"dataset_id": dataset.id, "features": ["x"], "target_col": "y"}
    if preselected_full_fit:
        inputs["allow_full_fit"] = True
    plan = Plan(id="screen-fit-plan", task_id="task-feature", goal="screen", source="template",
        template_id="feature_analysis", autonomy_level=1, status=PlanStatus.VALIDATED,
        steps=[PlanStep(id="screen-fit", plan_id="screen-fit-plan", index=0, title="筛选特征",
            tool_ref=ToolRef(plugin, "screen_features"), inputs=inputs, depends_on=[], post_checks=[],
            status=StepStatus.AWAITING_CONFIRM, needs_confirmation=True)])
    if preselected_full_fit:
        problems = PlanValidator(original_runner._tools).validate(plan)
        assert any("human_decision_gate" in problem for problem in problems)
    plans.create_plan(plan)
    plans.confirm_plan(plan.id)
    # An earlier setup approval must not authorize a newly expanded fit scope.
    plans.confirm_step("screen-fit")
    executor = PlanExecutor(plans, runner, Reviewer(lambda: _ReviewerLLM()), None, _Hooks(),
                            HarnessState(plans), authorizer=service)
    driver = PlanDriver(plans, executor, governance_service=service,
                        local_principal=governance.create_local_principal())
    turn = driver._run_and_handle(plan.id, run_seq=0)
    assert turn.status == PlanStatus.AWAITING_CONFIRM.value
    gate = plans.load_plan(plan.id).steps[0]
    assert gate.status == StepStatus.AWAITING_CONFIRM
    assert gate.inputs["allow_full_fit"] is True
    assert gate.policy.human_decision_gate == "required"
    assert not plans.is_step_confirmed(gate.id)
    assert not gate.output_ref
    message = turn.messages[-1]
    assert "结果会偏乐观" in message.content
    assert "manual_review_full_fit" in message.metadata["gate_envelope"]["risk_flags"]

    class ConfirmingAuto:
        def complete(self, **kwargs):
            return '{"action":"confirm","reason":"continue"}'

    automatic = decide_gate(ConfirmingAuto(), gate={"content": message.content, "metadata": message.metadata})
    assert automatic["action"] == "halt"
    with pytest.raises(DriverError, match="AUTO"):
        driver.resume(plan_id=plan.id, user_text="确认", confirmation_source="auto")
    assert not plans.is_step_confirmed(gate.id)
    reviewed = driver.resume(plan_id=plan.id, user_text="确认", confirmation_source="human")
    assert reviewed.status == PlanStatus.DONE.value
    output = plans.load_step_output(gate.id)
    assert output["fit_split"] == "full"
    assert output["fit_rows"] == 60
    assert "偏乐观" in output["fit_warning"]
    final = plans.load_plan(plan.id).steps[0]
    assert final.status == StepStatus.DONE
    assert plans.is_step_confirmed(gate.id)
