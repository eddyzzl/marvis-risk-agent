// @ts-check
import { claimProgressPoll, releaseProgressPoll } from "./polling.js";
import { isValidationBatchTask, usesAgentValidationWorkbench } from "./validation-batch.js";

/** @typedef {{id?: string, status?: string, task_type?: string, active_job_kind?: string | null}} Task */
/** @typedef {{cancelled: boolean, background: boolean, promise: Promise<Task | null> | null}} PollState */
/**
 * @param {{
 *   taskSession: {task: Task | null, taskId: string | null, modelId: string | null, model: Task | null,
 *     requests: ReturnType<typeof import("./task-request-scope.js").createTaskRequestScope>},
 *   progressPolls: Map<string, PollState>, terminalTaskStatuses: Set<string>, taskServerBusyAction: (task: Task | null) => unknown,
 *   isWorkbenchTaskId: (id: string) => boolean, pollScheduler: {wait(delay: number): Promise<unknown>},
 *   pulseDelayForTask: (id: string) => number, refreshTaskPulse: (id: string) => Promise<Task | null>,
 *   setActionStatus: (message: string, kind: string) => void, setTaskFailureActionStatus: (task: Task) => void,
 *   strategyCandidateLabController: {refresh(id: string, options: {silent: boolean}): Promise<unknown>},
 * }} options
 */
export function createValidationProgress({
  taskSession, progressPolls, terminalTaskStatuses, taskServerBusyAction, isWorkbenchTaskId, pollScheduler,
  pulseDelayForTask, refreshTaskPulse, setActionStatus, setTaskFailureActionStatus, strategyCandidateLabController,
}) {
  const taskRequests = taskSession.requests;

  function ensureActiveTaskProgressPolling(task = taskSession.task) {
    if (usesAgentValidationWorkbench(task)) {
      const childId = taskSession.modelId;
      const child = taskSession.model;
      if (!childId || !taskServerBusyAction(child)) return;
      if (progressPolls.has(childId)) return;
      pollValidationProgress(terminalTaskStatuses, childId, { background: true }).catch(() => null);
      return;
    }
    if (isValidationBatchTask(task)) return;
    const taskId = task?.id || taskSession.taskId;
    if (!taskId || !taskServerBusyAction(task)) return;
    if (progressPolls.has(taskId)) return;
    pollValidationProgress(terminalTaskStatuses, taskId, { background: true }).catch(() => null);
  }

  /** @param {string} taskId @param {Task} task */
  async function refreshStrategyCandidateLabAfterSettled(taskId, task) {
    if (
      taskSession.taskId !== taskId
      || task?.task_type !== "strategy"
    ) {
      return;
    }
    try {
      await strategyCandidateLabController.refresh(taskId, { silent: true });
    } catch (_error) {
      // Candidate evidence is secondary to the main job lifecycle. A projection
      // refresh failure must not keep a completed Agent task inside the poller.
    }
  }

  /**
   * @param {Set<string>} doneStatuses @param {string | null} taskId
   * @param {{stopping?: boolean, background?: boolean, settleWhenServerIdle?: boolean}} options
   * @returns {Promise<Task | null>}
   */
  async function pollValidationProgress(
    doneStatuses = terminalTaskStatuses,
    taskId = taskSession.taskId,
    { stopping = false, background = false, settleWhenServerIdle = false } = {},
  ) {
    if (!taskId) return null;
    const claim = claimProgressPoll(progressPolls, taskId, { background });
    if (!claim.claimed) return claim.existing.promise;
    const pollState = /** @type {PollState} */ (claim.pollState);
    const promise = (async () => {
      const startedAt = Date.now();
      const timeoutMs = 1000 * 60 * 60;
      while (true) {
        if (pollState.cancelled || !isWorkbenchTaskId(taskId)) return null;
        await pollScheduler.wait(pulseDelayForTask(taskId));
        if (pollState.cancelled || !isWorkbenchTaskId(taskId)) return null;
        const selection = taskRequests.capture({ operation: "agent" });
        let polledTask;
        try {
          polledTask = await refreshTaskPulse(taskId);
        } catch (_) {
          if (Date.now() - startedAt <= timeoutMs) continue;
          return null;
        }
        if (!polledTask) return null;

        const status = polledTask.status || "";
        const serverBusyAction = taskServerBusyAction(polledTask);
        const stopped = stopping && !serverBusyAction;
        const settledOnServerIdle = settleWhenServerIdle && !serverBusyAction;
        const reachedTerminalStatus = doneStatuses.has(status) && !serverBusyAction;
        if (stopping && !serverBusyAction) {
          if (taskRequests.current(selection) && isWorkbenchTaskId(taskId) && !background) {
            setActionStatus("Agent 已停止，可根据当前阶段结果重新发起或继续下一步。", "stopped");
          }
        }
        // Agent-stage exceptions may occur before a deterministic stage updates
        // the task status (for example while constructing the scan contract).
        // The job lease is the authoritative liveness signal in that gap: once
        // it is gone, return control to the composer instead of polling the stale
        // pre-stage status for an hour.
        if (!stopped && !settledOnServerIdle && reachedTerminalStatus) {
          if (taskRequests.current(selection) && isWorkbenchTaskId(taskId) && !background) {
            if (status === "failed" || status === "review_required") {
              setTaskFailureActionStatus(polledTask);
            } else {
              setActionStatus("验证完成。", "success");
            }
          }
        }
        if (stopped || settledOnServerIdle || reachedTerminalStatus) {
          await refreshStrategyCandidateLabAfterSettled(taskId, polledTask);
          return polledTask;
        }

        // Status copy for in-flight polling is owned by taskActionStatusSnapshot()
        // via renderCurrentTask(); writing here too would alternate the pill text
        // between two sources every second.

        if (Date.now() - startedAt > timeoutMs) {
          if (taskRequests.current(selection) && isWorkbenchTaskId(taskId) && !background) {
            setActionStatus("验证仍在后台运行，请稍后刷新查看结果。", "error");
          }
          return polledTask;
        }
      }
    })().finally(() => releaseProgressPoll(progressPolls, taskId, pollState));
    pollState.promise = promise;
    return promise;
  }

  /** @param {string} taskId */
  function settleCandidateLabSubmission(taskId) {
    return pollValidationProgress(terminalTaskStatuses, taskId, { settleWhenServerIdle: true });
  }

  return { ensureActiveTaskProgressPolling, pollValidationProgress, settleCandidateLabSubmission };
}
