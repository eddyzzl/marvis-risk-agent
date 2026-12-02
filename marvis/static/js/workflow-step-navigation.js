// @ts-check
import { $, escapeHtml } from "./ui-utils.js";
import { workflowSteps } from "./state.js";

// Plan-rail substeps (data, feature, modeling, strategy, risk, portfolio):
// a finished, failed or waiting step jumps to the step's latest message
// (step_id, or the expected_step_id a decision message hands off to); a step
// with no message of its own lands on the plan's latest result message.
/** @param {{step_id?: string, expected_step_id?: string, plan_id?: string, expected_plan_id?: string}} metadata */
export function planStepMessageAttrs(metadata = {}) {
  const stepId = String(metadata?.step_id || metadata?.expected_step_id || "");
  const planId = String(metadata?.plan_id || metadata?.expected_plan_id || "");
  return [
    stepId ? ` data-plan-step-message="${escapeHtml(stepId)}"` : "",
    planId ? ` data-plan-message="${escapeHtml(planId)}"` : "",
  ].join("");
}

/**
 * Routes validation actions and keeps step navigation scoped to the current task.
 * @param {{
 *   taskSession: {taskId: string | null}, selectedTaskIsAgentMode: () => boolean,
 *   conversationResultFolds: {revealTarget: (target: HTMLElement | null) => unknown},
 *   planRailController: {handleClick: (event: Event) => boolean},
 *   runAction: (action: () => unknown, options: {actionId?: string, busyText: string}) => unknown,
 *   actions: {
 *     scanCurrentTask: () => unknown, validateCurrentTask: () => unknown, cancelCurrentNotebook: () => unknown,
 *     generateMetrics: () => unknown, cancelCurrentMetrics: () => unknown,
 *     generateReport: () => unknown, cancelCurrentReport: () => unknown,
 *     downloadWordReport: () => unknown, downloadExcelAnalysis: () => unknown, previewWordReport: () => unknown
 *   }
 * }} options
 */
export function createWorkflowStepNavigation({
  taskSession, selectedTaskIsAgentMode, conversationResultFolds, planRailController, runAction, actions,
}) {
  const {
    scanCurrentTask, validateCurrentTask, cancelCurrentNotebook, generateMetrics, cancelCurrentMetrics,
    generateReport, cancelCurrentReport, downloadWordReport, downloadExcelAnalysis, previewWordReport,
  } = actions;
  const expandedValidationStages = new Map();

  /** @param {string | undefined} actionId */
  function workflowActionConfig(actionId) {
    if (actionId === "scan") {
      return { action: scanCurrentTask, busyText: "正在扫描材料..." };
    }
    if (actionId === "notebook") {
      return { action: validateCurrentTask, busyText: "正在运行 v2 验证..." };
    }
    if (actionId === "cancelNotebook") {
      return { action: cancelCurrentNotebook, busyText: "正在停止 Notebook..." };
    }
    if (actionId === "metrics") {
      return { action: generateMetrics, busyText: "正在生成指标与 Excel..." };
    }
    if (actionId === "cancelMetrics") {
      return { action: cancelCurrentMetrics, busyText: "正在停止指标生成..." };
    }
    if (actionId === "report") {
      return { action: generateReport, busyText: "正在生成 Word 报告..." };
    }
    if (actionId === "cancelReport") {
      return { action: cancelCurrentReport, busyText: "正在停止报告生成..." };
    }
    if (actionId === "downloadWordReport") {
      return { action: downloadWordReport, busyText: "" };
    }
    if (actionId === "downloadExcelAnalysis") {
      return { action: downloadExcelAnalysis, busyText: "" };
    }
    if (actionId === "previewWordReport") {
      return { action: previewWordReport, busyText: "正在打开 Word 预览..." };
    }
    return null;
  }

  // D17: a step jump lands on its card and briefly pulses it (neutral fill).
  /** @param {HTMLElement | null} element */
  function flashLocated(element) {
    if (!element) return;
    element.classList.remove("is-located");
    void element.offsetWidth;
    element.classList.add("is-located");
    window.setTimeout(() => element.classList.remove("is-located"), 1400);
  }

  /** @param {string | undefined} targetId */
  function scrollStepTarget(targetId) {
    if (!targetId) return;
    const target = $(targetId);
    conversationResultFolds.revealTarget(target);
    target?.scrollIntoView({ behavior: "smooth", block: "start" });
    flashLocated(target);
  }

  /** @param {string | undefined} stepId */
  function locatePlanStepMessage(stepId) {
    if (!stepId) return false;
    /** @param {string} selector */
    const visible = (selector) => [.../** @type {NodeListOf<HTMLElement> | never[]} */ ($("resultScrollContent")?.querySelectorAll(selector) || [])]
      .filter((node) => node.offsetParent !== null);
    let matches = visible(`[data-plan-step-message="${CSS.escape(stepId)}"]`);
    if (!matches.length) {
      const planId = stepId.replace(/-step-\d+$/, "");
      matches = visible(`[data-plan-message="${CSS.escape(planId)}"]`);
    }
    const target = matches[matches.length - 1];
    if (!target) return false;
    conversationResultFolds.revealTarget(target);
    target.scrollIntoView({ behavior: "smooth", block: "start" });
    flashLocated(target);
    return true;
  }

  /** @param {Event} event */
  function planSubstepFromEvent(event) {
    const target = /** @type {HTMLElement} */ (event.target);
    const substep = /** @type {HTMLElement | null} */ (target.closest(".notebook-step[data-plan-step-id]"));
    if (!substep || !substep.closest(".plan-rail-substeps")) return null;
    return /\b(succeeded|skipped|failed|review)\b/.test(substep.className) ? substep : null;
  }

  /** @param {string} stepId */
  function scrollToManualWorkflowSection(stepId) {
    if (!stepId) return;
    // Agent mode owns its own scroll behavior (follow-the-stream); reusing
    // the manual jump there would fight the typewriter auto-scroll.
    if (selectedTaskIsAgentMode()) return;
    const step = workflowSteps.find((candidate) => candidate.id === stepId);
    if (!step?.target) return;
    // Capture the task id at scheduling time so a deferred-frame scroll does
    // not jump the panel to the wrong section after the user switched tasks
    // mid-action.
    const targetTaskId = taskSession.taskId;
    window.requestAnimationFrame(() => {
      if (taskSession.taskId !== targetTaskId) return;
      scrollStepTarget(step.target);
    });
  }

  /** @param {Event} event */
  function handleWorkflowStepperClick(event) {
    const target = /** @type {HTMLElement} */ (event.target);
    if (planRailController.handleClick(event)) return;
    const actionButton = /** @type {HTMLElement | null} */ (target.closest("[data-step-action]"));
    if (actionButton) {
      event.preventDefault();
      event.stopPropagation();
      const actionId = actionButton.dataset.stepAction;
      const config = workflowActionConfig(actionId);
      if (config) runAction(config.action, { actionId, busyText: config.busyText });
      return;
    }
    const summary = target.closest("[data-validation-stage-expansion] > summary");
    if (summary) {
      const details = /** @type {HTMLDetailsElement} */ (summary.parentElement);
      expandedValidationStages.set(details.dataset.validationStageExpansion, !details.open);
      return;
    }
    const substep = planSubstepFromEvent(event);
    if (substep && locatePlanStepMessage(substep.dataset.planStepId)) return;
    const step = /** @type {HTMLElement | null} */ (target.closest(".step[data-step-target]"));
    if (step) scrollStepTarget(step.dataset.stepTarget);
  }

  /** @param {KeyboardEvent} event */
  function handleWorkflowStepperKeydown(event) {
    const target = /** @type {HTMLElement} */ (event.target);
    if (target.closest("[data-validation-stage-expansion] > summary, [data-plan-phase-expansion] > summary")) return;
    if (!["Enter", " "].includes(event.key)) return;
    const substep = planSubstepFromEvent(event);
    if (substep) {
      event.preventDefault();
      locatePlanStepMessage(substep.dataset.planStepId);
      return;
    }
    const step = /** @type {HTMLElement | null} */ (target.closest(".step[data-step-target]"));
    if (!step || target.closest("[data-step-action]")) return;
    event.preventDefault();
    scrollStepTarget(step.dataset.stepTarget);
  }

  /** @param {Event} event */
  function handleArtifactActionClick(event) {
    const target = /** @type {HTMLElement | null} */ (event.target);
    const button = /** @type {HTMLElement | null} */ (target?.closest?.("[data-artifact-action]"));
    if (!button || !$("resultScrollContent")?.contains(button)) return;
    event.preventDefault();
    const actionId = button.dataset.artifactAction;
    const config = workflowActionConfig(actionId);
    if (config) runAction(config.action, { actionId, busyText: config.busyText });
  }

  function bind() {
    const stepper = /** @type {HTMLElement} */ ($("workflowStepper"));
    const artifacts = /** @type {HTMLElement} */ ($("taskArtifacts"));
    stepper.onclick = handleWorkflowStepperClick;
    artifacts.onclick = handleWorkflowStepperClick;
    stepper.onkeydown = handleWorkflowStepperKeydown;
    document.addEventListener("click", handleArtifactActionClick);
  }

  return {
    bind,
    scrollToManualWorkflowSection,
    /** @param {string} key @param {boolean} defaultOpen */
    stageExpanded: (key, defaultOpen) => expandedValidationStages.get(key) ?? defaultOpen,
  };
}
