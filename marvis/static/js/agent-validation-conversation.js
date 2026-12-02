// @ts-check
import { agentMessageIsAdvanceIntent } from "./agent-conversation-view.js";
import { sendAgentMessage, agentMessageTimeoutMs } from "./agent-message-submission.js";

/** @typedef {{id:string, status?:string, stopped?:boolean, run_mode?:string}} Task */
/** @typedef {ReturnType<typeof import('./task-session.js').createTaskSession>} TaskSession */
/** @typedef {HTMLInputElement | HTMLButtonElement | HTMLTextAreaElement} Control */
/**
 * Runs user and platform validation requests against their captured workbench selection.
 * @param {{
 *   $: (id:string) => Control, api: typeof import('./api.js').api,
 *   taskSession: TaskSession, taskRequests: TaskSession['requests'],
 *   llmSettingsController: {settings:object}, reportDraftState: {get:(id:string)=>unknown, save:(id:string)=>Promise<unknown>},
 *   materialBindingDialog: {ensureMaterialSelection:(task:Task, options:{force:boolean})=>Promise<Task | null>},
 *   findTaskInCache:(id:string)=>Task | null, workbenchTask:()=>Task | null, workbenchTaskId:()=>string,
 *   isWorkbenchTaskId:(id:string)=>boolean, setSelectedTask:(task:Task)=>void, rememberSelectedTaskId:(id:string)=>void,
 *   refreshTasks:()=>Promise<unknown>, reloadDataWorkspace:(id:string, options:{silent:boolean})=>Promise<unknown>,
 *   loadReportFields:(id:string)=>Promise<unknown>, loadAgentMessages:(id:string)=>Promise<unknown>,
 *   selectedTaskIsRiskAnalysisAgent:()=>boolean, selectedTaskNeedsManualRiskIntake:()=>boolean,
 *   selectedTaskNeedsDeterministicPortfolioTurn:()=>boolean, agentModelUnavailableMessage:()=>string,
 *   agentModelConfigurationErrorMessage:(error:unknown)=>string, showAgentModelGuidance:(message:string)=>boolean, claimBusy:(action:string,message:string,id:string,operation:string)=>unknown,
 *   releaseBusy:(claim:unknown)=>void, taskBusyAction:(id:string)=>unknown, agentSendIsStopMode:()=>boolean,
 *   autoGrowComposerInput:()=>void, updateAgentSendDisabled:()=>void,
 *   runAction:(action:()=>Promise<unknown>, options:{actionId:string,busyText:string,taskId?:string})=>unknown,
 *   setActionStatus:(message:string,tone:string,detail?:string)=>void, setAgentComposerNotice:(message:string,tone?:string)=>void,
 *   onOptimisticMessagesChanged:()=>void,
 *   agentEffort:()=>string, agentAcceptanceModeValue:()=>string,
 *   pollAgentMessagesUntilSettled:(id:string, pending:Promise<unknown>, options?:{preserveOptimistic:boolean})=>Promise<unknown>,
 *   renderAgentConversation:()=>void, uploadDataset:(id:string,file:File,options:{role:string})=>Promise<unknown>,
 *   requireTaskId:(id:string | null,name:string)=>string, invalidateAgentBatchAutoRun:()=>void,
 *   agentComposerStopIntent:(content:string)=>boolean,
 *   pollValidationProgress:(states:Set<string>,id:string,options:{stopping:boolean,settleWhenServerIdle:boolean})=>Promise<Task | null>,
 *   setTaskFailureActionStatus:(task:Task | null)=>void
 * }} options
 */
export function createAgentValidationConversation({
  $, api, taskSession, taskRequests, llmSettingsController, reportDraftState, materialBindingDialog,
  findTaskInCache, workbenchTask, workbenchTaskId, isWorkbenchTaskId, setSelectedTask,
  rememberSelectedTaskId, refreshTasks, reloadDataWorkspace, loadReportFields, loadAgentMessages,
  selectedTaskIsRiskAnalysisAgent, selectedTaskNeedsManualRiskIntake, selectedTaskNeedsDeterministicPortfolioTurn,
  agentModelUnavailableMessage, agentModelConfigurationErrorMessage, showAgentModelGuidance, claimBusy, releaseBusy, taskBusyAction,
  agentSendIsStopMode, autoGrowComposerInput, updateAgentSendDisabled, runAction, setActionStatus,
  setAgentComposerNotice, onOptimisticMessagesChanged, agentEffort, agentAcceptanceModeValue, pollAgentMessagesUntilSettled,
  renderAgentConversation, uploadDataset, requireTaskId, invalidateAgentBatchAutoRun, agentComposerStopIntent,
  pollValidationProgress, setTaskFailureActionStatus,
}) {
  /** @param {string} content */
  function appendOptimisticAgentUserMessage(content, modelId = "") {
    /** @type {{optimistic:boolean, model_id?:string, intent?:string, streaming?:boolean}} */
    const metadata = { optimistic: true };
    if (modelId) metadata.model_id = modelId;
    if (agentMessageIsAdvanceIntent({ role: "user", stage: "chat", content, metadata })) {
      metadata.intent = "advance";
    }
    const message = {
      id: `optimistic-${Date.now()}-${Math.random().toString(36).slice(2)}`,
      role: "user",
      stage: "chat",
      content,
      metadata,
    };
    taskSession.appendMessages(taskRequests.capture(), [message]);
    onOptimisticMessagesChanged();
    return message;
  }

  function appendOptimisticAgentThinkingMessage(modelId = "") {
    /** @type {{optimistic:boolean, model_id?:string, intent?:string, streaming?:boolean}} */
    const metadata = { optimistic: true, streaming: true };
    if (modelId) metadata.model_id = modelId;
    const message = {
      id: `optimistic-thinking-${Date.now()}-${Math.random().toString(36).slice(2)}`,
      role: "assistant",
      stage: "chat",
      content: "",
      metadata,
    };
    taskSession.appendMessages(taskRequests.capture(), [message]);
    onOptimisticMessagesChanged();
    return message;
  }

  /** @param {string} messageId */
  function removeOptimisticAgentMessage(messageId) {
    if (!messageId) return;
    taskSession.removeMessage(taskRequests.capture(), messageId);
    onOptimisticMessagesChanged();
  }

  /** @param {string} taskId */
  async function handleAgentMaterialSelectionRequest(taskId) {
    const selection = taskRequests.capture({ operation: "agent" });
    const task = findTaskInCache(taskId) || (taskSession.taskId === taskId ? taskSession.task : null);
    if (!task) {
      setActionStatus("无法打开材料选择。", "error", "请刷新任务后重试。");
      return false;
    }
    const selectedMaterialsTask = await materialBindingDialog.ensureMaterialSelection(task, { force: true });
    if (!taskRequests.current(selection)) return false;
    if (!selectedMaterialsTask) {
      setActionStatus("等待选择验证材料。", "info", "完成材料选择后请重新扫描材料。");
      return false;
    }
    setSelectedTask(selectedMaterialsTask);
    rememberSelectedTaskId(selectedMaterialsTask.id);
    const resumeSelection = taskRequests.capture({ operation: "agent" });
    await refreshTasks();
    await reloadDataWorkspace(taskId, { silent: true });
    if (taskRequests.current(resumeSelection) && taskSession.taskId === taskId) {
      if ((selectedMaterialsTask.run_mode || task.run_mode) === "agent") {
        setActionStatus("材料选择已保存，正在重新扫描。", "info");
        continueAgentAfterMaterialSelection(taskId, resumeSelection);
      } else {
        setActionStatus("材料选择已保存。", "success", "下一步：请重新扫描材料。");
      }
    }
    return true;
  }

  // Saving new materials is the go-ahead to rescan (eval round 1: the Agent
  // said "保存后再重新扫描", then nothing happened until the user typed 继续).
  // Sent like a quick reply once the Agent request that opened the dialog has
  // released its busy claim.
  /** @param {string} taskId @param {ReturnType<TaskSession["requests"]["capture"]>} selection */
  function continueAgentAfterMaterialSelection(taskId, selection, attempt = 0) {
    setTimeout(() => {
      if (!taskRequests.current(selection) || taskSession.taskId !== taskId) return;
      if (taskBusyAction(taskId) || agentSendIsStopMode()) {
        if (attempt < 50) continueAgentAfterMaterialSelection(taskId, selection, attempt + 1);
        return;
      }
      const input = $("agentComposerInput");
      if (!input) return;
      input.value = "继续验证";
      autoGrowComposerInput();
      updateAgentSendDisabled();
      runAction(startAgentValidation, {
        actionId: "agent",
        busyText: "Agent 正在处理...",
        taskId: workbenchTaskId(),
      });
    }, attempt ? 120 : 0);
  }

  async function startAgentValidation() {
    const taskId = workbenchTaskId();
    if (!taskId) return;
    const input = $("agentComposerInput");
    const originalValue = input.value;
    const content = input.value.trim();
    if (!content) {
      setActionStatus("请输入要交给 Agent 的任务。", "error");
      return;
    }
    // Agent mode is manual operation delegated to an LLM and therefore requires a
    // configured model. Manual risk intake is the one deterministic exception: the
    // existing risk state machine parses the operator's explicit analysis type and
    // material contract without invoking an LLM.
    const deterministicRiskIntake = selectedTaskNeedsManualRiskIntake();
    const deterministicPortfolioTurn = deterministicRiskIntake
      ? false
      : selectedTaskNeedsDeterministicPortfolioTurn();
    const deterministicTurn = deterministicRiskIntake || deterministicPortfolioTurn;
    if (!deterministicTurn) {
      const unavailableModelMessage = agentModelUnavailableMessage();
      if (showAgentModelGuidance(unavailableModelMessage)) return;
    }
    const busy = claimBusy("agent", "Agent 正在处理...", taskId, "agent:request");
    if (!busy) return;
    try {
      const selection = taskRequests.advance("agent");
      taskRequests.advance("plan");
      setAgentComposerNotice("");
      const modelId = deterministicTurn ? "" : ($("agentModelSelect")?.value || "");
      input.value = "";
      autoGrowComposerInput();
      updateAgentSendDisabled();
      const optimisticMessage = appendOptimisticAgentUserMessage(content, modelId);
      const optimisticThinkingMessage = appendOptimisticAgentThinkingMessage(modelId);
      const request = taskSession.beginAgentRequest(taskId);
      /** @type {{content: string, model_id?: string | null, effort?: string, acceptance_mode?: string}} */
      const requestBody = { content };
      if (!deterministicTurn) {
        requestBody.model_id = modelId || null;
        requestBody.effort = agentEffort();
        requestBody.acceptance_mode = agentAcceptanceModeValue();
      }
      let result;
      try {
        // A revision or chat confirmation must see the latest local edits, even
        // when sent before the autosave delay or after a previous save failed.
        if (reportDraftState.get(taskId)) await reportDraftState.save(taskId);
        const requestPromise = sendAgentMessage(api, taskId, requestBody, { signal: request.signal, timeoutMs: agentMessageTimeoutMs(llmSettingsController.settings, requestBody) });
        const streamPollPromise = pollAgentMessagesUntilSettled(taskId, requestPromise, { preserveOptimistic: true });
        result = await requestPromise;
        await streamPollPromise;
      } catch (error) {
        if (!taskRequests.current(selection)) return;
        removeOptimisticAgentMessage(optimisticMessage.id);
        removeOptimisticAgentMessage(optimisticThinkingMessage.id);
        if (/** @type {Error | null} */ (error)?.name === "AbortError") {
          autoGrowComposerInput();
          updateAgentSendDisabled();
          setActionStatus("已停止当前动作，请问有什么指示？", "stopped");
          return;
        }
        input.value = originalValue;
        autoGrowComposerInput();
        updateAgentSendDisabled();
        if (showAgentModelGuidance(agentModelConfigurationErrorMessage(error))) return;
        throw error;
      } finally {
        taskSession.finishAgentRequest(request);
      }
      if (!taskRequests.current(selection)) return result;
      taskRequests.advance("plan");
      taskSession.replaceMessages(selection, result.messages, taskId);
      renderAgentConversation();
      if (result.status === "cancel_requested") {
        await waitForAgentValidation(taskId, { stopping: true });
        return;
      }
      if (
        result.status === "awaiting_material_selection"
        || result.ui_action?.type === "select_validation_materials"
      ) {
        await handleAgentMaterialSelectionRequest(taskId);
        return;
      }
      if (result.status !== "accepted") return;
      await waitForAgentValidation(taskId);
    } finally {
      releaseBusy(busy);
    }
  }

  /** @param {ArrayLike<File> | null} files */
  async function uploadRiskAnalysisMaterials(files) {
    const taskId = requireTaskId(taskSession.taskId, "上传风险分析材料");
    const selection = taskRequests.capture();
    if (
      !selectedTaskIsRiskAnalysisAgent()
      && !selectedTaskNeedsManualRiskIntake()
    ) {
      throw new Error("当前任务不支持风险分析材料上传。");
    }
    const selectedFiles = Array.from(files || []);
    if (!selectedFiles.length) return;
    const uploadButton = $("riskMaterialUploadButton");
    if (uploadButton) uploadButton.disabled = true;
    setAgentComposerNotice(`正在上传 ${selectedFiles.length} 个材料文件...`);
    try {
      for (const file of selectedFiles) {
        await uploadDataset(taskId, file, { role: "sample" });
      }
      await reloadDataWorkspace(taskId, { silent: true });
      if (!taskRequests.current(selection)) return;
      const names = selectedFiles.map((file) => file.name).join("、");
      const input = $("agentComposerInput");
      input.value = `已上传材料：${names}。请检查表结构和字段是否满足要求，并继续分析。`;
      autoGrowComposerInput();
      updateAgentSendDisabled();
      setAgentComposerNotice(`已上传 ${selectedFiles.length} 个文件，正在校验字段...`);
      await startAgentValidation();
    } finally {
      if (taskRequests.current(selection)) {
        if (uploadButton) uploadButton.disabled = false;
        const picker = $("riskMaterialUploadInput");
        if (picker) picker.value = "";
      }
    }
  }

  async function dispatchDriverStart(taskId = taskSession.taskId) {
    const normalizedTaskId = requireTaskId(taskId || taskSession.taskId, "启动");
    const busy = claimBusy("agent", "正在初始化任务...", normalizedTaskId, "agent:request");
    if (!busy) return;
    try {
      const selection = taskRequests.advance("agent");
      taskRequests.advance("plan");
      const result = await api(`/api/tasks/${normalizedTaskId}/agent/start`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (!taskRequests.current(selection) || !isWorkbenchTaskId(normalizedTaskId)) return result;
      taskRequests.advance("plan");
      taskSession.replaceMessages(selection, result.messages, taskId);
      renderAgentConversation();
      await reloadDataWorkspace(normalizedTaskId, { silent: true });
    } finally {
      releaseBusy(busy);
    }
  }

  async function dispatchAgentValidation(taskId = taskSession.taskId) {
    const normalizedTaskId = requireTaskId(taskId || taskSession.taskId, "Agent 初始化");
    const busy = claimBusy("agent", "Agent 正在初始化...", normalizedTaskId, "agent:request");
    if (!busy) return;
    try {
      const selection = taskRequests.advance("agent");
      taskRequests.advance("plan");
      const modelId = $("agentModelSelect").value || "";
      const result = await api(`/api/tasks/${normalizedTaskId}/agent/start`, {
        method: "POST",
        body: JSON.stringify({
          model_id: modelId || null,
          effort: agentEffort(),
          acceptance_mode: agentAcceptanceModeValue(),
        }),
      });
      if (!taskRequests.current(selection) || !isWorkbenchTaskId(normalizedTaskId)) return result;
      taskRequests.advance("plan");
      taskSession.replaceMessages(selection, result.messages, taskId);
      renderAgentConversation();
      if (result.status !== "accepted") return result;
      await waitForAgentValidation(normalizedTaskId);
      return result;
    } finally {
      releaseBusy(busy);
    }
  }

  async function stopAgentValidation(taskId = workbenchTaskId()) {
    invalidateAgentBatchAutoRun();
    const normalizedTaskId = requireTaskId(taskId || taskSession.taskId, "Agent 停止");
    const busy = claimBusy("agent", "Agent 正在停止...", normalizedTaskId, "agent:stop-request");
    if (!busy) return;
    try {
      const selection = taskRequests.advance("agent");
      taskRequests.advance("plan");
      setAgentComposerNotice("");
      taskSession.abortAgentRequest(normalizedTaskId);
      const result = await api(`api/tasks/${normalizedTaskId}/agent/stop`, {
        method: "POST",
      });
      if (!taskRequests.current(selection) || !isWorkbenchTaskId(normalizedTaskId)) return result;
      taskRequests.advance("plan");
      taskSession.replaceMessages(selection, result.messages, taskId);
      renderAgentConversation();
      updateAgentSendDisabled();
      if (result.status === "cancel_requested") {
        await waitForAgentValidation(normalizedTaskId, { stopping: true });
        return;
      }
      setActionStatus(result.message || "已停止当前动作，请问有什么指示？", "stopped");
    } finally {
      releaseBusy(busy);
    }
  }

  /** @param {string} content */
  async function stopAgentValidationByMessage(content, taskId = workbenchTaskId()) {
    invalidateAgentBatchAutoRun();
    const normalizedTaskId = requireTaskId(taskId || taskSession.taskId, "Agent 停止");
    const busy = claimBusy("agent", "Agent 正在停止...", normalizedTaskId, "agent:stop-request");
    if (!busy) return;
    try {
      const selection = taskRequests.advance("agent");
      taskRequests.advance("plan");
      const text = String(content || "").trim();
      if (!agentComposerStopIntent(text)) {
        setAgentComposerNotice("请输入明确的停止指令，例如“停止当前动作”。", "info");
        return;
      }
      const input = $("agentComposerInput");
      if (input) {
        input.value = "";
        autoGrowComposerInput();
        updateAgentSendDisabled();
      }
      const result = await sendAgentMessage(api, normalizedTaskId, { content: text }, { timeoutMs: agentMessageTimeoutMs(llmSettingsController.settings) });
      if (!taskRequests.current(selection) || !isWorkbenchTaskId(normalizedTaskId)) return result;
      taskRequests.advance("plan");
      taskSession.replaceMessages(selection, result.messages, taskId);
      renderAgentConversation();
      updateAgentSendDisabled();
      if (result.status === "cancel_requested") {
        await waitForAgentValidation(normalizedTaskId, { stopping: true });
        return;
      }
      setActionStatus(result.message || "当前没有可停止的 Agent 动作。", "info");
    } finally {
      releaseBusy(busy);
    }
  }

  /** @param {string} taskId */
  async function waitForAgentValidation(taskId, { stopping = false } = {}) {
    const selection = taskRequests.capture({ operation: "agent" });
    const busyText = stopping ? "Agent 正在停止..." : "Agent 正在执行验证...";
    const busy = claimBusy("agent", busyText, taskId, stopping ? "agent:stop-poll" : "agent:poll");
    if (isWorkbenchTaskId(taskId)) setActionStatus(busyText, "busy");
    try {
      const progressPromise = pollValidationProgress(
        new Set(["scanned", "executed", "writing_artifacts", "failed", "succeeded", "review_required"]),
        taskId,
        { stopping, settleWhenServerIdle: true },
      );
      const streamPollPromise = pollAgentMessagesUntilSettled(taskId, progressPromise);
      const finalTask = await progressPromise;
      await streamPollPromise;
      if (taskRequests.current(selection) && isWorkbenchTaskId(taskId)) {
        await loadAgentMessages(taskId);
        if (!taskRequests.current(selection)) return finalTask;
        await loadReportFields(taskId);
        if (!taskRequests.current(selection)) return finalTask;
        if (stopping || agentValidationStopped(finalTask || workbenchTask())) {
          setActionStatus("Agent 已停止，可根据当前阶段结果重新发起或继续下一步。", "stopped");
          return finalTask;
        }
        if (agentValidationPaused(finalTask || workbenchTask())) {
          setActionStatus("当前阶段已完成，等待你的下一步指令。", "success");
          return finalTask;
        }
        if (finalTask?.status === "failed" || taskSession.task?.status === "failed") {
          setTaskFailureActionStatus(finalTask || taskSession.task);
        } else {
          setActionStatus("Agent 已完成当前处理。", "success");
        }
      }
      return finalTask;
    } finally {
      releaseBusy(busy);
    }
  }

  /** @param {Task | null} task */
  function agentValidationStopped(task) {
    return task?.stopped === true;
  }

  /** @param {Task | null} task */
  function agentValidationPaused(task) {
    const status = task?.status || "";
    return ["scanned", "executed", "writing_artifacts", "review_required"].includes(status);
  }

  function bindMaterialUpload() {
    $("riskMaterialUploadButton").onclick = () => {
      if (
        (
          !selectedTaskIsRiskAnalysisAgent()
          && !selectedTaskNeedsManualRiskIntake()
        )
        || taskBusyAction(taskSession.taskId) === "agent"
      ) return;
      $("riskMaterialUploadInput")?.click();
    };
    $("riskMaterialUploadInput").addEventListener("change", (event) => {
      const files = (/** @type {HTMLInputElement} */ (event.currentTarget)).files;
      if (!files?.length) return;
      runAction(
        () => uploadRiskAnalysisMaterials(files),
        { actionId: "agent", busyText: "正在上传并校验风险分析材料..." },
      );
    });
  }

  return {
    bindMaterialUpload, handleAgentMaterialSelectionRequest, startAgentValidation, uploadRiskAnalysisMaterials,
    dispatchDriverStart, dispatchAgentValidation, stopAgentValidation, stopAgentValidationByMessage, waitForAgentValidation,
  };
}
