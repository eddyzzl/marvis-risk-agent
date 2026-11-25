"""Native-only entry to the reviewed detail-feature request service."""

from marvis.db_schema import connect
from marvis.governance.native_producers import NativeInvocation, _run_binding
from marvis.orchestrator.evidence import payload_hash
from marvis.risk_context.feature_factory_service import FeatureFactoryError, FeatureFactoryInput, FeatureFactoryService
from marvis.settings import build_settings


TOOL = "feature.build_detail_features"


def tool_build_detail_features(inputs, ctx):
    try:
        contract = FeatureFactoryInput.model_validate(inputs)
        invocation = NativeInvocation.from_context(ctx, TOOL, inputs)
        if invocation is None:
            raise FeatureFactoryError("feature_native_dispatch_required", 403)
        settings = build_settings(ctx.workspace)
        service = FeatureFactoryService(settings)
        with connect(settings.db_path) as conn:
            row, binding = _run_binding(conn, ctx.invocation_id)
            if (binding["task_id"] != ctx.task_id or binding["tool_ref"] != TOOL
                    or binding["input_hash"] != payload_hash(inputs) or row["status"] != "running"
                    or row["step_status"] != "running" or row["plan_status"] != "running"):
                raise FeatureFactoryError("feature_native_dispatch_mismatch", 403)
            request = conn.execute("SELECT actor_id FROM feature_factory_requests WHERE id=? AND task_id=?",
                                   (contract.request_id, ctx.task_id)).fetchone()
            if request is None:
                raise FeatureFactoryError("feature_request_not_found", 404)
            actor = request["actor_id"]
            service.authorize_inputs(conn, ctx.task_id, inputs, actor)
        return service.execute(ctx.task_id, contract, actor, invocation=invocation)
    except FeatureFactoryError as exc:
        raise ValueError(exc.code) from None
    except (ValueError, RuntimeError, KeyError, OSError):
        raise ValueError("feature_factory_material_invalid") from None
