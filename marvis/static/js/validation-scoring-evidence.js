// @ts-check
import { $, escapeHtml } from "./ui-utils.js";
import { renderPrecisionConsistencyChart } from "./precision-consistency.js";

/** @param {unknown} value */
export function formatScoreValue(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  if (!Number.isFinite(number)) return "-";
  return number.toFixed(6);
}

/** @param {unknown} status */
function reproducibilityStatusLabel(status) {
  if (status === "pass") return "一致";
  if (status === "fail") return "不一致";
  if (status === "review") return "需复核";
  return status || "未知";
}

/** @param {unknown} status */
function reproducibilityStatusClass(status) {
  if (status === "pass") return "repro-status-pass";
  if (status === "fail") return "repro-status-fail";
  if (status === "review") return "repro-status-review";
  return "";
}

/** @param {Record<string, any>} reproducibility @param {Record<string, any>} summary @param {any[]} rows */
function reproducibilityEvidenceSignature(reproducibility = {}, summary = {}, rows = []) {
  return JSON.stringify({
    status: summary.status || "",
    sample_size: reproducibility.sample_size ?? null,
    seed: reproducibility.seed ?? null,
    mismatch_count: summary.mismatch_count ?? null,
    max_abs_diff: summary.max_abs_diff ?? null,
    rows: rows.map((row) => ({
      row_index: row.row_index ?? null,
      score_code_model: row.score_code_model ?? null,
      score_submitted_pmml: row.score_submitted_pmml ?? null,
      abs_diff: row.abs_diff ?? null,
      matched: row.matched ?? null,
    })),
  });
}

/**
 * Renders the selected task's PMML test or Notebook score comparison.
 * @param {{
 *   taskSession: {taskId: string | null, task: object | null},
 *   workbenchTaskId: () => string | null,
 *   rememberScoreEvidence: (kind: string, data: object, taskId: string | null) => void,
 *   usesPmmlScoringWorkflow: (task: object | null) => boolean,
 *   taskFailureStage: (task: object | null) => string | null,
 *   taskFailedDuringNotebook: (task: object | null) => boolean,
 * }} options
 */
export function createValidationScoringEvidence({
  taskSession, workbenchTaskId, rememberScoreEvidence, usesPmmlScoringWorkflow,
  taskFailureStage, taskFailedDuringNotebook,
}) {
  let signature = "";
  let lastEmptyMessage = "";
  let lastTaskId = "";
  let animatedTaskId = "";

  function resetReproducibilityRenderSignatures() {
    signature = "";
    lastEmptyMessage = "";
    lastTaskId = "";
    animatedTaskId = "";
  }

  function renderScoringEvidenceEmpty(message = reproducibilityEmptyMessage()) {
    const element = $("reproducibilitySummary");
    if (!element) return;
    element.className = "result-summary empty";
    element.textContent = message;
  }

  function reproducibilityEmptyMessage(task = taskSession.task) {
    if (usesPmmlScoringWorkflow(task)) {
      const stage = taskFailureStage(task);
      if (stage === "notebook") return "PMML打分测试失败，检查 PMML 文件和输入字段后重新运行。";
      if (stage === "scan") return "材料完备性验证未通过，暂不展示 PMML 打分证据。";
      return "暂无 PMML 打分证据，完成 PMML 全量评分后展示结果";
    }
    const stage = taskFailureStage(task);
    if (stage === "notebook") {
      return "模型可复现性验证失败，修复 Notebook 后重新运行该阶段。";
    }
    if (stage === "scan") {
      return "材料完备性验证未通过，暂不展示分数一致性。";
    }
    return "暂无分数一致性证据，运行完建模代码后展示结果";
  }

  function currentReproducibilityTaskId() {
    return taskSession.taskId || "unselected";
  }

  /** @param {Record<string, any>} scoring */
  function renderPmmlScoringEvidence(scoring = {}) {
    const element = $("reproducibilitySummary");
    if (!element) return;
    const taskId = currentReproducibilityTaskId();
    rememberScoreEvidence("pmml", scoring, workbenchTaskId());
    if (!scoring || Object.keys(scoring).length === 0) {
      const emptyMessage = reproducibilityEmptyMessage();
      renderScoringEvidenceEmpty(emptyMessage);
      lastTaskId = taskId;
      signature = "";
      lastEmptyMessage = emptyMessage;
      return;
    }
    const evidenceSignature = JSON.stringify({
      status: scoring.status || "",
      input_row_count: scoring.input_row_count ?? null,
      success_count: scoring.success_count ?? null,
      failure_count: scoring.failure_count ?? null,
      null_count: scoring.null_count ?? null,
      non_finite_count: scoring.non_finite_count ?? null,
      output_field: scoring.output_field || "",
      engine: scoring.engine || "",
      elapsed_seconds: scoring.elapsed_seconds ?? null,
      rows_per_second: scoring.rows_per_second ?? null,
      bounded_errors: scoring.bounded_errors || [],
    });
    if (
      lastTaskId === taskId
      && signature === evidenceSignature
    ) {
      return;
    }
    const passed = scoring.status === "pass";
    const statusClass = passed ? "repro-status-pass" : "repro-status-fail";
    const errors = Array.isArray(scoring.bounded_errors) ? scoring.bounded_errors : [];
    const errorsHtml = errors.length
      ? `<div class="result-summary error-detail">${errors.slice(0, 5).map((error) => `<div>${escapeHtml(error)}</div>`).join("")}</div>`
      : "";
    const elapsed = Number(scoring.elapsed_seconds);
    const throughput = Number(scoring.rows_per_second);
    element.className = "result-summary";
    element.innerHTML = [
      '<div class="summary-grid">',
      `<div class="summary-item ${statusClass}"><span>状态</span><strong>${passed ? "通过" : "失败"}</strong></div>`,
      `<div class="summary-item"><span>全量样本</span><strong>${escapeHtml(scoring.input_row_count ?? "-")}</strong></div>`,
      `<div class="summary-item"><span>成功评分</span><strong>${escapeHtml(scoring.success_count ?? "-")}</strong></div>`,
      `<div class="summary-item"><span>失败评分</span><strong>${escapeHtml(scoring.failure_count ?? 0)}</strong></div>`,
      `<div class="summary-item"><span>空值 / 非有限值</span><strong>${escapeHtml(scoring.null_count ?? 0)} / ${escapeHtml(scoring.non_finite_count ?? 0)}</strong></div>`,
      `<div class="summary-item"><span>输出字段</span><strong>${escapeHtml(scoring.output_field || "-")}</strong></div>`,
      `<div class="summary-item"><span>批量引擎</span><strong>${escapeHtml(scoring.engine || "-")}</strong></div>`,
      `<div class="summary-item"><span>耗时 / 吞吐</span><strong>${Number.isFinite(elapsed) ? `${elapsed.toFixed(2)}s` : "-"} / ${Number.isFinite(throughput) ? `${Math.round(throughput)} 行/s` : "-"}</strong></div>`,
      "</div>",
      errorsHtml,
    ].join("");
    lastTaskId = taskId;
    signature = evidenceSignature;
    lastEmptyMessage = "";
  }

  /** @param {Record<string, any>} reproducibility */
  function renderReproducibilityEvidence(reproducibility = {}) {
    const summary = reproducibility?.summary || {};
    const rows = Array.isArray(reproducibility?.rows) ? reproducibility.rows : [];
    const element = /** @type {HTMLElement} */ ($("reproducibilitySummary"));
    const taskId = currentReproducibilityTaskId();
    rememberScoreEvidence("reproducibility", reproducibility, workbenchTaskId());
    if (!summary || Object.keys(summary).length === 0) {
      const emptyMessage = reproducibilityEmptyMessage();
      // While polling an active run, evidence payloads may transiently arrive
      // empty between populated ones (different backend writers update at
      // different times). Don't clobber a chart we've already rendered for
      // THIS task — that would let the next populated poll re-trigger the
      // precision-bar CSS entry animation, causing the bars to "keep
      // bouncing" each second.
      if (
        !taskFailedDuringNotebook(taskSession.task)
        && signature
        && lastTaskId === taskId
      ) {
        return;
      }
      if (
        !signature
        && emptyMessage === lastEmptyMessage
        && lastTaskId === taskId
      ) {
        return;
      }
      renderScoringEvidenceEmpty(emptyMessage);
      lastTaskId = taskId;
      signature = "";
      lastEmptyMessage = emptyMessage;
      return;
    }
    const evidenceSignature = reproducibilityEvidenceSignature(reproducibility, summary, rows);
    if (
      lastTaskId === taskId
      && signature === evidenceSignature
    ) {
      return;
    }
    // Animation policy: play the precision-bar entry animation only on the
    // FIRST populated render for a given task. Subsequent rebuilds caused by
    // real data drift (rows changed, summary updated) still rebuild the DOM
    // but with `data-animation="none"` so the bars do not visually replay.
    const shouldAnimatePrecisionChart = animatedTaskId !== taskId;
    const maxDiff = rows.reduce((current, row) => {
      const diff = row.abs_diff === null || row.abs_diff === undefined ? Number.NaN : Number(row.abs_diff);
      return Number.isFinite(diff) ? Math.max(current, diff) : current;
    }, 0);
    const rowLimit = 10;
    const rowItems = rows.slice(0, rowLimit).map((row) => {
      const diff = row.abs_diff === null || row.abs_diff === undefined ? Number.NaN : Number(row.abs_diff);
      const diffWidth = maxDiff > 0 && Number.isFinite(diff)
        ? Math.max(2, Math.min(100, (diff / maxDiff) * 100))
        : 0;
      return [
        `<div class="score-compare-row ${row.matched ? "matched" : "mismatched"}">`,
        `<span>${escapeHtml(row.row_index ?? "-")}</span>`,
        `<strong>${escapeHtml(formatScoreValue(row.score_code_model))}</strong>`,
        `<strong>${escapeHtml(formatScoreValue(row.score_submitted_pmml))}</strong>`,
        '<span class="score-diff-cell">',
        `<span>${escapeHtml(formatScoreValue(row.abs_diff))}</span>`,
        '<span class="score-diff-track" aria-hidden="true">',
        `<span class="score-diff-bar" style="width: ${diffWidth}%"></span>`,
        "</span>",
        "</span>",
        "</div>",
      ].join("");
    });
    const shouldShowRows = summary.status !== "pass";
    const rowsHtml = !shouldShowRows
      ? ""
      : rows.length
      ? [
          '<div class="score-compare-list">',
          '<div class="score-compare-row score-compare-head">',
          "<span>行号</span>",
          "<span>代码模型分</span>",
          "<span>PMML 分</span>",
          "<span>绝对差</span>",
          "</div>",
          ...rowItems,
          rows.length > rowLimit ? `<small>仅展示前 ${rowLimit} 行，共 ${rows.length} 行。</small>` : "",
          "</div>",
        ].join("")
      : '<div class="result-summary empty">暂无明细行。</div>';
    const precisionChartHtml = renderPrecisionConsistencyChart(rows, {
      animate: shouldAnimatePrecisionChart,
    });
    const statusClass = ["summary-item", reproducibilityStatusClass(summary.status)]
      .filter(Boolean)
      .join(" ");
    element.className = "result-summary";
    element.innerHTML = [
      '<div class="summary-grid">',
      `<div class="${statusClass}"><span>状态</span><strong>${escapeHtml(reproducibilityStatusLabel(summary.status))}</strong></div>`,
      `<div class="summary-item"><span>抽样行数</span><strong>${escapeHtml(reproducibility.sample_size ?? "-")}</strong></div>`,
      `<div class="summary-item"><span>6位小数不一致条数</span><strong>${escapeHtml(summary.mismatch_count ?? 0)}</strong></div>`,
      `<div class="summary-item"><span>最大绝对差</span><strong>${escapeHtml(formatScoreValue(summary.max_abs_diff))}</strong></div>`,
      "</div>",
      precisionChartHtml,
      rowsHtml,
    ].join("");
    lastTaskId = taskId;
    signature = evidenceSignature;
    lastEmptyMessage = "";
    if (shouldAnimatePrecisionChart) {
      animatedTaskId = taskId;
    }
  }

  return {
    resetReproducibilityRenderSignatures, renderScoringEvidenceEmpty,
    renderPmmlScoringEvidence, renderReproducibilityEvidence,
  };
}
