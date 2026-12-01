"""Fixed, reviewed single-operation feature transforms with explicit fit scope."""

from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef


TITLES = {"woe_encode": "数值 WOE 编码", "woe_encode_categorical": "类别 WOE 编码",
          "onehot_encode": "One-hot 编码", "normalize": "标准化",
          "impute_missing": "缺失填补", "cap_outliers": "异常值截尾", "derive_date_features": "日期衍生"}
COMMON = ("dataset_id", "split_col", "train_values", "holdout_values", "allow_full_fit", "preprocessing_review")
FIELDS = {
    "derive_date_features": ("recipe",),
    "woe_encode": ("features", "target_col", "drop_nan_labels", "method", "max_bins", "breakpoints", "min_bin_pct", "sentinel_values"),
    "woe_encode_categorical": ("features", "target_col", "drop_nan_labels", "min_count", "smoothing"),
    "onehot_encode": ("columns", "max_categories"),
    "normalize": ("columns", "method", "feature_range", "sentinel_values"),
    "impute_missing": ("columns", "strategy", "fill_value", "add_indicators", "indicator_policy", "sentinel_values"),
    "cap_outliers": ("columns", "method", "lower_q", "upper_q", "sentinel_values"),
}


def _template(operation):
    fields = (*COMMON, *FIELDS[operation])
    return WorkflowTemplate(
        id="feature_preprocessing_" + operation, title=TITLES[operation], goal_patterns=(),
        slots=tuple(SlotSpec(name, name in {"dataset_id", "preprocessing_review"},
                             "task_context" if name == "preprocessing_review" else "user", name)
                    for name in fields),
        steps=(StepTemplate(title=TITLES[operation], tool_ref=ToolRef("feature", operation),
                            inputs_template={name: "{slot:" + name + "}" for name in fields},
                            depends_on_titles=(), post_checks=(), needs_confirmation=True),),
        default_autonomy=1, source="builtin",
    )


FEATURE_PREPROCESSING_TEMPLATES = tuple(_template(operation) for operation in TITLES)
