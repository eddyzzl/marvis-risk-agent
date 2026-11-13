"""Measure how often the semantic intent router stalls on a real model.

    conda run -n py_313 python scripts/eval_semantic_stall.py \
        --workspace /path/to/workspace \
        [--model-id MODEL_ID] [--cases FILE.jsonl] [--baseline REPORT.json]

Uses the LLM profile already configured in the workspace (the same one the
agent's router uses). Makes real model calls, so it is not part of the test
suite. The report holds counts, failure codes and timings only: no prompt, no
model reply, no credential, and no instruction text.

Exit status: 0 on success, 1 when ``--baseline`` is given and a rate regressed,
2 on a usage or case-file error, 3 when too many cases never got a model answer
(the run measured the connection, not the model, and is not a usable baseline).
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from marvis.llm_client import OpenAICompatibleLLMClient  # noqa: E402
from marvis.llm_settings import resolve_llm_model  # noqa: E402
from marvis.orchestrator.eval.semantic_stall import (  # noqa: E402
    REPORT_SCHEMA,
    StallCaseError,
    compare_to_baseline,
    load_cases,
    run_cases,
    summarize,
)

MAX_UNANSWERED_SHARE = 0.1
DEFAULT_CASES = REPO_ROOT / "scripts" / "eval_data" / "semantic_stall_seed.jsonl"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--model-id", default=None)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--baseline", type=Path, default=None)
    parser.add_argument("--tolerance", type=float, default=0.05)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        cases = load_cases(args.cases)
    except (OSError, StallCaseError) as exc:
        print(f"case file error: {exc}", file=sys.stderr)
        return 2
    workspace = args.workspace.expanduser().resolve()
    try:
        profile = resolve_llm_model(workspace, model_id=args.model_id, role="router_intent")
    except Exception as exc:  # noqa: BLE001 - report the configuration problem, not a trace
        print(f"cannot resolve an LLM profile in {workspace}: {type(exc).__name__}", file=sys.stderr)
        return 2
    client = OpenAICompatibleLLMClient(profile)

    def progress(result: dict) -> None:
        print(
            f"{result['id']:<28} {result['outcome']:<13} "
            f"calls={result['llm_calls']} {result['seconds']:.1f}s "
            f"{result['failure_code'] or ''}",
            flush=True,
        )

    results = run_cases(client, cases, on_result=progress)
    summary = summarize(results)
    now = datetime.now(UTC)
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at": now.isoformat(timespec="seconds"),
        "model_name": str(profile.get("model_name") or ""),
        "model_id": str(profile.get("model_id") or ""),
        "cases_file": args.cases.name,
        "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        "summary": summary,
        "results": results,
    }
    out = args.out or (
        workspace / "eval" / f"semantic-stall-{now.strftime('%Y%m%dT%H%M%SZ')}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    actionable = summary["actionable"]
    other = summary["non_actionable"]
    unanswered = summary["infra_errors"] / max(1, summary["cases"])
    print()
    if summary["infra_errors"]:
        print(
            f"no model answer  {summary['infra_errors']} of {summary['cases']} cases "
            "(connection, timeout or HTTP error) - excluded from the rates below"
        )
    print(f"model            {report['model_name']}")
    simulated = sum(1 for case in cases if case.source_kind == "simulated")
    if simulated:
        print(
            f"simulated cases  {simulated} of {len(cases)} - these rates describe imagined "
            "phrasing, not production; see by_source_kind in the report"
        )
    print(f"actionable       {actionable['cases']} cases")
    print(f"  stall rate     {_pct(actionable['stall_rate'])}")
    print(f"  misroute rate  {_pct(actionable['misroute_rate'])}")
    print(f"non-actionable   {other['cases']} cases")
    print(f"  false actions  {_pct(other['false_action_rate'])}")
    print(f"LLM calls/case   {summary['llm_calls_per_case']}")
    print(f"seconds p50/p95  {summary['seconds_p50']} / {summary['seconds_p95']}")
    if summary["harness_errors"]:
        print(f"harness errors   {summary['harness_errors']} (case context rejected by the platform)")
    if summary["stall_failure_codes"]:
        print("stall causes:")
        for code, count in summary["stall_failure_codes"].items():
            print(f"  {count:>3}  {code}")
    print(f"report           {out}")
    if unanswered > MAX_UNANSWERED_SHARE:
        print(
            "too many cases got no model answer; this run is not a baseline. "
            "Check that the model endpoint is reachable and rerun.",
            file=sys.stderr,
        )
        return 3

    if args.baseline is not None:
        try:
            baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"cannot read baseline: {exc}", file=sys.stderr)
            return 2
        if baseline.get("cases_sha256") != report["cases_sha256"]:
            print("baseline used a different case file; rates are not comparable", file=sys.stderr)
            return 2
        regressions = compare_to_baseline(
            summary, baseline.get("summary") or {}, tolerance=args.tolerance
        )
        for line in regressions:
            print(f"REGRESSION: {line}", file=sys.stderr)
        if regressions:
            return 1
    return 0


def _pct(value) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


if __name__ == "__main__":
    raise SystemExit(main())
