const schemas = {
  queue: "collection.scorecard-evidence.v1",
  features: "collection.queue-features.v1",
  reason_dictionary: "collection.reason-dictionary.v1",
};
const partitions = [["train", "训练期"], ["validation", "验证期"], ["oot", "时间外检验期"]];

export function buildScorecardEditor(root, materials, {group, input, read, number}) {
  const byId = new Map(materials.map(item => [item.artifact_id, item]));

  function material(grid, prefix, role, title) {
    const items = materials.filter(item => item.schema_version === schemas[role]);
    const field = input(grid, prefix + "_" + role, title, {raw: true,
      options: items.map(item => [item.artifact_id, `${item.material_id} · ${item.artifact_hash.slice(0, 12)}`])});
    return () => {
      if (!field.value && role === "reason_dictionary") return undefined;
      const row = byId.get(read(field));
      return {artifact_id: row.artifact_id, artifact_hash: row.artifact_hash};
    };
  }
  const policy = group(root, "目标与结果口径").grid;
  const target = input(policy, "target", "训练目标", {options: [
    ["roll_deterioration", "逾期状态恶化概率"], ["reached_repayment_target", "回收达标概率"],
    ["net_principal_repayment_rate", "本金净回收率"],
  ]});
  const days = input(policy, "horizon_days", "结果窗口（天）", {type: "number"});
  const states = input(policy, "delinquent_states", "入组逾期状态（逗号分隔）");
  const order = input(policy, "state_order", "状态顺序（由轻到重，逗号分隔）");
  const basis = input(policy, "receivable_basis", "冻结应收口径", {options: [
    ["principal_due", "应收本金"], ["total_due", "应收总额"],
  ]});
  const threshold = input(policy, "repayment_target_bps", "回收达标阈值（基点）", {type: "number"});
  const overlap = input(policy, "account_overlap", "跨期账户策略", {options: [
    ["disjoint_accounts", "跨期账户不重复"], ["allow_repeat_accounts", "允许账户跨期重复"],
  ]});
  const bands = input(policy, "bands", "评分分组数", {type: "number"});
  const bins = input(policy, "max_woe_bins", "WOE 最大分箱数", {type: "number"});
  function targetChanged() {
    order.parentElement.hidden = target.value !== "roll_deterioration";
    basis.parentElement.hidden = !target.value || target.value === "roll_deterioration";
    threshold.parentElement.hidden = target.value !== "reached_repayment_target";
    bins.parentElement.hidden = !target.value || target.value === "net_principal_repayment_rate";
  }
  target.addEventListener("change", targetChanged); targetChanged();
  const intervals = partitions.map(([name, title]) => {
    const {grid} = group(root, title);
    const queue = material(grid, name, "queue", "队列与结果材料"), features = material(grid, name, "features", "特征材料");
    const timestamp = (key, label) => input(grid, name + "_" + key, label, {hint: "2026-07-01T00:00:00+08:00"});
    const start = timestamp("observation_start", "观察起点（含）"), end = timestamp("observation_end_exclusive", "观察终点（不含）"),
      cutoff = timestamp("knowledge_cutoff", "标签可知截止时点");
    return [name, () => ({queue: queue(), features: features(), observation_start: read(start),
      observation_end_exclusive: read(end), knowledge_cutoff: read(cutoff)})];
  });
  const applying = group(root, "应用期").grid;
  const queue = material(applying, "scoring", "queue", "评分队列材料"),
    features = material(applying, "scoring", "features", "特征材料"),
    dictionary = material(applying, "scoring", "reason_dictionary", "原因字典材料（可选）");
  function list(el) {
    const values = read(el).split(/[,，]/).map(value => value.trim());
    if (values.some(s => !s) || new Set(values).size !== values.length) {
      el.focus(); throw new Error("状态列表含空值或重复值，请核对。");
    }
    return values;
  }
  return () => {
    const chosen = read(target);
    const samples = Object.fromEntries(intervals.map(([name, collect]) => [name, collect()]));
    const roll = chosen === "roll_deterioration", binary = chosen !== "net_principal_repayment_rate";
    const outcome = {target: roll ? chosen : "net_principal_repayment_rate", horizon_days: number(days, {integer: true, min: 1, max: 3650}),
      evaluation_cutoff: samples.train.knowledge_cutoff, delinquent_states: list(states)};
    if (roll) outcome.state_order = list(order);
    else outcome.receivable_basis = read(basis);
    if (chosen === "reached_repayment_target") outcome.repayment_target_bps = number(threshold, {integer: true, min: 0, max: 10000});
    return {training: {target: chosen, outcome_policy: outcome, ...samples, bands: number(bands, {integer: true, min: 2, max: 20}),
      ...(binary ? {max_woe_bins: number(bins, {integer: true, min: 2, max: 20})} : {}),
      account_overlap: read(overlap)}, scoring: {queue: queue(), features: features(), reason_dictionary: dictionary()}};
  };
}
