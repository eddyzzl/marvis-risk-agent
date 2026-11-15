"""Run synthetic intent entry surfaces with effects blocked at executor seams."""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import logging
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from marvis.llm_client import OpenAICompatibleLLMClient  # noqa: E402
from marvis.llm_settings import resolve_llm_model  # noqa: E402
from marvis.orchestrator.eval.intent_surfaces import (  # noqa: E402
    REPORT_SCHEMA, SurfaceCaseError, load_cases, run_case, strict_regressions, summarize,
)

DEFAULT_CASES = REPO_ROOT / "scripts/eval_data/intent_surfaces_v1.jsonl"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--baseline", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    # All logging from owner/model dependencies is disabled for this process.
    # The only stdout below is an allowlisted case ID/outcome/count record.
    logging.disable(logging.CRITICAL)
    try:
        cases = load_cases(args.cases)
        profile = resolve_llm_model(args.workspace.expanduser().resolve(), model_id=args.model_id, role="router_intent")
        baselines = [json.loads(path.read_text(encoding="utf-8")) for path in args.baseline]
    except (OSError, ValueError, SurfaceCaseError) as exc:
        print(f"configuration error: {type(exc).__name__}", file=sys.stderr)
        return 2
    journal = args.out.with_suffix(".cases.jsonl")
    if args.out.exists() or journal.exists():
        print("report already exists; choose a new path to retain every run", file=sys.stderr)
        return 2
    client = OpenAICompatibleLLMClient(profile)
    rows = []
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with journal.open("x", encoding="utf-8") as stream:
        for case in cases:
            row = run_case(client, case)
            rows.append(row)
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print(f"{row['id']} {row['outcome']} calls={row['llm_calls']}", flush=True)
    report = {
        "schema_version": REPORT_SCHEMA, "generated_at": datetime.now(UTC).isoformat(),
        "model_id": str(profile.get("model_id", "")), "model_name": str(profile.get("model_name", "")),
        "scope": "synthetic actual-owner effects; business execution blocked; not production acceptance",
        "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        "summary": summarize(rows), "results": rows,
    }
    report["comparisons"] = [
        {"baseline_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
         "regressions": strict_regressions(report, baseline)}
        for path, baseline in zip(args.baseline, baselines, strict=True)
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))
    if report["summary"]["infra_errors"] or report["summary"]["harness_errors"]:
        return 3
    return 1 if any(item["regressions"] for item in report["comparisons"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
