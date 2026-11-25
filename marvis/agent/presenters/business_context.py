"""Keep business statements visibly separate from authenticated provenance."""

LABELS = {"business_line": "业务线", "decision_node": "决策环节", "population": "总体",
          "responsibility_source": "责任来源", "partition": "分区", "currency": "币种",
          "declared_label_origin": "声明标签来源"}
VALUES = {"development": "开发", "validation": "验证", "oot": "时间外", "observed": "观察（用户声明）",
          "reject_inferred": "拒绝推断", "assumed": "假设", "synthetic": "合成", "unknown": "未知"}


def business_context_tables(values):
    declaration = values["declaration"]
    tables = [{"title": "独立业务声明（未核实）", "columns": ["项目", "值"], "rows": [
        [label, VALUES.get(declaration.get(key), declaration.get(key)) if key in {"partition", "declared_label_origin"}
         else declaration.get(key)] for key, label in LABELS.items()]}]
    reference = values.get("sample_design_ref")
    if reference:
        tables.append({"title": "样本版本绑定", "columns": ["项目", "值"], "rows": [
            ["样本包", reference["bundle_artifact_id"]], ["样本包内容哈希", reference["expected_bundle_artifact_content_hash"]],
            ["成员产物", reference["membership_artifact_id"]], ["成员内容哈希", reference["expected_membership_artifact_content_hash"]],
            ["样本设计", reference["expected_sample_design_id"]], ["样本设计内容哈希", reference["expected_sample_design_content_hash"]],
        ]})
    receipt = values.get("labeling_evidence_ref")
    tables.append({"title": "标签来源证据", "columns": ["项目", "值"], "rows": [
        ["标签生产收据", receipt["artifact_id"] if receipt else "未提供；观察标签来源未获认证"],
        ["收据内容哈希", receipt["content_hash"] if receipt else None],
    ]})
    if values.get("business_context_ref"):
        tables.append({"title": "业务声明产物", "columns": ["产物", "内容哈希"],
            "rows": [[values["business_context_ref"]["artifact_id"], values["business_context_ref"]["content_hash"]]]})
    return tables


def render_business_context(output):
    return output["notice"], business_context_tables(output)
