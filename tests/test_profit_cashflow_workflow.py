import pandas as pd
import pytest

from marvis.agent.strategy_request_compiler.core import _optional_profit
from marvis.agent.strategy_workflows._analytics import validate_profit_inputs
from marvis.agent.strategy_workflows.contracts import StrategyWorkflowResolutionContext
from marvis.api_schemas import StrategyProfitInputRequest
from marvis.domain import StrategyProfitInput, StrategyTaskInput
from marvis.repositories.tasks import TaskRepository
from tests.test_strategy_pack import TaskCreate, ToolRef, _runtime


def test_agent_compiled_cashflows_preserve_evidence_across_task_and_runner(tmp_path):
    runner, _, registry, _ = _runtime(tmp_path)
    repo = TaskRepository(registry._repo.db_path)
    task = repo.create_task(TaskCreate(task_type="strategy", model_name="cashflow", validator="qa",
        source_dir=str(tmp_path), model_version="1", algorithm="lr", run_mode="manual"))
    path = tmp_path / "exposures.parquet"
    frame = pd.DataFrame({"line": [2000.0], "risk": [0.1]})
    frame.to_parquet(path, index=False)
    ds = registry.register_existing(path, task_id=task.id, role="strategy_sample")
    args = {"annual_rate": 0.12, "funding_rate": 0.06, "lgd": 0.5, "term_months": 2,
            "operating_cost_per_loan": 5.0, "pd_horizon_months": 1, "monthly_prepayment_rate": 0.2,
            "cashflow_utilization_rate": 0.5}
    columns = {"ead_col": "line", "pd_col": "risk"}
    request = StrategyProfitInputRequest(**columns, **args, exposure_basis="offered_limit", utilization_rate=0.5,
                                         conversion_rate=1.0, currency="CNY")
    contract = StrategyProfitInput(**request.model_dump())
    repo.update_strategy_input(task.id, StrategyTaskInput(profit=contract))
    assert repo.get_task(task.id).strategy_input.profit == contract

    compiled = _optional_profit({"profit": {**columns, **args}}, tuple(frame.columns))
    ctx = StrategyWorkflowResolutionContext(tuple(frame.columns), None)
    slots = validate_profit_inputs({**columns, "profit_params": {k: v for k, v in compiled.items()
                                                                if k not in columns}}, ctx)
    def invoke(params):
        result = runner.invoke(ToolRef("strategy", "profit_calc"),
            {"dataset_id": ds.id, **columns, "params": params}, task_id=task.id)
        assert result.ok, result.error
        return result.output
    actual = invoke(slots["profit_params"])
    assert actual["formula_version"] == actual["assumptions"]["assessment"]["profit_convention"]["formula_version"] == "profit.v3"
    assert actual["results"][0]["net_profit"] == pytest.approx(12.24 - 68 - 6.8 - 5)
    assert actual["source_evidence"]["dataset_content_hash"] == ds.content_hash
    assert {item["kind"] for item in actual["artifacts"]} == {"profit_csv", "profit_markdown"}
    prior = invoke({k: v for k, v in args.items() if k not in ("monthly_prepayment_rate", "cashflow_utilization_rate")})
    assert prior["formula_version"] == "profit.v2"
    assert prior["assumptions"]["assessment"]["missing"] == ["profit_contract"]
