"""Read-only feature diagnostics with exact reviewed source and membership."""
from marvis.orchestrator.contracts import PostCheck
from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef

FIELDS = ("dataset_id", "feature", "target_col", "method", "max_bins", "breakpoints", "min_bin_pct",
          "enforce_monotonic", "monotonic_direction", "seed", "drop_nan_labels", "sentinel_values", "diagnostic_review")
FEATURE_BINNING_DIAGNOSTIC = WorkflowTemplate(
    id="feature_diagnostic_bin_feature", title="单变量分箱诊断", goal_patterns=(),
    slots=tuple(SlotSpec(name, name in {"dataset_id", "feature", "target_col", "method", "diagnostic_review"},
                         "task_context" if name == "diagnostic_review" else "user", name) for name in FIELDS),
    steps=(StepTemplate(title="单变量分箱诊断", tool_ref=ToolRef("feature", "bin_feature"),
                         inputs_template={name: "{slot:" + name + "}" for name in FIELDS},
                         depends_on_titles=(), post_checks=tuple(PostCheck("range", {"field": path, "min": 0.0, "allow_null": True})
                                           for path in ("total_iv", "fit.total_iv", "evaluations.0.total_iv")) + tuple(
                             PostCheck("range", {"field": path, "min": 0.0, "max": 1.0, "allow_null": True})
                             for path in ("fit.bins.0.bad_rate", "evaluations.0.bins.0.bad_rate")), decision_point=False),),
    default_autonomy=1, source="builtin",
)


def _diagnostic_template(template_id, title, tool, fields, required, post_checks):
    return WorkflowTemplate(
        id=template_id, title=title, goal_patterns=(),
        slots=tuple(SlotSpec(name, name in required, "task_context" if name == "diagnostic_review" else "user", name)
                    for name in fields),
        steps=(StepTemplate(title=title, tool_ref=ToolRef("feature", tool),
                            inputs_template={name: "{slot:" + name + "}" for name in fields},
                            depends_on_titles=(), post_checks=post_checks, decision_point=False),),
        default_autonomy=1, source="builtin",
    )


PSI_FIELDS = ("dataset_id", "feature", "bins", "base_population", "compare_population", "min_population_rows",
              "sentinel_values", "diagnostic_review")
FEATURE_PSI_DIAGNOSTIC = _diagnostic_template(
    "feature_diagnostic_compute_psi", "两总体 PSI 诊断", "compute_psi", PSI_FIELDS,
    {"dataset_id", "feature", "bins", "base_population", "compare_population", "min_population_rows", "diagnostic_review"},
    (PostCheck("range", {"field": "psi", "min": 0.0, "allow_null": True}),),
)
CORRELATION_FIELDS = ("dataset_id", "features", "method", "threshold", "min_pair_rows", "population",
                      "sentinel_values", "diagnostic_review")
FEATURE_CORRELATION_DIAGNOSTIC = _diagnostic_template(
    "feature_diagnostic_correlation", "相关性诊断", "correlation_analysis", CORRELATION_FIELDS,
    {"dataset_id", "features", "method", "threshold", "min_pair_rows", "diagnostic_review"}, (),
)
FEATURE_DIAGNOSTIC_TEMPLATES = (FEATURE_BINNING_DIAGNOSTIC, FEATURE_PSI_DIAGNOSTIC, FEATURE_CORRELATION_DIAGNOSTIC)
