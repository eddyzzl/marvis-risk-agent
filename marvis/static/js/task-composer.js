// @ts-check
import { agentQuickReplies, agentQuickRepliesHtml, quickReplyLabelsByCommand } from "./agent-quick-replies.js";
import { localizeHtml, seedReplyLanguage, setQuickReplyCommands } from "./i18n.js";
import { bindSuggestionAccept } from "./composer-suggestion.js";

/** @param {unknown} value */
export function agentComposerStopIntent(value) {
  const text = String(value || "").trim().toLowerCase();
  if (!text) return false;
  const negated = [
    "不要停止", "不用停止", "无需停止", "别停止", "先别停止",
    "不要取消", "不用取消", "别取消", "先别取消", "不要中止", "别中止",
  ];
  if (negated.some((phrase) => text.includes(phrase))) return false;
  if (/[?？]|为什么|为何|怎么|如何|是否|有没有|停止了没|停止了吗/.test(text)) return false;
  if (/(?:(?:到|等到|待|运行到|执行到).{1,40}(?:处|后|时)?|在.{1,40}(?:处|时))(?:停止|停下|暂停|中止)/.test(text)) return false;
  return [
    "停止", "停下", "终止", "中止", "取消", "别跑", "不用跑",
    "stop", "cancel", "abort", "terminate",
  ].some((keyword) => text.includes(keyword));
}

/** @typedef {{agentComposerInput:HTMLTextAreaElement, sendAgentMessageButton:HTMLButtonElement,
 *             agentComposer:HTMLElement, agentQuickReplies:HTMLElement}} ComposerElements */
/**
 * @param {{
 *   $:<K extends keyof ComposerElements>(id:K)=>ComposerElements[K],
 *   taskSession:ReturnType<typeof import("./task-session.js").createTaskSession>,
 *   workbenchTaskId:()=>string, taskBusyAction:(id:string)=>unknown,
 *   selectedTaskIsAgentMode:()=>boolean, selectedTaskNeedsManualRiskIntake:()=>boolean,
 *   setAgentComposerNotice:(text:string,tone:string)=>void, syncAgentComposerClearance:FrameRequestCallback,
 *   openInspectorItem:(id:string)=>void,
 *   runAction:(action:()=>Promise<unknown>, options:{actionId:string,operation?:string,busyText:string,taskId?:string})=>unknown,
 *   startAgentValidation:()=>Promise<unknown>, stopAgentValidation:()=>Promise<unknown>,
 *   stopAgentValidationByMessage:(text:string)=>Promise<unknown>
 * }} options
 */
export function createTaskComposer({
  $, taskSession, workbenchTaskId, taskBusyAction, selectedTaskIsAgentMode, selectedTaskNeedsManualRiskIntake,
  setAgentComposerNotice, syncAgentComposerClearance, openInspectorItem, runAction,
  startAgentValidation, stopAgentValidation, stopAgentValidationByMessage,
}) {
  function autoGrowComposerInput() {
    const input = $("agentComposerInput");
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
    requestAnimationFrame(syncAgentComposerClearance);
  }

  function agentSendIsStopMode() {
    return Boolean((selectedTaskIsAgentMode() || selectedTaskNeedsManualRiskIntake()) && (
      taskBusyAction(taskSession.taskId) === "agent"
      || taskBusyAction(workbenchTaskId()) === "agent"
    ));
  }

  function renderAgentSendButtonState() {
    const button = $("sendAgentMessageButton");
    if (!button) return false;
    const stopMode = agentSendIsStopMode();
    button.dataset.agentSendState = stopMode ? "stop" : "send";
    button.setAttribute("aria-label", stopMode ? "停止当前 Agent 动作" : "发送消息");
    button.title = stopMode ? "停止当前 Agent 动作" : "";
    return stopMode;
  }

  // Send is disabled until the user has typed something; while Agent is running,
  // the same control becomes an always-enabled stop button.
  function updateAgentSendDisabled() {
    const input = $("agentComposerInput");
    const button = $("sendAgentMessageButton");
    if (!input || !button) return;
    const stopMode = renderAgentSendButtonState();
    button.disabled = stopMode ? false : !input.value.trim();
    renderAgentQuickReplies();
  }

  // D11 quick replies: shown wherever the composer is (agent mode and the
  // deterministic manual risk intake) while the platform waits for the user;
  // hidden while it is working (the send button is then a stop button).
  function renderAgentQuickReplies() {
    // D-10 §2.4: the reply-language hint follows the open task's latest typed
    // message; quick-reply commands are platform phrases and do not count.
    setQuickReplyCommands(quickReplyLabelsByCommand(taskSession.messages).keys());
    seedReplyLanguage(taskSession.messages, { taskId: taskSession.taskId });
    const box = $("agentQuickReplies");
    if (!box) return;
    const composer = $("agentComposer");
    const enabled = Boolean(composer) && !composer.classList.contains("hidden")
      && (selectedTaskIsAgentMode() || selectedTaskNeedsManualRiskIntake())
      && !agentSendIsStopMode();
    const replies = enabled ? agentQuickReplies(taskSession.messages) : [];
    const html = agentQuickRepliesHtml(replies);
    const shownHtml = localizeHtml(html, { context: box });
    const changed = box.innerHTML !== shownHtml || box.hidden !== !replies.length;
    if (box.innerHTML !== shownHtml) box.innerHTML = html;
    box.hidden = !replies.length;
    if (changed && typeof requestAnimationFrame === "function") requestAnimationFrame(syncAgentComposerClearance);
  }

  function sendComposerMessage() {
    runAction(startAgentValidation, {
      actionId: "agent",
      busyText: "Agent 正在处理...",
      taskId: workbenchTaskId(),
    });
  }

  /** @param {Event} event */
  function handleAgentQuickReplyClick(event) {
    const target = /** @type {Element | null} */ (event.target);
    const chip = target?.closest?.("[data-agent-quick-reply]");
    if (!chip || !taskSession.taskId) return;
    event.preventDefault();
    const command = String(chip.getAttribute("data-agent-quick-reply") || "").trim();
    const input = $("agentComposerInput");
    if (!command || !input || agentSendIsStopMode()) return;
    input.value = command;
    autoGrowComposerInput();
    updateAgentSendDisabled();
    sendComposerMessage();
  }
  // V3 D-7: an Inspector quick action only opens that panel; nothing is sent.
  /** @param {Event} event */
  function handleAgentInspectorActionClick(event) {
    const target = /** @type {Element | null} */ (event.target);
    const chip = target?.closest?.("[data-agent-inspector-item]");
    if (!chip) return;
    event.preventDefault();
    openInspectorItem(String(chip.getAttribute("data-agent-inspector-item") || ""));
  }

  /** @param {Event} event */
  function handleWorkflowRecoveryCommandClick(event) {
    const target = /** @type {Element | null} */ (event.target);
    const button = /** @type {HTMLElement | null} */ (target?.closest?.("[data-workflow-recovery-command]"));
    if (!button || !taskSession.taskId) return;
    event.preventDefault();
    const command = String(button.dataset.workflowRecoveryCommand || "").trim();
    const input = $("agentComposerInput");
    if (!command || !input) return;
    input.value = command;
    autoGrowComposerInput();
    updateAgentSendDisabled();
    runAction(startAgentValidation, { actionId: "agent", busyText: "Agent 正在恢复当前步骤..." });
  }

  /** @param {Document} root */
  function bind(root) {
    root.addEventListener("click", handleWorkflowRecoveryCommandClick);
    $("sendAgentMessageButton").onclick = () => {
      if (agentSendIsStopMode()) {
        runAction(stopAgentValidation, {
          operation: "agent:stop",
          actionId: "agent",
          busyText: "Agent 正在停止...",
          taskId: workbenchTaskId(),
        });
        return;
      }
      sendComposerMessage();
    };
    $("agentComposerInput").addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
      event.preventDefault();
      if (agentSendIsStopMode()) {
        const content = (/** @type {HTMLTextAreaElement} */ (event.currentTarget)).value.trim();
        if (!agentComposerStopIntent(content)) {
          setAgentComposerNotice("Agent 正在执行中；此时可输入“停止当前动作”并按 Enter。", "info");
          return;
        }
        runAction(
          () => stopAgentValidationByMessage(content),
          { actionId: "agent", operation: "agent:stop", busyText: "Agent 正在停止...", taskId: workbenchTaskId() },
        );
        return;
      }
      if ($("sendAgentMessageButton")?.disabled) return;
      sendComposerMessage();
    });
    bindSuggestionAccept($("agentComposerInput"), () => $("agentComposerInput")?.dataset.suggestion || "");
    $("agentComposerInput").addEventListener("input", () => {
      autoGrowComposerInput();
      updateAgentSendDisabled();
    });
    root.addEventListener("click", handleAgentQuickReplyClick);
    root.addEventListener("click", handleAgentInspectorActionClick);
    updateAgentSendDisabled();
  }

  return { bind, autoGrowComposerInput, updateAgentSendDisabled, agentSendIsStopMode, renderAgentQuickReplies };
}
