"""Stable presentation contracts retain the underlying deterministic decisions."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from marvis.agent import gate_payloads
from marvis.agent.gate_response_adapter import GateControlValidationError, validate_gate_control
from marvis.agent.plan_driver import DriverError
from marvis.agent.validation_app_service import resolve_agent_model
from marvis.error_codes import exception_detail
from marvis.llm_settings import LLMSettingsError, resolve_llm_model
from marvis.state_machine import ConflictError
from marvis.validation.input_contracts import ValidationInputConfirmationRequired


@pytest.mark.parametrize("error_type", [DriverError, ConflictError, LLMSettingsError])
def test_only_source_assigned_code_changes_exception_detail(error_type):
    message = "task already has an active stage"
    assert exception_detail(error_type(message)) == message
    assert exception_detail(error_type(message), message="existing transport copy") == "existing transport copy"
    coded = error_type("localized display copy", code="active_driver_job")
    assert str(coded) == "localized display copy"
    assert exception_detail(coded, message="existing transport copy") == {
        "code": "active_driver_job", "message": "existing transport copy",
    }
    assert exception_detail(coded) == {
        "code": "active_driver_job", "message": "localized display copy",
    }


@pytest.mark.parametrize(("models", "selected", "code"), [
    ([], None, "llm_no_enabled_model"),
    ([{"enabled": False}], None, "llm_no_enabled_model"),
    ([{"enabled": True, "model_id": "a"}], "missing", "llm_selected_model_unavailable"),
    ([{"enabled": True, "model_id": "a"}], "a", "llm_selected_model_unavailable"),
    ([{"enabled": True, "model_id": "a", "api_key": "test-only"}], "a", "llm_model_configuration_incomplete"),
])
def test_model_configuration_source_and_http_preserve_code(monkeypatch, tmp_path, models, selected, code):
    monkeypatch.setattr("marvis.llm_settings._load_private_settings", lambda _path: {"models": models})
    with pytest.raises(LLMSettingsError) as domain:
        resolve_llm_model(tmp_path, selected)
    assert isinstance(domain.value, ValueError)
    assert domain.value.code == code
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        settings=SimpleNamespace(workspace=tmp_path),
    )))
    with pytest.raises(HTTPException) as http:
        resolve_agent_model(request, selected)
    assert http.value.status_code == 409
    assert http.value.detail == {"code": code, "message": str(domain.value)}


def test_validation_confirmation_error_keeps_value_error_contract():
    exc = ValidationInputConfirmationRequired()
    assert isinstance(exc, ValueError)
    assert exception_detail(exc) == {
        "code": "validation_input_contract_requires_confirmation",
        "message": "validation input contract requires confirmation",
    }


def test_stale_gate_code_is_created_at_target_check():
    with pytest.raises(GateControlValidationError) as rejected:
        validate_gate_control(
            None, None, expected_step_id="old-gate", selection=None,
            dedup_strategies=None, adjust_params=None,
        )
    assert rejected.value.code == "confirmation_snapshot_stale"
    assert "待确认步骤已变化" in str(rejected.value)


@pytest.mark.parametrize(("metrics", "label", "code", "status"), [
    ({}, "待评估", "not_evaluated", "neutral"),
    ({"psi_test_vs_train": 0.099}, "稳定", "stable", "ready"),
    ({"psi_test_vs_train": 0.10}, "关注", "watch", "warning"),
    ({"psi_test_vs_train": 0.25}, "高风险", "high_risk", "warning"),
    ({"psi_test_vs_train": 0.25, "psi_oot_vs_train": 0.02}, "稳定", "stable", "ready"),
    ({"test_ks": 0.20, "oot_ks": 0.30}, "稳定", "stable", "ready"),
    ({"test_ks": 0.20, "oot_ks": 0.31}, "关注", "watch", "warning"),
    ({"psi_oot_vs_train": 0.01, "overfit_flag": True}, "需复核", "review_required", "warning"),
])
def test_stability_codes_preserve_threshold_and_priority(metrics, label, code, status):
    signals = gate_payloads._business_signals({"metrics": metrics})
    assert (signals["stability"], signals["stability_code"], signals["stability_status"]) == (label, code, status)


@pytest.mark.parametrize(("caps", "label", "code", "status"), [
    ({"pmml_supported": True, "handoff_supported": True}, "可移交", "handoff_ready", "ready"),
    ({"pmml_supported": True, "native_model_supported": True}, "仅原生", "native_only", "warning"),
    ({"pmml_supported": True}, "不可交付", "unavailable", "warning"),
    ({}, "不可交付", "unavailable", "warning"),
])
def test_delivery_codes_preserve_capability_combinations(caps, label, code, status):
    signals = gate_payloads._business_signals({"capabilities": caps})
    assert (signals["delivery"], signals["delivery_code"], signals["delivery_status"]) == (label, code, status)


@pytest.mark.parametrize(("row", "label", "code", "status"), [
    ({"calibration": {"pmml_includes_calibration": False}}, "已校准（PMML不含）", "calibrated_pmml_excluded", "neutral"),
    ({"calibration": {"method": "sigmoid"}}, "已校准", "calibrated", "neutral"),
    ({"capabilities": {"reason": "calibration requires review"}}, "需说明", "explanation_required", "warning"),
    ({}, "未校准", "not_calibrated", "neutral"),
])
def test_calibration_codes_keep_existing_labels(row, label, code, status):
    signals = gate_payloads._business_signals(row)
    assert (signals["calibration"], signals["calibration_code"], signals["calibration_status"]) == (label, code, status)


@pytest.mark.parametrize("row", [
    {"metrics": {"test_ks": 0.3, "psi_oot_vs_train": 0.3}},
    {"metrics": {"test_ks": 0.3}, "capabilities": {}},
    {"metrics": {"test_ks": 0.3}, "capabilities": {"pmml_supported": True, "handoff_supported": True}},
])
def test_policy_decision_does_not_depend_on_display_language(monkeypatch, row):
    expected = gate_payloads._policy_signals(row)
    original = gate_payloads._business_signals
    monkeypatch.setattr(gate_payloads, "_business_signals", lambda value: {
        **original(value), "stability": "translated stability", "delivery": "translated delivery",
    })
    assert gate_payloads._policy_signals(row) == expected
