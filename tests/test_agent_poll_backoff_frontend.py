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


def _function(source: str, signature: str) -> str:
    start = source.index(signature)
    # The poller has a destructured default argument (`{ preserveOptimistic }
    # = {}`), so the first brace after the name is not the function body.
    brace = source.index(") {", start) + 2
    depth = 0
    for index in range(brace, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start : index + 1]
    raise AssertionError(f"unterminated function: {signature}")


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
    source = APP_JS.read_text(encoding="utf-8")
    functions = "\n".join([
        _function(source, "function isWorkbenchTaskId"),
        _function(source, "async function pollAgentMessagesUntilSettled"),
    ])
    payload = _run(_session(parent_id, child_id) + f"""
import {{createTaskPulseController}} from {json.dumps((APP_JS.parent / 'js/polling.js').as_uri())};
let now=0, reads=0, loads=0, revision=1, resetExpectedAt=-1, resolvePending;
const pending=new Promise(resolve=>{{resolvePending=resolve;}}), delays=[];
const context={{taskId:{json.dumps(parent_id)},resourceId:'task-A'}};
const taskPulseContext=()=>context;
const pollScheduler={{hidden:()=>false,wait:async(delay)=>{{delays.push(delay);now+=delay;return 'poll';}}}};
const taskPulseController=createTaskPulseController({{
  now:()=>now,
  read:async()=>{{
    reads++;
    if(reads===15){{revision++;resetExpectedAt=delays.length;}}
    if(reads===43)resolvePending();
    return {{task_id:context.taskId,resource_task_id:'task-A',versions:{{messages:String(revision)}}}};
  }},
  apply:async(_context,changed)=>{{if(changed.has('messages'))loads++;}},
}});
const refreshTaskPulse=()=>taskPulseController.refresh(context);
async function reloadDataWorkspace() {{}}
{functions}
await pollAgentMessagesUntilSettled('task-A',pending);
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
    source = APP_JS.read_text(encoding="utf-8")
    functions = "\n".join([
        _function(source, "function isWorkbenchTaskId"),
        _function(source, "async function pollAgentMessagesUntilSettled"),
    ])
    payload = _run(_session(parent_id, child_id) + f"""
import {{createVisiblePollScheduler}} from {json.dumps((APP_JS.parent / 'js/polling.js').as_uri())};
let loads=0, resolvePending, activeTimers=0;
const listeners=new Set();
const documentObj={{hidden:{json.dumps(hidden)},addEventListener:(_name,fn)=>listeners.add(fn),
  removeEventListener:(_name,fn)=>listeners.delete(fn)}};
const pollScheduler=createVisiblePollScheduler({{documentObj,
  schedule:()=>{{activeTimers++;return 1;}},cancel:()=>{{activeTimers--;}}}});
const taskPulseController={{delay:()=>1500}},taskPulseContext=()=>({{}});
const pending=new Promise(resolve=>{{resolvePending=resolve;}});
async function refreshTaskPulse() {{loads++;}}
async function reloadDataWorkspace() {{}}
{functions}
const polling=pollAgentMessagesUntilSettled('task-A',pending);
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
