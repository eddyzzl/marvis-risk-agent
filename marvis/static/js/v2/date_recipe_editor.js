/** Explicit row-local date recipes; no inferred format or execution date. */
export function createDateRecipeEditor(get, status) {
  const names = ["Kind", "Column", "Output", "Format", "Invalid", "Reference", "AnchorKind", "LiteralGroup", "Literal",
    "ColumnGroup", "AnchorColumn", "AnchorFormat", "AnchorInvalid", "UnitGroup", "Unit", "Use", "Add", "Rows"];
  const el = Object.fromEntries(names.map(name => [name, get(`preprocessingDate${name}`)]));
  let recipes = [];
  function fields() {
    el.Reference.hidden = !el.Kind.value || el.Kind.value === "month";
    el.UnitGroup.hidden = el.Kind.value !== "datediff";
    el.LiteralGroup.hidden = el.AnchorKind.value !== "literal";
    el.ColumnGroup.hidden = el.AnchorKind.value !== "column";
  }
  function clearDraft() {
    for (const name of ["Kind", "Column", "Output", "Format", "Invalid", "AnchorKind", "Literal", "AnchorColumn", "AnchorFormat", "AnchorInvalid", "Unit"]) el[name].value = "";
    fields();
  }
  function current() {
    const item = {kind: el.Kind.value, col: el.Column.value, output_col: el.Output.value.trim(),
      date_format: el.Format.value, invalid_dates: el.Invalid.value};
    if (Object.values(item).some(value => !value)) throw new Error("请明确日期字段、输出字段、衍生方式、格式和无效日期处理。");
    if (item.kind !== "month") {
      item.anchor_kind = el.AnchorKind.value;
      if (item.anchor_kind === "literal") {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(el.Literal.value)) throw new Error("请填写固定 ISO 参考日期。");
        item.anchor = el.Literal.value;
      } else if (item.anchor_kind === "column") {
        if (!el.AnchorColumn.value || !el.AnchorFormat.value || !el.AnchorInvalid.value) throw new Error("请明确参考日期字段、格式和无效值处理。");
        Object.assign(item, {anchor: el.AnchorColumn.value, anchor_format: el.AnchorFormat.value, anchor_invalid_dates: el.AnchorInvalid.value});
      } else throw new Error("请选择固定日期或日期字段作为参考。");
      if (item.kind === "datediff") {
        if (!el.Unit.value) throw new Error("请选择天或平均月作为差值单位。");
        item.unit = el.Unit.value;
      }
    }
    return item;
  }
  function render() {
    el.Rows.textContent = "";
    const doc = el.Rows.ownerDocument;
    recipes.forEach((item, index) => {
      const row = doc.createElement("div"), label = doc.createElement("span"), remove = doc.createElement("button");
      label.setAttribute("translate", "no"); label.textContent = `${item.col} → ${item.output_col}`;
      remove.type = "button"; remove.className = "button compact secondary"; remove.textContent = "移除";
      remove.addEventListener("click", () => { recipes.splice(index, 1); render(); });
      row.className = "model-monitoring-tools"; row.append(label, remove); el.Rows.append(row);
    });
  }
  function add() {
    try {
      if (recipes.length >= 100) throw new Error("一次最多提交 100 项日期衍生。");
      const item = current();
      if (recipes.some(row => row.output_col === item.output_col)) throw new Error("输出字段不能重复。");
      recipes.push(item); clearDraft(); render(); status("");
      return true;
    } catch (error) { status(error.message, "error"); return false; }
  }
  function request() {
    const dirty = ["Kind", "Column", "Output", "Format", "Invalid", "AnchorKind", "Literal", "AnchorColumn", "AnchorFormat", "AnchorInvalid", "Unit"].some(name => el[name].value);
    const items = [...recipes, ...(dirty ? [current()] : [])];
    if (!items.length || !el.Use.value.trim()) throw new Error("请添加日期衍生并明确时间用途声明。");
    if (new Set(items.map(item => item.output_col)).size !== items.length) throw new Error("输出字段不能重复。");
    return {transform: {operation: "derive_date_features", recipe: items}, time_use_declaration: el.Use.value.trim()};
  }
  el.Kind.addEventListener("change", fields); el.AnchorKind.addEventListener("change", fields);
  el.Add.addEventListener("click", add);
  return {fields, request, reset() { recipes = []; clearDraft(); el.Use.value = ""; el.Rows.textContent = ""; }};
}
