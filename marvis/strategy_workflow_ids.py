"""Public strategy workflow identities shared by prompts and the Agent catalog.

Exposure is declared here; validators, preparation and Tool execution remain
in their respective layers.
"""

STRATEGY_OPERATIONS = (
    "develop",
    "analyze",
    "backtest",
    "apply",
    "compare",
    "adopt",
    "report",
    "monitor",
    "mine_rules",
)

STRATEGY_TYPES = (
    "approval",
    "reject",
    "limit",
    "pricing",
    "segmentation",
)

FRESH_STANDARD_STRATEGY_WORKFLOWS = (
    "bind_business_context",
    "diagnose_time_leakage",
    "diagnose_selection_bias",
    "segment_disparity_evidence",
    "strategy_project_context",
    "strategy_sample_design_v2",
    "strategy_model_evidence_v2",
    "strategy_model_score_comparison_v2",
    "profit_calc",
    "roll_rate_matrix",
    "limit_pricing_matrix",
    "univariate_candidate_analysis",
    "univariate_candidate_refinement",
    "candidate_monthly_stability",
    "scorecard_model_score_evidence_build",
    "scorecard_band_build",
    "scorecard_cutoff_selection",
    "automatic_tree_candidate_build",
    "automatic_tree_apply",
    "automatic_tree_leaf_materialization",
    "interactive_tree_split_search",
    "interactive_tree_auto_continuation",
    "interactive_tree_revision",
    "interactive_tree_frontier_group_materialization",
    "interactive_tree_frontier_materialization",
    "voting_candidate_search",
    "voting_candidate_build_from_search",
    "voting_candidate_build",
    "cross_matrix_candidate_search",
    "cross_matrix_candidate_build_from_search",
    "cross_rule_search",
    "cross_rule_candidate_build_from_search",
    "cross_matrix_analysis",
    "cross_matrix_cell_selection",
    "strategy_pool_add_candidate",
    "strategy_pool_remove_entry",
    "strategy_pool_set_action",
    "strategy_pool_reorder",
    "strategy_pool_compile",
    "strategy_pool_materialize",
    "strategy_pool_apply",
    "strategy_pool_validation",
    "strategy_pool_impact",
    "strategy_impact_cube",
    "strategy_pool_stability",
    "strategy_dsl_delivery",
    "strategy_report_bundle_v2",
)


def strategy_operation_candidates():
    lifecycle = tuple(f"{operation}/{kind}" for operation in STRATEGY_OPERATIONS for kind in STRATEGY_TYPES)
    return (*FRESH_STANDARD_STRATEGY_WORKFLOWS, *lifecycle, "develop", "none")
