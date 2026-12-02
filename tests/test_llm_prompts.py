"""LLM-10: prompt registry invariants.

marvis.llm_prompts is the single source of truth for every system prompt's
text + version. These tests lock two things: (1) every prompt's text hash
matches its declared version, so an editor who changes wording without
bumping the version fails CI instead of silently drifting the eval baseline
(LLM-2) away from what the recorded prompt_version claims was live; (2) every
module that used to define its own SYS constant re-exports the exact same
text unchanged, so this refactor introduced zero prompt-wording changes.
"""

from __future__ import annotations

from marvis.llm_prompts import ALL_PROMPTS, PromptSpec, prompt_version_snapshot
from marvis.llm_prompts import STRATEGY_REQUEST_COMPILER_SYS


# Hash-lock table: bump the version AND update the hash here in the same
# commit whenever a prompt's wording changes. A mismatch means either the
# text changed without a version bump (fix: bump the version) or the version
# was bumped without updating this lock (fix: update the hash below).
_LOCKED_HASHES = {
    "PLAN_SYS": (3, "3c6cfb356d591761"),
    "REPLAN_SYS": (3, "e4122cdc65809ab9"),
    "EXPLORE_SYS": (3, "815e9fe5eac70dbb"),
    "CRITIC_SYS": (2, "b3147a519b1572db"),
    "CLASSIFY_SYS": (2, "dcd87d31aa649b6e"),
    "STRATEGY_OPERATION_REVIEW_SYS": (2, "7aa81d6f9c9e06a6"),
    "WORKFLOW_INTENT_REVIEW_SYS": (1, "03cf5a9dd14364d4"),
    "GATE_SYSTEM_TEMPLATE": (3, "00c268c68138086e"),
    "GATE_INSTRUCTION_ROUTER_SYS": (8, "c4478db0f9678dcf"),
    "GATE_SEMANTIC_AUTHORIZATION_REVIEW_SYS": (3, "fb03aed76b75ca9b"),
    "TOP_LEVEL_INTENT_ROUTER_SYS": (6, "d6d257a96582be95"),
    "TOP_LEVEL_INTENT_REVIEW_SYS": (6, "8567cbcd3f46dea8"),
    "RISK_INTAKE_INTENT_ROUTER_SYS": (3, "4b5d7313a2d7e59b"),
    "RISK_INTAKE_INTENT_REVIEW_SYS": (3, "e248a1cdd0dc6b09"),
    "TOP_LEVEL_INTENT_REPAIR_SYS": (1, "2c74151f80278217"),
    "WORKFLOW_INSIGHT_SYS": (1, "7984417217ee72da"),
    "AGENT_SYSTEM_PROMPT": (3, "c2c661c3b3778141"),
    "WORD_CONCLUSION_SYSTEM_PROMPT": (4, "2e8a2124088e20a0"),
    "WORD_CONCLUSION_REVISION_SYSTEM_PROMPT": (1, "0663790f08a4455e"),
    "WORD_CONCLUSION_V2_SYSTEM_PROMPT": (4, "cc87aa58e614e451"),
    "DISTILL_SYS": (2, "07cb294b073f937a"),
    "SQL_SELECT_COMPILER_SYS": (1, "d2412cc3ad6d1b6a"),
    "MONITORING_SCHEDULE_FORM_SYS": (1, "be1996386b068da4"),
    "AUTHOR_SYS": (2, "4b57e8e17abd5cf9"),
    "LEARN_SYS": (1, "40267be3b94b3147"),
    "CROSS_SYS": (1, "0d13fa241b855e51"),
    "REPORT_NARRATIVE_SYS": (1, "a6ff4690f78c4fe2"),
    "SLICE_SPEC_SYS": (1, "11e47cc62475346a"),
    "STRATEGY_REQUEST_COMPILER_SYS": (56, "1721aa5b2b3e712d"),
    "SAMPLE_DESIGN_V2_CORRECTION_SYS": (1, "6ffd79f3c4790e46"),
}


def test_every_registered_prompt_is_locked():
    registered_names = {spec.name for spec in ALL_PROMPTS}
    assert registered_names == set(_LOCKED_HASHES)


def test_prompt_text_hash_matches_locked_version():
    for spec in ALL_PROMPTS:
        expected_version, expected_hash = _LOCKED_HASHES[spec.name]
        assert spec.version == expected_version, (
            f"{spec.name}: version changed to {spec.version} without updating "
            "the lock table in tests/test_llm_prompts.py"
        )
        assert spec.text_hash == expected_hash, (
            f"{spec.name}: text changed but version is still {spec.version} — "
            "bump PromptSpec.version in marvis/llm_prompts.py and update the "
            "lock table here in the same commit."
        )


def test_prompt_names_are_unique():
    names = [spec.name for spec in ALL_PROMPTS]
    assert len(names) == len(set(names))


def test_version_tag_format():
    spec = PromptSpec(name="FOO_SYS", version=3, text="hello")
    assert spec.version_tag == "FOO_SYS_v3"


def test_prompt_version_snapshot_covers_all_prompts():
    snapshot = prompt_version_snapshot()
    assert snapshot == {spec.name: spec.version for spec in ALL_PROMPTS}
    assert snapshot["PLAN_SYS"] == 3


def test_strategy_compiler_prompt_owns_pool_materialization_contract():
    assert STRATEGY_REQUEST_COMPILER_SYS.version == 56
    assert "scorecard_model_score_evidence_build" in (
        STRATEGY_REQUEST_COMPILER_SYS.text
    )
    assert "strategy_pool_materialize" in STRATEGY_REQUEST_COMPILER_SYS.text
    assert "draft Strategy" in STRATEGY_REQUEST_COMPILER_SYS.text
    assert "不采纳、不部署" in STRATEGY_REQUEST_COMPILER_SYS.text
    assert "match、conditions" in STRATEGY_REQUEST_COMPILER_SYS.text
    assert "parallel_time_cohorts" in STRATEGY_REQUEST_COMPILER_SYS.text
    assert "原生 V2" in STRATEGY_REQUEST_COMPILER_SYS.text
    assert "单层 flat and/or" in STRATEGY_REQUEST_COMPILER_SYS.text
    assert "time_ranges.column 必须与非空 field_bindings.time_field" in (
        STRATEGY_REQUEST_COMPILER_SYS.text
    )
    assert "cross_matrix_candidate_search" in STRATEGY_REQUEST_COMPILER_SYS.text
    assert "cross_matrix_candidate_build_from_search" in (
        STRATEGY_REQUEST_COMPILER_SYS.text
    )


def test_call_site_constants_re_export_registry_text_unchanged():
    """Every call site's module-level SYS constant must equal the registry's
    text byte-for-byte — this refactor moved prompts into one module, it did
    not change any wording."""
    import marvis.agent.auto_drive as auto_drive
    import marvis.agent.instruction_router as instruction_router
    import marvis.agent.prompts as agent_prompts
    import marvis.agent.strategy_request_compiler as strategy_request_compiler
    import marvis.agent_memory.distillation as distillation
    import marvis.drafts.authoring as authoring
    import marvis.drafts.learning as learning
    import marvis.feature.derive as derive
    import marvis.orchestrator.intent as intent
    import marvis.orchestrator.planner as planner
    import marvis.orchestrator.reviewer as reviewer
    import marvis.packs.modeling.tools as modeling_tools
    from marvis import llm_prompts as lp

    pairs = [
        (planner.PLAN_SYS, lp.PLAN_SYS.text),
        (planner.REPLAN_SYS, lp.REPLAN_SYS.text),
        (planner.EXPLORE_SYS, lp.EXPLORE_SYS.text),
        (reviewer.CRITIC_SYS, lp.CRITIC_SYS.text),
        (intent.CLASSIFY_SYS, lp.CLASSIFY_SYS.text),
        (auto_drive._SYSTEM_TEMPLATE, lp.GATE_SYSTEM_TEMPLATE.text),
        (instruction_router._SYSTEM, lp.GATE_INSTRUCTION_ROUTER_SYS.text),
        (distillation.DISTILL_SYS, lp.DISTILL_SYS.text),
        (authoring.AUTHOR_SYS, lp.AUTHOR_SYS.text),
        (learning.LEARN_SYS, lp.LEARN_SYS.text),
        (derive.CROSS_SYS, lp.CROSS_SYS.text),
        (agent_prompts.AGENT_SYSTEM_PROMPT, lp.AGENT_SYSTEM_PROMPT.text),
        (
            agent_prompts.WORD_CONCLUSION_SYSTEM_PROMPT,
            lp.WORD_CONCLUSION_SYSTEM_PROMPT.text,
        ),
        (modeling_tools.REPORT_NARRATIVE_SYS, lp.REPORT_NARRATIVE_SYS.text),
        (
            strategy_request_compiler._SYSTEM,
            lp.STRATEGY_REQUEST_COMPILER_SYS.text,
        ),
    ]
    for call_site_text, registry_text in pairs:
        assert call_site_text == registry_text
