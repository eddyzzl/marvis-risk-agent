import { escapeHtml } from "../ui-utils.js";
import { copyResultIdentifier, isRawResultTextColumn, resultNumberText, tableCellSpec, tableDisplayColumns, typedResultCell } from "../typed-result-cells.js";

const MOUNTED = new WeakSet();

export function renderWorkflowDataWidget({
  title = "数据结果",
  chartHtml = "",
  tableHtml = "",
  table = null,
  taskId = "",
  rowCount = 0,
  index = 0,
} = {}) {
  if (table) {
    tableHtml = renderWorkflowTable(table, { taskId });
    rowCount = Array.isArray(table.rows) ? table.rows.length : 0;
  }
  const filter = Number(rowCount) > 20
    ? `<button type="button" class="workflow-widget-toggle workflow-widget-filter-toggle" data-workflow-widget-filter-toggle data-gate-passive-control aria-expanded="false" aria-label="筛选当前表格">
        <svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5"/><path d="m13 13 4 4"/></svg>
      </button>
      <label class="workflow-widget-search" hidden>
        <span class="sr-only">筛选${escapeHtml(String(title))}</span>
        <input type="search" data-workflow-widget-filter placeholder="筛选当前组件…" autocomplete="off">
      </label>`
    : "";
  return `<section class="workflow-data-widget" data-workflow-widget data-widget-index="${Number(index) || 0}" style="--widget-order:${Number(index) || 0}">
    <header class="workflow-widget-head">
      <span class="workflow-widget-glyph" aria-hidden="true">${workflowWidgetGlyph(title)}</span>
      <span class="workflow-widget-title">
        <strong>${escapeHtml(String(title))}</strong>
      </span>
      <span class="workflow-widget-tools">
        ${filter}
        <button type="button" class="workflow-widget-toggle" data-workflow-widget-toggle data-gate-passive-control aria-expanded="true" aria-label="收起${escapeHtml(String(title))}">
          <span aria-hidden="true">⌃</span>
        </button>
      </span>
    </header>
    <div class="workflow-widget-body">
      ${chartHtml}
      <div class="agent-inline-table-scroll workflow-widget-scroll">${tableHtml}</div>
      <div class="workflow-widget-empty" hidden>没有匹配的行</div>
    </div>
  </section>`;
}

export function renderWorkflowTable(table, context = {}) {
  const columns = tableDisplayColumns(table);
  const rows = Array.isArray(table?.rows) ? table.rows : [];
  return `<table><thead><tr>${columns.map((label, index) => `<th${table.presentation?.raw_headers?.includes(index) ? ' translate="no"' : ""}>${escapeHtml(String(label))}</th>`).join("")}</tr></thead><tbody>${rows.map((row, r) => `<tr>${(Array.isArray(row) ? row : [row]).map((value, c) => {
    const cell = typedResultCell(value, tableCellSpec(table, r, c), { ...context, rawColumn: isRawResultTextColumn(columns[c]) });
    return `<td class="${cell?.cls || "cell-text"}">${cell?.html || `<span translate="no">${escapeHtml(resultNumberText(value))}</span>`}</td>`;
  }).join("")}</tr>`).join("")}</tbody></table>`;
}

export function mountWorkflowWidgetInteractions(root = document) {
  if (!root || MOUNTED.has(root) || typeof root.addEventListener !== "function") return;
  MOUNTED.add(root);
  root.addEventListener("click", handleWorkflowWidgetClick);
  root.addEventListener("input", handleWorkflowWidgetInput);
}

export function handleWorkflowWidgetClick(event) {
  const copy = event.target?.closest?.("[data-result-copy]");
  if (copy) { void copyResultIdentifier(copy); return; }
  const filterToggle = event.target?.closest?.("[data-workflow-widget-filter-toggle]");
  if (filterToggle) {
    const widget = filterToggle.closest("[data-workflow-widget]");
    const search = widget?.querySelector(".workflow-widget-search");
    const input = search?.querySelector("input");
    if (!search || !input) return;
    search.hidden = !search.hidden;
    filterToggle.setAttribute("aria-expanded", String(!search.hidden));
    if (search.hidden) {
      input.value = "";
      handleWorkflowWidgetInput({ target: input });
    } else {
      input.focus();
    }
    return;
  }
  const toggle = event.target?.closest?.("[data-workflow-widget-toggle]");
  if (!toggle) return;
  const widget = toggle.closest("[data-workflow-widget]");
  if (!widget) return;
  const collapsed = widget.classList.toggle("is-collapsed");
  toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
  const label = widget.querySelector(".workflow-widget-title strong")?.textContent || "数据组件";
  toggle.setAttribute("aria-label", `${collapsed ? "展开" : "收起"}${label}`);
}

export function handleWorkflowWidgetInput(event) {
  const input = event.target?.closest?.("[data-workflow-widget-filter]");
  if (!input) return;
  const widget = input.closest("[data-workflow-widget]");
  if (!widget) return;
  const query = String(input.value || "").trim().toLocaleLowerCase();
  const rows = [...widget.querySelectorAll("tbody tr, .result-field-list > .result-field")];
  let visible = 0;
  rows.forEach((row) => {
    const matched = !query || String(row.textContent || "").toLocaleLowerCase().includes(query);
    row.hidden = !matched;
    if (matched) visible += 1;
  });
  const empty = widget.querySelector(".workflow-widget-empty");
  if (empty) empty.hidden = visible > 0;
}

function workflowWidgetGlyph(title) {
  const text = String(title || "");
  if (/特征|变量/.test(text)) return "◇";
  if (/模型|建模|算法|训练|实验|指标/.test(text)) return "▥";
  if (/拼接|匹配|键/.test(text)) return "⇄";
  if (/样本|切分|分布|质量|缺失/.test(text)) return "◫";
  if (/报告|产物/.test(text)) return "↗";
  return "∷";
}
