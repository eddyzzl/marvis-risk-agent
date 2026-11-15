import json
import subprocess
from pathlib import Path


STATIC_DIR = Path(__file__).parents[1] / "marvis" / "static"


def _run_node(source: str) -> dict:
    completed = subprocess.run(
        ["node", "--input-type=module", "-e", source],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_workflow_status_snapshot_maps_backend_fallback_for_task_pills():
    module_url = (STATIC_DIR / "js" / "v2" / "plan_rail_controller.js").as_uri()
    payload = _run_node(
        "\n".join(
            [
                (
                    "const { workflowStatusSnapshot } = "
                    f"await import({json.dumps(module_url)});"
                ),
                "console.log(JSON.stringify({",
                "  failed: workflowStatusSnapshot('failed'),",
                "  waiting: workflowStatusSnapshot('awaiting_confirm'),",
                "  running: workflowStatusSnapshot('running'),",
                "  done: workflowStatusSnapshot('done'),",
                "}));",
            ]
        )
    )

    assert payload["failed"]["label"] == "失败"
    # Batch 4 (2026-10-14 redesign): snapshots use the shared tone set (ok|fail|run|review|neutral).
    assert payload["failed"]["tone"] == "fail"
    assert payload["waiting"]["label"] == "待确认"
    assert payload["running"]["label"] == "执行中"
    assert payload["running"]["tone"] == "run"
    assert payload["done"]["label"] == "已完成"
    # Batch 4 (2026-10-14 redesign): success -> ok in the shared tone set.
    assert payload["done"]["tone"] == "ok"


def test_task_status_rendering_prefers_plan_then_workflow_then_task_status():
    payload = _run_node("""
import { createTaskSession } from './marvis/static/js/task-session.js';
import { workflowStatusSnapshot } from './marvis/static/js/task-status.js';
import { createWorkbenchStatusFixture } from './tests/js/workbench-status-fixture.mjs';
const taskSession = createTaskSession();
let plan = workflowStatusSnapshot('failed');
const status = await createWorkbenchStatusFixture(taskSession, {planStatusSnapshot:() => plan});
const task = {id:'model', task_type:'modeling', status:'succeeded', workflow_status:'running'};
taskSession.selectTask(task);
const read = task => [status.taskStatusLabel(task), status.taskStatusTone(task)];
const planWins = read(task);
plan = null;
const workflowWins = read(task);
const unprovenPlan = read({...task, workflow_status:null});
const nativeStatus = read({...task, task_type:'validation', workflow_status:null});
console.log(JSON.stringify({planWins, workflowWins, unprovenPlan, nativeStatus}));
""")
    assert payload == {
        "planWins": ["失败", "fail"],
        "workflowWins": ["执行中", "run"],
        "unprovenPlan": ["待确认", "review"],
        "nativeStatus": ["已完成", "ok"],
    }
