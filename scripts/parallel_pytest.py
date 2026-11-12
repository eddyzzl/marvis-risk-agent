"""Run a pytest selection in independent, balanced groups of whole files."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

from scripts.test_file_groups import balanced_file_groups, file_for_nodeid


def _junit_args(args: list[str], group: int | None) -> list[str]:
    """Collect without writing a report; give each worker its own report."""
    result = []
    iterator = iter(args)
    for arg in iterator:
        flag, equals, value = arg.partition("=")
        if flag not in ("--junitxml", "--junit-xml"):
            result.append(arg)
            continue
        if not equals:
            value = next(iterator, "")
        if group is not None:
            path = Path(value)
            result.append(f"{flag}={path.with_name(f'{path.stem}-group-{group}{path.suffix}')}")
    return result


def _environment(**updates: str) -> dict[str, str]:
    env = os.environ.copy()
    # Check tests can themselves invoke this runner. Never inherit an outer
    # invocation's collection or selection manifests into the nested run.
    env.pop("MARVIS_CHECK_COLLECTION", None)
    env.pop("MARVIS_CHECK_SELECTION", None)
    env.update(updates)
    return env


def run_parallel(pytest_args: list[str], jobs: int, *, root: Path) -> int:
    if jobs < 1:
        raise ValueError("jobs must be a positive integer")
    command = [sys.executable, "-m", "pytest", "-p", "scripts.pytest_parallel"]
    # Collection/help requests do not execute tests and need no worker pool.
    if any(arg in ("--collect-only", "--co", "--help", "-h", "--version") for arg in pytest_args):
        return subprocess.call(command + pytest_args, cwd=root, env=_environment())
    logs = root / ".pytest_cache/check-runs"
    logs.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=logs))
    collected_path = run_dir / "collected.json"
    collect_log = run_dir / "collection.log"
    print(f"parallel pytest: collecting selection; logs: {run_dir}", flush=True)
    with collect_log.open("w", encoding="utf-8") as stream:
        collected = subprocess.run(
            command + _junit_args(pytest_args, None) + ["--collect-only", "-q"],
            cwd=root, env=_environment(MARVIS_CHECK_COLLECTION=str(collected_path)),
            stdout=stream, stderr=subprocess.STDOUT, check=False,
        )
    if collected.returncode not in (0, 5) or not collected_path.is_file():
        print(collect_log.read_text(encoding="utf-8"), end="", flush=True)
        return collected.returncode or 3
    nodeids = json.loads(collected_path.read_text(encoding="utf-8"))
    if not nodeids:
        print(collect_log.read_text(encoding="utf-8"), end="", flush=True)
        return 5
    by_file: dict[str, list[str]] = {}
    for nodeid in nodeids:
        by_file.setdefault(file_for_nodeid(nodeid), []).append(nodeid)
    groups = balanced_file_groups(by_file, min(jobs, len(by_file)), root=root)
    workers = []
    started = time.monotonic()
    try:
        for index, files in enumerate(groups, 1):
            manifest = run_dir / f"group-{index}.json"
            manifest.write_text(json.dumps([nodeid for file in files for nodeid in by_file[file]], ensure_ascii=False), encoding="utf-8")
            logfile = run_dir / f"group-{index}.log"
            with logfile.open("w", encoding="utf-8") as stream:
                process = subprocess.Popen(
                    command + _junit_args(pytest_args, index), cwd=root,
                    env=_environment(MARVIS_CHECK_SELECTION=str(manifest)),
                    stdout=stream, stderr=subprocess.STDOUT, start_new_session=True,
                )
            workers.append((process, logfile, files))
        print(f"parallel pytest: {len(nodeids)} tests in {len(by_file)} files, {len(groups)} processes", flush=True)
        summaries = []
        for index, (process, logfile, files) in enumerate(workers, 1):
            status = process.wait()
            content = logfile.read_text(encoding="utf-8")
            print(f"group {index}/{len(groups)}: exit {status}; {len(files)} files; {logfile}", flush=True)
            if status:
                print(content, end="", flush=True)
            else:
                lines = [line for line in content.splitlines() if re.search(r"\b\d+ (passed|failed|skipped|deselected|xfailed|xpassed)\b.*\bin [\d.]+s", line)]
                print(lines[-1] if lines else content, flush=True)
            summaries.append({"group": index, "files": files, "exit_code": status, "log": str(logfile)})
        (run_dir / "summary.json").write_text(json.dumps({"groups": summaries, "elapsed_seconds": time.monotonic() - started}, indent=2), encoding="utf-8")
        # All groups were nonempty at collection. A worker selecting nothing is
        # a failure too: do not hide changing/invalid collection behind success.
        return next((
            entry["exit_code"] if entry["exit_code"] > 0 and entry["exit_code"] != 5 else 1
            for entry in summaries if entry["exit_code"]
        ), 0)
    except KeyboardInterrupt:
        return 130
    finally:
        for process, _, _ in workers:
            if process.poll() is None:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGTERM)
                else:
                    process.terminate()
        for process, _, _ in workers:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
                process.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, required=True)
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("jobs must be a positive integer")
    pytest_args = args.pytest_args[1:] if args.pytest_args[:1] == ["--"] else args.pytest_args
    return run_parallel(pytest_args, args.jobs, root=Path.cwd())


if __name__ == "__main__":
    raise SystemExit(main())
