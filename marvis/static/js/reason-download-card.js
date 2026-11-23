import { escapeHtml } from "./ui-utils.js";
import { safeSameOriginApiHref } from "./url-safety.js";
import { t } from "./i18n.js";

export function renderReasonDownloadCard(message) {
  const downloads = (Array.isArray(message?.metadata?.reason_downloads)
    ? message.metadata.reason_downloads
    : [])
    .map((item) => ({ ...item, download_url: safeSameOriginApiHref(item?.download_url) }))
    .filter((item) => item.download_url);
  if (!downloads.length) return "";
  const messageId = String(message?.id || "reasons").replace(/[^a-zA-Z0-9_-]/g, "_");
  const links = downloads.map((item, index) => {
    const systemLabel = item.label_is_system === true || !(item.detail_label || item.label);
    const sourceLabel = item.detail_label
      ? String(item.detail_label)
      : systemLabel ? String(item.label || "原因码附件").replace(/^下载\s*/, "") : String(item.label);
    const label = systemLabel ? t(sourceLabel) : sourceLabel;
    const labelId = `reason-download-${messageId}-${index}`;
    return [
      '<div class="report-result-download-item">',
      `<span id="${labelId}" title="${escapeHtml(label)}"${systemLabel ? "" : ' translate="no"'}>${escapeHtml(label)}</span>`,
      `<a class="button compact primary" data-agent-reason-download href="${escapeHtml(item.download_url)}" aria-describedby="${labelId}" download>下载</a>`,
      '</div>',
    ].join("");
  }).join("");
  return [
    '<section class="result-dataset-download report-result-download reason-result-download">',
    '<div class="report-result-download-header">',
    '<div class="result-dataset-download-copy"><strong>逐户原因码</strong></div>',
    '</div>',
    `<div class="report-result-download-list">${links}</div>`,
    '</section>',
  ].join("");
}
