// @ts-check
/** @typedef {{id: string, task_type?: string, run_mode?: string}} Task */
/** @typedef {{taskType?: string, text?: string, analysis?: string}} HomeDraft */

/**
 * @param {{
 *   $: (id: string) => any,
 *   taskSession: {readonly taskId: string | null},
 *   taskTypeDefinition: (type?: string) => {initialGoal?: string},
 *   createTaskDialog: {activeTaskType(): string, prefillTaskDialog(draft: HomeDraft, options?: {show: boolean}): void},
 *   createTaskAndScan: (options: {firstMessage?: string, onCreated?: () => void}) => Promise<unknown>,
 *   autoGrowComposerInput: () => void, updateAgentSendDisabled: () => void,
 *   runAction: (action: () => unknown, options: object) => Promise<void>, startAgentValidation: () => unknown,
 *   workbenchTaskId: () => string | null, setActionStatus: (message: string, kind: string, detail: string) => void,
 *   renderAll: () => void,
 * }} dependencies
 */
export function createHomeTaskLaunch({
  $, taskSession, taskTypeDefinition, createTaskDialog, createTaskAndScan,
  autoGrowComposerInput, updateAgentSendDisabled, runAction, startAgentValidation, workbenchTaskId, setActionStatus, renderAll,
}) {
  /** @type {HomeDraft | null} */
  let homeAdvancedDraft = null;

  // "创建并开始" is the user's explicit go-ahead, so the first Agent message leads
  // with the workflow's own start command (the governed router never creates a
  // plan from a bare goal) and carries the home sentence as the goal. Validation
  // sends the bare command: its start check rejects any question form and the
  // run takes no free-text goal. Vintage has no start command; its first
  // question is what to analyse, which the sentence answers.
  /** @param {Task} task @param {string} sentence */
  function homeFirstAgentMessage(task, sentence) {
    const goal = String(sentence || "").trim();
    if (!goal) return "";
    const command = taskTypeDefinition(task?.task_type).initialGoal || "";
    if (!command) return goal;
    if (task?.task_type === "validation" || goal === command) return command;
    return `${command}。我的目标：${goal}`;
  }

  // Sent through the normal Agent send path (same busy, model and error rules).
  // Not awaited: the turn can run for minutes and must not hold the create lock;
  // startAgentValidation reads the composer before its first await.
  /** @param {Task} task @param {string} firstMessage */
  async function sendFirstAgentMessage(task, firstMessage) {
    const content = homeFirstAgentMessage(task, firstMessage);
    const input = $("agentComposerInput");
    const manualRiskIntake = task?.run_mode === "manual" && task?.task_type === "vintage";
    if (!content || !input || taskSession.taskId !== task?.id) return false;
    if (task.run_mode !== "agent" && !manualRiskIntake) return false;
    input.value = content;
    autoGrowComposerInput();
    updateAgentSendDisabled();
    void runAction(startAgentValidation, {
      actionId: "agent", busyText: "Agent 正在处理...", taskId: workbenchTaskId(),
    });
    return true;
  }

  // The risk intake takes the chosen analysis command, not free text.
  /** @param {HomeDraft} draft */
  function homeDraftFirstMessage(draft) {
    return draft?.taskType === "vintage" ? draft.analysis || "" : draft?.text || "";
  }

  /** @param {Error} error */
  function reportStartError(error) {
    setActionStatus("任务已创建，但后续步骤失败。", "error", error?.message || "操作失败");
  }

  // Resolves as soon as the task exists; the rest of the start (material
  // selection, scan, first Agent message) carries on on the task itself, and
  // its failures are reported there.
  /** @param {HomeDraft} draft */
  function createTaskFromHome(draft) {
    createTaskDialog.prefillTaskDialog(draft);
    return new Promise((resolve, reject) => {
      let created = false;
      createTaskAndScan({
        firstMessage: homeDraftFirstMessage(draft),
        onCreated: () => {
          created = true;
          resolve(true);
        },
      }).then(() => {
        if (created) return;
        // The dialog's own checks stay the contract; show their message on the card.
        const message = $("statusMessage")?.textContent?.trim();
        reject(new Error(message ? `${message}可以在「高级设置」里补充。` : "没有创建任务，请检查后重试。"));
      }).catch((error) => {
        if (!created) {
          reject(error);
          return;
        }
        reportStartError(error);
        renderAll();
      });
    });
  }

  /** @param {HomeDraft} draft */
  function openHomeAdvancedSettings(draft) {
    createTaskDialog.prefillTaskDialog(draft, { show: true });
    homeAdvancedDraft = draft;
  }

  // Create from the dialog; when it was opened from the home card for the same
  // task type, the home sentence still becomes the first Agent message.
  function createTaskFromDialog() {
    const draft = homeAdvancedDraft;
    const sameType = draft && ($("taskType")?.value || createTaskDialog.activeTaskType()) === draft.taskType;
    return createTaskAndScan(sameType ? { firstMessage: homeDraftFirstMessage(draft) } : {});
  }

  function bind() {
    $("taskDialog").addEventListener("close", () => { homeAdvancedDraft = null; });
  }

  return { createTaskFromHome, openHomeAdvancedSettings, createTaskFromDialog, sendFirstAgentMessage, reportStartError, bind };
}
