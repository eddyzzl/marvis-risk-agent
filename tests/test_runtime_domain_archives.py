"""Actual HTTP/Agent/worker originals; independent normal-domain revalidation."""
import pytest

from marvis.orchestrator.eval.runtime_archive_modeling import FrozenFitRepresentation, FrozenModelingBinding, revalidate_modeling_archive
from marvis.orchestrator.eval.runtime_archive_monitoring import FrozenMonitoringBinding, revalidate_monitoring_archive
from marvis.orchestrator.eval.runtime_archive_strategy import FrozenStrategyBinding, revalidate_strategy_archive


def _revalidate(archive, sha, binding):
    reader = revalidate_monitoring_archive if isinstance(binding, FrozenMonitoringBinding) else revalidate_strategy_archive if isinstance(binding, FrozenStrategyBinding) else revalidate_modeling_archive
    return reader(archive, expected_manifest_sha256=sha, frozen_binding=binding)


def _forbid_producer_functions(monkeypatch):
    import marvis.packs.modeling.recipes.common as common
    import marvis.packs.modeling.scoring as scoring
    def forbidden(*args, **kwargs):
        pytest.fail("producer math/scoring must not establish independent correctness")
    for name in ("compute_model_metrics", "compute_regression_metrics", "compute_multiclass_model_metrics"):
        monkeypatch.setattr(common, name, forbidden)
    monkeypatch.setattr(scoring, "_ModelArtifactScorer", forbidden)


def test_actual_archive_recomputes_fit_baseline_and_drift_without_producer_functions(actual_archive, monkeypatch):
    _forbid_producer_functions(monkeypatch)
    result = _revalidate(*actual_archive)
    assert result["supported_checks_verified"], result["checks"]
    assert result["archive_unchanged_during_revalidation"]
    if isinstance(actual_archive[2], FrozenMonitoringBinding):
        assert result["values"]["overall_level"] == "red"
        assert result["values"]["label_maturity_assurance"] == "unknown"
        scope = result["checks"]["model_fit_and_baseline"]["fit_scope"]
        assert scope["baseline_verification"] == "independently_recomputed"
        assert scope["fit_scope"] == "outer_train" and scope["fit_rows"] == 360
        assert scope["test_evaluation"] == "independent_heldout"
    elif isinstance(actual_archive[2], FrozenModelingBinding):
        assert result["values"]["scope"]["fit_scope"] == "outer_train"
        assert result["values"]["scope"]["fit_rows"] == 360
        assert result["values"]["scope"]["test_evaluation"] == "independent_heldout"
        assert result["values"]["scope"]["parent_experiment_id"] is None
        assert result["values"]["metrics"]["test_auc"] is not None
        assert result["values"]["selection_evidence"]["metrics"]["test_auc"] is not None
    else:
        assert result["values"]["population_count"] == 60
        assert result["values"]["metrics"]["approve_count"] == 48


def test_explicit_refit_archive_recomputes_development_child_and_heldout_parent(actual_refit_archive, monkeypatch):
    _forbid_producer_functions(monkeypatch)
    archive, sha, binding = actual_refit_archive
    model = binding.modeling if isinstance(binding, FrozenMonitoringBinding) else binding
    result = revalidate_modeling_archive(archive, expected_manifest_sha256=sha, frozen_binding=model)
    assert result["supported_checks_verified"], result["checks"]
    assert result["archive_unchanged_during_revalidation"]
    values = result["values"]
    assert values["scope"]["fit_scope"] == "full_development"
    assert values["scope"]["fit_rows"] == 480
    assert values["scope"]["test_evaluation"] == "unavailable_consumed_in_fit"
    assert values["scope"]["baseline_verification"] == "independently_recomputed"
    assert values["metrics"]["test_auc"] is None
    assert values["selection_evidence"]["metrics"]["test_auc"] is not None
    assert values["scope"]["parent_experiment_id"] == values["selection_evidence"]["experiment_id"]
    assert values["scope"]["parent_experiment_id"] != model.selected_experiment_id
    if isinstance(binding, FrozenMonitoringBinding):
        monitored = _revalidate(*actual_refit_archive)
        assert monitored["supported_checks_verified"], monitored["checks"]
        assert monitored["archive_unchanged_during_revalidation"]
        assert monitored["values"]["overall_level"] == "red"
        assert monitored["values"]["label_maturity_assurance"] == "unknown"
        assert monitored["checks"]["model_fit_and_baseline"]["fit_scope"] == values["scope"]


def _reject_wrong_output_and_fit_representation(archive, sha, binding):
    wrong = binding.model_copy(update={"output_sha256": {key: "0" * 64 for key in binding.output_sha256}})
    result = _revalidate(archive, sha, wrong)
    assert not result["supported_checks_verified"] and result["checks"]["native_steps"]["status"] == "mismatch"
    if isinstance(binding, FrozenStrategyBinding):
        wrong = binding.model_copy(update={"strategy_spec_sha256": "0" * 64})
        assert not _revalidate(archive, sha, wrong)["supported_checks_verified"]
        return
    model = binding.modeling if isinstance(binding, FrozenMonitoringBinding) else binding
    profiles = dict(model.fit_representations)
    profile = profiles[model.selected_experiment_id]
    opposite = "compact_float32" if profile.representation == "source_native" else "source_native"
    profiles[model.selected_experiment_id] = FrozenFitRepresentation(representation=opposite, noncompact_features=[])
    wrong_model = model.model_copy(update={"fit_representations": profiles})
    wrong = binding.model_copy(update={"modeling": wrong_model}) if isinstance(binding, FrozenMonitoringBinding) else wrong_model
    result = _revalidate(archive, sha, wrong)
    assert not result["supported_checks_verified"]
    profiles.pop(model.selected_experiment_id)
    wrong_model = model.model_copy(update={"fit_representations": profiles})
    wrong = binding.model_copy(update={"modeling": wrong_model}) if isinstance(binding, FrozenMonitoringBinding) else wrong_model
    with pytest.raises(ValueError, match="final fit numerical representation must be independently frozen"):
        _revalidate(archive, sha, wrong)


def test_actual_archive_rejects_frozen_wrong_output_and_unbound_fit_representation(actual_archive):
    _reject_wrong_output_and_fit_representation(*actual_archive)


def test_explicit_refit_archive_rejects_wrong_output_and_fit_representation(actual_refit_archive):
    _reject_wrong_output_and_fit_representation(*actual_refit_archive)


def test_monitoring_cannot_omit_fit_source_or_select_another_model(actual_archive):
    if not isinstance(actual_archive[2], FrozenMonitoringBinding):
        return
    binding = actual_archive[2]
    payload = binding.model_dump()
    payload.pop("modeling")
    with pytest.raises(ValueError):
        FrozenMonitoringBinding.model_validate(payload)
    payload = binding.model_dump()
    payload["modeling"]["final_artifact_id"] = "another-native-model"
    with pytest.raises(ValueError):
        FrozenMonitoringBinding.model_validate(payload)
