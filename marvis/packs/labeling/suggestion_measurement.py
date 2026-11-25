"""Measure one exact MOB transition window without treating absent rows as cures."""

import math

from pandas.api.types import is_bool_dtype, is_numeric_dtype

from marvis.packs.strategy.roll_rate import roll_rate_matrix


def measure_bad_definition(frame, assumptions, request):
    id_col, status_col = assumptions["id_col"], assumptions["status_col"]
    balance_col, states = assumptions.get("balance_col"), assumptions["states"]
    mob_col = request.mob_col
    columns = [id_col, mob_col, status_col] + ([balance_col] if balance_col else [])
    if len(set(columns)) != len(columns) or set(columns) - set(frame.columns):
        raise ValueError("MOB、主体、状态和余额须为独立且存在的字段。")
    if len(states) < 2 or len(set(states)) != len(states) or any(not str(s).strip() for s in states):
        raise ValueError("来源状态顺序无效。")
    mob = frame[mob_col]
    if not is_numeric_dtype(mob) or is_bool_dtype(mob):
        raise ValueError("MOB 必须为非负有限整数列，不能把日期或文本自动当作账龄。")
    observed = mob.dropna().astype(float)
    if not observed.map(lambda v: math.isfinite(v) and v >= 0 and v.is_integer() and v <= 1200).all():
        raise ValueError("MOB 必须为 0–1200 的有限整数。")
    if not frame[status_col].dropna().map(str).isin(states).all():
        raise ValueError("数据存在来源状态顺序之外的值，不能静默排除。")
    identified = frame.loc[frame[id_col].notna() & mob.notna()]
    if identified.duplicated([id_col, mob_col]).any():
        raise ValueError("同一主体的同一 MOB 存在重复记录。")
    window = identified.loc[identified[mob_col].isin([request.at_mob, request.at_mob + 1])]
    start = window.loc[window[mob_col].eq(request.at_mob)].set_index(id_col)
    end = window.loc[window[mob_col].eq(request.at_mob + 1)].set_index(id_col)
    shared = start.index.intersection(end.index, sort=False)
    complete = shared[start.loc[shared, status_col].notna() & end.loc[shared, status_col].notna()]
    # Feed only two complete observations per subject to the existing deterministic
    # kernel. Other MOBs never become substitute endpoints for a missing month.
    paired = window.loc[window[id_col].isin(complete)].copy()
    result = roll_rate_matrix(paired, id_col=id_col, time_col=mob_col, status_col=status_col,
                              states=states, balance_col=balance_col)
    if (any(not math.isfinite(float(value)) for value in result.base_counts.values())
            or any(not math.isfinite(float(value)) for row in result.matrix for value in row)):
        raise ValueError("转移矩阵或加权分母超出可表示范围，不能生成候选。")
    counts = start.loc[complete, status_col].map(str).value_counts()
    rows, suggestion = [], None
    for index, state in enumerate(states):
        count, denominator = int(counts.get(state, 0)), float(result.base_counts[state])
        rollback = sum(result.matrix[index][:index]) if denominator > 0 else None
        if index == 0:
            reason = "good_state"
        elif denominator <= 0:
            reason = "no_denominator"
        elif count < request.min_transitions:
            reason = "insufficient_transitions"
        elif rollback >= request.roll_back_threshold:
            reason = "threshold_not_met"
        else:
            reason = "eligible"
        rows.append({"state": state, "transition_count": count, "weighted_denominator": denominator,
                     "roll_back_rate": rollback, "eligibility": reason})
        if reason == "eligible" and suggestion is None:
            suggestion = {"at_mob": request.at_mob, "state": state, "roll_back_rate": rollback,
                          "transition_count": count, "weighted_denominator": denominator}
    return {"states": list(states), "matrix": [list(row) for row in result.matrix], "state_assessment": rows,
            "suggestion": suggestion, "from_mob": request.at_mob, "to_mob": request.at_mob + 1,
            "weight_basis": "start_balance" if balance_col else "transition_count",
            "counts": {"input_rows": len(frame), "outside_window_rows": int((frame[id_col].notna() & mob.notna() & ~mob.isin(
                [request.at_mob, request.at_mob + 1])).sum()),
                "missing_id_or_mob_rows": int(frame[[id_col, mob_col]].isna().any(axis=1).sum()),
                "window_subjects": len(start.index.union(end.index)), "paired_subjects": len(complete),
                "missing_endpoint_subjects": len(start.index.symmetric_difference(end.index)),
                "missing_status_subjects": len(shared) - len(complete)},
            "roll_back_threshold": request.roll_back_threshold, "min_transitions": request.min_transitions,
            "observation_semantics": "exact_mob_pair", "label_maturity": "unknown", "acceptance": "evidence_only"}
