"""Strict M5 comparison of immutable semantic or surface reports; no model calls."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from marvis.orchestrator.eval.intent_surfaces import strict_regressions  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, action="append", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.exists():
        print("acceptance output already exists", file=sys.stderr)
        return 2
    try:
        candidate = json.loads(args.candidate.read_text())
        baselines = [json.loads(path.read_text()) for path in args.baseline]
        comparisons = []
        for path, baseline in zip(args.baseline, baselines, strict=True):
            groups = sorted({row["group"] for row in candidate["results"]})
            changes = {}
            for group in groups:
                current = Counter(row["outcome"] for row in candidate["results"] if row["group"] == group)
                before = Counter(row["outcome"] for row in baseline["results"] if row["group"] == group)
                changes[group] = {key: current[key] - before[key] for key in ("stalled", "misrouted", "false_action")}
            comparisons.append({"baseline_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                "regressions": strict_regressions(candidate, baseline),
                                "group_count_changes": changes})
    except (OSError, ValueError, TypeError, KeyError):
        print("invalid report input", file=sys.stderr)
        return 2
    result = {"schema_version": "marvis.intent_acceptance.v1",
              "candidate_sha256": hashlib.sha256(args.candidate.read_bytes()).hexdigest(),
              "comparisons": comparisons, "accepted": not any(c["regressions"] for c in comparisons)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
