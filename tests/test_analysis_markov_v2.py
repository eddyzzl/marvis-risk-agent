from dataclasses import asdict
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from marvis.agent.renderers import render_tool_output
from marvis.packs.analysis import loss
from marvis.packs.analysis.errors import AnalysisError


def hand_frame():
    rows = []
    moves = {
        "M0": ["M0"] * 8 + ["M1", "exited"],
        "M1": ["M0"] * 3 + ["M1"] * 2 + ["loss"] * 5,
        "loss": ["loss"],
    }
    for origin, targets in moves.items():
        for index, target in enumerate(targets):
            loan = f"{origin}-{index}"
            rows.append({"loan": loan, "month": "2026-01", "state": origin, "balance": 100})
            if target != "exited":
                rows.append({"loan": loan, "month": "2026-02", "state": target, "balance": 100})
    return pd.DataFrame(rows)


def estimate(frame=None, **kwargs):
    return loss.expected_loss_estimate(
        hand_frame() if frame is None else frame,
        id_col="loan", snapshot_col="month", bucket_col="state", balance_col="balance",
        states=["M0", "M1", "loss"], loss_state="loss", lgd=0.5,
        **kwargs,
    )


def mocked_matrix(monkeypatch, matrix):
    monkeypatch.setattr(loss, "bucket_migration", lambda *args, **kwargs: SimpleNamespace(
        avg_matrix=matrix, red_flags=[], window_months=("2026-01",),
    ))


def test_legacy_loss_display_is_labeled_without_changing_stored_numbers():
    from copy import deepcopy
    from openpyxl import Workbook
    from marvis.output.portfolio_report import _write_expected_loss

    payload = {"loss_state": "loss", "total_el": 100, "chain": [{"from_state": "M0", "p_to_loss": .5}], "el_by_month": [], "assumptions": {"horizon_months": 12}}
    before = deepcopy(payload)
    rendered = render_tool_output("expected_loss_estimate", payload)
    assert "旧损失口径" in str(rendered)
    workbook = Workbook()
    _write_expected_loss(workbook, payload)
    assert any("旧损失口径" in str(cell.value) for row in workbook["预期损失"] for cell in row)
    assert payload == before


def test_final_absorption_matches_five_thirteenths_and_horizon_el_stays_separate():
    result = estimate(horizon_months=1)
    chain = {row.from_state: row for row in result.chain}
    assert chain["M0"].p_loss == pytest.approx(5 / 13)
    assert chain["M0"].p_exit == pytest.approx(8 / 13)
    assert chain["M1"].p_loss == pytest.approx(10 / 13)
    assert chain["M1"].p_exit == pytest.approx(3 / 13)
    assert chain["M0"].p_to_loss == 0
    assert chain["M1"].p_to_loss == pytest.approx(0.5)
    assert result.total_el == pytest.approx((3 * 100 * 0.5 + 6 * 100) * 0.5)
    assert result.method_version == result.assumptions["method_version"] == "markov.v2"
    assert result.assumptions["el_probability"] == "p_to_loss"
    for row in result.chain:
        assert row.p_loss + row.p_exit == pytest.approx(1)
        assert row.p_unresolved == pytest.approx(0)
        assert row.absorption_status == "complete"


def test_exit_probability_mass_is_preserved_in_finite_horizon(monkeypatch):
    mocked_matrix(monkeypatch, [[0.5, 0, 0.25, 0.25], [0, 0, 1, 0], [0, 0, 1, 0]])
    result = estimate(horizon_months=2)
    row = result.chain[0]
    assert row.p_to_loss == pytest.approx(0.25 + 0.5 * 0.25)
    assert row.p_loss == pytest.approx(0.5)
    assert row.p_exit == pytest.approx(0.5)


def test_exit_only_is_known_zero_loss_while_unobserved_state_remains_none(monkeypatch):
    mocked_matrix(monkeypatch, [[0, 0, 0, 1], [None] * 4, [None] * 4])
    result = estimate(horizon_months=12)
    exited, unknown, declared_loss = result.chain
    assert exited.p_to_loss == exited.p_loss == 0
    assert exited.p_exit == 1
    assert exited.absorption_status == "complete"
    assert unknown.p_to_loss is unknown.p_loss is unknown.p_exit is unknown.p_unresolved is None
    assert unknown.absorption_status == "unestimated"
    assert declared_loss.p_loss == declared_loss.p_to_loss == 1
    flag = next(flag for flag in result.red_flags if flag["kind"] == "unestimated_state")
    assert flag["states"] == ["M1"]


def test_closed_class_has_explicit_unabsorbed_probability_without_singular_solve(monkeypatch):
    mocked_matrix(monkeypatch, [[0, 0.5, 0.25, 0.25], [0, 1, 0, 0], [0, 0, 1, 0]])
    result = estimate(horizon_months=12)
    partial, closed, _ = result.chain
    assert (partial.p_loss, partial.p_exit, partial.p_unresolved) == pytest.approx((0.25, 0.25, 0.5))
    assert partial.absorption_status == "partial"
    assert (closed.p_loss, closed.p_exit, closed.p_unresolved) == (0, 0, 1)
    assert closed.absorption_status == "non_absorbing"
    flag = next(flag for flag in result.red_flags if flag["kind"] == "incomplete_absorption")
    assert flag["states"] == ["M0", "M1"]


def test_reachable_unknown_state_does_not_get_renormalized_to_known_absorbers(monkeypatch):
    mocked_matrix(monkeypatch, [[0, 0.5, 0.25, 0.25], [None] * 4, [0, 0, 1, 0]])
    result = estimate(horizon_months=12)
    row = result.chain[0]
    assert (row.p_loss, row.p_exit, row.p_unresolved) == pytest.approx((0.25, 0.25, 0.5))
    assert row.absorption_status == "partial"
    assert result.chain[1].p_loss is None


@pytest.mark.parametrize("bad", [
    [[0.5, 0, 0.25, 0.1], [0, 0, 1, 0], [0, 0, 1, 0]],
    [[-0.1, 0, 0.5, 0.6], [0, 0, 1, 0], [0, 0, 1, 0]],
    [[float("nan"), 0, 0, 0], [0, 0, 1, 0], [0, 0, 1, 0]],
    [[float("inf"), 0, 0, 0], [0, 0, 1, 0], [0, 0, 1, 0]],
    [[None, 0, 0, 1], [0, 0, 1, 0], [0, 0, 1, 0]],
    [[0, 0, 1, 0], [0, 0, 1, 0]],
])
def test_invalid_transition_rows_fail_closed(monkeypatch, bad):
    mocked_matrix(monkeypatch, bad)
    with pytest.raises(AnalysisError):
        estimate()


def test_legacy_matrix_without_exit_column_keeps_finite_horizon_results(monkeypatch):
    matrix = [[0.5, 0.5, 0], [0, 0.5, 0.5], [0, 0, 1]]
    mocked_matrix(monkeypatch, matrix)
    result = estimate(horizon_months=2)
    assert [row.p_to_loss for row in result.chain] == pytest.approx([0.25, 0.75, 1])
    assert [row.p_exit for row in result.chain] == [0, 0, 0]


def test_failed_numerical_absorption_is_unknown_without_changing_finite_el(monkeypatch):
    def fail(*args, **kwargs):
        raise np.linalg.LinAlgError("singular")

    monkeypatch.setattr(np.linalg, "solve", fail)
    result = estimate(horizon_months=1)
    assert result.chain[0].p_loss is result.chain[0].p_exit is None
    assert result.chain[0].absorption_status == "unestimated"
    assert result.chain[1].p_to_loss == 0.5
    assert result.total_el == 375
    assert any(flag["kind"] == "absorption_unestimated" for flag in result.red_flags)


def test_result_table_separates_horizon_from_final_absorption():
    output = asdict(estimate(horizon_months=12))
    text, tables = render_tool_output("expected_loss_estimate", output)
    table = tables[0]
    assert "期限内P(损失)" in table["columns"]
    assert "最终P(损失)" in table["columns"]
    assert "最终P(退出)" in table["columns"]
    assert "未吸收概率" in table["columns"]
    assert "12" in text


def test_workbook_carries_version_and_both_probability_bases(tmp_path):
    from openpyxl import load_workbook

    from marvis.output.portfolio_report import PortfolioReportPayload, render_portfolio_report

    result = asdict(estimate(horizon_months=1))
    path = render_portfolio_report(PortfolioReportPayload(expected_loss=result), tmp_path / "loss.xlsx")
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        overview = list(book["组合概览"].values)
        assert ("假设.method_version", "markov.v2") in overview
        assert ("假设.el_probability", "p_to_loss") in overview
        rows = list(book["预期损失"].values)
        header = next(row for row in rows if row[0] == "起始状态")
        assert header[:6] == ("起始状态", "期限内P(损失)", "最终P(损失)", "最终P(退出)", "未吸收概率", "吸收状态")
        m0 = next(row for row in rows if row[0] == "M0")
        assert m0[1] == 0
        assert m0[2:5] == pytest.approx((5 / 13, 8 / 13, 0))
    finally:
        book.close()


def test_independent_fraction_reference_matches_hand_absorption_and_keeps_legacy():
    from marvis.orchestrator.eval.runtime_portfolio_reference import transition_reference

    params = dict(id_col="loan", snapshot_col="month", bucket_col="state", balance_col="balance",
                  states=["M0", "M1", "loss"], loss_state="loss", lgd=0.5, horizon_months=12)
    rows = hand_frame().to_dict("records")
    current = transition_reference(rows, **params)["expected_loss"]
    old = transition_reference(rows, **params, method_version="markov.v1")["expected_loss"]
    assert current["method_version"] == "markov.v2"
    assert current["chain"][0]["p_loss"] == pytest.approx(5 / 13)
    assert current["chain"][0]["p_exit"] == pytest.approx(8 / 13)
    assert current["chain"][0]["p_to_loss"] < old["chain"][0]["p_to_loss"]
    assert "method_version" not in old


@pytest.mark.slow
def test_tool_returns_versioned_probabilities_through_registered_output_schema(tmp_path):
    from marvis.plugins.manifest import ToolRef
    from tests.test_analysis_pack import _register, _runtime

    runner, _, registry, task = _runtime(tmp_path)
    dataset = _register(registry, tmp_path, task.id, hand_frame(), "perf")
    result = runner.invoke(ToolRef("analysis", "expected_loss_estimate"), {
        "dataset_id": dataset.id, "expected_content_hash": dataset.content_hash,
        "id_col": "loan", "snapshot_col": "month", "bucket_col": "state",
        "balance_col": "balance", "states": ["M0", "M1", "loss"], "loss_state": "loss",
        "horizon_months": 12,
    }, task_id=task.id)
    assert result.ok, result.error
    assert result.output["method_version"] == "markov.v2"
    assert result.output["chain"][0]["p_loss"] == pytest.approx(5 / 13)
    assert result.output["chain"][0]["p_exit"] == pytest.approx(8 / 13)
