// @ts-check
import { $, escapeHtml, signatureFromParts } from "./ui-utils.js";
import { attachResultCardInteractions, scoreEvidenceTile, validationMetricCardHtml, validationMetricCardModel } from "./result-cards.js";
import { attachMetricTooltip, attachRocInteractions, renderMetricTableSection } from "./metric-tables.js";

/** @typedef {Record<string, any>} Data */
/** @typedef {{title?: string, tables?: Array<{title?: string, layout?: string, headers?: unknown[], curves?: Data}>}} Section */
/** @typedef {{kind: string, data: Data, taskId: string | null}} ScoreEvidence */
/** @typedef {{values: Data, valuesTaskId: string | null, tableSections: Section[], scoreEvidence: ScoreEvidence | null, sectionsOwnerId: string | null}} MetricState */

/**
 * @param {{
 *   taskSession: {taskId: string | null, task: Data | null, panels: {metrics: MetricState}},
 *   renderSignatures: {metricPreview: string, metricPreviewTaskId: string, metricPreviewAnimatedTaskId: string},
 *   workbenchTask: () => Data | null, workbenchTaskId: () => string | null,
 *   renderMetricSectionVisibility: () => void, taskFailureStage: (task: Data | null) => string | null,
 *   usesPmmlScoringWorkflow: (task: Data | null) => boolean,
 * }} options
 */
export function createValidationMetricPreview({
  taskSession, renderSignatures, workbenchTask, workbenchTaskId, renderMetricSectionVisibility,
  taskFailureStage, usesPmmlScoringWorkflow,
}) {
  /** @param {string} taskId @param {Data} metricValues @param {unknown[]} tableSections */
  function metricPreviewSignature(taskId, metricValues, tableSections, emptyMessage = "") {
    return signatureFromParts([
      taskId || "",
      emptyMessage || "",
      metricValues || {},
      tableSections || [],
    ]);
  }

  function metricPreviewEmptyMessage(task = taskSession.task) {
    const stage = taskFailureStage(task);
    if (stage === "notebook") {
      return usesPmmlScoringWorkflow(task)
        ? "PMML打分测试未通过，暂不展示效果&稳定性指标。"
        : "模型可复现性验证未通过，暂不展示效果&稳定性指标。";
    }
    if (stage === "metrics") {
      return "模型效果&稳定性验证失败，修复后重新生成指标概览。";
    }
    if (stage === "scan") {
      return "材料完备性验证未通过，暂不展示效果&稳定性指标。";
    }
    return "效果&稳定性验证完成后展示";
  }

  function renderMetricPreviewEmpty(message = metricPreviewEmptyMessage()) {
    const element = $("metricPreview");
    if (!element) return;
    element.innerHTML = `<div class="result-summary empty">${escapeHtml(message)}</div>`;
  }

  /** @param {Data} metricValues @param {unknown} _workbookSource @param {Section[]} sections */
  function renderMetricPreview(
    metricValues = taskSession.panels.metrics.values,
    _workbookSource = null,
    sections = taskSession.panels.metrics.tableSections,
  ) {
    const metrics = taskSession.panels.metrics;
    renderMetricSectionVisibility();
    metrics.values = metricValues || {};
    metrics.valuesTaskId = taskSession.taskId || null;
    metrics.tableSections = Array.isArray(sections) ? sections : [];

    // Identical metric payloads (same taskId + same values + same sections) must
    // leave the existing DOM intact so charts and KPI cards do not replay their
    // animations or drop hover state during the per-second polling loop.
    const previewTaskId = metrics.valuesTaskId || "";
    const emptyMessage = metricPreviewEmptyMessage();
    const scoreTile = metrics.scoreEvidence && metrics.scoreEvidence.taskId === workbenchTaskId()
      ? scoreEvidenceTile(metrics.scoreEvidence)
      : null;
    const cardTitle = String(workbenchTask()?.model_name || "");
    const nextSignature = metricPreviewSignature(
      previewTaskId,
      metrics.values,
      [metrics.tableSections, scoreTile, cardTitle],
      emptyMessage,
    );
    if (
      renderSignatures.metricPreviewTaskId === previewTaskId
      && renderSignatures.metricPreview === nextSignature
    ) {
      return;
    }
    renderSignatures.metricPreviewTaskId = previewTaskId;
    renderSignatures.metricPreview = nextSignature;

    // VD-9: play the databar/KPI-bar entry animation only on the first
    // populated metric render for this task - later rebuilds triggered by
    // real data drift (polling) still rebuild the DOM but skip the replay,
    // mirroring the reproducibility precision-bar animation policy above.
    const shouldAnimateMetricBars = renderSignatures.metricPreviewAnimatedTaskId !== previewTaskId;

    // Extract the standalone ROC&KS section so each curve can sit beneath
    // its matching KPI card. The original section is dropped from the
    // visible list (we render 6 sections, not 7).
    /** @type {Data | null} */
    let rocCurves = null;
    const visibleSections = metrics.tableSections.filter((section) => {
      const tables = Array.isArray(section?.tables) ? section.tables : [];
      const isRocSection =
        (tables[0] && tables[0].layout === "roc_ks_curve")
        || (section && section.title === "ROC&KS 曲线");
      if (isRocSection) {
        rocCurves = (tables[0] && tables[0].curves) || null;
        return false;
      }
      return true;
    });

    if (visibleSections.length === 0) {
      renderMetricPreviewEmpty(emptyMessage);
      return;
    }
    // D12 (batch 6a) + 2026-10-19 user feedback: one result card in the
    // conversation, everything open and nothing twice. The card's summary
    // already shows the overall KPIs, the monthly trend and the stress test, so
    // only the other sections follow it (the stress section keeps its coverage
    // table; the ROC/KS curves stand on their own).
    /** @type {Set<string | undefined>} */
    const summarizedLayouts = new Set(["kpi_cards", "trend_table"]);
    const detailSections = /** @type {Section[]} */ (metrics.tableSections
      .map((section) => {
        const tables = Array.isArray(section?.tables) ? section.tables : [];
        if (tables.some((table) => summarizedLayouts.has(table?.layout))) return null;
        if (String(section?.title || "").includes("压力测试")) {
          const coverage = tables.filter((table) => !(table?.headers || []).some((header) => /delta/i.test(String(header))));
          return coverage.length
            ? { ...section, title: coverage.length === 1 ? (coverage[0].title || section.title) : section.title, tables: coverage }
            : null;
        }
        return section;
      })
      .filter(Boolean));
    const sectionHtml = detailSections
      .map((section, index) => renderMetricTableSection(section, index, { rocCurves, animate: shouldAnimateMetricBars }))
      .join("");
    /** @type {HTMLElement} */ ($("metricPreview")).innerHTML = validationMetricCardHtml(
      validationMetricCardModel(metrics.tableSections),
      { title: cardTitle, scoreTile, detailsHtml: sectionHtml },
    );
    attachRocInteractions($("metricPreview"));
    attachMetricTooltip($("metricPreview"));
    attachResultCardInteractions($("resultScrollContent"));
    if (shouldAnimateMetricBars) {
      renderSignatures.metricPreviewAnimatedTaskId = previewTaskId;
    }
  }

  /** @param {string} kind @param {Data} data @param {string | null} taskId */
  function rememberScoreEvidence(kind, data, taskId) {
    const metrics = taskSession.panels.metrics;
    const populated = data && Object.keys(data).length;
    // Polls can arrive empty between populated ones; keep what this model showed.
    if (!populated && metrics.scoreEvidence?.taskId === taskId) return;
    const next = populated ? { kind, taskId, data } : null;
    if (JSON.stringify(next) === JSON.stringify(metrics.scoreEvidence)) return;
    metrics.scoreEvidence = next;
    // The sections on screen may still be another model's while a switch loads.
    if (metrics.tableSections.length && metrics.sectionsOwnerId === taskId) renderMetricPreview();
  }

  return { rememberScoreEvidence, renderMetricPreview, renderMetricPreviewEmpty };
}
