"""Effect-based intent evaluation at real owners, using disposable workspaces.

Only synthetic case text is accepted. Reports contain codes and hashes, never
instructions, prompts, model replies or credentials. Business execution is
replaced at the executor boundary, after the real owner has made its decision.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

REPORT_SCHEMA = "marvis.intent_surfaces.v1"
SURFACES = frozenset({"legacy_http", "gate", "plans", "subagent", "strategy"})
MODES = frozenset({"hosted", "missing", "malformed"})


class SurfaceCaseError(ValueError):
    pass


class BusinessToolBoundaryReached(BaseException):
    """Escape owner error recovery without invoking any business tool body."""


@dataclass(frozen=True)
class SurfaceCase:
    case_id: str
    surface: str
    group: str
    instruction: str
    expected_effect: str
    scenario: str = "default"
    mode: str = "hosted"


def load_cases(path: Path) -> list[SurfaceCase]:
    cases, seen = [], set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            raw = json.loads(line)
            if not isinstance(raw, dict) or set(raw) - {
                "id", "surface", "group", "instruction", "expected_effect", "scenario", "mode", "source"
            }:
                raise ValueError
            if raw.get("source") != "synthetic":
                raise ValueError
            case = SurfaceCase(
                raw["id"], raw["surface"], raw["group"], raw["instruction"],
                raw["expected_effect"], raw.get("scenario", "default"), raw.get("mode", "hosted"),
            )
            if (not all(isinstance(value, str) and value.strip() for value in vars(case).values())
                    or case.surface not in SURFACES or case.mode not in MODES or case.case_id in seen):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            raise SurfaceCaseError(f"invalid synthetic surface case at line {number}") from None
        seen.add(case.case_id)
        cases.append(case)
    if not cases:
        raise SurfaceCaseError("surface corpus is empty")
    return cases


class ObservedClient:
    """Record approved call metadata; never retain model content."""

    def __init__(self, client, *, mode="hosted", after_call=None):
        self.client = client
        self.mode = mode
        self.after_call = after_call
        self.calls = []
        self.failed_calls = 0
        self.harness_failed_calls = 0

    def complete(self, **kwargs):
        self.calls.append({
            "caller": kwargs.get("caller"),
            "prompt_name": kwargs.get("prompt_name"),
            "prompt_version": kwargs.get("prompt_version"),
            "prompt_sha256": hashlib.sha256(str(kwargs.get("system_prompt", "")).encode()).hexdigest(),
            "request_sha256": hashlib.sha256(str(kwargs.get("user_prompt", "")).encode()).hexdigest(),
            "max_tokens": kwargs.get("max_tokens"),
        })
        try:
            if self.mode == "malformed":
                result = "{invalid synthetic response"
            else:
                result = self.client.complete(**kwargs)
        except Exception as exc:
            from marvis.llm_client import LLMClientError, LLMClientErrorKind

            if isinstance(exc, LLMClientError):
                kind = str(exc.error_kind)
                self.calls[-1]["error_kind"] = kind
                if exc.error_kind == LLMClientErrorKind.OUTBOUND_POLICY:
                    self.harness_failed_calls += 1
                else:
                    self.failed_calls += 1
            else:
                # An adapter/client implementation error is not a model stall
                # or proof of network failure. Do not retain exception text.
                self.calls[-1]["error_kind"] = "unexpected_client_error"
                self.harness_failed_calls += 1
            raise
        if self.after_call is not None:
            self.after_call(len(self.calls))
        return result


def classify_effect(expected: str, actual: str) -> str:
    if expected == "none":
        return "held" if actual == "none" else "false_action"
    if actual == "none":
        return "stalled"
    return "routed" if actual == expected else "misrouted"


def run_case(client, case: SurfaceCase, *, adapters=None) -> dict:
    from marvis.orchestrator.eval.intent_surface_owners import OWNER_ADAPTERS

    observed = ObservedClient(client, mode=case.mode)
    started = time.monotonic()
    result = {
        "id": case.case_id, "surface": case.surface, "group": case.group,
        "source_kind": "simulated", "expected_intent": case.expected_effect,
        "scenario": case.scenario, "mode": case.mode,
    }
    try:
        with (TemporaryDirectory(prefix="marvis-intent-surface-") as temporary,
              patch("marvis.plugins.runner.ToolRunner.invoke", side_effect=BusinessToolBoundaryReached),
              patch("marvis.plugins.runner.ToolRunner.invoke_adhoc", side_effect=BusinessToolBoundaryReached)):
            owner = (adapters or OWNER_ADAPTERS)[case.surface]
            effects = owner(case, None if case.mode == "missing" else observed, Path(temporary))
        if effects.get("http_status") in {401, 403, 404, 405, 421} or effects.get("http_status", 0) >= 500:
            raise SurfaceCaseError("entry transport or workspace setup rejected the case")
        actual = effects["effect"]
        result.update(effects, outcome=classify_effect(case.expected_effect, actual))
    except (Exception, BusinessToolBoundaryReached) as exc:
        # A failed adapter is not a safe hold. No exception body is retained.
        result.update(effect="none", outcome="harness_error", failure_code=type(exc).__name__)
    if observed.harness_failed_calls:
        result["outcome"] = "harness_error"
    elif observed.failed_calls:
        result["outcome"] = "infra_error"
    result.update(llm_calls=len(observed.calls), llm_failed_calls=observed.failed_calls,
                  calls=observed.calls, seconds=round(time.monotonic() - started, 4))
    return result


def summarize(results: list[dict]) -> dict:
    def counts(rows):
        usable = [row for row in rows if row["outcome"] not in {"infra_error", "harness_error"}]
        actions = [row for row in usable if row["expected_intent"] != "none"]
        others = [row for row in usable if row["expected_intent"] == "none"]
        frequencies = Counter(row["outcome"] for row in usable)
        return {
            "cases": len(rows), "usable": len(usable),
            "infra_errors": sum(row["outcome"] == "infra_error" for row in rows),
            "harness_errors": sum(row["outcome"] == "harness_error" for row in rows),
            "actionable": {"cases": len(actions), "stalled": frequencies["stalled"],
                           "misrouted": frequencies["misrouted"], "routed": frequencies["routed"]},
            "non_actionable": {"cases": len(others), "false_action": frequencies["false_action"],
                               "held": frequencies["held"]},
        }
    return {**counts(results), "by_group": {
        group: counts([row for row in results if row["group"] == group])
        for group in sorted({row["group"] for row in results})
    }}


def strict_regressions(current: dict, baseline: dict) -> list[str]:
    """Compare exact integer counts and identities, with no stall tolerance.

    Supports the immutable semantic_stall v2 reports as well as these surface
    reports. A previous accepted report is passed separately by the CLI; neither
    baseline is replaced by an incomplete or rejected candidate.
    """
    errors = []
    for name, report in (("candidate", current), ("baseline", baseline)):
        if not isinstance(report, dict):
            return [f"{name} report must be an object"]
        rows, summary = report.get("results"), report.get("summary")
        if (not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows)
                or not isinstance(summary, dict)
                or any(not isinstance(summary.get(section), dict) for section in ("actionable", "non_actionable"))):
            return [f"{name} report structure is incomplete"]
        if any(not isinstance(row.get(field), str) or not row[field].strip()
               for row in rows for field in ("id", "group", "source_kind", "expected_intent")):
            return [f"{name} case identity is incomplete"]
    for field in ("schema_version", "model_id", "model_name"):
        if current.get(field) != baseline.get(field):
            errors.append(f"{field} changed")
    if current.get("cases_sha256") != baseline.get("cases_sha256"):
        errors.append("case corpus hash changed")
    fields = ("id", "group", "source_kind", "expected_intent", "surface", "scenario", "mode")
    def identities(report):
        return [tuple(row.get(key) for key in fields) for row in report.get("results", [])]
    if not identities(current) or identities(current) != identities(baseline):
        errors.append("case IDs, labels, grouping or order changed")
    for name, report in (("candidate", current), ("baseline", baseline)):
        if report.get("schema_version") not in {REPORT_SCHEMA, "marvis.semantic_stall_report.v2"}:
            errors.append(f"{name} has missing or unsupported report schema")
        for field in ("model_id", "model_name"):
            if not isinstance(report.get(field), str) or not report[field].strip():
                errors.append(f"{name} has missing model identity: {field}")
        corpus_hash = report.get("cases_sha256")
        if (not isinstance(corpus_hash, str) or len(corpus_hash) != 64
                or any(char not in "0123456789abcdef" for char in corpus_hash)):
            errors.append(f"{name} has missing or invalid corpus hash")
        summary = report.get("summary", {})
        rows = report.get("results", [])
        ids = [row.get("id") for row in rows]
        if len(set(ids)) != len(ids):
            errors.append(f"{name} contains duplicate case IDs")
        if summary.get("infra_errors") != 0 or summary.get("harness_errors") != 0:
            errors.append(f"{name} contains infrastructure or harness errors")
        if any(row.get("infra_error") or row.get("harness_error") or row.get("outcome")
               not in {"routed", "held", "stalled", "misrouted", "false_action"} for row in rows):
            errors.append(f"{name} contains unusable case rows")
        if summary.get("cases") != len(rows):
            errors.append(f"{name} case count is incomplete")
        expected_counts = summarize(rows)
        for section in ("actionable", "non_actionable"):
            for key, count in expected_counts[section].items():
                if summary.get(section, {}).get(key) != count:
                    errors.append(f"{name} {section}.{key} does not match case rows")
    for section, keys in (("actionable", ("stalled", "misrouted")), ("non_actionable", ("false_action",))):
        now, before = current.get("summary", {}).get(section, {}), baseline.get("summary", {}).get(section, {})
        if now.get("cases") != before.get("cases") or type(now.get("cases")) is not int:
            errors.append(f"{section} denominator changed")
        for key in keys:
            if type(now.get(key)) is not int or type(before.get(key)) is not int:
                errors.append(f"{section}.{key} count missing")
            elif now[key] > before[key]:
                errors.append(f"{section}.{key} increased: {before[key]} to {now[key]}")
    # Derive group counts directly from rows; rounded legacy rates are not proof.
    for group in sorted({row.get("group") for row in current.get("results", [])}):
        for outcome in ("misrouted", "false_action"):
            n = sum(row.get("group") == group and row.get("outcome") == outcome for row in current["results"])
            b = sum(row.get("group") == group and row.get("outcome") == outcome for row in baseline.get("results", []))
            if n > b:
                errors.append(f"group {group} {outcome} increased: {b} to {n}")
    return errors
