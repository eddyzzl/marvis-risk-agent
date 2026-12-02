// @ts-check
import { requiredMaterialRoles } from "./state.js";
import { $, escapeHtml, setHtmlIfChanged } from "./ui-utils.js";

/** @typedef {Record<string, any>} Data */
/** @typedef {{artifacts?: {role: string}[], selected_materials?: Record<string, unknown>, checks?: Data[], validation_input_contract?: Data, notebook_steps?: Data[], notebook_cells?: Data[]}} ScanResult */
/**
 * @param {{
 *   taskSession: {panels: {notebook: {steps: Data[]}}}, workbenchTaskId: () => string | null,
 *   renderValidationInputContract: (record: Data | null, context: {taskId: string | null, source: string}) => void,
 *   scanCheckMessage: (check: Data) => string, syncScanContractCheck: () => void,
 *   updateAgentScanSectionVisibility: () => void, mergePendingSystemSteps: (steps: Data[]) => Data[],
 *   renderReproducibilitySectionVisibility: () => void, renderMetricSectionVisibility: () => void,
 *   renderWorkflowStepper: () => void,
 * }} options
 */
export function createValidationScanEvidence({
  taskSession, workbenchTaskId, renderValidationInputContract, scanCheckMessage, syncScanContractCheck,
  updateAgentScanSectionVisibility, mergePendingSystemSteps, renderReproducibilitySectionVisibility,
  renderMetricSectionVisibility, renderWorkflowStepper,
}) {
  /** @param {{role: string}[]} artifacts */
  function roleCounts(artifacts) {
    return artifacts.reduce((counts, artifact) => {
      counts[artifact.role] = (counts[artifact.role] || 0) + 1;
      return counts;
    }, /** @type {Record<string, number>} */ ({}));
  }

  /** @param {string} role */
  function materialRoleField(role) {
    const fields = /** @type {Record<string, string>} */ ({
      notebook: "notebook_path",
      sample: "sample_path",
      model_pmml: "pmml_path",
      data_dictionary: "dictionary_path",
    });
    return fields[role] || "";
  }

  /** @param {string} status */
  function scanCheckTone(status) {
    if (status === "success") return "success";
    if (status === "warning") return "warning";
    if (status === "error") return "danger";
    return "";
  }

  /** @param {ScanResult} result @param {Record<string, any>[]} notebookCells */
  function renderScanResult(result, notebookCells = []) {
    const artifacts = result.artifacts || [];
    const section = $("scanSection");
    if (section) section.dataset.materialCount = String(artifacts.length);
    const checks = result.checks || [];
    const counts = roleCounts(artifacts);
    const selectedMaterials = result.selected_materials || {};
    const materialChecks = requiredMaterialRoles.map(({ role, label }) => {
      const selected = selectedMaterials[materialRoleField(role)];
      if (selected) {
        return `<span class="pill success">${escapeHtml(label)} · 已指定</span>`;
      }
      const found = counts[role] || 0;
      const tone = found === 0 ? "danger" : found > 1 ? "warning" : "success";
      const text = found === 0 ? "缺失" : found > 1 ? `${found} 个候选` : "已识别";
      return `<span class="pill ${tone}">${escapeHtml(label)} · ${escapeHtml(text)}</span>`;
    }).join("");
    const preflightChecks = checks.length
      ? [
          '<div class="preflight-check-list" aria-label="扫描前置检查">',
          ...checks.map((check) => {
            const tone = scanCheckTone(check.status);
            const contractClass = check.id === "notebook_contract" ? " notebook-contract-check" : "";
            const statusText = check.status === "error"
              ? "异常"
              : check.status === "warning"
                ? "提示"
                : "通过";
            // Mockup step rows (2026-10-19): a round mark carries the state —
            // check, exclamation or cross — and the status word stays for
            // screen readers.
            const mark = check.status === "error" ? "×" : check.status === "warning" ? "!" : "✓";
            return [
              `<div class="preflight-check-item ${tone}${contractClass}" data-check-id="${escapeHtml(check.id || "")}">`,
              `<span class="preflight-check-mark" aria-hidden="true">${mark}</span>`,
              `<span class="visually-hidden">${escapeHtml(statusText)}</span>`,
              `<strong>${escapeHtml(check.label || check.id || "检查项")}</strong>`,
              `<small>${escapeHtml(scanCheckMessage(check))}</small>`,
              "</div>",
            ].join("");
          }),
          "</div>",
        ].join("")
      : "";
    const summary = /** @type {HTMLElement} */ ($("scanSummary"));
    if (summary.className !== "result-summary") summary.className = "result-summary";
    setHtmlIfChanged(summary, [
      `<strong data-scan-material-count>识别到 ${artifacts.length} 个材料文件。</strong>`,
      `<div class="chip-row">${materialChecks}</div>`,
      preflightChecks,
    ].join(""));
    renderValidationInputContract(result.validation_input_contract || null, {
      taskId: workbenchTaskId(),
      source: "scan",
    });
    syncScanContractCheck();
    updateAgentScanSectionVisibility();
    renderNotebookSteps(result.notebook_steps || [], result.notebook_cells || notebookCells);
  }

  /** @param {Data[]} notebookSteps @param {Data[]} notebookCells */
  function normalizeNotebookSteps(notebookSteps = [], notebookCells = []) {
    const steps = Array.isArray(notebookSteps) ? notebookSteps : [];
    const cells = Array.isArray(notebookCells) ? notebookCells : [];
    if (!cells.length) return steps;
    const cellsByIndex = new Map(cells.map((cell) => [Number(cell?.cell_index), cell]));
    return steps.map((step) => {
      const id = String(step?.id || "");
      const cellIndexes = Array.isArray(step?.cell_indexes) ? step.cell_indexes : [];
      if (!step?.system || !id.startsWith("system-") || cellIndexes.length <= 1) return step;

      /** @type {Data | null} */
      let latestCell = null;
      /** @type {number | null} */
      let latestCellIndex = null;
      /** @type {unknown} */
      let latestSourcePreview = null;
      for (const [index, cellIndex] of cellIndexes.entries()) {
        const numericIndex = Number(cellIndex);
        if (!Number.isFinite(numericIndex)) continue;
        const cell = cellsByIndex.get(numericIndex);
        if (!cell || (cell.step_id && cell.step_id !== id)) continue;
        if (latestCellIndex !== null && numericIndex < latestCellIndex) continue;
        latestCell = cell;
        latestCellIndex = numericIndex;
        latestSourcePreview = Array.isArray(step.source_previews) ? step.source_previews[index] : null;
      }
      if (!latestCell || latestCellIndex === null) return step;

      /** @type {Data} */
      const normalized = {
        ...step,
        status: latestCell.status || step.status,
        started_at: latestCell.started_at ?? step.started_at,
        ended_at: latestCell.ended_at ?? step.ended_at,
        elapsed_seconds: latestCell.elapsed_seconds ?? null,
        cell_count: 1,
        cell_indexes: [latestCellIndex],
      };
      if (latestSourcePreview !== null && latestSourcePreview !== undefined) {
        normalized.source_previews = [latestSourcePreview];
      }
      return normalized;
    });
  }

  /** @param {Data[]} notebookSteps @param {Data[]} notebookCells */
  function renderNotebookSteps(notebookSteps = [], notebookCells = []) {
    taskSession.panels.notebook.steps = mergePendingSystemSteps(normalizeNotebookSteps(notebookSteps, notebookCells));
    renderReproducibilitySectionVisibility();
    renderMetricSectionVisibility();
    renderWorkflowStepper();
  }

  return { renderScanResult, renderNotebookSteps };
}
