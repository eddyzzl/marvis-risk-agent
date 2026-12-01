import { escapeHtml } from "./ui-utils.js";
import { safeSameOriginApiHref } from "./url-safety.js";
import { renderReasonDownloadCard } from "./reason-download-card.js";
import { renderFeatureFactoryCard } from "./feature-factory-card.js";

function reportName(report, task, multiple) {
  if (report.model_name) return { text: String(report.model_name), raw: true };
  if (!multiple && task?.model_name) return { text: String(task.model_name), raw: true };
  if (report.detail_label) return { text: String(report.detail_label), raw: false };
  if (report.recipe) return { text: String(report.recipe), raw: true };
  if (task?.model_name) return { text: String(task.model_name), raw: true };
  const label = task?.task_type === "portfolio" && report.label === "下载模型开发报告"
    ? "下载组合分析报告"
    : String(report.label || "下载分析报告");
  return { text: label.replace(/^下载\s*/, ""), raw: false };
}

function bundleHref(reports, task) {
  if (reports.length <= 4 || !task?.id) return "";
  const ids = [];
  for (const report of reports) {
    const match = /^api\/tasks\/([^/]+)\/driver-reports\/([a-f0-9]{24})\/download$/.exec(report.download_url);
    if (!match) return "";
    let taskId;
    try { taskId = decodeURIComponent(match[1]); } catch (_error) { return ""; }
    if (taskId !== String(task.id) || ids.includes(match[2])) return "";
    ids.push(match[2]);
  }
  const query = new URLSearchParams(ids.map((id) => ["report_id", id]));
  return `api/tasks/${encodeURIComponent(task.id)}/driver-reports/download?${query}`;
}

function servicingDownloads(message) {
  const items = message?.metadata?.post_loan_downloads;
  if (!Array.isArray(items)) return "";
  const links = items.map(item => {
    const href = safeSameOriginApiHref(item?.download_url);
    if (!href) return "";
    return `<a class="button compact secondary" data-agent-servicing-download href="${escapeHtml(href)}" download>${escapeHtml(item.label || "下载逐户明细")}</a>`;
  }).join("");
  return links ? '<section class="result-dataset-download" data-result-delivery>' + links + '</section>' : "";
}

export function renderReportDownloadCard(message, { task = null } = {}) {
  const reasonDownloads = renderReasonDownloadCard(message) + renderFeatureFactoryCard(message) + servicingDownloads(message);
  const multiple = Array.isArray(message?.metadata?.report_downloads)
    ? message.metadata.report_downloads
    : [];
  const reports = (multiple.length ? multiple : [message?.metadata?.report_download])
    .map((report) => ({ ...report, download_url: safeSameOriginApiHref(report?.download_url) }))
    .filter((report) => report.download_url);
  if (!reports.length) return reasonDownloads;
  const allHref = bundleHref(reports, task);
  const links = reports.map((report, index) => {
    const name = reportName(report, task, reports.length > 1);
    const title = [name.text, report.experiment_id].filter(Boolean).join(" · ");
    const labelId = `report-download-${String(message?.id || "report").replace(/[^a-zA-Z0-9_-]/g, "_")}-${index}`;
    return [
      '<div class="report-result-download-item">',
      `<span id="${labelId}" title="${escapeHtml(title)}"${name.raw ? ' translate="no"' : ""}>${escapeHtml(name.text)}</span>`,
      `<a class="button compact primary" data-agent-report-download href="${escapeHtml(report.download_url)}" aria-describedby="${labelId}" download>下载</a>`,
      '</div>',
    ].join("");
  }).join("");
  return [
    '<section class="result-dataset-download report-result-download">',
    '<div class="report-result-download-header">',
    '<div class="result-dataset-download-copy">',
    `<strong>${reports.length > 1 ? `已生成 ${reports.length} 份分析报告` : "分析报告已生成"}</strong>`,
    '<span>Excel 报告包含完整指标、说明和 Agent 建议</span>',
    '</div>',
    allHref ? `<a class="button compact secondary" data-agent-reports-download-all href="${escapeHtml(allHref)}" download>全部下载</a>` : "",
    '</div>',
    `<div class="report-result-download-list">${links}</div>`,
    '</section>',
  ].join("") + reasonDownloads;
}
