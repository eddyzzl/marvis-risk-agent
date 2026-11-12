"""Independent portfolio arithmetic over authenticated source records.

No producer algorithms, output payloads, or producer-selected parameters are
accepted here. Callers must authenticate source bytes and bind the business
declaration separately. This calculator alone does not establish acceptance.
"""

from collections import defaultdict
from fractions import Fraction
import math
import re

from .runtime_archive_reader import _Unsupported


def segment_reference(records, *, segment_col, balance_col, top_k=20):
    """Full-panel count and EAD concentrations, before small groups are merged."""
    if not records or type(top_k) is not int or top_k < 1:
        raise ValueError("invalid segment reference declaration")
    groups = {}
    for row in records:
        segment, balance = row[segment_col], row[balance_col]
        if not isinstance(segment, str) or not segment:
            raise _Unsupported("ambiguous portfolio segment representation")
        if type(balance) not in {int, float} or not math.isfinite(balance) or balance < 0:
            raise ValueError("invalid segment exposure")
        group = groups.setdefault(segment, [0, 0.0])
        group[0] += 1
        group[1] += balance
    if sum(value[1] for value in groups.values()) <= 0:
        raise ValueError("empty portfolio exposure")

    def concentration(weights):
        weights = sorted(weights, reverse=True)
        shares = [weight / sum(weights) for weight in weights]
        return {"top1_pct": shares[0], "top5_pct": sum(shares[:5]),
                "hhi": sum(value * value for value in shares)}

    counts = concentration([value[0] for value in groups.values()])
    exposure = concentration([value[1] for value in groups.values()])
    ordered = sorted(groups, key=lambda key: -groups[key][0])
    kept, merged = ordered[:top_k], ordered[top_k:]
    if merged and "其他" in kept:
        raise _Unsupported("declared segment collides with aggregate display label")
    display = [(key, groups[key][0]) for key in kept]
    if merged:
        display.append(("其他", sum(groups[key][0] for key in merged)))
    flags = []
    # An even split has top1 = HHI = 1/n, so thresholds scale with the segment count.
    even_floor = 1.5 / len(groups)
    top1_limit, hhi_limit = max(0.4, even_floor), max(0.25, even_floor)
    if counts["top1_pct"] > top1_limit or counts["hhi"] > hhi_limit:
        flags.append({"kind": "high_concentration", "top1_pct": counts["top1_pct"], "hhi": counts["hhi"],
                      "segment_count": len(groups), "top1_threshold": top1_limit, "hhi_threshold": hhi_limit})
    if merged:
        flags.append({"kind": "sparse_segment", "merged_count": len(merged)})
    return {
        "segments": [{"segment": key, "count": count, "pop_pct": count / len(records),
                      "approval_rate": None, "bad_rate": None, "avg_score": None, "net_profit": None}
                     for key, count in display],
        "concentration": counts, "concentration_basis": "count",
        "ead_concentration": exposure, "ead_concentration_basis": "ead", "red_flags": flags,
    }


def reference_flag_text(flag, *, top_k=20, method_version="markov.v2"):
    """Standard report wording for independently established flag values."""
    kind = flag["kind"]
    if kind == "sparse_month":
        return f"月 {flag['month']} 对齐月对仅 {flag['pair_count']} 对（<100），转移率不稳健。"
    if kind == "month_gap":
        return (f"快照 {flag['month']} 至 {flag['to_month']} 间隔 {flag['interval_months']} 个月；"
                "该转移是跨期观测，不能作为单月迁移概率用于月度预期损失。")
    if kind == "matrix_not_absorbing":
        return (f"损失态 `{flag['loss_state']}` 在观测迁徙矩阵中并非吸收态（有迁出概率）；"
                + ("已按吸收态强制处理（该行自环=1）后估计，结果偏保守下限。"
                   if method_version == "markov.v1" else "已按声明强制该行自环=1；此假设可能提高损失概率。"))
    if kind == "short_history":
        return f"可用快照月仅 {flag['months_available']} 个（<3），迁徙矩阵估计不稳健。"
    if kind == "high_concentration":
        return (f"细分高度集中：{flag['segment_count']} 个细分，top1 占比 {flag['top1_pct']:.1%}，"
                f"HHI {flag['hhi']:.3f}（阈值 top1>{flag['top1_threshold']:.1%} 或 HHI>{flag['hhi_threshold']:.3f}；"
                f"按细分个数调整：至少为均匀分布 1/{flag['segment_count']} 的 1.5 倍，且不低于 40% / 0.25）。")
    if kind == "unobserved_state":
        return (f"迁徙窗口内状态 {'、'.join(flag['states'])} 没有迁出基数，该行迁徙率无法估计，"
                "以空值（无观测）表示，不按 0% 处理。")
    if kind == "unestimated_state":
        label = "桶内迁出" if method_version == "markov.v1" else "迁出"
        text = f"状态 {'、'.join(flag['states'])} 在迁徙窗口内没有{label}观测，到损失态的概率无法估计（显示为空）"
        if flag["affected_states"]:
            text += f"；链式计算暂按其停留原状态处理，{'、'.join(flag['affected_states'])} 的 P(损失) 是偏低下限"
        if flag["reference_snapshot"] is not None:
            text += f"；参考快照 {flag['reference_snapshot']} 中这些状态的余额 {flag['unestimated_balance']:,.2f} 未计入 EL"
        return text + "。"
    if kind == "incomplete_absorption":
        return (f"状态 {'、'.join(flag['states'])} 存在闭合迁徙路径或可达的未观测状态；"
                "最终损失与退出概率仅覆盖已识别吸收，剩余概率单列显示，不分摊为损失或退出。")
    if kind == "sparse_segment":
        return f"{flag['merged_count']} 个小细分已归并为「其他」（top_k={top_k}）。"
    raise _Unsupported("unrecognized independent portfolio flag")


def transition_reference(records, *, id_col, snapshot_col, bucket_col,
                         balance_col, states, loss_state, lgd, horizon_months,
                         window=None, method_version="markov.v2"):
    """Count transitions by snapshot, then propagate loss probabilities as a vector.

    Canonical YYYY-MM snapshots only. Other source representations need a
    separately reviewed decoder; ambiguity is never converted into a pass.
    Returned flags contain semantic values, excluding presentation prose.
    """
    states = list(states)
    if method_version not in {"markov.v1", "markov.v2"}:
        raise _Unsupported("unsupported portfolio loss method version")
    legacy = method_version == "markov.v1"
    if (not states or len(set(states)) != len(states)
            or any(not isinstance(s, str) or not s for s in states)
            or {"exited", "from"}.intersection(states) or loss_state not in states):
        raise ValueError("invalid portfolio state declaration")
    if (type(lgd) not in {int, float} or not math.isfinite(lgd) or not 0 <= lgd <= 1
            or type(horizon_months) is not int or not 1 <= horizon_months <= 1200):
        raise ValueError("invalid portfolio loss declaration")
    if len(records) > 1_000_000 or len(states) > 100:
        raise _Unsupported("portfolio independent computation budget exceeded")
    panel = defaultdict(dict)
    id_types = set()
    for row in records:
        loan, month, state = row[id_col], row[snapshot_col], row[bucket_col]
        if type(loan) not in {str, int} or loan == "":
            raise _Unsupported("ambiguous portfolio loan identity")
        id_types.add(type(loan))
        if len(id_types) != 1:
            raise _Unsupported("mixed portfolio loan identity representations")
        if not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month) or month[:4] == "0000":
            raise _Unsupported("portfolio reference requires canonical calendar months")
        weight = row[balance_col]
        if type(weight) not in {int, float} or not math.isfinite(weight) or weight < 0:
            raise ValueError("invalid portfolio balance")
        if state not in states or loan in panel[month]:
            raise ValueError("unknown state or duplicate loan snapshot")
        panel[month][loan] = (state, float(weight))
    months = sorted(panel)
    if len(months) < 2:
        raise _Unsupported("no observed portfolio transition")
    selected = months[:-1] if not window else [m for m in months[:-1] if m in window]
    if window and set(window) - set(months[:-1]):
        raise ValueError("unavailable portfolio migration window")
    destinations = states + ["exited"]
    weighted_matrices, month_amounts, month_counts, net_flows, flags = [], {}, {}, [], []
    for month, next_month in zip(months, months[1:]):
        year, number = map(int, month.split("-"))
        next_year, next_number = map(int, next_month.split("-"))
        interval = 12 * (next_year - year) + next_number - number
        if interval != 1:
            flags.append({"kind": "month_gap", "month": month, "to_month": next_month, "interval_months": interval})
            if month in selected:
                raise ValueError("non-monthly portfolio loss migration")
        amounts, counts = defaultdict(float), defaultdict(int)
        into_bad = out_of_bad = 0.0
        for loan, (origin, weight) in panel[month].items():
            target = panel[next_month].get(loan, ("exited", 0))[0]
            amounts[origin, target] += weight
            counts[origin, target] += 1
            if origin != states[-1] and target == states[-1]:
                into_bad += weight
            if origin == states[-1] and target not in {states[-1], "exited"}:
                out_of_bad += weight

        def normalized(cells):
            result = []
            for origin in states:
                row = [cells[origin, target] for target in destinations]
                total = sum(row)
                result.append([value / total if total else 0.0 for value in row])
            return result

        month_amounts[month], month_counts[month] = amounts, counts
        weighted_matrices.append({
            "month": month, "to_month": next_month,
            "from_to_matrix": normalized(amounts),
            "base": {state: sum(amounts[state, dest] for dest in destinations) for state in states},
            "base_kind": "balance", "pair_count": len(panel[month]),
        })
        net_flows.append({"month": month, "into_bad": into_bad, "out_of_bad": out_of_bad})
        if len(panel[month]) < 100:
            flags.append({"kind": "sparse_month", "month": month, "pair_count": len(panel[month])})
    # Pooled over the window: summed weights / summed origin base. Months where an
    # origin has no weight do not enter its row; an origin never weighted is undefined.
    by_month_matrix = {item["month"]: item["from_to_matrix"] for item in weighted_matrices}
    average, worst, unobserved = [], [], []
    for i, origin in enumerate(states):
        live = [m for m in selected if sum(month_amounts[m][origin, d] for d in destinations) > 0]
        base = sum(month_amounts[m][origin, d] for m in live for d in destinations)
        if not live or base <= 0:
            unobserved.append(origin)
            average.append([None] * len(destinations))
            worst.append([None] * len(destinations))
            continue
        average.append([sum(month_amounts[m][origin, d] for m in live) / base for d in destinations])
        worst.append([max(by_month_matrix[m][i][j] for m in live) for j in range(len(destinations))])
    transition, unestimated = [], []
    transition_states = states if legacy else destinations
    for i, origin in enumerate(states):
        row = [sum(month_counts[m][origin, target] for m in selected) for target in transition_states]
        total = sum(row)
        if total:
            transition.append([Fraction(value, total) for value in row])
        else:
            transition.append([Fraction(i == j) for j in range(len(transition_states))])
            if origin != loss_state:
                unestimated.append(origin)
    if not legacy:
        transition.append([Fraction(state == "exited") for state in transition_states])
    loss_index = states.index(loss_state)
    was_absorbing = transition[loss_index][loss_index] >= 1 - 1e-9
    transition[loss_index] = [Fraction(j == loss_index) for j in range(len(transition_states))]
    probability = [float(j == loss_index) for j in range(len(transition_states))]
    reach = [float(state in unestimated) for state in transition_states]
    # Backward recurrence uses a vector; producer uses full matrix powers.
    for _ in range(horizon_months):
        probability = [sum(weight * p for weight, p in zip(row, probability)) for row in transition]
        reach = [sum(weight * r for weight, r in zip(row, reach)) for row in transition]
    by_state = {state: (None if state in unestimated else value) for state, value in zip(states, probability)}
    by_month = [{
        "month": month, "balance": sum(weight for _, weight in panel[month].values()),
        "expected_loss": sum(weight * by_state[state] * lgd for state, weight in panel[month].values()
                             if by_state[state] is not None),
        "is_reference": month == months[-1],
    } for month in months]
    loss_flags = []
    if unestimated:
        loss_flags.append({
            "kind": "unestimated_state", "states": unestimated,
            "affected_states": [state for state, value in zip(states, reach)
                                if state not in unestimated and state != loss_state and value > 1e-12],
            "reference_snapshot": months[-1],
            "unestimated_balance": sum((weight for state, weight in panel[months[-1]].values()
                                        if state in unestimated), 0.0),
        })
    chain = [{"from_state": state, "p_to_loss": by_state[state]} for state in states]
    if not legacy:
        ultimate = _ultimate_reference(transition, states, loss_index, unestimated)
        chain = [{**row, **values} for row, values in zip(chain, ultimate)]
        incomplete = [row for row in chain if row["absorption_status"] in {"partial", "non_absorbing"}]
        if incomplete:
            loss_flags.append({
                "kind": "incomplete_absorption",
                "states": [row["from_state"] for row in incomplete],
                "remaining_probability": {row["from_state"]: row["p_unresolved"] for row in incomplete},
            })
    if not was_absorbing:
        loss_flags.append({"kind": "matrix_not_absorbing", "loss_state": loss_state})
    if len(months) < 3:
        loss_flags.append({"kind": "short_history", "months_available": len(months)})
    assumptions = {"lgd": float(lgd), "horizon_months": horizon_months,
                   "matrix_window": selected, "loss_state": loss_state,
                   "total_el_basis": "reference_snapshot", "reference_snapshot": months[-1]}
    if not legacy:
        assumptions.update({
            "method_version": "markov.v2", "p_to_loss_basis": "horizon_months",
            "p_loss_basis": "ultimate_absorption", "p_exit_basis": "ultimate_absorption",
            "el_probability": "p_to_loss", "exit_state": "exited",
            "exit_interpretation": "missing_next_snapshot_not_confirmed_repayment",
            "unresolved_probability": "closed_classes_or_unobserved_states_not_redistributed",
        })
    return {
        "flow": {"states": states, "to_states": destinations, "months": months[:-1],
                 "matrix_by_month": weighted_matrices, "net_flows": net_flows, "red_flags": flags},
        "migration": {"states": states, "to_states": destinations, "window_months": selected,
                      "avg_matrix": average, "worst_matrix": worst,
                      "heat_table": [{"from": state, **dict(zip(destinations, row))}
                                     for state, row in zip(states, average)],
                      # Per-month sparsity is reported once, by the flow step.
                      "red_flags": [flag for flag in flags if flag["kind"] == "month_gap" and flag["month"] in selected]
                      + ([{"kind": "unobserved_state", "states": unobserved}] if unobserved else [])},
        "expected_loss": {"loss_state": loss_state, "chain": chain,
            **({} if legacy else {"method_version": "markov.v2"}),
            "el_by_month": by_month, "total_el": by_month[-1]["expected_loss"],
            "assumptions": assumptions,
            "red_flags": loss_flags},
    }


def _ultimate_reference(transition, states, loss_index, unestimated):
    """Exact rational elimination from source counts, independent of NumPy producer."""
    exit_index = len(states)
    reachable = {loss_index, exit_index}
    changed = True
    while changed:
        changed = False
        for i, row in enumerate(transition):
            if i not in reachable and any(row[j] > 0 for j in reachable):
                reachable.add(i)
                changed = True
    active = sorted(reachable - {loss_index, exit_index})
    size = len(active)
    equations = [
        [Fraction(i == j) - transition[i][j] for j in active]
        + [transition[i][loss_index], transition[i][exit_index]]
        for i in active
    ]
    for column in range(size):
        pivot = next((row for row in range(column, size) if equations[row][column]), None)
        if pivot is None:
            raise _Unsupported("independent ultimate absorption system is singular")
        equations[column], equations[pivot] = equations[pivot], equations[column]
        divisor = equations[column][column]
        equations[column] = [value / divisor for value in equations[column]]
        for row in range(size):
            if row == column:
                continue
            multiplier = equations[row][column]
            equations[row] = [left - multiplier * right for left, right in zip(equations[row], equations[column])]
    solved = {state: (row[-2], row[-1]) for state, row in zip(active, equations)}
    solved[loss_index], solved[exit_index] = (Fraction(1), Fraction(0)), (Fraction(0), Fraction(1))
    output = []
    for i, state in enumerate(states):
        if state in unestimated:
            output.append({"p_loss": None, "p_exit": None, "p_unresolved": None, "absorption_status": "unestimated"})
            continue
        p_loss, p_exit = solved.get(i, (Fraction(0), Fraction(0)))
        remaining = 1 - p_loss - p_exit
        status = "complete" if remaining <= Fraction(1, 10**9) else "partial" if i in reachable else "non_absorbing"
        output.append({"p_loss": float(p_loss), "p_exit": float(p_exit),
                       "p_unresolved": 0.0 if status == "complete" else float(remaining),
                       "absorption_status": status})
    return output
