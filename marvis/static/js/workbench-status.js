import { resolveTaskStatus } from "./task-status.js";
import { taskUsesPlanRail, workflowStatusSnapshot } from "./v2/plan_rail_controller.js";
import { metricOverviewCompleteStatuses, notebookReproducibilityCompleteStatuses, workflowSteps } from "./state.js";

import { isValidationBatchTask } from "./validation-batch.js";
import { signatureFromParts } from "./ui-utils.js";

export function stepFingerprint(steps) {
  // Backend-driven progress fields ONLY. Wall-clock-derived elapsed must
  // stay out; clock ticks belong in a separate text-only refresher
  // (refreshWorkflowStepperElapsedTimes), not in the structural signature.
  return Array.isArray(steps)
    ? steps.map((step) => [
        step?.id || "",
        step?.status || "",
        step?.started_at || "",
        step?.ended_at || "",
        Number.isFinite(step?.elapsed_seconds) ? Number(step.elapsed_seconds) : "",
        Number.isFinite(step?.cell_count) ? Number(step.cell_count) : "",
      ])
    : [];
}

// VD-5: V2 driver (plan-rail) tasks never reach the V1-only "review_required"
// task status while a gate sits open awaiting confirmation - the task record
// itself typically stays at "running", so without this the mascot kept
// spinning its busy mood while the system was actually idle, waiting on the
// human. This is a pure read of already-polled state (agentMessages / the
// gate's own red-flag metadata) - no new backend calls, upholding INV-4.
function latestAssistantGate(messages = []) {
  for (let index = messages.length - 1; index >= 0; index--) {
    const message = messages[index];
    if (message?.role !== "assistant") continue;
    const meta = message?.metadata || {};
    if (meta.kind === "gate" || meta.join_c1) return message;
    return null;
  }
  return null;
}

/** Interprets live task, activity, plan, batch and evidence state for workbench views. */
export function createWorkbenchStatus({
  taskSession, workbenchTask,
  planStatusSnapshot, batchPayloadForTask, latestOpenGateMessage = () => latestAssistantGate(taskSession.messages),
}) {
  const taskActivities = taskSession.activities;

  function taskStopped(task = taskSession.task) {
    return task?.stopped === true;
  }

  function taskBusyAction(taskId = taskSession.taskId) {
    if (!taskId) return taskActivities.action(null);
    const localBusyAction = taskActivities.action(taskId);
    if (localBusyAction) return localBusyAction;
    if (taskId === taskSession.taskId) return taskServerBusyAction();
    if (taskId === taskSession.modelId) {
      return taskServerBusyAction(taskSession.model);
    }
    return null;
  }

  function taskServerBusyAction(task = taskSession.task) {
    const kind = task?.active_job_kind || "";
    if (kind === "agent") return "agent";
    if (kind === "plan") return "agent";
    // REL-1/UX-1: the V2 driver turn (JOIN/feature/modeling/strategy/vintage
    // conversation confirm) now runs inside a task job of kind "driver" so this
    // busy state is visible after a refresh or from any entry point, not just the
    // tab that sent the confirm — and it claims the same 1s progress polling as
    // every other long-running kind below.
    if (kind === "driver") return "agent";
    if (kind === "join") return "join";
    if (kind === "validation_batch") return "validation_batch";
    if (kind === "pipeline" || kind === "notebook") return "notebook";
    if (kind === "metrics") return "metrics";
    if (kind === "report") return "report";
    if (taskStopped(task)) return null;
    return null;
  }

  function selectedTaskIsBusy() {
    return Boolean(taskBusyAction());
  }

  function taskFailureActionStatusMessage(task = taskSession.task) {
    if (!task || !["failed", "review_required"].includes(task.status)) return "";
    if (task.status === "review_required") return "验证已完成，需复核报告。";
    if (task.status_message) return task.status_message;
    return "验证失败。";
  }

  function taskStoppedActionStatusMessage(task = taskSession.task) {
    if (!taskStopped(task)) return "";
    return "已停止当前动作，请问有什么指示？";
  }

  function taskFailedDuringScan(task = taskSession.task) {
    return task?.status === "failed" && normalizedFailureStage(task.failure_stage) === "scan";
  }

  function taskFailureWasRestartReclaim(task = taskSession.task) {
    return task?.status === "failed" && task?.failure_reason_code === "server_restart_while_running";
  }

  function normalizedFailureStage(stage) {
    const value = String(stage || "");
    return ["scan", "notebook", "metrics", "report"].includes(value) ? value : null;
  }

  function failureStageRank(stage) {
    return {
      scan: 0,
      notebook: 1,
      metrics: 2,
      report: 3,
    }[stage] ?? Number.POSITIVE_INFINITY;
  }

  function earliestFailureStage(...stages) {
    const normalizedStages = stages
      .map((stage) => normalizedFailureStage(stage))
      .filter(Boolean);
    if (normalizedStages.length === 0) return null;
    return normalizedStages.reduce((earliest, stage) => (
      failureStageRank(stage) < failureStageRank(earliest) ? stage : earliest
    ));
  }

  function notebookStepStageFailure() {
    if (notebookStepsForRail().some((step) => notebookStepTone(step?.status) === "failed")) {
      return "notebook";
    }
    if (metricStepsForRail().some((step) => notebookStepTone(step?.status) === "failed")) {
      return "metrics";
    }
    return null;
  }

  function taskFailureStage(task = taskSession.task) {
    if (!task || task.status !== "failed") return null;
    const structuredStage = normalizedFailureStage(task.failure_stage);
    return earliestFailureStage(structuredStage, notebookStepStageFailure());
  }

  function taskFailedDuringMetrics(task = taskSession.task) {
    return taskFailureStage(task) === "metrics";
  }

  function taskFailedDuringReport(task = taskSession.task) {
    return taskFailureStage(task) === "report";
  }

  function taskFailedDuringNotebook(task = taskSession.task) {
    return taskFailureStage(task) === "notebook";
  }

  function taskFailureActionStatusTitle(task = taskSession.task) {
    if (!task || !["failed", "review_required"].includes(task.status)) return "";
    if (task.status === "review_required") return "验证已完成，需复核报告。";
    const stage = taskFailureStage(task);
    if (stage === "scan") return "材料识别失败。";
    if (stage === "metrics") return "模型效果&稳定性验证失败。";
    if (stage === "report") return "报告输出失败。";
    if (stage === "notebook") {
      return usesPmmlScoringWorkflow(task) ? "PMML打分测试失败。" : "模型可复现性验证失败。";
    }
    return "任务执行失败。";
  }

  function taskStoppedActionStatusTitle(task = taskSession.task) {
    if (!taskStopped(task)) return "";
    return "已停止当前动作。";
  }

  function actionFailureStatusTitle(actionId) {
    switch (actionId) {
      case "agent":
        return "Agent 执行失败。";
      case "join":
        return "数据拼接失败。";
      case "scan":
        return "材料识别失败。";
      case "notebook":
        return usesPmmlScoringWorkflow() ? "PMML打分测试失败。" : "模型可复现性验证失败。";
      case "metrics":
        return "指标概览失败。";
      case "report":
        return "报告输出失败。";
      case "delete":
        return "任务删除失败。";
      default:
        return "操作失败。";
    }
  }

  function actionCancelledStatusTitle(actionId) {
    switch (actionId) {
      case "scan":
        return "材料扫描已停止。";
      case "notebook":
      case "cancelNotebook":
        return usesPmmlScoringWorkflow() ? "PMML打分测试已停止，可重新运行。" : "Notebook 已停止，可重新运行。";
      case "metrics":
      case "cancelMetrics":
        return "指标生成已停止，可重新生成。";
      case "report":
      case "cancelReport":
        return "报告生成已停止，可重新生成。";
      default:
        return "操作已停止。";
    }
  }

  function taskActionStatusSnapshot(task = taskSession.task) {
    if (!task) return { message: "", kind: "info", detail: "" };
    if (taskStopped(task)) {
      return { message: "已停止当前动作。", kind: "stopped", detail: "当前步骤已停止，可按需重新发起。" };
    }
    if (task.active_job_kind === "join") {
      return { message: "数据拼接进行中。", kind: "busy", detail: "当前步骤：执行数据拼接。" };
    }
    if (task.active_job_kind === "plan") {
      return { message: "计划执行进行中。", kind: "busy", detail: "当前步骤：执行已确认计划。" };
    }
    if (task.active_job_kind === "validation_batch") {
      // Batch 4: kind "info" (not "busy") so the pill resolves through the batch's
      // worst-first aggregation like the sidebar; an all-pending running batch
      // still reads 执行中 there.
      return {
        message: "批次模型验证进行中。",
        kind: "info",
        detail: "平台正在按顺序处理批次中的模型。",
      };
    }
    // REL-1/UX-1: V2 driver-turn task (data_join/feature_analysis/modeling/
    // strategy/vintage) job — these task types don't carry the V1.1 validation
    // task.status values the switch below keys on, so without this the busy pill
    // would go blank for the whole turn instead of showing "正在执行下一步…".
    if (task.active_job_kind === "driver") {
      return { message: "正在执行下一步…", kind: "busy", detail: "当前步骤：执行工作流任务。" };
    }
    const usesPlanWorkflow = taskUsesPlanRail(task);
    const workflowSnapshot = taskPlanWorkflowStatusSnapshot(task);
    if (workflowSnapshot) return workflowSnapshot;
    // Driver/portfolio task.status reuses the shared task record and can look
    // terminal after a setup/contract sub-stage. Until an authoritative plan or
    // workflow_status says `done`, never feed that value into the validation-only
    // switch below (which would claim the whole task/report is complete).
    if (usesPlanWorkflow) {
      return {
        message: "等待下一步确认。",
        kind: "info",
        detail: "请在中间信息流完成当前工作流输入或确认。",
      };
    }
    switch (task.status) {
      case "created":
        return { message: "任务已创建。", kind: "info", detail: "当前步骤：等待材料识别。" };
      case "scanned":
      case "configured":
        return {
          message: "材料识别完成。",
          kind: "success",
          detail: usesPmmlScoringWorkflow(task)
            ? "已完成：材料识别；下一步：PMML打分测试。"
            : "已完成：材料识别；下一步：模型可复现性验证。",
        };
      case "running":
        return {
          message: usesPmmlScoringWorkflow(task) ? "PMML打分测试进行中。" : "模型可复现性验证进行中。",
          kind: "busy",
          detail: usesPmmlScoringWorkflow(task) ? "当前步骤：PMML解析与全量评分。" : "当前步骤：执行 Notebook 与分数一致性验证。",
        };
      case "executed":
        return {
          message: usesPmmlScoringWorkflow(task) ? "PMML打分测试完成。" : "模型可复现性验证完成。",
          kind: "success",
          detail: usesPmmlScoringWorkflow(task)
            ? "已完成：PMML打分测试；下一步：模型效果、稳定性与压力测试。"
            : "已完成：模型可复现性验证；下一步：模型效果与稳定性验证。",
        };
      case "computing_metrics":
        return {
          message: "指标概览进行中。",
          kind: "busy",
          detail: "当前步骤：模型效果、稳定性与压力测试。",
        };
      case "writing_artifacts":
        // writing_artifacts is dual-meaning: backend flips here the moment
        // metrics finishes (idle, awaiting "生成 Word") and stays here while
        // the report job actually runs. Only the second case is in-progress.
        if (task.active_job_kind === "report") {
          return {
            message: "报告输出进行中。",
            kind: "busy",
            detail: "当前步骤：生成最终结论、Word报告与Excel分析。",
          };
        }
        return {
          message: "模型效果&稳定性验证完成。",
          kind: "success",
          detail: "已完成：模型效果、稳定性与压力测试；下一步：报告输出。",
        };
      case "succeeded":
        return {
          message: "验证完成。",
          kind: "success",
          detail: usesPmmlScoringWorkflow(task)
            ? "已完成：材料识别、PMML打分、模型验证与报告输出。"
            : "已完成：材料识别、可复现性验证、模型验证与报告输出。",
        };
      case "review_required":
        return {
          message: "验证完成，需人工复核。",
          kind: "review",
          detail: "已完成：全部验证与报告输出；当前：等待人工复核。",
        };
      default:
        // An unrecognised status still resolves to 状态未知 in the pill, as it
        // does in the sidebar and rail.
        return { message: task.status ? "状态未知。" : "", kind: "info", detail: task.status_message || "" };
    }
  }

  function taskPlanWorkflowStatusSnapshot(task) {
    if (taskUsesPlanRail(task)) {
      const planSnapshot = planStatusSnapshot(task?.id);
      if (planSnapshot) return planSnapshot;
    }
    return workflowStatusSnapshot(task?.workflow_status);
  }

  function taskStatusContext(task) {
    const usesPlanWorkflow = taskUsesPlanRail(task);
    const selected = Boolean(task?.id) && task.id === taskSession.taskId;
    const batchPayload = (id) => (
      id ? batchPayloadForTask(id) || null
        : null
    );
    // A batch parent aggregates its items (worst first): from the loaded batch
    // payload when it is the selected batch, otherwise from the task list's
    // batch_summary, so a row's dot does not change when it is clicked. The
    // projected child reads its own item, so the rail matches that model's chip.
    const batch = batchPayload(task?.id)
      || (task?.task_type === "validation_batch" && task.batch_summary ? task.batch_summary : null);
    const parentBatch = !batch && task?.id && task.id === taskSession.modelId
      ? batchPayload(taskSession.taskId)
      : null;
    return {
      usesPlanWorkflow,
      planStatus: taskPlanWorkflowStatusSnapshot(task),
      busy: Boolean(task?.id && taskBusyAction(task.id)),
      openGate: Boolean(
        usesPlanWorkflow && selected && latestOpenGateMessage(),
      ),
      batch,
      batchItem: parentBatch?.items?.find((item) => item.childTaskId === task.id) || null,
      batchStatus: parentBatch?.status || "",
    };
  }

  function taskResolvedStatus(task) {
    return resolveTaskStatus(task, taskStatusContext(task));
  }

  function taskStatusLabel(task) {
    return taskResolvedStatus(task).label;
  }

  function taskStatusTone(task) {
    return taskResolvedStatus(task).tone;
  }

  function taskStatusDot(task) {
    return taskResolvedStatus(task).dot;
  }

  function notebookReproducibilityComplete(task = taskSession.task) {
    return (
      notebookReproducibilityCompleteStatuses.has(task?.status || "") ||
      taskFailedDuringMetrics(task) ||
      taskFailedDuringReport(task) ||
      (taskFailureWasRestartReclaim(task) && workflowStageCompleteFromEvidence("notebook"))
    );
  }

  function metricOverviewComplete(task = taskSession.task) {
    return (
      metricOverviewCompleteStatuses.has(task?.status || "") ||
      taskFailedDuringReport(task) ||
      (taskFailureWasRestartReclaim(task) && workflowStageCompleteFromEvidence("metrics"))
    );
  }

  function workflowIndex(status, task = taskSession.task) {
    if (!taskSession.taskId && !task?.id) return -1;
    if (taskFailedDuringScan(task)) return 0;
    if (taskFailedDuringMetrics(task)) return 2;
    if (taskFailedDuringReport(task)) return 3;
    if (status === "succeeded" || status === "review_required") return 3;
    if (status === "writing_artifacts") return 3;
    if (status === "computing_metrics" || status === "executed") return 2;
    if (status === "running" || status === "failed" || status === "scanned" || status === "configured") return 1;
    return 0;
  }

  function taskFailureStepId(task = taskSession.task) {
    return taskFailureStage(task);
  }

  function taskRunningStepId(status = taskSession.task?.status, taskId = taskSession.taskId) {
    const selectedBusyAction = taskBusyAction(taskId);
    if (selectedBusyAction === "scan") return "scan";
    if (selectedBusyAction === "notebook" || selectedBusyAction === "cancelNotebook") return "notebook";
    if (selectedBusyAction === "metrics" || selectedBusyAction === "cancelMetrics") return "metrics";
    if (selectedBusyAction === "report" || selectedBusyAction === "cancelReport") return "report";
    if (status === "running") return "notebook";
    if (status === "computing_metrics") return "metrics";
    return null;
  }

  function recommendedAction() {
    if (!taskSession.taskId || selectedTaskIsBusy()) return null;
    const status = taskSession.task?.status;
    if (status === "created" || taskFailedDuringScan(taskSession.task)) return "scan";
    if (taskFailedDuringMetrics(taskSession.task)) return "metrics";
    if (taskFailedDuringReport(taskSession.task)) return "report";
    if (taskFailedDuringNotebook(taskSession.task)) return "notebook";
    if (status === "scanned" || status === "configured") {
      return "notebook";
    }
    if (status === "executed") return "metrics";
    if (status === "writing_artifacts") return "report";
    return null;
  }

  function canRunStepAction(actionId) {
    if (!taskSession.taskId) return false;
    const status = taskSession.task?.status;
    if (actionId === "notebook" && status === "running") return true;
    switch (actionId) {
      case "scan":
        return ["created", "scanned", "failed", "executed", "writing_artifacts", "succeeded", "review_required"].includes(status);
      case "notebook":
        if (taskFailedDuringScan(taskSession.task)) return false;
        return ["scanned", "configured", "executed", "writing_artifacts", "succeeded", "review_required"].includes(status) || taskFailedDuringNotebook(taskSession.task);
      case "metrics":
        return status === "executed" || taskFailedDuringMetrics(taskSession.task);
      case "report":
        return ["writing_artifacts", "review_required"].includes(status) || taskFailedDuringReport(taskSession.task);
      default:
        return false;
    }
  }

  function notebookStepTone(status) {
    const value = String(status || "").toLowerCase();
    if (["success", "succeeded", "done", "completed", "passed"].includes(value)) return "succeeded";
    if (taskStopped(taskSession.task) && ["running", "executing", "active"].includes(value)) return "stopped";
    if (["running", "executing", "active"].includes(value)) return "running";
    if (["failed", "error", "exception"].includes(value)) return "failed";
    return "pending";
  }

  function notebookStepStartedOrFinished(step) {
    const tone = notebookStepTone(step?.status);
    return tone !== "pending" || Boolean(step?.started_at || step?.ended_at);
  }

  function notebookStepToneForRail(step, parentStatus = "", nextStep = null) {
    const tone = notebookStepTone(step?.status);
    if (parentStatus === "succeeded" && tone === "running") return "succeeded";
    if (tone === "running" && notebookStepStartedOrFinished(nextStep)) return "succeeded";
    return tone;
  }

  function workflowStageCompleteFromEvidence(stepId) {
    if (stepId === "scan") return taskSession.panels.notebook.steps.length > 0;
    const stageSteps = stepId === "notebook"
      ? notebookStepsForRail()
      : stepId === "metrics"
        ? metricStepsForRail()
        : [];
    return stageSteps.length > 0 && stageSteps.every((step) => notebookStepTone(step.status) === "succeeded");
  }

  function stepWorkflowStage(step) {
    const id = String(step?.id || "");
    if (id.startsWith("system-metrics-")) return "metrics";
    return "notebook";
  }

  function notebookStepsForRail() {
    const pmmlWorkflow = usesPmmlScoringWorkflow();
    if (pmmlWorkflow) {
      return taskSession.panels.notebook.steps.filter((step) => {
        const id = String(step?.id || "");
        return id.startsWith("system-repro-");
      });
    }
    return taskSession.panels.notebook.steps.filter((step) => stepWorkflowStage(step) === "notebook");
  }

  function metricStepsForRail() {
    return taskSession.panels.notebook.steps.filter((step) => stepWorkflowStage(step) === "metrics");
  }

  function usesPmmlScoringWorkflow(task = workbenchTask()) {
    return Number(task?.validation_workflow_version) === 2;
  }

  function workflowStepStatus(index, activeIndex, task = taskSession.task) {
    if (!taskSession.taskId && !task?.id) return "pending";
    const status = task?.status || "";
    const step = workflowSteps[index];
    const runningStepId = taskRunningStepId(status, task?.id);
    if (runningStepId && step.id === runningStepId) return "running";
    if (taskFailureWasRestartReclaim(task) && workflowStageCompleteFromEvidence(step.id)) return "succeeded";
    const failedStepId = taskFailureStepId(task);
    if (failedStepId) {
      const failedIndex = workflowSteps.findIndex((candidate) => candidate.id === failedStepId);
      if (step.id === failedStepId) return "failed";
      if (failedIndex >= 0) return index < failedIndex ? "succeeded" : "pending";
    }
    // A user-stopped task parks the step it stopped on (D16: 已停止 on the rail
    // as in the title), instead of showing it as an untouched pending step.
    if (index === activeIndex && taskStopped(task)) return "stopped";
    // D6: the step the platform waits for the user to start (待继续) carries the
    // review state, so the rail shows the 等你 face on it as the title does.
    const waitsOnUser = taskResolvedStatus(task)?.key === "awaiting_next";
    const nextOrPending = (nextIndex) => (index === nextIndex && waitsOnUser ? "review" : "pending");
    if (status === "created") return "pending";
    if (status === "scanned" || status === "configured") {
      return index < 1 ? "succeeded" : nextOrPending(1);
    }
    if (status === "running") {
      return index < 1 ? "succeeded" : index === 1 ? "running" : "pending";
    }
    if (status === "executed") {
      return index < 2 ? "succeeded" : nextOrPending(2);
    }
    if (status === "computing_metrics") {
      return index < 2 ? "succeeded" : index === 2 ? "running" : "pending";
    }
    if (status === "writing_artifacts") {
      return index < 3 ? "succeeded" : index === 3 && taskServerBusyAction(task) === "report" ? "running" : nextOrPending(3);
    }
    if (status === "review_required") return "succeeded";
    if (status === "succeeded") return "succeeded";
    return "pending";
  }

  // 接着做 progress: a validation task's rail is its status-driven workflowSteps;
  // other tasks carry their latest plan's current step (task.current_step).
  function homeTaskCurrentStep(task) {
    if (isValidationBatchTask(task)) return null;
    if (task?.task_type === "validation") {
      const index = workflowIndex(task.status, task);
      const step = workflowSteps[index];
      return step ? { number: index + 1, title: workflowStepForTask(step, task).title } : null;
    }
    return task?.current_step || null;
  }

  function workflowStepForTask(step, task = taskSession.task) {
    if (!usesPmmlScoringWorkflow(task)) return step;
    if (step.id === "notebook") {
      return {
        ...step,
        title: "PMML打分测试",
        hint: "PMML全量评分",
      };
    }
    if (step.id === "metrics") {
      return {
        ...step,
        title: "模型效果&稳定性验证",
        hint: "效果、稳定性与模型压力测试",
      };
    }
    if (step.id === "report") {
      return {
        ...step,
        hint: "Word验证报告",
      };
    }
    return step;
  }

  function workflowStepperSignature(task) {
    if (!task) return "empty";
    return signatureFromParts([
      task.id || "",
      task.status || "",
      task.failure_stage || "",
      taskFailureStage(task) || "",
      task.status_message || "",
      task.active_job_kind || "",
      task.validation_workflow_version || 0,
      task.report_available ? 1 : 0,
      taskStopped(task) ? 1 : 0,
      taskBusyAction(task.id) || "",
      stepFingerprint(notebookStepsForRail()),
      stepFingerprint(metricStepsForRail()),
      // The PMML run button waits for confirmed fields (stepActionBlockedReason).
      taskSession.panels.contract.taskId === task.id ? taskSession.panels.contract.value?.status || "" : "",
    ]);
  }

  return {
    latestOpenGateMessage,
    usesPmmlScoringWorkflow,
    stepWorkflowStage,
    notebookStepsForRail,
    metricStepsForRail,
    taskStopped,
    taskBusyAction,
    taskServerBusyAction,
    selectedTaskIsBusy,
    taskFailureActionStatusMessage,
    taskStoppedActionStatusMessage,
    taskFailureWasRestartReclaim,
    taskFailureStage,
    taskFailedDuringNotebook,
    taskFailureActionStatusTitle,
    taskStoppedActionStatusTitle,
    actionFailureStatusTitle,
    actionCancelledStatusTitle,
    taskActionStatusSnapshot,
    taskPlanWorkflowStatusSnapshot,
    taskStatusContext,
    taskResolvedStatus,
    taskStatusLabel,
    taskStatusTone,
    taskStatusDot,
    notebookReproducibilityComplete,
    metricOverviewComplete,
    homeTaskCurrentStep,
    workflowStepForTask,
    workflowStepperSignature,
    workflowStepStatus,
    workflowIndex,
    taskFailureStepId,
    taskRunningStepId,
    recommendedAction,
    canRunStepAction,
    notebookStepTone,
    notebookStepToneForRail,
    workflowStageCompleteFromEvidence,
  };
}
