"""期限内预期损失与最终吸收概率 (markov.v2).

月度矩阵保留 exited 作为第二个吸收态，不重新分摊退出质量。EL 始终使用
``p_to_loss = (T**horizon)[:, loss]``；``p_loss`` / ``p_exit`` 单独表示最终
进入损失/退出态的概率。exited 表示缺失下一快照，不证明已经结清。

没有迁出观测的行保留 None，期限计算以自环占位且明确标为下限。最终计算只在
能到达指定吸收态的子链求解；闭类及未观测状态所占概率保留为 p_unresolved，
不伪造两项吸收概率和为 1。跨整月缺口不视为月度迁徙。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from marvis.data.performance import parse_snapshot_month, validate_performance_frame
from marvis.data.errors import PerformanceFrameError
from marvis.packs.analysis.errors import AnalysisError
from marvis.packs.analysis.flow import bucket_migration

#: 可用月份 < 该值 -> short_history 红旗。
SHORT_HISTORY_MIN_MONTHS = 3
#: (T^h)[i][u] 超过该值视为状态 i 能在 horizon 内迁入未估计状态 u。
_REACH_EPSILON = 1e-12
_PROBABILITY_TOLERANCE = 1e-9
METHOD_VERSION = "markov.v2"


@dataclass(frozen=True)
class ChainRow:
    from_state: str
    #: 期限内损失概率；None 表示没有迁出观测。
    p_to_loss: float | None
    p_loss: float | None = None
    p_exit: float | None = None
    p_unresolved: float | None = None
    absorption_status: str = "unestimated"


@dataclass(frozen=True)
class MonthEL:
    month: str
    balance: float
    expected_loss: float
    is_reference: bool = False


@dataclass(frozen=True)
class ExpectedLossResult:
    loss_state: str
    lgd: float
    horizon_months: int
    chain: list[ChainRow]
    el_by_month: list[MonthEL]
    total_el: float
    assumptions: dict
    red_flags: list[dict] = field(default_factory=list)
    method_version: str = METHOD_VERSION


def expected_loss_estimate(
    df: pd.DataFrame,
    *,
    id_col: str,
    snapshot_col: str,
    bucket_col: str,
    states: list[str] | tuple[str, ...],
    balance_col: str,
    loss_state: str | None = None,
    lgd: float = 0.6,
    horizon_months: int = 12,
    window: list[str] | tuple[str, ...] | None = None,
) -> ExpectedLossResult:
    if horizon_months < 1:
        raise AnalysisError("horizon_months 必须为正整数")
    contract = validate_performance_frame(
        df,
        id_col=id_col,
        snapshot_col=snapshot_col,
        bucket_col=bucket_col,
        states=states,
        balance_col=balance_col,
    )
    state_order = tuple(str(state) for state in states)
    resolved_loss = str(loss_state) if loss_state else state_order[-1]
    if resolved_loss not in state_order:
        raise AnalysisError(f"loss_state {resolved_loss!r} 不在 states 内")

    migration = bucket_migration(
        df,
        id_col=id_col,
        snapshot_col=snapshot_col,
        bucket_col=bucket_col,
        states=state_order,
        balance_col=None,  # transition probabilities are count-based, not balance-weighted
        window=window,
    )

    selected_gaps = [flag for flag in migration.red_flags
                     if flag.get("kind") == "month_gap" and flag.get("month") in migration.window_months]
    if selected_gaps:
        raise PerformanceFrameError(
            reason="所选迁移窗口包含非连续月快照，不能把跨期转移当作月度概率；请补齐月份或选择实际连续月份的迁移窗口。",
            problem="non_monthly_migration", column=snapshot_col,
            samples=[f"{flag['month']} -> {flag['to_month']}" for flag in selected_gaps[:5]],
        )

    transition, was_absorbing, unestimated = _absorbing_transition(
        migration.avg_matrix, state_order, resolved_loss
    )
    powered = _matrix_power(transition, horizon_months)
    loss_index = state_order.index(resolved_loss)
    ultimate, numerical_failures = _ultimate_absorption(
        transition, state_order, loss_index, unestimated
    )
    chain = [
        ChainRow(
            from_state=state,
            p_to_loss=None if state in unestimated else float(powered[i][loss_index]),
            p_loss=ultimate[i][0],
            p_exit=ultimate[i][1],
            p_unresolved=ultimate[i][2],
            absorption_status=ultimate[i][3],
        )
        for i, state in enumerate(state_order)
    ]
    p_to_loss = {row.from_state: row.p_to_loss for row in chain}

    el_by_month, total_el, months_available, reference_month, reference_unestimated = _el_by_month(
        df, contract, state_order, p_to_loss, lgd=lgd
    )

    red_flags: list[dict] = []
    if unestimated:
        unestimated_index = [state_order.index(state) for state in unestimated]
        affected = [
            state
            for i, state in enumerate(state_order)
            if state not in unestimated
            and state != resolved_loss
            and float(sum(powered[i][u] for u in unestimated_index)) > _REACH_EPSILON
        ]
        red_flags.append(
            {
                "kind": "unestimated_state",
                "states": list(unestimated),
                "affected_states": affected,
                "reference_snapshot": reference_month,
                "unestimated_balance": float(reference_unestimated),
                "message": _unestimated_message(
                    unestimated, affected, reference_month, reference_unestimated
                ),
            }
        )
    incomplete = [row for row in chain if row.absorption_status in {"partial", "non_absorbing"}]
    if incomplete:
        red_flags.append({
            "kind": "incomplete_absorption",
            "states": [row.from_state for row in incomplete],
            "remaining_probability": {row.from_state: row.p_unresolved for row in incomplete},
            "message": (
                f"状态 {'、'.join(row.from_state for row in incomplete)} 存在闭合迁徙路径或可达的未观测状态；"
                "最终损失与退出概率仅覆盖已识别吸收，剩余概率单列显示，不分摊为损失或退出。"
            ),
        })
    if numerical_failures:
        red_flags.append({
            "kind": "absorption_unestimated", "states": numerical_failures,
            "message": (
                f"状态 {'、'.join(numerical_failures)} 的最终吸收概率无法可靠求解，显示为空；"
                "期限内概率与 EL 仍按原期限计算。"
            ),
        })
    if not was_absorbing:
        red_flags.append(
            {
                "kind": "matrix_not_absorbing",
                "loss_state": resolved_loss,
                "message": (
                    f"损失态 `{resolved_loss}` 在观测迁徙矩阵中并非吸收态（有迁出概率）；"
                    "已按声明强制该行自环=1；此假设可能提高损失概率。"
                ),
            }
        )
    if months_available < SHORT_HISTORY_MIN_MONTHS:
        red_flags.append(
            {
                "kind": "short_history",
                "months_available": months_available,
                "message": f"可用快照月仅 {months_available} 个（<{SHORT_HISTORY_MIN_MONTHS}），迁徙矩阵估计不稳健。",
            }
        )

    assumptions = {
        "lgd": float(lgd),
        "horizon_months": int(horizon_months),
        "matrix_window": list(migration.window_months),
        "loss_state": resolved_loss,
        # total_el is a point-in-time EL of the reference snapshot (latest month),
        # NOT a cross-month sum; these keys document that口径 to gate/xlsx/renderer.
        "total_el_basis": "reference_snapshot",
        "reference_snapshot": reference_month,
        "method_version": METHOD_VERSION,
        "p_to_loss_basis": "horizon_months",
        "p_loss_basis": "ultimate_absorption",
        "p_exit_basis": "ultimate_absorption",
        "el_probability": "p_to_loss",
        "exit_state": "exited",
        "exit_interpretation": "missing_next_snapshot_not_confirmed_repayment",
        "unresolved_probability": "closed_classes_or_unobserved_states_not_redistributed",
    }
    return ExpectedLossResult(
        loss_state=resolved_loss,
        lgd=float(lgd),
        horizon_months=int(horizon_months),
        chain=chain,
        el_by_month=el_by_month,
        total_el=float(total_el),
        assumptions=assumptions,
        red_flags=red_flags,
    )


def _absorbing_transition(
    avg_matrix: list[list[float | None]], states: tuple[str, ...], loss_state: str
) -> tuple[np.ndarray, bool, list[str]]:
    """保留退出质量并验证概率行；旧 NxN 矩阵等价于 exited 列全零。"""
    n = len(states)
    loss_index = states.index(loss_state)
    if len(avg_matrix) != n or any(len(row) not in {n, n + 1} for row in avg_matrix):
        raise AnalysisError("迁徙矩阵尺寸与声明状态不一致")
    if len({len(row) for row in avg_matrix}) != 1:
        raise AnalysisError("迁徙矩阵各行列数必须一致")
    square = np.zeros((n + 1, n + 1), dtype=float)
    square[n, n] = 1.0
    unestimated: list[str] = []
    for i in range(n):
        cells = avg_matrix[i]
        if all(cell is None for cell in cells):
            square[i, i] = 1.0  # placeholder; never presented as an estimate
            if i != loss_index:
                unestimated.append(states[i])
            continue
        try:
            values = np.asarray(cells, dtype=float)
        except (TypeError, ValueError):
            raise AnalysisError(f"状态 {states[i]!r} 的迁徙概率必须为有限非负数") from None
        if (any(cell is None for cell in cells) or not np.isfinite(values).all()
                or (values < 0).any() or (values > 1).any()):
            raise AnalysisError(f"状态 {states[i]!r} 的迁徙概率必须为有限非负数且不大于 1")
        if abs(float(values.sum()) - 1.0) > _PROBABILITY_TOLERANCE:
            raise AnalysisError(f"状态 {states[i]!r} 的迁徙概率行和必须为 1（含 exited）")
        square[i, :len(values)] = values
    # detect whether loss row was already (near-)absorbing before we force it;
    # an unobserved loss row carries no evidence of out-flow, so it counts as absorbing.
    was_absorbing = bool(square[loss_index, loss_index] >= 1.0 - 1e-9)
    square[loss_index] = 0.0
    square[loss_index, loss_index] = 1.0
    return square, was_absorbing, unestimated


def _ultimate_absorption(transition, states, loss_index, unestimated):
    """Solve the reachable transient subchain, leaving other classes unresolved."""
    exit_index = len(states)
    reachable = {loss_index, exit_index}
    while True:
        expanded = reachable | {
            i for i in range(len(states))
            if any(transition[i, j] > 0 for j in reachable)
        }
        if expanded == reachable:
            break
        reachable = expanded
    transient = sorted(reachable - {loss_index, exit_index})
    absorbed = np.zeros((len(states) + 1, 2), dtype=float)
    absorbed[loss_index, 0] = absorbed[exit_index, 1] = 1.0
    failed: list[int] = []
    if transient:
        q = transition[np.ix_(transient, transient)]
        r = transition[np.ix_(transient, [loss_index, exit_index])]
        try:
            solution = np.linalg.solve(np.eye(len(transient)) - q, r)
            if (not np.isfinite(solution).all()
                    or (solution < -_PROBABILITY_TOLERANCE).any()
                    or (solution.sum(axis=1) > 1 + _PROBABILITY_TOLERANCE).any()
                    or not np.allclose((np.eye(len(transient)) - q) @ solution, r,
                                       rtol=1e-9, atol=1e-12)):
                failed = transient
            else:
                # ``+ 0.0`` turns a clipped -0.0 into 0.0 so it never shows as "-0.0%".
                absorbed[transient] = np.clip(solution, 0, 1) + 0.0
        except np.linalg.LinAlgError:
            failed = transient
    rows = []
    for i, state in enumerate(states):
        if state in unestimated or i in failed:
            rows.append((None, None, None, "unestimated"))
            continue
        p_loss, p_exit = (float(value) for value in absorbed[i])
        unresolved = max(0.0, 1.0 - p_loss - p_exit)
        status = (
            "complete" if unresolved <= _PROBABILITY_TOLERANCE
            else "partial" if i in reachable else "non_absorbing"
        )
        rows.append((p_loss, p_exit, 0.0 if status == "complete" else unresolved, status))
    return rows, [states[i] for i in failed]


def _unestimated_message(
    states: list[str], affected: list[str], reference_month: str | None, balance: float
) -> str:
    text = (
        f"状态 {'、'.join(states)} 在迁徙窗口内没有迁出观测，到损失态的概率无法估计（显示为空）"
    )
    if affected:
        text += (
            f"；链式计算暂按其停留原状态处理，{'、'.join(affected)} 的 P(损失) 是偏低下限"
        )
    if reference_month is not None:
        text += f"；参考快照 {reference_month} 中这些状态的余额 {balance:,.2f} 未计入 EL"
    return text + "。"


def _matrix_power(matrix: np.ndarray, power: int) -> np.ndarray:
    result = np.eye(matrix.shape[0], dtype=float)
    for _ in range(power):
        result = result @ matrix
    return result


def _el_by_month(
    df: pd.DataFrame,
    contract,
    states: tuple[str, ...],
    p_to_loss: dict[str, float | None],
    *,
    lgd: float,
) -> tuple[list[MonthEL], float, int, str | None, float]:
    """Per-month point-in-time EL rows + a reference-snapshot headline total_el.

    Each MonthEL row is a self-contained point-in-time EL for that snapshot month.
    `total_el` is NOT the cross-month sum (that double-counts the same loans once
    per snapshot they appear in, inflating ~N× on an N-month panel); it is the EL
    of the reference snapshot (default = latest month present in the frame). The
    reference row carries is_reference=True. Balance in a state whose P(loss) is
    undefined (None) is excluded from EL, and the reference snapshot's excluded
    balance is returned for the caller's red flag. Returns
    (rows, total_el, months_available, reference_month, reference_unestimated_balance).
    """
    frame = df[[contract.snapshot_col, contract.bucket_col, contract.balance_col]].copy()
    frame["_month"] = frame[contract.snapshot_col].map(parse_snapshot_month)
    frame["_bucket"] = frame[contract.bucket_col].astype(str)
    frame["_balance"] = pd.to_numeric(frame[contract.balance_col], errors="coerce").fillna(0.0).astype(float)
    frame = frame[frame["_month"].notna()]
    months = sorted({str(month) for month in frame["_month"].tolist()})
    reference_month = months[-1] if months else None
    rows: list[MonthEL] = []
    reference_unestimated = 0.0
    for month in months:
        month_frame = frame[frame["_month"] == month]
        balance = float(month_frame["_balance"].sum())
        el = 0.0
        for bucket, group in month_frame.groupby("_bucket", sort=False):
            probability = p_to_loss.get(str(bucket), 0.0)
            if probability is None:
                if month == reference_month:
                    reference_unestimated += float(group["_balance"].sum())
                continue
            el += float(group["_balance"].sum()) * probability * float(lgd)
        rows.append(
            MonthEL(
                month=month,
                balance=balance,
                expected_loss=el,
                is_reference=(month == reference_month),
            )
        )
    total_el = next(
        (row.expected_loss for row in rows if row.month == reference_month), 0.0
    )
    return rows, total_el, len(months), reference_month, reference_unestimated


__all__ = [
    "SHORT_HISTORY_MIN_MONTHS",
    "ChainRow",
    "ExpectedLossResult",
    "MonthEL",
    "expected_loss_estimate",
]
