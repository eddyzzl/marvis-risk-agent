"""Request-scoped trust boundary for the first H1 report source family."""

from __future__ import annotations

from collections import Counter
from copy import copy, deepcopy
from dataclasses import FrozenInstanceError, replace
import json
import pickle
from types import SimpleNamespace

import pytest

from marvis.packs.strategy.errors import StrategyError
import marvis.packs.strategy.impact_cube_binding as cube_binding
from marvis.packs.strategy.report_bundle import StrategyReportBundleError
import marvis.packs.strategy.report_bundle_adapters as adapters
import marvis.packs.strategy.report_bundle_tools as report_tools
from marvis.packs.strategy.report_projection_session import (
    AuthenticatedImpactCube,
    ProjectionReadSession,
)
import test_strategy_report_bundle_tools as report_fixtures
from test_strategy_report_bundle_tools import _setup_impact_cube_report
from test_strategy_impact_cube_tools import _setup_native
from marvis.packs.strategy.pool_tools import (
    load_current_strategy_candidate_pool_artifact,
    run_set_pool_entry_action,
)


def _sources(fixture, session=None):
    return report_tools._load_sources(
        fixture["runtime"], task_id=fixture["task"].id,
        request=report_tools._validate_inputs(fixture["request"]),
        projection_session=session,
    )


def _projection_kwargs(sources):
    return {
        name: getattr(sources, name)
        for name in (
            "project_context", "sample_design", "candidate_pool", "pool_validations",
            "candidate_stability", "pool_stability", "voting_candidate_search",
            "cross_candidate_search", "cross_rule_search", "pool_impact",
            "model_evidence", "training_evidence", "score_evidence",
        )
    }


def _project(sources, session):
    return adapters.build_strategy_report_bundle_source_inputs_from_session(
        session=session, impact_cube_value=sources.impact_cube_projection,
        **_projection_kwargs(sources),
    )


@pytest.mark.parametrize("source_mode", ["legacy", "native"])
def test_session_projection_preserves_legacy_json_and_has_no_mutable_aliases(
    tmp_path, monkeypatch, source_mode,
):
    if source_mode == "native":
        def native_setup(path):
            fx = _setup_native(path)
            return {**fx, "sample_ref": fx["impact_request"]["sample_design_ref"]}
        monkeypatch.setattr(report_fixtures, "_cube_setup", native_setup)
    fixture = _setup_impact_cube_report(tmp_path)
    with ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id) as session:
        sources = _sources(fixture, session)
        receipt = sources.impact_cube_projection
        expected = adapters.build_strategy_report_bundle_source_inputs(
            **_projection_kwargs(sources), impact_cube=sources.impact_cube,
        )
        actual = _project(sources, session)
        assert json.dumps(actual, ensure_ascii=False) == json.dumps(expected, ensure_ascii=False)
        before = deepcopy(session.impact_cube_binding(receipt).cube)
        # Escaped legacy views and returned output cannot alter the private value.
        sources.impact_cube.cube["identity"]["task_id"] = "unrelated"
        sources.impact_cube.artifact_provenance["task_id"] = "unrelated"
        fixture["request"]["impact_cube_ref"]["expected_cube_content_hash"] = "0" * 64
        slices = next(
            table for table in actual["sections"][5]["tables"]
            if table["table_id"] == "impact_cube_slices"
        )
        metric_cells = next(
            row["cells"] for row in slices["rows"]
            if row["cells"]["new_metrics"]["availability"] == "present"
        )
        metric_cells["new_metrics"]["value"].clear()
        actual["strategy_artifact_refs"][0]["content_hash"] = "0" * 64
        actual.clear()
        assert _project(sources, session) == expected
        assert session.impact_cube_binding(receipt).cube == before
        with pytest.raises(StrategyReportBundleError):
            adapters.build_strategy_report_bundle_source_inputs(
                **_projection_kwargs(sources), impact_cube=sources.impact_cube,
            )
        # Verify every private JSON container is immutable, including provenance.
        snapshot = session._registered[id(receipt)][1]
        with pytest.raises(TypeError):
            snapshot.binding["cube"]["identity"]["task_id"] = "forged"
        with pytest.raises(TypeError):
            snapshot.record["provenance"]["producer_run"]["task_id"] = "forged"
        with pytest.raises(AttributeError):
            snapshot.binding["cube"]["partitions"].append({})


def test_receipts_reject_forgery_copy_serialization_other_session_and_closed_owner(tmp_path):
    fixture = _setup_impact_cube_report(tmp_path)
    session = ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id)
    receipt = session.authenticate_impact_cube(fixture["request"]["impact_cube_ref"])
    forged = [
        AuthenticatedImpactCube(session), replace(receipt),
        object.__new__(AuthenticatedImpactCube), {}, session.impact_cube_binding(receipt),
    ]
    for value in forged:
        with pytest.raises(StrategyError, match="not registered"):
            session.impact_cube_binding(value)
    with pytest.raises(FrozenInstanceError):
        receipt._owner = object()
    for operation in (copy, deepcopy, pickle.dumps):
        with pytest.raises(TypeError, match="cannot be serialized"):
            operation(receipt)
        with pytest.raises(TypeError, match="cannot be serialized"):
            operation(session)
    with ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id) as other:
        with pytest.raises(StrategyError, match="not registered"):
            other.impact_cube_binding(receipt)
    session.close()
    with pytest.raises(StrategyError, match="closed"):
        session.impact_cube_binding(receipt)
    with pytest.raises(StrategyError, match="closed"):
        session.authenticate_impact_cube(fixture["request"]["impact_cube_ref"])


def test_fast_entry_does_not_accept_duck_typed_session_or_legacy_binding(tmp_path):
    fixture = _setup_impact_cube_report(tmp_path)
    sources = _sources(fixture)
    fake_session = SimpleNamespace(impact_cube_binding=lambda _value: sources.impact_cube)
    with pytest.raises(StrategyError, match="registered read session"):
        adapters.build_strategy_report_bundle_source_inputs_from_session(
            session=fake_session, impact_cube_value=object(), **_projection_kwargs(sources),
        )
    with ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id) as session:
        with pytest.raises(StrategyError, match="not registered"):
            adapters.build_strategy_report_bundle_source_inputs_from_session(
                session=session, impact_cube_value=sources.impact_cube,
                **_projection_kwargs(sources),
            )


def test_registered_cube_still_rejects_authentic_unrelated_sources(tmp_path):
    fixture = _setup_impact_cube_report(tmp_path / "first")
    other = _setup_impact_cube_report(tmp_path / "other")
    other_sources = _sources(other)
    with ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id) as session:
        sources = _sources(fixture, session)
        for name in ("project_context", "sample_design", "candidate_pool"):
            kwargs = _projection_kwargs(sources)
            kwargs[name] = getattr(other_sources, name)
            with pytest.raises(StrategyReportBundleError, match="task"):
                adapters.build_strategy_report_bundle_source_inputs_from_session(
                    session=session, impact_cube_value=sources.impact_cube_projection, **kwargs,
                )
        # A structurally valid pool view with another artifact still fails the
        # unchanged cube/pool relationship check, after individual authentication.
        kwargs = _projection_kwargs(sources)
        kwargs["candidate_pool"] = replace(sources.candidate_pool, artifact_id="f" * 64)
        with pytest.raises(StrategyReportBundleError, match="another candidate-pool artifact"):
            adapters.build_strategy_report_bundle_source_inputs_from_session(
                session=session, impact_cube_value=sources.impact_cube_projection, **kwargs,
            )


def test_registered_cube_rejects_a_valid_later_pool_revision_for_same_task(tmp_path):
    fixture = _setup_impact_cube_report(tmp_path)
    with ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id) as session:
        sources = _sources(fixture, session)
        pool = sources.candidate_pool.pool
        entry = pool["entries"][0]
        run_set_pool_entry_action(
            {
                "strategy_type": pool["strategy_type"],
                "expected_pool_revision": pool["revision"],
                "expected_pool_snapshot_hash": pool["snapshot_hash"],
                "rule_id": entry["rule_id"],
                "action": {**entry["action"], "reason_code": "DIFFERENT_VALID_POLICY"},
            },
            fixture["ctx"], fixture["runtime"],
        )
        later_pool = load_current_strategy_candidate_pool_artifact(
            fixture["runtime"], task_id=fixture["task"].id, strategy_type="approval",
        )
        assert later_pool.pool["revision"] == pool["revision"] + 1
        kwargs = {**_projection_kwargs(sources), "candidate_pool": later_pool}
        with pytest.raises(StrategyReportBundleError, match="candidate-pool identity changed"):
            adapters.build_strategy_report_bundle_source_inputs_from_session(
                session=session, impact_cube_value=sources.impact_cube_projection, **kwargs,
            )
        # The captured earlier revision remains usable as historical evidence;
        # only a fresh locked write check can authorize current publication.
        assert _project(sources, session)


def test_projection_removes_only_one_same_value_validation_and_no_source_reads(tmp_path, monkeypatch):
    fixture = _setup_impact_cube_report(tmp_path)
    counts = Counter()
    original_validate = cube_binding.validate_strategy_impact_cube_artifact_binding
    original_read = cube_binding._read_impact_cube_source_file
    original_identity = adapters._require_impact_cube_identity

    def validate(binding):
        counts["validate"] += 1
        return original_validate(binding)

    def read(*args, **kwargs):
        counts["read"] += 1
        return original_read(*args, **kwargs)

    def identity(**kwargs):
        counts["combination"] += 1
        return original_identity(**kwargs)

    monkeypatch.setattr(cube_binding, "validate_strategy_impact_cube_artifact_binding", validate)
    monkeypatch.setattr(adapters, "_validate_impact_cube_binding", validate)
    monkeypatch.setattr(cube_binding, "_read_impact_cube_source_file", read)
    monkeypatch.setattr(adapters, "_require_impact_cube_identity", identity)
    with ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id) as session:
        sources = _sources(fixture, session)
        loaded = counts.copy()
        assert loaded == {"validate": 2, "read": 2}
        expected = adapters.build_strategy_report_bundle_source_inputs(
            **_projection_kwargs(sources), impact_cube=sources.impact_cube,
        )
        assert counts - loaded == {"validate": 1, "combination": 1}
        counts.clear()
        assert _project(sources, session) == expected
        assert _project(sources, session) == expected
        assert counts == {"combination": 2}


def test_source_capture_owns_registry_before_validation_and_new_request_reauthenticates(tmp_path, monkeypatch):
    fixture = _setup_impact_cube_report(tmp_path)
    ref = fixture["request"]["impact_cube_ref"]
    repository = fixture["runtime"].task_artifacts
    original_get = repository.get_for_task
    leaked_row = original_get(fixture["task"].id, ref["artifact_id"])
    monkeypatch.setattr(repository, "get_for_task", lambda *_args: leaked_row)
    original_read = cube_binding._read_impact_cube_source_file

    def mutate_external_row(*args, **kwargs):
        leaked_row["provenance"]["task_id"] = "caller-mutation"
        return original_read(*args, **kwargs)

    monkeypatch.setattr(cube_binding, "_read_impact_cube_source_file", mutate_external_row)
    with ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id) as session:
        value = session.authenticate_impact_cube(ref)
        binding = session.impact_cube_binding(value)
        assert binding.artifact_provenance["task_id"] == fixture["task"].id
    # Each new request re-enters the loader. A caller-corrupted row cannot reuse
    # the earlier valid snapshot, even when artifact id and byte hash are equal.
    with ProjectionReadSession(fixture["runtime"], task_id=fixture["task"].id) as session:
        with pytest.raises(StrategyError, match="provenance identity changed"):
            session.authenticate_impact_cube(ref)


def test_report_publication_keeps_both_locked_cube_rechecks_and_output_verification(tmp_path, monkeypatch):
    fixture = _setup_impact_cube_report(tmp_path)
    counts = Counter()
    original_sources = report_tools._revalidate_sources
    original_cube = report_tools.require_strategy_impact_cube_artifact_binding_on_connection
    original_project = report_tools.require_strategy_project_context_artifact_binding_on_connection
    original_output = report_tools._read_exact_regular_file

    def sources(conn, *args, **kwargs):
        assert conn.in_transaction
        counts["source_recheck"] += 1
        return original_sources(conn, *args, **kwargs)

    def cube(conn, binding):
        assert conn.in_transaction
        counts["cube_recheck"] += 1
        return original_cube(conn, binding)

    def project(conn, binding):
        assert conn.in_transaction
        counts["project_recheck"] += 1
        return original_project(conn, binding)

    def output(*args, **kwargs):
        counts["output_check"] += 1
        return original_output(*args, **kwargs)

    monkeypatch.setattr(report_tools, "_revalidate_sources", sources)
    monkeypatch.setattr(report_tools, "require_strategy_impact_cube_artifact_binding_on_connection", cube)
    monkeypatch.setattr(report_tools, "require_strategy_project_context_artifact_binding_on_connection", project)
    monkeypatch.setattr(report_tools, "_read_exact_regular_file", output)
    result = report_tools.run_build_strategy_report_bundle_v2(
        fixture["request"], fixture["ctx"], fixture["runtime"],
    )
    assert len(result["artifacts"]) == 4
    assert counts["source_recheck"] == counts["cube_recheck"] == counts["project_recheck"] == 2
    assert counts["output_check"] >= 4


def test_deep_registry_json_keeps_legacy_rejection_order_and_types(tmp_path):
    fixture = _setup_impact_cube_report(tmp_path)
    runtime = fixture["runtime"]
    ref = fixture["request"]["impact_cube_ref"]
    record = runtime.task_artifacts.get_for_task(fixture["task"].id, ref["artifact_id"])
    nested = "leaf"
    for _ in range(600):
        nested = {"next": nested}
    # This remains valid SQLite/JSON input. Recursive deepcopy fails at this
    # depth before the original loader's scalar/field checks can run.
    provenance = {**record["provenance"], "unexpected_nested": nested}
    raw_provenance = json.dumps(provenance, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with runtime.task_artifacts.transaction() as conn:
        conn.execute("DROP TRIGGER trg_task_artifacts_immutable_update")
        conn.commit()
    for field in ("kind", "origin_tool", None):
        kind = "wrong-kind" if field == "kind" else record["kind"]
        origin = "wrong-origin" if field == "origin_tool" else record["origin_tool"]
        with runtime.task_artifacts.transaction() as conn:
            conn.execute(
                "UPDATE task_artifacts SET kind = ?, origin_tool = ?, provenance_json = ? WHERE id = ?",
                (kind, origin, raw_provenance, record["id"]),
            )
            conn.commit()
        expected = (
            "ImpactCube artifact registry binding changed"
            if field else "ImpactCube artifact provenance fields changed"
        )
        with pytest.raises(StrategyError) as public_error:
            cube_binding.load_strategy_impact_cube_artifact(
                runtime, task_id=fixture["task"].id, **ref,
            )
        assert str(public_error.value) == expected
        assert public_error.value.__cause__ is None
        with ProjectionReadSession(runtime, task_id=fixture["task"].id) as session:
            with pytest.raises(StrategyError) as receipt_error:
                session.authenticate_impact_cube(ref)
        assert str(receipt_error.value) == expected
        assert receipt_error.value.__cause__ is None
