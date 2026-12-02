import json
import subprocess
from pathlib import Path

import pytest

APP_JS = Path(__file__).resolve().parents[1] / "marvis" / "static" / "app.js"


def _session(parent_id, child_id=""):
    module = APP_JS.parent / "js" / "task-session.js"
    return "\n".join([
        f"import {{ createTaskSession }} from {json.dumps(module.as_uri())};",
        "const taskSession = createTaskSession();",
        "const taskRequests = taskSession.requests;",
        f"taskSession.selectTask({{ id: {json.dumps(parent_id)} }});",
        f"taskSession.selectModel({json.dumps(child_id)});",
    ])


def _run(script: str) -> dict:
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("parent_id,child_id", [("task-A", ""), ("parent-A", "task-A")])
def test_agent_message_polling_backs_off_and_resets_after_progress(parent_id, child_id):
    module = (APP_JS.parent / "js/workbench-task-pulse.js").as_uri()
    payload = _run(_session(parent_id, child_id) + f"""
import {{ createWorkbenchTaskPulse }} from {json.dumps(module)};
let now=0, reads=0, loads=0, revision=1, resetExpectedAt=-1, resolvePending;
Date.now=()=>now;
const pending=new Promise(resolve=>{{resolvePending=resolve;}}), delays=[];
const pulse=createWorkbenchTaskPulse({{
  taskSession,workbenchTaskId:()=>"task-A",workbenchTask:()=>taskSession.task,isWorkbenchTaskId:id=>id==="task-A",
  pollScheduler:{{hidden:()=>false,wait:async(delay)=>{{delays.push(delay);now+=delay;return 'poll';}}}},
  api:async url=>{{
    reads++;
    if(reads===15){{revision++;resetExpectedAt=delays.length;}}
    if(reads===43)resolvePending();
    return {{task_id:{json.dumps(parent_id)},resource_task_id:"task-A",versions:{{messages:String(revision)}}}};
  }},
  selectedTaskIsAgentMode:()=>true,loadAgentMessages:async()=>{{loads++;}},renderChangedValidationViews(){{}},
  findTaskInCache:()=>taskSession.task,reloadDataWorkspace:async()=>{{}}
}});
await pulse.pollAgentMessagesUntilSettled("task-A",pending);
process.stdout.write(JSON.stringify({{delays,reads,loads,resetExpectedAt}}));
""")
    assert payload["reads"] == 43
    assert payload["loads"] == 2, "unchanged full messages must not be fetched again"
    assert payload["delays"][0] == 1000
    assert 1500 in payload["delays"]
    assert max(payload["delays"]) <= 1500
    assert payload["delays"][payload["resetExpectedAt"]] == 1000
    assert len(payload["delays"]) == payload["reads"]


@pytest.mark.parametrize("parent_id,child_id", [("task-A", ""), ("parent-A", "task-A")])
@pytest.mark.parametrize("hidden", [False, True])
def test_agent_message_polling_stops_immediately_when_request_settles_during_wait(parent_id, child_id, hidden):
    module = (APP_JS.parent / "js/workbench-task-pulse.js").as_uri()
    payload = _run(_session(parent_id, child_id) + f"""
import {{createWorkbenchTaskPulse}} from {json.dumps(module)};
import {{createVisiblePollScheduler}} from {json.dumps((APP_JS.parent / 'js/polling.js').as_uri())};
let loads=0, resolvePending, activeTimers=0;
const listeners=new Set();
const documentObj={{hidden:{json.dumps(hidden)},addEventListener:(_name,fn)=>listeners.add(fn),
  removeEventListener:(_name,fn)=>listeners.delete(fn)}};
const pollScheduler=createVisiblePollScheduler({{documentObj,
  schedule:()=>{{activeTimers++;return 1;}},cancel:()=>{{activeTimers--;}}}});
const pending=new Promise(resolve=>{{resolvePending=resolve;}});
const pulse=createWorkbenchTaskPulse({{
  taskSession,pollScheduler,workbenchTaskId:()=>"task-A",isWorkbenchTaskId:id=>id==="task-A",
  api:async()=>{{loads++;}},reloadDataWorkspace:async()=>{{}}
}});
const polling=pulse.pollAgentMessagesUntilSettled("task-A",pending);
resolvePending();await polling;
process.stdout.write(JSON.stringify({{loads,activeTimers,listeners:listeners.size}}));
""")
    assert payload == {"loads": 0, "activeTimers": 0, "listeners": 0}


@pytest.mark.parametrize("reject", [False, True])
def test_batch_auto_run_releases_lock_after_settlement(reject):
    module = (APP_JS.parent / "js" / "validation-batch-auto-run.js").as_uri()
    payload = _run(f"""
import {{ createValidationBatchAutoRun }} from {json.dumps(module)};
const task = {{id: "parent", run_mode: "agent", task_type: "validation_batch"}};
const calls = [];
let settle;
const mode = {json.dumps("reject" if reject else "resolve")};
const controller = createValidationBatchAutoRun({{
  taskSession: {{task, taskId: task.id}}, composerPreferences: {{}},
  renderAgentAcceptanceModePreference() {{}},
  validationBatchPanelController: {{selectTask: async () => {{}}, selectChild() {{}}}},
  api: async path => path.includes("validation-batches") ? {{
    batch: {{status: "pending"}}, items: [{{id: "i", child_task_id: "child", ordinal: 1}}]
  }} : {{status: "created"}},
  llmSettingsController: {{settings: {{enabled_models: ["synthetic"]}}}},
  setActionStatus() {{}}, applyProjectedValidationChild: async () => {{}},
  dispatchAgentValidation(id) {{
    calls.push(id);
    return new Promise((resolve, reject) => {{
      settle = () => mode === "reject" ? reject(Error("injected")) : resolve({{status:"awaiting_confirmation"}});
    }});
  }},
  renderEmptyConversationAction() {{ calls.push("render"); }}
}});
async function finish(requests) {{
  await new Promise(resolve => setImmediate(resolve));
  const running = controller.running;
  settle();
  const results = await Promise.allSettled(requests);
  return {{running, settled: results.map(r => r.status), cleared: !controller.running}};
}}
const first = await finish([controller.continueAgentValidationBatch(), controller.continueAgentValidationBatch()]);
const retry = await finish([controller.continueAgentValidationBatch()]);
process.stdout.write(JSON.stringify({{first, retry, calls}}));
""")
    status = "rejected" if reject else "fulfilled"
    assert payload == {
        "first": {"running": True, "settled": [status, status], "cleared": True},
        "retry": {"running": True, "settled": [status], "cleared": True},
        "calls": ["child", "render", "child", "render"],
    }
