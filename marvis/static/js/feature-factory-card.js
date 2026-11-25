import { escapeHtml } from "./ui-utils.js";
import { safeSameOriginApiHref } from "./url-safety.js";

export function renderFeatureFactoryCard(message) {
  const metadata = message?.metadata || {};
  if (metadata.feature_factory_setup_required) {
    return '<button type="button" class="button compact secondary" data-agent-inspector-item="featureFactoryPanel">填写明细特征口径</button>';
  }
  const result = metadata.feature_factory_result;
  if (!result) return "";
  const links = (result.downloads || []).map(item => ({...item, href: safeSameOriginApiHref(item.download_url)})).filter(item => item.href);
  if (links.length !== 2) return "";
  return '<section class="result-dataset-download" data-result-delivery>'
    + '<div class="result-dataset-download-copy"><strong>明细特征已生成</strong></div>'
    + '<div class="data-workspace-actions">'
    + links.map(item => `<a class="button compact primary" href="${escapeHtml(item.href)}" download>${escapeHtml(item.label)}</a>`).join("")
    + `<button type="button" class="button compact secondary" data-feature-factory-use="${escapeHtml(result.request_id)}" data-proposal-hash="${escapeHtml(result.proposal_hash)}">选择为活动数据…</button>`
    + '</div></section>';
}
