from dataclasses import asdict

from fastapi import APIRouter, Request

from marvis.error_codes import exception_detail
from marvis.errors import not_found, unprocessable

from marvis.api_schemas import (
    ExecutionEnvironmentRequest,
    LLMConnectionTestRequest,
    LLMSettingsRequest,
    MemoryPolicyRequest,
    model_payload,
)
from marvis.execution_environment import (
    ExecutionEnvironmentSettings,
    detect_execution_environment_options,
    execution_settings_unreadable,
    load_execution_environment,
    save_execution_environment,
    validate_execution_environment,
)
from marvis.llm_client import test_llm_connection
from marvis.local_execution import SETTINGS_UNREADABLE
from marvis.llm_settings import (
    LLMSettingsError,
    load_llm_settings,
    resolve_llm_model,
    save_llm_settings,
)
from marvis.memory_policy import (
    MemoryPolicySettings,
    load_memory_policy,
    save_memory_policy,
)


router = APIRouter()

# Every text choice that is unknown when the settings file cannot be read.
_UNKNOWN_TEXT_FIELDS = (
    "execution_mode", "kernel_name", "conda_env_name", "python_executable",
    "notebook_network_mode", "worker_isolation_mode",
)


def _public_settings(settings: ExecutionEnvironmentSettings) -> dict:
    """Unknown choices are reported as placeholders, never as defaults."""
    payload = asdict(settings)
    if execution_settings_unreadable(settings):
        payload.update(dict.fromkeys(_UNKNOWN_TEXT_FIELDS, SETTINGS_UNREADABLE))
        payload.update(rss_memory_limit_mb=None, notebook_memory_limit_mb=None, settings_unreadable=True)
    return payload


@router.get("/settings/execution-environment")
def get_execution_environment_settings(request: Request) -> dict:
    settings = load_execution_environment(request.app.state.settings.workspace)
    validation = validate_execution_environment(settings)
    return {
        "settings": _public_settings(settings),
        "validation": asdict(validation),
    }


@router.get("/settings/execution-environment/options")
def get_execution_environment_options(request: Request) -> dict:
    settings = load_execution_environment(request.app.state.settings.workspace)
    validation = validate_execution_environment(settings)
    options = detect_execution_environment_options()
    return {
        "settings": _public_settings(settings),
        "validation": asdict(validation),
        "options": [asdict(option) for option in options],
    }


@router.put("/settings/execution-environment")
def update_execution_environment_settings(
    payload: ExecutionEnvironmentRequest,
    request: Request,
) -> dict:
    workspace = request.app.state.settings.workspace
    # Preserve the plugin RSS limit, which this request never carries -- otherwise
    # saving a kernel selection would silently reset it to the default.
    current = load_execution_environment(workspace)
    placeholder_fields = [name for name in _UNKNOWN_TEXT_FIELDS
                          if getattr(payload, name, None) == SETTINGS_UNREADABLE]
    explicit_modes = {"notebook_network_mode", "worker_isolation_mode"} <= payload.model_fields_set
    if placeholder_fields or (execution_settings_unreadable(current) and not explicit_modes):
        # Never persist the placeholder or fill an unknown choice with a default
        # (the UI echoes defaults for unknown fields): the user must choose the
        # Python environment and state both execution boundaries to repair it.
        raise unprocessable({
            "code": "execution_settings_unreadable",
            "fields": placeholder_fields,
            "message": (
                "执行环境设置文件无法读取，本次未保存：请依次选择 Python 环境、Notebook 网络模式，"
                "最后在「第三方工具执行边界」点「确认执行边界」，三项都明确后才会重写设置文件。"
            ),
        })
    settings = ExecutionEnvironmentSettings(
        execution_mode=payload.execution_mode,
        kernel_name=payload.kernel_name,
        conda_env_name=payload.conda_env_name,
        python_executable=payload.python_executable,
        rss_memory_limit_mb=current.rss_memory_limit_mb,
        notebook_memory_limit_mb=payload.notebook_memory_limit_mb,
        notebook_network_mode=(payload.notebook_network_mode
            if "notebook_network_mode" in payload.model_fields_set
            else current.notebook_network_mode),
        worker_isolation_mode=(payload.worker_isolation_mode
            if "worker_isolation_mode" in payload.model_fields_set
            else current.worker_isolation_mode),
    )
    if "worker_isolation_mode" in payload.model_fields_set and settings.worker_isolation_mode == "os_sandbox":
        from marvis.plugins.native_isolation import capability
        worker = capability("os_sandbox", probe=True, python_executable=settings.python_executable or None)
        if not worker["available"]:
            raise unprocessable({"code":"worker_isolation_unavailable","capability":worker})
        if current.rss_memory_limit_mb is None:
            raise unprocessable({"code":"worker_isolation_rss_monitor_required","capability":worker})
    saved = save_execution_environment(workspace, settings)
    validation = validate_execution_environment(saved)
    return {
        "settings": asdict(saved),
        "validation": asdict(validation),
    }


@router.get("/settings/llm")
def get_llm_settings(request: Request) -> dict:
    try:
        return load_llm_settings(request.app.state.settings.workspace)
    except LLMSettingsError as exc:
        raise unprocessable(exception_detail(exc)) from exc


@router.put("/settings/llm")
def update_llm_settings(payload: LLMSettingsRequest, request: Request) -> dict:
    try:
        return save_llm_settings(
            request.app.state.settings.workspace,
            model_payload(payload),
        )
    except LLMSettingsError as exc:
        raise unprocessable(exception_detail(exc)) from exc


# GAP-8: preflight connection check, called either from the "add/edit model"
# dialog (inline candidate profile, not yet saved) or against an already-saved
# model_id -- so a mistyped base_url/port/model name is caught at
# configuration time instead of surfacing later as a silent agent degradation.
@router.post("/settings/llm/test")
def test_llm_settings_connection(payload: LLMConnectionTestRequest, request: Request) -> dict:
    workspace = request.app.state.settings.workspace
    profile: dict = {
        "api_base_url": payload.api_base_url,
        "model_name": payload.model_name,
        "api_key": payload.api_key,
    }
    if payload.model_id:
        try:
            saved = resolve_llm_model(workspace, payload.model_id)
        except LLMSettingsError as exc:
            raise not_found(exception_detail(exc)) from exc
        profile = {**saved, **{k: v for k, v in profile.items() if v}}
    result = test_llm_connection(profile, timeout_seconds=min(max(payload.timeout_seconds, 1), 60))
    return {
        "ok": result.ok,
        "latency_ms": result.latency_ms,
        "model_echo": result.model_echo,
        "error_kind": result.error_kind,
        "error_detail": result.error_detail,
    }


@router.get("/settings/memory-policy")
def get_memory_policy_settings(request: Request) -> dict:
    # Create-on-read safe: if no settings file exists, this returns defaults
    # (both flags on) without writing anything to disk.
    settings = load_memory_policy(request.app.state.settings.workspace)
    return {"settings": asdict(settings)}


@router.put("/settings/memory-policy")
def update_memory_policy_settings(
    payload: MemoryPolicyRequest,
    request: Request,
) -> dict:
    settings = MemoryPolicySettings(
        reference_cross_task=payload.reference_cross_task,
        auto_distill=payload.auto_distill,
    )
    saved = save_memory_policy(request.app.state.settings.workspace, settings)
    # Unlike execution-environment (which returns {settings, validation}),
    # memory-policy returns only {settings} -- there is nothing to validate.
    return {"settings": asdict(saved)}
