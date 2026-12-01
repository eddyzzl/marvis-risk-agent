import { buildScorecardEditor } from "./collection_scorecard_editor.js";
import { createReviewedDatasetPanel } from "./population_diagnostic_panels.js";

const commands = {early_warning: "发起贷后预警", limit_adjustment: "发起额度调整测算"};
const make = tag => document.createElement(tag);

function group(parent, title) {
  const box = make("fieldset"), heading = make("legend"), grid = make("div");
  box.className = "post-loan-group"; heading.textContent = title;
  grid.className = "model-monitoring-fields";
  box.append(heading, grid); parent.append(box); return {box, grid};
}

function action(parent, label, run) {
  const button = make("button"); button.type = "button"; button.className = "button compact secondary";
  button.textContent = label; button.addEventListener("click", run); parent.append(button); return button;
}

function input(parent, name, label, {options, raw = false, type = "text", hint} = {}) {
  const wrap = make("label"), caption = make("span"), element = make(options ? "select" : "input");
  caption.textContent = label; element.name = name;
  if (options) {
    for (const [value, title] of [["", "请选择"], ...options]) {
      const option = make("option"); option.value = value; option.textContent = title;
      if (raw && value) option.setAttribute("translate", "no");
      element.append(option);
    }
  } else {
    element.type = type;
    if (type === "number") element.step = "any";
    if (hint) element.placeholder = hint;
  }
  wrap.append(caption, element); parent.append(wrap); return element;
}

function read(el) {
  if (!el.value.trim()) { el.focus(); throw new Error("请补全所选分析的必填字段。"); }
  return el.tagName === "SELECT" ? el.value : el.value.trim();
}

function number(el, {integer = false, min = -Infinity, max = Infinity} = {}) {
  const raw = read(el), n = Number(raw);
  if (!Number.isFinite(n) || (integer && !Number.isSafeInteger(n)) ||
      (/^[+-]?\d+$/.test(raw) && !Number.isSafeInteger(n)) || n < min || n > max) {
    el.focus(); throw new Error("数值超出范围或精度，请核对。");
  }
  return n;
}

function repeated(parent, title, addLabel, build) {
  const section = group(parent, title), rows = new Map();
  const list = make("div"); section.grid.replaceWith(list);
  function append() {
    const row = make("div"); row.className = "post-loan-row"; list.append(row);
    rows.set(row, build(row));
    action(row, "移除", () => { rows.delete(row); row.remove(); });
  }
  action(section.box, addLabel, append); append();
  return () => {
    if (!rows.size) throw new Error("请至少添加一项。");
    return [...rows.values()].map(collect => collect());
  };
}

function optional(parent, title, build) {
  const box = make("div"), label = make("label"), checkbox = make("input"), titleNode = make("span");
  label.className = "preprocessing-check"; checkbox.type = "checkbox";
  titleNode.textContent = title; label.append(checkbox, titleNode); parent.append(label, box);
  let collect = null;
  checkbox.addEventListener("change", () => {
    box.hidden = !checkbox.checked;
    if (checkbox.checked && !collect) collect = build(box);
  });
  return () => checkbox.checked ? collect() : undefined;
}

function rateInput(grid, name, label, field) {
  const mode = input(grid, name + "_mode", label, {options: [["fixed", "固定比例"], ["column", "取自字段"]]});
  const fixed = input(grid, name + "_fixed", "固定比例", {type: "number"}),
    column = field(grid, name + "_column", "比例字段");
  const update = () => {
    fixed.parentElement.hidden = mode.value !== "fixed"; column.parentElement.hidden = mode.value !== "column";
  };
  mode.addEventListener("change", update); update();
  return () => read(mode) === "fixed" ? number(fixed, {min: 0, max: 1}) : {column: read(column)};
}

function rules(parent, field, limit) {
  return repeated(parent, limit ? "额度规则（依次匹配）" : "行为规则", "添加规则", row => {
    const grid = make("div"); grid.className = "model-monitoring-fields"; row.append(grid);
    const id = input(grid, "rule_id", "规则名称");
    const currency = limit ? input(grid, "rule_currency", "规则币种") : null;
    const join = input(grid, "join", "条件关系", {options: [["and", "同时满足"], ["or", "任一满足"]]});
    const clauses = repeated(row, "匹配条件", "添加条件", clause => {
      const fields = make("div"); fields.className = "model-monitoring-fields"; clause.append(fields);
      const col = field(fields, "condition_field", "条件字段");
      const op = input(fields, "operator", "比较方式", {options: [
        [">=", "大于等于"], [">", "大于"], ["<=", "小于等于"], ["<", "小于"], ["==", "等于"], ["!=", "不等于"],
        ["is_null", "为空"], ["is_not_null", "非空"],
      ]});
      const kind = input(fields, "value_kind", "比较值类型", {options: [["number", "数值"], ["text", "文本"]]});
      const val = input(fields, "condition_value", "比较值");
      function showValue() {
        const hidden = ["is_null", "is_not_null"].includes(op.value);
        val.parentElement.hidden = hidden; kind.parentElement.hidden = hidden;
      }
      op.addEventListener("change", showValue);
      return () => {
        const name = read(col), operator = read(op);
        if (["is_null", "is_not_null"].includes(operator)) return {op: operator, field: name};
        const textual = read(kind) === "text";
        if (textual && !["==", "!="].includes(operator)) throw new Error("文本条件请选择等于或不等于。");
        return {op: "compare", field: name, operator, value: textual ? read(val) : number(val),
          ...(textual ? {coercion: "strict"} : {})};
      };
    });
    let target = () => ({});
    if (limit) {
      const mode = input(grid, "target_mode", "目标额度来源", {options: [["fixed", "固定额度"], ["column", "取自字段"]]});
      const fixed = input(grid, "target_minor", "目标额度（最小货币单位）", {type: "number"});
      const col = field(grid, "target_col", "目标额度字段");
      const update = () => { fixed.parentElement.hidden = mode.value !== "fixed"; col.parentElement.hidden = mode.value !== "column"; };
      mode.addEventListener("change", update); update();
      target = () => read(mode) === "fixed" ? {target_limit_minor: number(fixed, {integer: true, min: 0, max: 1e15})}
        : {target_limit_col: read(col)};
    }
    return () => {
      const args = clauses();
      return {rule_id: read(id), condition: args.length === 1 ? args[0] : {op: read(join), args},
        ...(limit ? {currency: read(currency), ...target()} : {})};
    };
  });
}

function buildEditor(root, operation, columns) {
  const field = (parent, name, label) => input(parent, name, label, {
    options: columns.map(col => [col.name, col.name]), raw: true,
  });
  const common = group(root, "账户观察口径");
  const account = field(common.grid, "account_col", "账户标识"), observed = field(common.grid, "observation_at_col", "观察时点字段"),
    known = field(common.grid, "known_at_col", "信息可知时点字段"), basis = input(common.grid, "availability_basis", "可知时间依据");
  const declaration = () => ({account_col: read(account), observation_at_col: read(observed),
    known_at_col: read(known), availability_basis: read(basis)});
  if (operation === "early_warning") {
    const score = group(root, "行为评分");
    const scoreCol = field(score.grid, "score_col", "评分字段"), source = input(score.grid, "score_source", "评分模型与来源"),
      direction = input(score.grid, "score_direction", "评分方向", {options: [["higher_is_riskier", "高分高风险"], ["higher_is_better", "低分高风险"]]}),
      threshold = input(score.grid, "threshold", "预警阈值（含等号）", {type: "number"});
    const readRules = rules(root, field, false);
    const evaluate = optional(root, "评估预警效果", body => {
      const {grid} = group(body, "评估样本");
      const split = field(grid, "split_col", "分区列"), member = input(grid, "evaluation_value", "评估分区取值"),
        label = field(grid, "label_col", "标签列"), bad = input(grid, "bad_value", "坏样本取值", {options: [["1", "1"], ["0", "0"]]}),
        labelSource = input(grid, "label_source", "标签来源"), mature = field(grid, "mature_at_col", "标签成熟时点字段"),
        available = field(grid, "label_known_at_col", "标签可知时点字段"),
        asOf = input(grid, "as_of", "评估截止时点（含时区）", {hint: "2026-07-01T00:00:00+08:00"});
      return () => ({split_col: read(split), evaluation_value: read(member), label_col: read(label),
        bad_value: number(bad), label_source: read(labelSource), mature_at_col: read(mature),
        label_known_at_col: read(available), as_of: read(asOf)});
    });
    return () => ({...declaration(), score_col: read(scoreCol), score_source: read(source),
      score_direction: read(direction), threshold: number(threshold), rules: readRules(), evaluation: evaluate()});
  }
  const {grid} = group(root, "额度与已用余额");
  const asOf = input(grid, "observation_at", "观察时点（含时区）", {hint: "2026-07-01T00:00:00+08:00"}),
    currency = field(grid, "currency_col", "币种字段"), current = field(grid, "current_limit_col", "当前额度字段"),
    used = field(grid, "used_balance_col", "已用余额字段"), amountUnit = input(grid, "amount_unit", "来源金额单位", {
      options: [["major", "主货币单位"], ["minor", "最小货币单位"]]}),
    floor = input(grid, "balance_floor_policy", "目标低于已用余额时", {
      options: [["exclude", "排除此账户"], ["floor_at_balance", "以已用余额为下限"]]});
  const units = repeated(root, "币种定义", "添加币种", row => {
    const fields = make("div"); fields.className = "model-monitoring-fields"; row.append(fields);
    const code = input(fields, "unit_currency", "币种代码"), exp = input(fields, "minor_unit_exponent", "最小单位小数位", {type: "number"}),
      source = input(fields, "definition_source", "单位定义来源");
    return () => ({currency: read(code), minor_unit_exponent: number(exp, {integer: true, min: 0, max: 4}), definition_source: read(source)});
  });
  const readRules = rules(root, field, true);
  const scenario = optional(root, "测算情景风险差异", box => {
    const {grid: inputs} = group(box, "风险情景假设");
    const source = input(inputs, "basis", "假设来源"), months = input(inputs, "pd_horizon_months", "PD 观察期（月）", {type: "number"});
    const pd = rateInput(inputs, "pd", "违约概率（PD）", field), lgd = rateInput(inputs, "lgd", "违约损失率（LGD）", field),
      utilization = rateInput(inputs, "utilization", "额度使用率", field);
    return () => ({basis: read(source), pd_horizon_months: number(months, {integer: true, min: 1, max: 600}),
      pd: pd(), lgd: lgd(), utilization: utilization()});
  });
  return () => ({...declaration(), observation_at: read(asOf), currency_col: read(currency),
    current_limit_col: read(current), used_balance_col: read(used), amount_unit: read(amountUnit),
    balance_floor_policy: read(floor), currency_units: units(), rules: readRules(), risk_scenario: scenario()});
}

export function createPostLoanPanel(dependencies) {
  let collect;
  function rebuild({el, columns}) {
    el.Editor.replaceChildren(); collect = null;
    if (el.Dataset.value && commands[el.Operation.value]) collect = buildEditor(el.Editor, el.Operation.value, columns());
  }
  const servicing = createReviewedDatasetPanel("postLoan", {
    taskTypes: new Set(["strategy"]), operation: "post_loan", fields: ["Operation", "Editor"], watch: ["Operation"],
    pendingMessage: "正在生成贷后分析提案…", datasetChanged: () => {}, fieldsChanged: rebuild,
    request({el}) {
      if (!collect) throw new Error("请选择数据和分析类型。");
      return {operation: read(el.Operation), declaration: collect()};
    },
    message(body) { return {content: commands[body.operation], post_loan_request: body}; },
  }, dependencies);
  let scorecardDeclaration;
  const scorecard = createReviewedDatasetPanel("collectionScorecard", {
    taskTypes: new Set(["strategy"]), operation: "collection_scorecard", fields: ["Editor"],
    pendingMessage: "正在生成催收评分卡提案…",
    materialSource: {
      load: (id, api) => api(`api/tasks/${encodeURIComponent(id)}/collection/scorecard-materials`),
      emptyMessage: "当前会话在此任务中尚无已登记的评分卡材料。",
      render({el}, materials) {
        el.Editor.replaceChildren();
        scorecardDeclaration = materials.length
          ? buildScorecardEditor(el.Editor, materials, {group, input, read, number}) : null;
      },
    },
    request() {
      if (!scorecardDeclaration) throw new Error("请先登记并刷新评分卡材料。");
      return {declaration: scorecardDeclaration()};
    },
    message(body) { return {content: "发起催收评分卡", post_loan_request: body}; },
  }, dependencies);
  return {
    renderAvailability() { servicing.renderAvailability(); scorecard.renderAvailability(); },
    acceptPlan(plan) { servicing.acceptPlan(plan); scorecard.acceptPlan(plan); },
  };
}
