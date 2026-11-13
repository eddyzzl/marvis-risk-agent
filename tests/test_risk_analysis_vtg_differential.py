"""Public VTG behavior against the frozen pre-M6 calculation, including errors."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from decimal import Decimal
from functools import lru_cache
from itertools import combinations, product
import json
from pathlib import Path
import random
import warnings

import numpy as np
import pandas as pd
import pytest

from marvis.packs.risk_analysis import calculations


_FROZEN = json.loads(
    (Path(__file__).parent / "fixtures/risk_analysis_vtg_before_m6.json").read_text()
)


@lru_cache(maxsize=1)
def _before_m6():
    namespace = dict(vars(calculations))
    exec(
        compile(
            "from __future__ import annotations\n" + _FROZEN["source"],
            "<frozen-vtg-terminal-before-m6>",
            "exec",
        ),
        namespace,
    )
    return namespace["calculate_vtg_terminal"]


@dataclass(frozen=True)
class _Case:
    name: str
    frame: object
    mapping: object


def _row(**changes):
    return {
        "product": "贷款甲",
        "cohort": "2025-01",
        "as_of_date": "2025-03-31",
        "amount_unit": "万元",
        "disbursement_amount": 1000.0,
        "mob14_bad_rate": 0.1,
        "turnover": 2.0,
        "terminal_bad_rate": 0.08,
        **changes,
    }


def _case(name, rows, *, mapping=None):
    frame = pd.DataFrame(rows, dtype=object)
    return _Case(name, frame, mapping if mapping is not None else {c: c for c in frame})


def _curve_rows(balance="rate"):
    rows = []
    for mob, days, rate in [(0, 30.0, 1.0), (1, 330.0, 0.5)]:
        row = _row(mob=mob, mob_days=days, day_count_basis=360.0)
        row.pop("turnover")
        if balance in {"rate", "both", "mixed"}:
            row["mob_balance_rate"] = rate if balance != "mixed" or mob == 0 else None
        if balance in {"amount", "both", "mixed"}:
            row["mob_balance_amount"] = (
                1000 * rate if balance != "mixed" or mob == 1 else None
            )
        rows.append(row)
    return rows


def _cases():
    yield _case("direct", [_row()])
    for direct, recovery, auxiliary, method, selection in product(
        [None, 0.08],
        [None, 0.2],
        [None, 0.06],
        [None, "min_mob14_auxiliary", "业务自定方法"],
        [None, "min_auxiliary_recovery", "全量已成熟"],
    ):
        suffix = f"{direct}-{recovery}-{auxiliary}-{method}-{selection}"
        yield _case(
            "terminal-policy-" + suffix,
            [
                _row(
                    terminal_bad_rate=direct,
                    long_term_recovery_rate=recovery,
                    auxiliary_terminal_bad_rate=auxiliary,
                    terminal_method=method,
                    selection_rule=selection,
                )
            ],
        )
    prior = {
        "previous_mob14_bad_rate": 0.08,
        "previous_terminal_bad_rate": 0.06,
        "previous_turnover": 2.0,
        "previous_annualized_bad_rate": 0.12,
        "previous_disbursement_amount": 900.0,
        "previous_avg_daily_balance": 450.0,
    }
    for present in product([False, True], repeat=len(prior)):
        values = {
            key: value
            for (key, value), include in zip(prior.items(), present, strict=True)
            if include
        }
        yield _case(
            "prior-presence-" + "".join(str(int(v)) for v in present), [_row(**values)]
        )
    numeric_fields = [
        "disbursement_amount",
        "mob14_bad_rate",
        "turnover",
        "terminal_bad_rate",
        "long_term_recovery_rate",
        "auxiliary_terminal_bad_rate",
        "avg_daily_balance",
        "tenor_months",
        "day_count_basis",
        *prior,
    ]
    numeric_values = [
        None,
        "",
        " ",
        "0.1",
        "10%",
        "bad",
        True,
        np.bool_(True),
        np.int64(1),
        -1.0,
        -0.0,
        0.0,
        1.0,
        1.01,
        float("nan"),
        float("inf"),
        float("-inf"),
        pd.NA,
        Decimal("0.08"),
        [1, 2],
    ]
    for field in numeric_fields:
        for index, value in enumerate(numeric_values):
            yield _case(f"numeric-{field}-{index}", [_row(**{field: value})])
    for field in (
        "product",
        "cohort",
        "as_of_date",
        "amount_unit",
        "scenario",
        "channel",
        "terminal_method",
        "selection_rule",
    ):
        for index, value in enumerate(
            [None, "", " ", " 中文 ", "a\x00b", 1, True, pd.NA]
        ):
            yield _case(f"text-{field}-{index}", [_row(**{field: value})])
    for first, second in combinations(numeric_fields, 2):
        yield _case(
            f"error-order-{first}-{second}",
            [_row(**{first: "invalid", second: "invalid"})],
        )
    phase_errors = [
        {
            "previous_disbursement_amount": 0.0,
            "previous_avg_daily_balance": 0.0,
            "avg_daily_balance": 1.0,
            "terminal_method": "min_mob14_auxiliary",
        },
        {
            "previous_disbursement_amount": 900.0,
            "previous_avg_daily_balance": 400.0,
            "previous_turnover": 2.0,
            "avg_daily_balance": 1.0,
        },
        {
            "avg_daily_balance": 1.0,
            "terminal_method": "min_mob14_auxiliary",
            "long_term_recovery_rate": 0.5,
        },
        {
            "terminal_method": "min_mob14_auxiliary",
            "long_term_recovery_rate": 0.5,
            "previous_annualized_bad_rate": 0.9,
            "previous_terminal_bad_rate": 0.1,
            "previous_turnover": 2.0,
        },
        {
            "previous_disbursement_amount": 900.0,
            "previous_avg_daily_balance": 450.0,
            "previous_terminal_bad_rate": 0.1,
            "previous_annualized_bad_rate": 0.9,
        },
    ]
    for index, changes in enumerate(phase_errors):
        yield _case(f"cross-stage-error-order-{index}", [_row(**changes)])
    for name, changes in {
        "zero-mob": {"mob14_bad_rate": 0.0},
        "annualized-above-one": {"terminal_bad_rate": 0.8, "turnover": 3.0},
        "previous-above-one": {"previous_annualized_bad_rate": 1.2},
        "both-annualized-warnings": {
            "turnover": 20.0,
            "previous_annualized_bad_rate": 1.2,
        },
        "balance-tolerance-inside": {"avg_daily_balance": 500.04},
        "balance-tolerance-outside": {"avg_daily_balance": 500.06},
        "recovery-tolerance-inside": {"long_term_recovery_rate": 0.20005},
        "recovery-tolerance-outside": {"long_term_recovery_rate": 0.2002},
        "prior-tolerance-inside": {**prior, "previous_annualized_bad_rate": 0.12005},
        "prior-tolerance-outside": {**prior, "previous_annualized_bad_rate": 0.1202},
        "floating-overflow": {"disbursement_amount": 1e308, "turnover": 1e-308},
        "floating-underflow": {"disbursement_amount": 5e-324, "turnover": 1e308},
    }.items():
        yield _case(name, [_row(**changes)])
    zero = _row(disbursement_amount=0.0, product=None, mob14_bad_rate="invalid")
    yield _case("skip-zero-before-invalid-row", [zero, _row(turnover=0.0)])
    yield _case("skip-zero-before-valid-row", [zero, _row()])
    yield _case("skip-zero-after-valid-row", [_row(), zero])
    yield _case("all-zero", [zero, zero])
    for name, changes in {
        "duplicate": {},
        "units": {"cohort": "2025-02", "amount_unit": "元"},
        "scenarios": {"cohort": "2025-02", "scenario": "压力"},
        "snapshots": {"cohort": "2025-02", "as_of_date": "2025-04-30"},
        "duplicate-before-unit-error": {"amount_unit": "元"},
        "row-before-scope-error": {
            "cohort": "2025-02",
            "turnover": 0.0,
            "amount_unit": "元",
        },
    }.items():
        yield _case("portfolio-" + name, [_row(), _row(**changes)])
    yield _case(
        "stable-tie-order",
        [
            _row(product="乙", previous_annualized_bad_rate=0.1),
            _row(product="甲", previous_annualized_bad_rate=0.1),
        ],
    )
    yield _case(
        "bounded-product-metadata",
        [_row(product=str(i) + "长名称" * 40) for i in range(11)],
    )
    for balance in ("rate", "amount", "both", "mixed"):
        yield _case("curve-" + balance, _curve_rows(balance))
        modifications = [
            ("mob", 0),
            ("mob", 0.5),
            ("mob", -1),
            ("mob_days", 0.0),
            ("mob_days", 300.0),
            ("day_count_basis", 365.0),
            ("disbursement_amount", 900.0),
            ("amount_unit", None),
            ("terminal_bad_rate", None),
            ("product", None),
            ("avg_daily_balance", 1.0),
            ("mob_balance_rate", -0.1),
            ("mob_balance_amount", -1.0),
            ("mob_balance_rate", 0.7),
        ]
        for index, (field, value) in enumerate(modifications):
            rows = _curve_rows(balance)
            rows[1][field] = value
            yield _case(f"curve-{balance}-invalid-{index}", rows)
        rows = _curve_rows(balance)
        zero_curve = {**rows[0], "cohort": "未来账期", "disbursement_amount": 0.0}
        yield _case("curve-zero-" + balance, [*rows, zero_curve])
        yield _case("curve-all-zero-" + balance, [zero_curve])
        yield _case(
            "curve-group-order-" + balance,
            [
                *rows,
                *[{**row, "product": "贷款乙", "cohort": "2025-02"} for row in rows],
            ],
        )
    for field in ("mob", "mob_days", "day_count_basis", "mob_balance_rate"):
        rows = [
            {key: value for key, value in row.items() if key != field}
            for row in _curve_rows()
        ]
        yield _case("curve-missing-" + field, rows)
    base_frame = pd.DataFrame([_row()])
    mapping = {c: c for c in base_frame}
    for index, invalid in enumerate(
        [
            None,
            {},
            [],
            {"": "product"},
            {"product": "missing"},
            {**mapping, "other": "product"},
        ]
    ):
        yield _Case(f"mapping-invalid-{index}", base_frame, invalid)
    for field in mapping:
        yield _Case(
            "mapping-missing-" + field,
            base_frame,
            {k: v for k, v in mapping.items() if k != field},
        )
    yield _Case(
        "mapping-whitespace",
        base_frame,
        {" " + k + " ": " " + v + " " for k, v in mapping.items()},
    )
    yield _Case(
        "duplicate-columns",
        pd.concat([base_frame, base_frame[["product"]]], axis=1),
        mapping,
    )
    yield _Case("empty-frame", base_frame.iloc[:0], mapping)
    for index, invalid in enumerate([None, [], {}]):
        yield _Case(f"non-frame-{index}", invalid, mapping)
    indexed = base_frame.copy()
    indexed.index = ["source-row-17"]
    yield _Case("nondefault-index", indexed, mapping)
    randomizer = random.Random(81265)
    for index in range(128):
        rows = []
        for position in range(randomizer.randint(1, 8)):
            mob14 = randomizer.random() * 0.7
            recovery = randomizer.random()
            turnover = randomizer.uniform(0.1, 5.0)
            amount = randomizer.uniform(1.0, 100000.0)
            row = _row(
                product=f"产品{position % 3}",
                cohort=f"2025-{position + 1:02d}",
                mob14_bad_rate=mob14,
                turnover=turnover,
                disbursement_amount=amount,
            )
            if position % 3 == 0:
                row.update(
                    terminal_bad_rate=mob14 * (1 - recovery),
                    long_term_recovery_rate=recovery,
                )
            elif position % 3 == 1:
                row.pop("terminal_bad_rate")
                row.update(
                    long_term_recovery_rate=recovery,
                    auxiliary_terminal_bad_rate=mob14 / 2,
                    selection_rule="min_auxiliary_recovery",
                )
            else:
                row.pop("terminal_bad_rate")
                row.update(
                    terminal_method="min_mob14_auxiliary",
                    auxiliary_terminal_bad_rate=mob14 / 2,
                )
            if index % 2 == 0:
                row["avg_daily_balance"] = amount / turnover
            if index % 4 == 0:
                row.update(
                    previous_terminal_bad_rate=0.06,
                    previous_disbursement_amount=900.0,
                    previous_avg_daily_balance=450.0,
                )
            elif index % 4 == 1:
                row["previous_mob14_bad_rate"] = 0.1
            rows.append(row)
        yield _case(f"generated-portfolio-{index}", rows)


def _exception_signature(exc):
    if exc is None:
        return None
    return (
        type(exc),
        str(exc),
        getattr(exc, "analysis_kind", None),
        getattr(exc, "field", None),
        getattr(exc, "row_number", None),
        _exception_signature(exc.__cause__),
        exc.__suppress_context__,
    )


def _outcome(function, frame, mapping):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            result = function(frame, column_map=mapping)
        except Exception as exc:
            outcome = ("error", _exception_signature(exc))
        else:
            outcome = (
                "value",
                type(result),
                json.dumps(
                    asdict(result),
                    ensure_ascii=False,
                    allow_nan=True,
                    separators=(",", ":"),
                ).encode("utf-8", errors="surrogatepass"),
            )
    return outcome, [(warning.category, str(warning.message)) for warning in caught]


@pytest.mark.parametrize("case", list(_cases()), ids=lambda case: case.name)
def test_vtg_public_contract_matches_before_m6(case):
    before_frame, current_frame = deepcopy(case.frame), deepcopy(case.frame)
    before_mapping, current_mapping = deepcopy(case.mapping), deepcopy(case.mapping)
    assert _outcome(
        calculations.calculate_vtg_terminal, current_frame, current_mapping
    ) == _outcome(_before_m6(), before_frame, before_mapping)
    if isinstance(before_frame, pd.DataFrame):
        pd.testing.assert_frame_equal(current_frame, before_frame, check_exact=True)
    assert current_mapping == before_mapping
