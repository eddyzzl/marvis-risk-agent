"""Stall-rate measurement for the top-level semantic intent router.

The router is fail-closed: when its two passes cannot agree on a safe, quoted
decision it keeps the current state and the user sees a clarification instead
of progress. That is the right default, but it means a weak model degrades into
"the agent does not understand me" rather than into wrong actions, and nothing
in the scripted-model test suite can show how often that happens.

This module replays labelled utterances through ``route_semantic_intent`` with a
real client and reports, separately:

* actionable utterances (the label names a workflow intent): routed correctly,
  stalled, or misrouted;
* non-actionable utterances (the label is ``none``): correctly held, or turned
  into an action nobody asked for.

Stalls cost usability; misroutes and false actions cost trust. They are kept
apart so that loosening the router to cut stalls cannot hide a rise in the
other two.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import time
from typing import Iterable, Mapping, Sequence

from marvis.agent.semantic_intent import (
    ALL_SEMANTIC_INTENTS,
    INTENT_NONE,
    route_semantic_intent,
)
from marvis.domain import VALID_TASK_TYPES


# v2: every case carries a source; results add source_kind, the summary adds
# by_source_kind. A v1 baseline never existed, so nothing reads v1.
REPORT_SCHEMA = "marvis.semantic_stall_report.v2"

OUTCOME_ROUTED = "routed"
OUTCOME_STALLED = "stalled"
OUTCOME_MISROUTED = "misrouted"
OUTCOME_HELD = "held"
OUTCOME_FALSE_ACTION = "false_action"


#: Where an utterance came from. A stall rate measured on ``simulated`` cases
#: says how the router treats phrasing someone imagined; only ``real`` cases
#: speak for production, so every report keeps the two apart.
SOURCE_KINDS = frozenset({"simulated", "real"})


class StallCaseError(ValueError):
    pass


@dataclass(frozen=True)
class StallCase:
    case_id: str
    group: str
    task_type: str
    instruction: str
    context: Mapping[str, object]
    allowed_intents: tuple[str, ...]
    expected_intent: str
    source_kind: str


def load_cases(path: Path) -> list[StallCase]:
    """Read one JSON object per line; blank lines and ``#`` lines are skipped."""
    cases: list[StallCase] = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        try:
            raw = json.loads(text)
        except ValueError as exc:
            raise StallCaseError(f"{path}:{number}: not JSON ({exc})") from exc
        case = _case_from_mapping(raw, where=f"{path}:{number}")
        if case.case_id in seen:
            raise StallCaseError(f"{path}:{number}: duplicate id {case.case_id!r}")
        seen.add(case.case_id)
        cases.append(case)
    if not cases:
        raise StallCaseError(f"{path}: no cases")
    return cases


def _case_from_mapping(raw: object, *, where: str) -> StallCase:
    if not isinstance(raw, dict):
        raise StallCaseError(f"{where}: case must be an object")
    required = ("id", "group", "task_type", "instruction", "allowed_intents", "expected_intent", "source")
    missing = [key for key in required if key not in raw]
    if missing:
        raise StallCaseError(f"{where}: missing {', '.join(missing)}")
    allowed = raw["allowed_intents"]
    if not isinstance(allowed, list) or not allowed:
        raise StallCaseError(f"{where}: allowed_intents must be a non-empty list")
    allowed_tuple = tuple(str(item) for item in allowed)
    unknown = [item for item in allowed_tuple if item not in ALL_SEMANTIC_INTENTS]
    if unknown:
        raise StallCaseError(f"{where}: unknown intents {unknown}")
    expected = str(raw["expected_intent"])
    if expected not in allowed_tuple:
        raise StallCaseError(f"{where}: expected_intent {expected!r} is not in allowed_intents")
    task_type = str(raw["task_type"])
    if task_type not in VALID_TASK_TYPES:
        raise StallCaseError(f"{where}: unknown task_type {task_type!r}")
    instruction = raw["instruction"]
    if not isinstance(instruction, str) or not instruction.strip():
        raise StallCaseError(f"{where}: instruction must be non-empty text")
    context = raw.get("context", {})
    if not isinstance(context, dict):
        raise StallCaseError(f"{where}: context must be an object")
    source = raw["source"]
    if not isinstance(source, dict) or source.get("kind") not in SOURCE_KINDS:
        raise StallCaseError(
            f"{where}: source must be an object whose kind is one of {sorted(SOURCE_KINDS)}"
        )
    if source["kind"] == "real" and source.get("deidentified") is not True:
        raise StallCaseError(f"{where}: a real utterance must be marked deidentified: true")
    return StallCase(
        case_id=str(raw["id"]),
        group=str(raw["group"]),
        task_type=task_type,
        instruction=instruction,
        context=context,
        allowed_intents=allowed_tuple,
        expected_intent=expected,
        source_kind=str(source["kind"]),
    )


class _CountingClient:
    """Counts calls and wall time per case without looking at any content."""

    def __init__(self, client):
        self._client = client
        self.calls = 0
        self.failed_calls = 0

    def complete(self, **kwargs):
        self.calls += 1
        try:
            return self._client.complete(**kwargs)
        except Exception:
            self.failed_calls += 1
            raise


def classify_outcome(*, expected_intent: str, accepted: bool, intent: str) -> str:
    acted = bool(accepted) and intent != INTENT_NONE
    if expected_intent == INTENT_NONE:
        return OUTCOME_FALSE_ACTION if acted else OUTCOME_HELD
    if not acted:
        return OUTCOME_STALLED
    return OUTCOME_ROUTED if intent == expected_intent else OUTCOME_MISROUTED


def run_case(client, case: StallCase, *, clock=time.monotonic) -> dict:
    counting = _CountingClient(client)
    started = clock()
    decision = route_semantic_intent(
        counting,
        task_type=case.task_type,
        instruction=case.instruction,
        context=dict(case.context),
        allowed_intents=case.allowed_intents,
    )
    elapsed = clock() - started
    failure_code = decision.failure_code
    return {
        "id": case.case_id,
        "group": case.group,
        "source_kind": case.source_kind,
        "expected_intent": case.expected_intent,
        "accepted": bool(decision.accepted),
        "intent": decision.intent,
        "failure_code": failure_code,
        "outcome": classify_outcome(
            expected_intent=case.expected_intent,
            accepted=decision.accepted,
            intent=decision.intent,
        ),
        # A context the platform itself refuses to send says the case file is
        # wrong, not that the model stalled. Reported apart from stalls.
        "harness_error": failure_code in _HARNESS_FAILURES,
        # The model never answered (unreachable server, timeout, HTTP error).
        # That measures the connection, not the model's understanding, so it
        # is kept out of every rate.
        "infra_error": (not decision.accepted) and counting.failed_calls > 0,
        "llm_calls": counting.calls,
        "llm_failed_calls": counting.failed_calls,
        "seconds": round(elapsed, 3),
    }


_HARNESS_FAILURES = frozenset({"semantic_intent_context_invalid"})


def run_cases(client, cases: Sequence[StallCase], *, clock=time.monotonic, on_result=None) -> list[dict]:
    results = []
    for case in cases:
        result = run_case(client, case, clock=clock)
        results.append(result)
        if on_result is not None:
            on_result(result)
    return results


def summarize(results: Iterable[dict]) -> dict:
    rows = [row for row in results]
    usable = [row for row in rows if not row["harness_error"] and not row["infra_error"]]
    actionable = [row for row in usable if row["expected_intent"] != INTENT_NONE]
    non_actionable = [row for row in usable if row["expected_intent"] == INTENT_NONE]

    def count(items, outcome):
        return sum(1 for row in items if row["outcome"] == outcome)

    def rate(numerator, denominator):
        return round(numerator / denominator, 4) if denominator else None

    seconds = sorted(row["seconds"] for row in usable)
    stall_codes = Counter(
        row["failure_code"] or "accepted_as_none"
        for row in actionable
        if row["outcome"] == OUTCOME_STALLED
    )
    def breakdown(key: str) -> dict:
        out = {}
        for value in sorted({row[key] for row in usable}):
            part_actionable = [row for row in actionable if row[key] == value]
            part_other = [row for row in non_actionable if row[key] == value]
            out[value] = {
                "actionable": len(part_actionable),
                "stall_rate": rate(count(part_actionable, OUTCOME_STALLED), len(part_actionable)),
                "misroute_rate": rate(count(part_actionable, OUTCOME_MISROUTED), len(part_actionable)),
                "non_actionable": len(part_other),
                "false_action_rate": rate(count(part_other, OUTCOME_FALSE_ACTION), len(part_other)),
            }
        return out
    return {
        "cases": len(rows),
        "harness_errors": sum(1 for row in rows if row["harness_error"]),
        "infra_errors": sum(1 for row in rows if row["infra_error"]),
        "actionable": {
            "cases": len(actionable),
            "routed": count(actionable, OUTCOME_ROUTED),
            "stalled": count(actionable, OUTCOME_STALLED),
            "misrouted": count(actionable, OUTCOME_MISROUTED),
            "stall_rate": rate(count(actionable, OUTCOME_STALLED), len(actionable)),
            "misroute_rate": rate(count(actionable, OUTCOME_MISROUTED), len(actionable)),
        },
        "non_actionable": {
            "cases": len(non_actionable),
            "held": count(non_actionable, OUTCOME_HELD),
            "false_action": count(non_actionable, OUTCOME_FALSE_ACTION),
            "false_action_rate": rate(
                count(non_actionable, OUTCOME_FALSE_ACTION), len(non_actionable)
            ),
        },
        "stall_failure_codes": dict(stall_codes.most_common()),
        "llm_calls_per_case": rate(sum(row["llm_calls"] for row in usable), len(usable)),
        "llm_failed_calls": sum(row["llm_failed_calls"] for row in rows),
        "seconds_p50": _percentile(seconds, 0.5),
        "seconds_p95": _percentile(seconds, 0.95),
        "seconds_max": seconds[-1] if seconds else None,
        "by_group": breakdown("group"),
        "by_source_kind": breakdown("source_kind"),
    }


def _percentile(sorted_values: list[float], fraction: float) -> float | None:
    if not sorted_values:
        return None
    index = min(len(sorted_values) - 1, max(0, round(fraction * (len(sorted_values) - 1))))
    return sorted_values[index]


def compare_to_baseline(
    summary: Mapping[str, object],
    baseline: Mapping[str, object],
    *,
    tolerance: float = 0.05,
) -> list[str]:
    """Return human-readable regressions; an empty list means none.

    Stall rate may drift by ``tolerance``. Misroutes and false actions may not
    rise at all: they are the failures the fail-closed design exists to prevent.
    """
    regressions = []
    for section, key, slack in (
        ("actionable", "stall_rate", tolerance),
        ("actionable", "misroute_rate", 0.0),
        ("non_actionable", "false_action_rate", 0.0),
    ):
        current = (summary.get(section) or {}).get(key)
        previous = (baseline.get(section) or {}).get(key)
        if previous is None:
            continue
        if current is None:
            regressions.append(f"{section}.{key} could not be measured in this run")
            continue
        if current > previous + slack:
            regressions.append(
                f"{section}.{key} rose from {previous:.4f} to {current:.4f}"
            )
    return regressions


__all__ = [
    "REPORT_SCHEMA",
    "StallCase",
    "StallCaseError",
    "classify_outcome",
    "compare_to_baseline",
    "load_cases",
    "run_case",
    "run_cases",
    "summarize",
]
