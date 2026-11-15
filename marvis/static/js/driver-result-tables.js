import { escapeHtml } from "./ui-utils.js";
import { platformLabelSource } from "./platform-labels.js";
import { fieldListHtml, fieldListModel, presentedCellHtml } from "./table-presentation.js";
import { isRawResultTextColumn, resultNumberText, tableCellSpec, tableDisplayColumns, typedResultCell } from "./typed-result-cells.js";
import { columnFractions, parseNumeric, psiTier, psiTooltipText } from "./render-metrics.js";
import { metricHeaderShouldRightAlign, renderCalibrationCard, renderScoreBandCard, renderVintageCurvesCard } from "./metric-tables.js";
import { resultSummaryHtml } from "./result-summary.js";
import { renderWorkflowDataWidget } from "./v2/workflow_widgets.js";

const FIELD_LABEL_HEADERS = /^(特征|特征A|特征B|字段|变量|列|feature|field|column)$/i;

function driverColumnKindFromHeader(headerLabel) {
  const label = String(headerLabel || "").trim();
  if (!label) return "text";
  if (/^PSI$/i.test(label)) return "psi";
  if (/(匹配率|命中率|缺失率|占比|比例|坏率|坏账率|审批率|通过率|match rate|hit rate|missing rate|share|proportion|bad rate|bad.debt rate|approval rate|pass rate)/i.test(label)) return "databar-percent";
  if (/^(KS|KS\(%\)|AUC|AUC\(%\)|IV|VIF|重要性|相关系数|预期利润|Gain|Lift|Importance|Correlation|Expected profit)/i.test(label)) return "databar";
  if (/(行数|列数|样本数|记录数|新增列|特征数|数量|个数|row count|column count|sample count|record count|new columns|feature count|quantity|count)/i.test(label)) return "integer";
  return "text";
}

function driverIntegerText(value) {
  const numeric = parseNumeric(value);
  return numeric === null ? String(value ?? "") : String(Math.trunc(numeric));
}

// These cells display platform values; task identity only scopes typed artifact links.
function driverTableCellHtml(value, rowIndex, columnIndex, headerLabel, kind, fractionsForColumn, presentation, rawColumn = false, taskId = "") {
  const raw = value ?? "";
  const displayRaw = resultNumberText(raw, presentation?.decimals);
  const platformValue = /^(状态|结果|检查结果|校验结果|判断|结论|建议|Agent建议|Agent 建议|风险等级|Status|Result|Check result|Validation result|Verdict|Conclusion|Recommendation|Suggestion|Agent suggestion|Risk level)$/i.test(String(headerLabel || "").trim());
  if (!rawColumn && columnIndex === 0 && /^(算法|algorithm|recipe)$/i.test(String(headerLabel).trim())
      && typeof value === "string" && /\s★$/.test(value)) {
    const label = String(raw).replace(/\s★$/, "");
    return {
      cls: "cell-text cell-champion",
      html: `<span class="champion-badge" data-tip="表现最优，当前推荐候选"><span translate="no">${escapeHtml(label)}</span></span>`,
      platform: true,
    };
  }
  const typed = typedResultCell(value, presentation, {
    taskId, rawColumn: rawColumn || isRawResultTextColumn(headerLabel),
  });
  if (typed && typed.cls !== "cell-number") return typed;
  // Status codes read as tags and evidence strings as metric chips
  // (js/table-presentation.js); the raw text stays in the tooltip.
  const identifierColumn = /特征|变量|字段|名称|文件|路径|列名|类别|分类|数据源|feature|variable|field|name|file|path|column|category|source|^id$/i.test(String(headerLabel || ""));
  const presented = !identifierColumn && (columnIndex > 0 || platformValue)
    ? presentedCellHtml(raw) : null;
  if (presented) return { ...presented, platform: true };
  if (kind === "psi") {
    const numeric = parseNumeric(raw);
    const thresholds = [0.02, 0.10];
    const tier = psiTier(numeric, thresholds);
    const tip = psiTooltipText(numeric, thresholds);
    const stripMarker = numeric === null
      ? ""
      : `<i class="psi-marker" style="left:${Math.min(Math.abs(numeric) / 0.20, 1) * 100}%"></i>`;
    return {
      cls: "cell-psi",
      platform: true,
      html: `<span class="psi-cell" data-tip="${escapeHtml(tip)}">`
        + `<span class="psi-value" data-tier="${tier}">${escapeHtml(displayRaw)}</span>`
        + `<span class="psi-strip"><span></span><span></span><span></span>${stripMarker}</span>`
        + `</span>`,
    };
  }
  if (kind === "integer") {
    return { cls: "cell-number cell-integer", html: escapeHtml(driverIntegerText(raw)) };
  }
  if (kind === "matrix-heat") {
    // Migration matrix: each cell is shaded by its own 0..1 rate (U13). The
    // printed value stays the platform's; 无观测 cells stay plain.
    const numeric = parseNumeric(raw);
    if (numeric === null) return { cls: "cell-matrix-heat is-empty", html: escapeHtml(displayRaw), platform: raw === "无观测" };
    const heat = Math.max(0, Math.min(1, numeric));
    const strong = heat >= 0.65 ? " data-strong" : "";
    return {
      cls: "cell-matrix-heat",
      platform: true,
      html: `<span class="matrix-heat" style="--heat:${heat.toFixed(4)}"${strong} title="${escapeHtml(`${headerLabel} ${raw}`)}">${escapeHtml(displayRaw)}</span>`,
    };
  }
  if (kind === "databar" || kind === "databar-percent") {
    const fraction = fractionsForColumn.get(rowIndex);
    if (fraction !== undefined && parseNumeric(raw) !== null) {
      const tip = `${headerLabel} ${raw}`;
      return {
        cls: "cell-databar",
        platform: true,
        // VD-9: driver-timeline tables render once and are never rebuilt in
        // place (see comment on agentMessageTablesHtml below), so the entry
        // animation is always safe to play here - no data-animation gate
        // needed, unlike the polled validation metric preview above.
        html: `<span class="databar" data-color="primary" data-tip="${escapeHtml(tip)}" style="--fraction:${fraction.toFixed(4)};--bar-index:${rowIndex}">`
          + `<span class="databar-fill"></span>`
          + `<span class="databar-label">${escapeHtml(displayRaw)}</span>`
          + `</span>`,
      };
    }
    if (metricHeaderShouldRightAlign(headerLabel) && parseNumeric(raw) !== null) {
      return { cls: "cell-number", html: escapeHtml(displayRaw) };
    }
    return { cls: "cell-text", html: escapeHtml(displayRaw) };
  }
  if (metricHeaderShouldRightAlign(headerLabel) && parseNumeric(raw) !== null) {
    return { cls: "cell-number", html: escapeHtml(displayRaw) };
  }
  return { cls: "cell-text", html: escapeHtml(displayRaw), platform: platformValue };
}

export function driverTableChartHtml(chart) {
  if (!chart || typeof chart !== "object") return "";
  if (chart.kind === "calibration_curve") {
    if (!Array.isArray(chart.points) || chart.points.length === 0) return "";
    return `<div class="agent-inline-table-chart">${renderCalibrationCard(chart)}</div>`;
  }
  if (chart.kind === "score_band_bars") {
    if (!Array.isArray(chart.bands) || chart.bands.length === 0) return "";
    return `<div class="agent-inline-table-chart">${renderScoreBandCard(chart)}</div>`;
  }
  if (chart.kind === "vintage_curves") {
    const html = renderVintageCurvesCard(chart);
    return html ? `<div class="agent-inline-table-chart">${html}</div>` : "";
  }
  return "";
}

/** Renders structured driver tables and owns user-opened folds across redraws. */
export function createDriverResultTables({ getTaskId }) {
  const openResultTableFolds = new Set();

  function agentMessageTablesHtml(message) {
    const tables = message?.metadata?.tables;
    if (!Array.isArray(tables) || !tables.length) return "";
    const blocks = tables
      // Historical gates may have persisted the old flattened alternatives table.
      // It made two key candidates for one feature look like two additional joins;
      // the per-feature join-key picker is now the single authoritative surface.
      .filter((table) => !String(table?.title || "").startsWith("择键建议"))
      .map((table, tableIndex) => {
        const columns = Array.isArray(table?.columns) ? tableDisplayColumns(table) : [];
        const rows = Array.isArray(table?.rows)
          ? table.rows.map((row) => (Array.isArray(row) ? row : [row]))
          : [];
        if (!columns.length && !rows.length) return "";
        // A table may declare matrix-heat cells (the migration matrix); other
        // column kinds are still read off the header.
        const specs = Array.isArray(table?.column_specs) ? table.column_specs : [];
        const fieldLabels = table?.field_labels && typeof table.field_labels === "object" ? table.field_labels : {};
        const kinds = columns.map((col, index) => (
          specs[index]?.kind === "matrix-heat" ? "matrix-heat" : driverColumnKindFromHeader(col)
        ));
        const fractionsByColumn = new Map();
        kinds.forEach((kind, columnIndex) => {
          if (kind === "databar" || kind === "databar-percent") {
            fractionsByColumn.set(columnIndex, columnFractions(rows, columnIndex));
          }
        });
        const head = columns.length
          ? `<thead><tr>${columns.map((col, index) => table.presentation?.raw_headers?.includes(index)
            ? `<th translate="no">${escapeHtml(String(col))}</th>`
            : `<th>${escapeHtml(platformLabelSource(col))}</th>`).join("")}</tr></thead>`
          : "";
        const body = `<tbody>${rows
          .map((cells, rowIndex) => {
            const tds = cells.map((cell, columnIndex) => {
              const rendered = driverTableCellHtml(
                cell,
                rowIndex,
                columnIndex,
                columns[columnIndex] ?? "",
                kinds[columnIndex] || "text",
                fractionsByColumn.get(columnIndex) || new Map(),
                tableCellSpec(table, rowIndex, columnIndex),
                Boolean(table.presentation?.raw_headers?.includes(columnIndex)),
                getTaskId(),
              );
              const explicitPlatformValue = ["enum", "status", "tag", "platform-label", "split-badge"].includes(specs[columnIndex]?.kind);
              const rawLabel = /^(特征|特征名|字段|字段名|名称|文件名|路径|类别|数据源|feature|feature name|field|field name|name|file name|path|category|source)$/i.test(String(columns[columnIndex] || "").trim());
              const platformCell = rendered.platform || (explicitPlatformValue && !rawLabel);
              // V3 5.7: a confirmed business name sits under the field code; the
              // code stays the cell's value.
              const alias = typeof cell === "string"
                && FIELD_LABEL_HEADERS.test(String(columns[columnIndex] || "").trim())
                ? fieldLabels[cell] : "";
              const aliasHtml = typeof alias === "string" && alias ? `<small class="field-alias">${escapeHtml(alias)}</small>` : "";
              return `<td class="${rendered.cls}"${platformCell ? "" : ' translate="no"'}>${rendered.html}${aliasHtml}</td>`;
            });
            return `<tr>${tds.join("")}</tr>`;
          })
          .join("")}</tbody>`;
        const chartHtml = driverTableChartHtml(table?.chart);
        const title = String(table?.title || `结果组件 ${tableIndex + 1}`);
        // A field/value table (验证字段候选, 最优 trial 指标 …) reads as a list.
        const fieldList = fieldListModel(table, { taskId: getTaskId() });
        return {
          title,
          rows: rows.length,
          columns: columns.length,
          hasChart: Boolean(chartHtml),
          html: `<div class="agent-inline-table">${renderWorkflowDataWidget({
            title,
            chartHtml,
            tableHtml: fieldList ? fieldListHtml(fieldList) : `<table>${head}${body}</table>`,
            rowCount: rows.length,
            columnCount: columns.length,
            index: tableIndex,
          })}</div>`,
        };
      })
      .filter(Boolean);
    if (!blocks.length) return "";
    // D12 (batch 6b): one result card per message. The step's first table (the
    // platform's own order) stays open; the others fold into one line each and
    // open in place. Every table, value and chart is the same as before.
    // A confirmation gate never folds: its tables are the evidence being
    // confirmed. Risk tables (red flags, leakage, blocking questions) stay open
    // everywhere.
    const isGate = message?.metadata?.kind === "gate";
    const messageKey = String(message?.id || "");
    // 2026-10-19: the card leads with its headline — metric tiles and one bar
    // chart copied from the platform tables (js/result-summary.js). With a
    // headline the tables fold beneath it, except in a gate, whose tables are
    // the evidence being confirmed and stay open.
    const summaryHtml = resultSummaryHtml(tables);
    // Platform titles of tables that must never start folded.
    // A table that carries its own chart (Vintage curves) opens with it: the
    // chart is what the user came for (U13).
    const open = (block, index) => isGate
      || (index === 0 && !summaryHtml)
      || block.hasChart
      || /红旗|泄漏|风险|警告|待补充|阻断/.test(block.title);
    const remembered = openResultTableFolds;
    const openHtml = blocks.filter(open).map((block) => block.html).join("");
    const rest = blocks.map((block, index) => ({ block, index })).filter(({ block, index }) => !open(block, index));
    const folded = rest.length
      ? [
        '<div class="result-tables-more" role="list">',
        rest.map(({ block, index }) => {
          const foldKey = `${messageKey}:${index}`;
          return [
            '<div role="listitem">',
            `<details class="result-more result-table-more" data-fold-key="${escapeHtml(foldKey)}"${messageKey && remembered.has(foldKey) ? " open" : ""}>`,
            `<summary><span class="result-grow">${escapeHtml(block.title)}</span>`,
            "</summary>",
            block.html,
            "</details>",
            "</div>",
          ].join("");
        }).join(""),
        "</div>",
      ].join("")
      : "";
    return `<div class="agent-message-tables result-tables-card" data-result-message-id="${escapeHtml(messageKey)}">${summaryHtml}${openHtml}${folded}</div>`;
  }

  function handleToggle(event) {
    const key = event.target?.dataset?.foldKey;
    if (!key || !event.target.matches?.("details.result-table-more")) return;
    if (event.target.open) openResultTableFolds.add(key);
    else openResultTableFolds.delete(key);
  }

  return { renderTables: agentMessageTablesHtml, handleToggle };
}
