// @ts-check
import { renderReportDownloadCard } from "./report-download-card.js";
import { escapeHtml } from "./ui-utils.js";
import { safeSameOriginApiHref } from "./url-safety.js";

// File-type icons (brand/file-icons/*.svg, css/workbench-shell.css): a proper
// document icon with a coloured Word / Excel badge (2026-10-19 user feedback).
export const RAIL_ARTIFACT_ICONS = {
  doc: '<span class="file-type-icon rail-artifact-icon" data-kind="word" aria-hidden="true"></span>',
  sheet: '<span class="file-type-icon rail-artifact-icon is-sheet" data-kind="excel" aria-hidden="true"></span>',
};

/** @typedef {{icon: "doc" | "sheet", name: string, detail?: string, actions: {action: string, label: string}[]}} ArtifactRow */

/**
 * @param {{
 *   taskSession: ReturnType<typeof import("./task-session.js").createTaskSession>,
 *   completedReportReadyForDownloads: (step: {action: string}) => boolean,
 * }} options
 */
export function createConversationArtifacts({ taskSession, completedReportReadyForDownloads }) {
  /** @param {MouseEvent} event */
  function handleDriverReportDownloadClick(event) {
    const button = /** @type {Element | null} */ (event.target)?.closest?.("[data-driver-report-download]");
    if (!button || !taskSession.taskId) return;
    event.preventDefault();
    window.location.href = `api/tasks/${encodeURIComponent(taskSession.taskId)}/driver-report/download`;
  }

  /** @param {Record<string, any>} message */
  function agentMessageResultDatasetHtml(message) {
    const result = message?.metadata?.result_dataset;
    const datasetId = String(result?.dataset_id || "").trim();
    if (!datasetId) return "";
    const persistedHref = String(result?.download_url || "");
    const expectedPrefix = taskSession.taskId
      ? `/api/tasks/${encodeURIComponent(taskSession.taskId)}/datasets/${encodeURIComponent(datasetId)}/download?`
      : "";
    const href = expectedPrefix
      && persistedHref.startsWith(expectedPrefix)
      && persistedHref.includes("plan_id=")
      && persistedHref.includes("step_id=")
      && persistedHref.includes("output_ref=")
      && persistedHref.includes("expected_content_hash=")
      ? safeSameOriginApiHref(persistedHref)
      : "";
    if (!href) return "";
    const title = String(result?.title || "结果数据集已生成");
    const downloadLabel = String(result?.download_label || "下载结果数据集");
    return [
      '<section class="result-dataset-download">',
      '<div class="result-dataset-download-copy">',
      `<strong>${escapeHtml(title)}</strong>`,
      // The dataset id is for tracing only; it rides in the tooltip.
      `<span title="${escapeHtml(datasetId)}">包含这一步处理后的全部样本行</span>`,
      '</div>',
      `<a class="button compact primary" data-result-dataset-download href="${escapeHtml(href)}" download>${escapeHtml(downloadLabel)}</a>`,
      '</section>',
    ].join("");
  }

  // 2026-10-19 (plan batch 3 follow-up): a finished validation report shows its
  // files in the conversation as well as in the rail's 产物 list. The actions
  // reuse the rail's handlers, so preview and download behave identically.
  /** @param {ArtifactRow[]} rows */
  function artifactCardHtml(rows = []) {
    const items = rows.filter(Boolean);
    if (!items.length) return "";
    return [
      '<section class="artifact-card" aria-label="产物">',
      ...items.map((row) => [
        '<div class="artifact-row">',
        RAIL_ARTIFACT_ICONS[row.icon] || RAIL_ARTIFACT_ICONS.doc || "",
        '<span class="artifact-row-name">',
        `<b>${escapeHtml(row.name)}</b>`,
        row.detail ? `<small>${escapeHtml(row.detail)}</small>` : "",
        "</span>",
        '<span class="artifact-row-actions">',
        ...(row.actions || []).map((action) => (
          `<button type="button" class="artifact-action" data-artifact-action="${escapeHtml(action.action)}">${escapeHtml(action.label)}</button>`
        )),
        "</span>",
        "</div>",
      ].join("")),
      "</section>",
    ].join("");
  }

  /** @param {Record<string, any>} message */
  function agentMessageValidationArtifactsHtml(message) {
    if (message?.stage !== "word_report_ready" || message?.metadata?.report_ready !== true) return "";
    // Same readiness check as the rail's 产物 rows: the report exists, the task
    // finished, and no report job is rewriting it right now.
    if (!completedReportReadyForDownloads({ action: "report" })) return "";
    return artifactCardHtml([
      {
        icon: "doc",
        name: "验证报告",
        detail: "Word，按确认后的报告文案生成",
        actions: [
          { label: "预览", action: "previewWordReport" },
          { label: "下载Word", action: "downloadWordReport" },
        ],
      },
      {
        icon: "sheet",
        name: "指标明细",
        detail: "Excel，平台计算的全部指标",
        actions: [{ label: "下载Excel", action: "downloadExcelAnalysis" }],
      },
    ]);
  }

  /** @param {Record<string, any>} message */
  function agentMessageReportDownloadHtml(message) {
    return renderReportDownloadCard(message, { task: taskSession.task });
  }

  return {
    agentMessageReportDownloadHtml, agentMessageResultDatasetHtml, agentMessageValidationArtifactsHtml,
    handleDriverReportDownloadClick,
  };
}
