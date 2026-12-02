// @ts-check
import { localizeHtml } from "./i18n.js";
import { runningStepAnimationStyle, stepCheckerHtml } from "./step-checker.js";
import { escapeHtml, setTextIfChanged } from "./ui-utils.js";

/** @typedef {Record<string, any>} Step */
/** @typedef {Record<string, any>} Task */

/** @param {Step} step @param {Step | null} nextStep */
function stepElapsedSeconds(step, nextStep = null) {
  const startedAt = Date.parse(step?.started_at || "");
  if (step?.status !== "running" && Number.isFinite(step?.elapsed_seconds)) {
    const elapsed = Number(step.elapsed_seconds);
    const nextStartedAt = Date.parse(nextStep?.started_at || "");
    if (
      elapsed < 1 &&
      Number.isFinite(startedAt) &&
      Number.isFinite(nextStartedAt) &&
      nextStartedAt > startedAt
    ) {
      return Math.max(elapsed, (nextStartedAt - startedAt) / 1000);
    }
    return elapsed;
  }
  if (!Number.isFinite(startedAt)) return null;
  const endedAt = Date.parse(step?.ended_at || "");
  const endMs = Number.isFinite(endedAt) ? endedAt : Date.now();
  return Math.max(0, (endMs - startedAt) / 1000);
}

/** @param {Step} step @param {Step | null} nextStep */
function formatStepElapsed(step, nextStep = null) {
  const seconds = stepElapsedSeconds(step, nextStep);
  if (seconds === null || !Number.isFinite(seconds)) return "";
  const totalSeconds = Math.max(0, Math.round(seconds));
  if (totalSeconds === 0 && seconds >= 0 && step?.status !== "pending" && step?.started_at) return "0s";
  const minutes = Math.floor(totalSeconds / 60);
  const remainder = totalSeconds % 60;
  if (minutes <= 0) return `${remainder}s`;
  return `${minutes}m ${String(remainder).padStart(2, "0")}s`;
}

/**
 * @param {{
 *   $: (id: string) => HTMLElement, taskSession: {panels: {notebook: {steps: Step[]}}},
 *   workflowSteps: Step[], workflowStepNavigation: {stageExpanded(key: string, defaultOpen: boolean): boolean},
 *   renderSignatures: Record<string, any>, planRailController: {render(options: object): boolean, clearRetryPanel(): void, clearDriverActionsPanel(): void},
 *   workbenchTask: () => Task | null, workbenchTaskId: () => string | null, taskResolvedStatus: (task: Task) => {key: string},
 *   renderTaskArtifacts: () => void, workflowStepperSignature: (task: Task | null) => string,
 *   workflowIndex: (status: string | undefined, task: Task | null) => number,
 *   workflowStepForTask: (step: Step, task: Task | null) => Step,
 *   workflowStepStatus: (index: number, active: number, task: Task | null) => string,
 *   usesPmmlScoringWorkflow: (task: Task | null) => boolean, v2WorkflowSubsteps: (id: string, status: string) => Step[],
 *   notebookStepsForRail: () => Step[], metricStepsForRail: () => Step[],
 *   notebookStepToneForRail: (step: Step, parentStatus: string, next: Step | null) => string,
 *   stepActionButtonHtml: (step: Step, status: string) => string,
 * }} options
 */
export function createValidationStepRail({
  $, taskSession, workflowSteps, workflowStepNavigation, renderSignatures, planRailController, workbenchTask,
  workbenchTaskId, taskResolvedStatus, renderTaskArtifacts, workflowStepperSignature, workflowIndex,
  workflowStepForTask, workflowStepStatus, usesPmmlScoringWorkflow, v2WorkflowSubsteps, notebookStepsForRail,
  metricStepsForRail, notebookStepToneForRail, stepActionButtonHtml,
}) {
  // Compare structural renders at the installed icons' phase. New nodes take
  // the current phase when mounted so spinning indicators stay synchronized.
  let mountedAt = Date.now();

  /** @param {Step} step */
  function stepAfterInLatestNotebookSteps(step) {
    if (!step || !Array.isArray(taskSession.panels.notebook.steps)) return null;
    const index = taskSession.panels.notebook.steps.findIndex((candidate) => (
      candidate === step || (step.id && candidate.id === step.id)
    ));
    return index >= 0 ? taskSession.panels.notebook.steps[index + 1] || null : null;
  }

  /** @param {Step[]} notebookSteps @param {string} title @param {string|number} parentNumber */
  function renderNotebookStepRail(
    notebookSteps = taskSession.panels.notebook.steps,
    title = "分段进度",
    parentNumber = "",
    parentStatus = "",
    stageId = "",
  ) {
    if (!Array.isArray(notebookSteps) || notebookSteps.length === 0) {
      return "";
    }
    const tones = notebookSteps.map((step, index) => (
      notebookStepToneForRail(step, parentStatus, notebookSteps[index + 1] || null)
    ));
    // When the parent stage is running but the backend has not flagged a specific
    // sub-step as running yet, spin the first unfinished sub-step so it stays in
    // sync with the parent's spinner instead of sitting on a hollow circle.
    const hasRunning = tones.includes("running");
    const activeIndex = parentStatus === "running" && !hasRunning
      ? tones.findIndex((tone) => tone !== "succeeded" && tone !== "failed")
      : -1;
    return [
      `<section class="notebook-step-group" aria-label="${escapeHtml(title)}">`,
      ...notebookSteps.map((step, index) => {
        const title = step.title || step.heading || step.name || `步骤 ${step.step_order ?? index + 1}`;
        const tone = index === activeIndex ? "running" : tones[index];
        const cells = Number.isFinite(step.cell_count) ? `${step.cell_count} 格` : "";
        const elapsed = formatStepElapsed(step, notebookSteps[index + 1] || stepAfterInLatestNotebookSteps(step));
        const number = parentNumber ? `${parentNumber}.${index + 1}` : `${index + 1}`;
        // Two separate spans so the per-second elapsed updater can rewrite just
        // the elapsed text without touching the rest of the substep DOM.
        const cellsHtml = cells ? `<span class="step-cells">${escapeHtml(cells)}</span>` : "";
        const elapsedKey = stageId && step?.id ? `${stageId}:${step.id}` : "";
        const elapsedHtml = elapsedKey
          ? `<span class="step-elapsed" data-step-elapsed-key="${escapeHtml(elapsedKey)}">${escapeHtml(elapsed)}</span>`
          : (elapsed ? `<span class="step-elapsed">${escapeHtml(elapsed)}</span>` : "");
        const metaHtml = cellsHtml || elapsedHtml ? `<small class="step-meta">${cellsHtml}${elapsedHtml}</small>` : "";
        return [
          `<div class="notebook-step ${tone}">`,
          stepCheckerHtml(tone, mountedAt),
          `<span class="notebook-step-no">${escapeHtml(number)}</span>`,
          `<strong title="${escapeHtml(title)}">`,
          escapeHtml(title),
          "</strong>",
          metaHtml,
          "</div>",
        ].join("");
      }),
      "</section>",
    ].join("");
  }

  function refreshWorkflowStepperElapsedTimes() {
    const stepper = $("workflowStepper");
    if (!stepper) return;
    const notebookSteps = notebookStepsForRail();
    const metricSteps = metricStepsForRail();
    const lookup = new Map();
    /** @param {string} stageId @param {Step[]} steps */
    const fillLookup = (stageId, steps) => {
      steps.forEach((step, index, arr) => {
        if (!step?.id) return;
        lookup.set(`${stageId}:${step.id}`, {
          step,
          next: arr[index + 1] || stepAfterInLatestNotebookSteps(step),
        });
      });
    };
    fillLookup("notebook", notebookSteps);
    fillLookup("metrics", metricSteps);
    stepper.querySelectorAll("[data-step-elapsed-key]").forEach((node) => {
      const entry = lookup.get(/** @type {HTMLElement} */ (node).dataset.stepElapsedKey || "");
      if (!entry) return;
      const elapsed = formatStepElapsed(entry.step, entry.next);
      if (node.textContent !== elapsed) node.textContent = elapsed;
    });
  }

  // D16 (batch 4): the collapsed rail capsule reads the rail record's resolved
  // status from this attribute (js/workbench-chrome.js); step classes only give
  // the position.
  function syncRailStatus() {
    const stepper = $("workflowStepper");
    if (!stepper?.dataset) return;
    const task = workbenchTask();
    const key = task ? taskResolvedStatus(task).key : "";
    if ((stepper.dataset.railStatus || "") !== key) stepper.dataset.railStatus = key;
  }

  function renderWorkflowStepper({ force = false } = {}) {
    renderTaskArtifacts();
    const progressRail = $("progressRail");
    const railTitle = document.querySelector("#progressRail .step-rail-head h3");
    progressRail?.classList.remove("hidden");
    if (planRailController.render({ force, renderSignatures })) {
      syncRailStatus();
      return;
    }
    syncRailStatus();
    if (progressRail && progressRail.getAttribute("aria-label") !== "验证步骤") {
      progressRail.setAttribute("aria-label", "验证步骤");
    }
    planRailController.clearRetryPanel();
    planRailController.clearDriverActionsPanel();
    setTextIfChanged(railTitle, "验证步骤");
    const task = workbenchTask();
    const nextSignature = workflowStepperSignature(task);
    if (!force && renderSignatures.workflowStepper === nextSignature) {
      // Structure unchanged; still tick elapsed-seconds spans so running steps
      // do not freeze at the value captured during the last structural render.
      refreshWorkflowStepperElapsedTimes();
      return;
    }
    renderSignatures.workflowStepper = nextSignature;

    const stepper = $("workflowStepper");
    const activeIndex = workflowIndex(task?.status, task);
    const stepActionIds = ["scan", "notebook", "metrics", "report"];
    const renderTaskId = workbenchTaskId() || "";
    const previousScrollTop = stepper.dataset.taskId === renderTaskId ? stepper.scrollTop : 0;
    // Built off-screen and swapped in only when it differs: forced renders
    // (renderAll on every poll) otherwise rebuilt identical steps each second.
    const nextSteps = document.createElement("div");
    workflowSteps.forEach((step, index) => {
      if (step.action && !stepActionIds.includes(step.action)) return;
      const displayStep = workflowStepForTask(step, task);
      const classes = ["step"];
      const stepStatus = workflowStepStatus(index, activeIndex, task);
      const childSteps = usesPmmlScoringWorkflow(task)
        ? v2WorkflowSubsteps(step.id, stepStatus)
        : step.id === "notebook" ? notebookStepsForRail()
          : step.id === "metrics" ? metricStepsForRail() : [];
      const hasChildren = childSteps.length > 0;
      const item = document.createElement(hasChildren ? "details" : "div");
      if (stepStatus === "succeeded") {
        classes.push("succeeded");
      } else if (stepStatus === "running") {
        classes.push("running");
      } else if (stepStatus === "failed") {
        classes.push("failed");
      } else if (stepStatus === "stopped") {
        classes.push("stopped");
      } else if (stepStatus === "review") {
        classes.push("review");
      } else {
        classes.push("pending");
      }
      item.className = classes.join(" ");
      item.dataset.stepTarget = displayStep.target;
      item.setAttribute("role", "group");
      if (hasChildren) {
        const expansionKey = `${renderTaskId}:${step.id}`;
        item.dataset.validationStageExpansion = expansionKey;
        /** @type {HTMLDetailsElement} */ (item).open = workflowStepNavigation.stageExpanded(expansionKey, stepStatus !== "succeeded");
      } else {
        item.tabIndex = 0;
      }
      item.innerHTML = [
        hasChildren ? '<summary class="step-head">' : '<div class="step-head">',
        // The step waiting on the user shows the amber 等你 mark; the rail carries
        // no mascot (2026-10-19 user feedback).
        stepCheckerHtml(stepStatus, mountedAt),
        `<span class="step-number">${index + 1}</span>`,
        '<span class="step-copy">',
        `<strong class="step-title" title="${escapeHtml(displayStep.title)}">${escapeHtml(displayStep.title)}</strong>`,
        !hasChildren && stepStatus !== "succeeded" ? `<small class="step-hint">${escapeHtml(displayStep.hint)}</small>` : "",
        "</span>",
        stepActionButtonHtml(displayStep, stepStatus),
        hasChildren ? "</summary>" : "</div>",
        hasChildren ? renderNotebookStepRail(childSteps, displayStep.title, index + 1, stepStatus, step.id) : "",
      ].join("");
      nextSteps.appendChild(item);
    });
    if (stepper.dataset.taskId !== renderTaskId || (nextSteps.innerHTML !== stepper.innerHTML
      && localizeHtml(nextSteps.innerHTML, { context: stepper }) !== stepper.innerHTML)) {
      mountedAt = Date.now();
      for (const icon of nextSteps.querySelectorAll(".check-icon.running")) {
        icon.setAttribute("style", runningStepAnimationStyle(mountedAt));
      }
      stepper.replaceChildren(...nextSteps.childNodes);
    }
    if (stepper.dataset.taskId !== renderTaskId) stepper.dataset.taskId = renderTaskId;
    if (stepper.scrollTop !== previousScrollTop) stepper.scrollTop = previousScrollTop;
    refreshWorkflowStepperElapsedTimes();
  }

  return renderWorkflowStepper;
}
