// Presentation contracts never replace the evidence value. Legacy structured
// values remain inspectable, but are not spread across the default table view.
import { escapeHtml } from "./ui-utils.js";
import { isRawColumnHeader } from "./raw-columns.js";

const TYPES = new Set(["number", "status", "file", "identifier", "key_values", "text"]);
const TONES = new Set(["good", "warn", "bad", "info", "muted"]);
const DECIMAL = /^[+-]?(?:\d+(?:,\d{3})*(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?%?$/i;

export function isRawResultTextColumn(header) {
  const name = String(header || "").trim();
  return (isRawColumnHeader(name) && !/文件|路径|file|path/i.test(name))
    || /^(特征[AB]|feature[ _][ab])$/i.test(name)
    || /分箱|区间|interval|bucket|^bin$|^(train|test|oot)(?:\s*[(（]|$)/i.test(name);
}

function rawText(value) {
  if (value == null) return "";
  if (typeof value !== "object") return String(value);
  try { return JSON.stringify(value, null, 2); } catch (_) { return ""; }
}

function protectedText(value) {
  return `<span translate="no">${escapeHtml(rawText(value))}</span>`;
}

function details(value) {
  return { cls: "cell-detail", platform: true, html: `<details class="result-cell-detail" data-gate-passive-control><summary>查看明细</summary><pre translate="no">${escapeHtml(rawText(value))}</pre></details>` };
}

export function resultNumberText(value, decimals = 4) {
  const raw = rawText(value).trim();
  if (!DECIMAL.test(raw)) return raw;
  const suffix = raw.endsWith("%") ? "%" : "";
  const number = Number(raw.replaceAll(",", "").replace(/%$/, ""));
  if (!Number.isFinite(number)) return raw;
  const places = Number.isInteger(decimals) ? Math.min(6, Math.max(0, decimals)) : 4;
  // Keep integers/short decimals as written, including percentage units. A
  // display precision is not permission to scale or recompute a metric.
  const fractional = raw.replace(/%$/, "").split(".")[1] || "";
  if (!/[eE]/.test(raw) && fractional.length <= places) return raw;
  return `${number.toFixed(places)}${suffix}`;
}

function fileUrl(url, taskId) {
  if (!taskId || typeof url !== "string") return "";
  const prefix = `/api/artifacts/tasks/${encodeURIComponent(taskId)}/`;
  if (!url.startsWith(prefix) || /[?#\\\u0000-\u0020]/.test(url)) return "";
  try {
    const parts = url.slice(prefix.length).split("/").map(decodeURIComponent);
    if (parts.some(part => !part || part === "." || part === ".." || /[/\\\u0000-\u001f]/.test(part))) return "";
  } catch (_) { return ""; }
  // Resolve beneath document.baseURI, including a JupyterHub proxy mount.
  return url.slice(1);
}

export function typedResultCell(value, spec, context = {}) {
  const type = TYPES.has(spec?.type) ? spec.type : "";
  const raw = rawText(value);
  if (!type) {
    if (typeof value === "string" && context.rawColumn) return { cls: "cell-text", platform: true, html: protectedText(value) };
    if ((value !== null && typeof value === "object") || /^\s*[{[]/.test(raw)) return details(value);
    if (/^(?:\/|[A-Za-z]:[/\\])/.test(raw)) return typedResultCell(value, { type: "file" }, context);
    if (/^(?:sha256:)?[a-f\d]{32,}$/i.test(raw)) return typedResultCell(value, { type: "identifier" }, context);
    return null;
  }
  if (type === "number") return { cls: "cell-number", platform: true, html: protectedText(resultNumberText(value, spec.decimals)) };
  if (type === "status") return {
    cls: "cell-tag", platform: true,
    html: `<span class="result-tag" data-tone="${TONES.has(spec.tone) ? spec.tone : "muted"}"${spec.raw_label ? ' translate="no"' : ""}>${escapeHtml(spec.label || raw)}</span>`,
  };
  if (type === "file") {
    const label = rawText(spec.label || raw).split(/[\\/]/).pop() || "文件";
    const href = fileUrl(spec.download_url, context.taskId);
    const copy = /[a-f\d]{32,}/i.test(label)
      ? `<button type="button" class="result-copy" data-result-copy="${escapeHtml(label)}" data-gate-passive-control>复制</button><span class="result-copy-status" role="status"></span>` : "";
    const file = href
      ? `<a class="result-file-link" data-result-file-download href="${escapeHtml(href)}" download="${escapeHtml(label)}" translate="no">${escapeHtml(label)}</a>`
      : `<span class="result-file-name" translate="no">${escapeHtml(label)}</span>`;
    return { cls: "cell-file", platform: true, html: `<span class="result-file">${file}${copy}</span>` };
  }
  if (type === "identifier") return {
    cls: "cell-identifier", platform: true,
    html: `<span class="result-identifier"><code translate="no">${escapeHtml(raw.slice(0, 8))}${raw.length > 8 ? "…" : ""}</code><button type="button" class="result-copy" data-result-copy="${escapeHtml(raw)}" data-gate-passive-control>复制</button><span class="result-copy-status" role="status"></span></span>`,
  };
  if (type === "key_values") {
    if ((context.depth || 0) >= 4 || !Array.isArray(spec.entries)) return details(value);
    const html = spec.entries.slice(0, 100).map(entry => {
      const cell = typedResultCell(entry.value, entry.spec, { ...context, depth: (context.depth || 0) + 1 });
      return `<div><dt${entry.raw_label ? ' translate="no"' : ""}>${escapeHtml(entry.label || "")}</dt><dd>${cell?.html || protectedText(entry.value)}</dd></div>`;
    }).join("");
    const remaining = spec.truncated || spec.entries.length > 100 ? details(value).html : "";
    return { cls: "cell-key-values", platform: true, html: `<dl class="result-cell-values">${html}</dl>${remaining}` };
  }
  if (spec.detail) return details(value);
  return { cls: "cell-text", platform: true, html: spec.label != null ? escapeHtml(String(spec.label)) : protectedText(value) };
}

export function tableCellSpec(table, row, column) {
  return table?.presentation?.version === 1 ? table.presentation.cells?.[row]?.[column] : undefined;
}

export function tableDisplayColumns(table) {
  const raw = table?.columns || table?.headers || [];
  const labels = table?.presentation?.version === 1 ? table.presentation.columns : null;
  return Array.isArray(labels) && labels.length === raw.length ? labels : raw;
}

export async function copyResultIdentifier(button) {
  const value = button?.getAttribute?.("data-result-copy");
  if (value == null) return;
  const status = button.parentElement?.querySelector(".result-copy-status");
  try {
    await navigator.clipboard.writeText(value);
    if (status) status.textContent = "已复制";
  } catch (_) {
    if (status) status.textContent = "复制失败";
  }
}
