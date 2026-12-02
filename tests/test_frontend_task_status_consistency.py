from pathlib import Path
import subprocess
import textwrap


ROOT = Path(__file__).resolve().parents[1]


def test_current_task_render_signature_tracks_live_plan_status() -> None:
    script = textwrap.dedent(
        """
        import assert from "node:assert/strict";

        let planStatus = { label: "已完成", tone: "success" };
        function taskStatusLabel() {
          return planStatus.label;
        }
        function taskStatusTone() {
          return planStatus.tone;
        }
        function taskStopped() {
          return false;
        }

        import {createCurrentTaskRenderer} from "./marvis/static/js/current-task-context.js";
        const renderSignatures={};
        const session={};
        const {renderCurrentTask}=createCurrentTaskRenderer({
          $:()=>null, taskSession:session, workbenchTask:()=>session.task, renderSignatures,
          taskStopped,taskStatusLabel,taskStatusTone,refreshBlindOot:()=>{},refreshNotebookTrust:async()=>{},
          getStatusOverride:()=>null,taskKindIconHtml:()=>'',taskDisplayName:task=>task.id,
        });

        const task = {
          id: "strategy-task",
          name: "Strategy",
          status: "created",
          workflow_status: null,
          status_message: "创建不可变交互式树修订已提交。",
        };
        Object.assign(session,{task,taskId:task.id});
        renderCurrentTask();
        const completedSignature = renderSignatures.currentTask;
        planStatus = { label: "失败", tone: "danger" };
        renderCurrentTask();
        const failedSignature = renderSignatures.currentTask;

        assert.notEqual(
          completedSignature,
          failedSignature,
          "plan/step failure must invalidate the hero render guard",
        );
        """
    )

    subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )
