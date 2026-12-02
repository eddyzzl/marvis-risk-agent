"""Frozen dispatcher comparison: routing order, effects and failure boundaries.

The old function is compiled with the same dependency doubles as the current
one. No model, Tool, database or network is invoked by these cases; real HTTP
and SQLite consumers remain separate tests. Recorded arguments are explicit
contract observations, not normalized output or rewritten error messages.
"""

from __future__ import annotations

import ast
from copy import deepcopy
from dataclasses import fields
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from marvis.agent.turn_handlers import dispatch
from marvis.agent.turn_handlers import collections_guidance, model_monitoring, workflow_repair_turn
from marvis.agent.turn_handlers.contracts import DriverTurnRuntime


FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "m6_dispatch_before"
FROZEN_SOURCE = (FIXTURE_ROOT / "dispatch_driver_turn.py.txt").read_text()
FROZEN_MANIFEST = json.loads((FIXTURE_ROOT / "manifest.json").read_text())


class _ProbeStop(BaseException):
    """A non-Exception cooperative stop must continue to escape the core."""


class _Recorder:
    def __init__(self, config):
        self.config = config
        self.events = []
        self.messages = [{"role": "assistant", "content": "existing", "metadata": {"stable": 1}}]
        self.snapshot_index = 0
        self.model_calls = []
        self.task = SimpleNamespace(id="task", task_type=config.get("task_type", "strategy"))
        self.kwargs = {
            "user_text": "the full request & constraints",
            "agent_client": None,
            "auto_accept_enabled": False,
            "selection": None,
            "dedup_strategies": None,
            "adjust_params": None,
            "expected_step_id": None,
            "expected_plan_id": None,
            "expected_plan_status": None,
            "expected_plan_revision": None,
            "expected_plan_fingerprint": None,
            "expected_step_fingerprint": None,
            "strategy_request": None,
            "portfolio_request": None,
            "labeling_request": None,
            "model_monitoring_request": None,
            "confirmation_source": "human",
            "ui_action": None,
            "recovery_bypass": False,
            **deepcopy(config.get("inputs", {})),
        }
        self.repo = SimpleNamespace(list_agent_messages=self.list_messages)
        self.client = SimpleNamespace(complete=self.model_call)
        self.kwargs["agent_client"] = self.client if config.get("client", True) else None
        self.runtime = DriverTurnRuntime(
            settings=object(), plan_repo=object(), plan_executor=object(),
            planner=object(), plan_validator=object(), llm_client=self.client,
            tier="test", require_semantic_text_authorization=config.get("semantic", False),
        )

    def event(self, name, **details):
        self.events.append((name, deepcopy(details)))
        if self.config.get("fault") == name:
            try:
                raise ValueError("original cause")
            except ValueError as cause:
                error_type = _ProbeStop if self.config.get("base_exception") else RuntimeError
                raise error_type("failure at " + name) from cause
        if name in self.config.get("mutate_messages_at", ()):
            self.messages.append({"role": "assistant", "content": "effect at " + name, "metadata": {}})

    def runtime_view(self, runtime):
        unchanged = {
            field.name: getattr(runtime, field.name) is getattr(self.runtime, field.name)
            for field in fields(runtime)
            if field.name not in {"semantic_intent", "workflow_intake_route"}
        }
        return {
            "same_runtime": runtime is self.runtime,
            "semantic_intent": runtime.semantic_intent,
            "workflow_intake_route": deepcopy(runtime.workflow_intake_route),
            "unchanged_dependency_identity": unchanged,
        }

    def list_messages(self, task_id):
        self.event("messages.read", task_id=task_id, messages=self.messages)
        return deepcopy(self.messages)

    def model_call(self, *, caller, **kwargs):
        self.event("model.call", caller=caller, arguments=kwargs)
        self.model_calls.append({"caller": caller, "arguments": deepcopy(kwargs)})
        return "controlled reply"

    def model_pair(self, runtime, caller):
        runtime.llm_client.complete(caller=caller, instruction=self.kwargs["user_text"])
        runtime.llm_client.complete(caller=caller + ".review", instruction=self.kwargs["user_text"])

    def handler(self, name):
        def call(runtime, repo, task, **kwargs):
            self.event(name, runtime=self.runtime_view(runtime), task=vars(task),
                       same_repo=repo is self.repo, arguments=kwargs)
            result = deepcopy(self.config.get("returns", {}).get(name))
            if result is not None:
                self.messages.append({"role": "assistant", "content": "handled " + name, "metadata": {"route": name}})
            return result
        return call

    def active_plan(self, plan_repo, task_id):
        self.event("plan.read", same_repo=plan_repo is self.runtime.plan_repo, task_id=task_id)
        return {"id": "active"} if self.config.get("active_plan") else None

    def open_gate(self, conversation):
        self.event("gate.read", conversation=conversation)
        return {"id": "gate"} if self.config.get("open_gate") else None

    def pending(self, name):
        def read(conversation):
            self.event(name, conversation=conversation)
            return {"id": name} if self.config.get(name) else None
        return read

    def predicate(self, name):
        def check(*args):
            self.event(name, arguments=args)
            return bool(self.config.get(name))
        return check

    def feature_target(self, text, state):
        self.event("feature.target", text=text, state=state)
        return "selected_target" if self.config.get("feature_answer") else None

    def vintage_answer(self, runtime, task, **kwargs):
        self.event("vintage.answer", runtime=self.runtime_view(runtime), task=vars(task), arguments=kwargs)
        return self.config.get("vintage_answer", False)

    def unresolved_failure(self, conversation, *, workflow):
        self.event("failure.read", conversation=conversation, workflow=workflow)
        return {"id": "failure"} if self.config.get("failure") else None

    def repair(self, runtime, repo, task, *, append, **kwargs):
        assert append == self.append
        return self.handler("repair")(runtime, repo, task, **kwargs)

    def append(self, *args, **kwargs):
        raise AssertionError("repair double must not invoke append")

    def collections(self, repo, task, **kwargs):
        self.event("collections", task=vars(task), same_repo=repo is self.repo, arguments=kwargs)
        return deepcopy(self.config.get("returns", {}).get("collections"))

    def specialized_pending(self, runtime, task, conversation):
        self.event("specialized.pending", runtime=self.runtime_view(runtime), task=vars(task), conversation=conversation)
        return self.config.get("specialized", False)

    def specialized_route(self, runtime, task, *, instruction):
        self.event("specialized.route", runtime=self.runtime_view(runtime), task=vars(task), instruction=instruction)
        self.model_pair(runtime, "specialized")
        return deepcopy(self.config.get("intake_route", {"workflow": "chosen"})), "intake reason"

    def snapshot(self, runtime, repo, task):
        self.event("snapshot", runtime=self.runtime_view(runtime), same_repo=repo is self.repo,
                   task=vars(task), index=self.snapshot_index)
        values = self.config.get("snapshots", ["same"])
        value = values[min(self.snapshot_index, len(values) - 1)]
        self.snapshot_index += 1
        return value

    def semantic_contract(self, runtime, repo, task):
        self.event("semantic.contract", runtime=self.runtime_view(runtime), same_repo=repo is self.repo, task=vars(task))
        return {"context": "exact"}, ["current_workflow", "dataset_analysis"], {"id": "pending-adhoc"}

    def semantic_route(self, client, **kwargs):
        self.event("semantic.route", same_client=client is self.client, arguments=kwargs)
        self.model_pair(self.runtime, "semantic")
        return SimpleNamespace(
            accepted=self.config.get("accepted", True),
            intent=self.config.get("intent", "current_workflow"), reason="semantic reason",
            diagnostics={"passes": [{"stage": "first", "accepted": True}]},
        )

    def clarification(self, repo, task, **kwargs):
        self.event("clarification", same_repo=repo is self.repo, task=vars(task), arguments=kwargs)
        self.messages.append({"role": "assistant", "content": kwargs["reason"], "metadata": deepcopy(kwargs)})
        return {"status": "clarification_required", "task_id": task.id, "messages": deepcopy(self.messages)}

    def task_finished(self, runtime, task):
        self.event("task.finished", runtime=self.runtime_view(runtime), task=vars(task))
        return self.config.get("finished", False)

    def driver(self, runtime, repo, task, **kwargs):
        identity = {key: kwargs[key] is self.kwargs[key] for key in ("selection", "dedup_strategies", "adjust_params")}
        self.event("driver", runtime=self.runtime_view(runtime), same_repo=repo is self.repo,
                   task=vars(task), arguments=kwargs, control_identity=identity)
        if self.config.get("mutate_controls"):
            kwargs["selection"].append("driver-side selection")
            kwargs["adjust_params"]["driver-side"] = True
            task.observed = "driver-side task effect"
        self.messages.append({"role": "assistant", "content": "driver result", "metadata": {"kind": "result"}})
        return deepcopy(self.config.get("driver_result", {"status": "ok", "task_id": "task", "value": [1, 2]}))

    def autodrive(self, runtime, repo, task, *, client):
        self.event("auto", runtime=self.runtime_view(runtime), same_repo=repo is self.repo,
                   task=vars(task), same_client=client is self.client)
        self.messages.append({"role": "assistant", "content": "auto result", "metadata": {"kind": "auto"}})

    def response(self, repo, task_id):
        self.event("response.read", same_repo=repo is self.repo, task_id=task_id)
        return {"status": "message_saved", "task_id": task_id, "messages": deepcopy(self.messages)}

    def install(self, patch):
        class Registry(dict):
            def __getitem__(registry, key):
                self.event("registry.lookup", key=key)
                return self.driver

        patch.setattr(dispatch, "_registry_lane", SimpleNamespace(DRIVER_TURN_FUNCS=Registry()))
        patch.setattr(dispatch, "shared_lane", SimpleNamespace(
            _active_plan=self.active_plan, latest_open_gate=self.open_gate,
            append_driver_messages=self.append,
        ))
        patch.setattr(dispatch, "labeling_lane", SimpleNamespace(
            _handle_structured_labeling_request_turn=self.handler("typed.labeling"),
            _maybe_handle_labeling_preplan_confirmation_turn=self.handler("labeling.confirm"),
        ))
        patch.setattr(dispatch, "portfolio_lane", SimpleNamespace(
            _handle_structured_portfolio_request_turn=self.handler("typed.portfolio"),
        ))
        patch.setattr(dispatch, "recovery_lane", SimpleNamespace(
            _maybe_handle_workflow_recovery_turn=self.handler("recovery"),
        ))
        patch.setattr(dispatch, "feature_lane", SimpleNamespace(
            _latest_feature_target_state=self.pending("feature.state"),
        ))
        patch.setattr(dispatch, "c1_state_lane", SimpleNamespace(_natural_language_c1_target=self.feature_target))
        patch.setattr(dispatch, "vintage_lane", SimpleNamespace(is_pending_label_answer=self.vintage_answer))
        patch.setattr(dispatch, "dataset_turns_lane", SimpleNamespace(
            _latest_pending_transform_protected_drop=self.pending("pending.transform"),
            _maybe_handle_dataset_transform_turn=self.handler("dataset.transform"),
            _maybe_handle_dataset_export_turn=self.handler("dataset.export"),
            _maybe_handle_dataset_analysis_turn=self.handler("dataset.analysis"),
        ))
        patch.setattr(dispatch, "strategy_request_lane", SimpleNamespace(
            diagnostic_intent=dispatch.strategy_request_lane.diagnostic_intent,
            business_context_intent=dispatch.strategy_request_lane.business_context_intent,
            _handle_structured_strategy_request_turn=self.handler("typed.strategy"),
            _maybe_handle_strategy_development_answer=self.handler("strategy.answer"),
            _maybe_handle_project_context_missing_answer=self.handler("project.answer"),
            _is_strategy_request_intent=self.predicate("strategy.intent"),
            _latest_strategy_request_pending=self.pending("pending.strategy"),
            _specialized_workflow_intake_is_pending=self.specialized_pending,
            _specialized_workflow_intake_route=self.specialized_route,
            _handle_strategy_sample_binding_intent=self.handler("strategy.binding"),
            _maybe_handle_strategy_request_turn=self.handler("strategy.request"),
        ))
        patch.setattr(dispatch, "strategy_sample_lane", SimpleNamespace(
            _latest_strategy_nan_label_confirmation=self.pending("pending.nan"),
        ))
        patch.setattr(dispatch, "adhoc_lane", SimpleNamespace(
            _latest_adhoc_pending=self.pending("pending.adhoc"),
            _maybe_handle_adhoc_turn=self.handler("adhoc"),
        ))
        patch.setattr(dispatch, "semantic_lane", SimpleNamespace(
            _semantic_intent_state_snapshot=self.snapshot,
            _semantic_intent_clarification_response=self.clarification,
            _semantic_intent_route_contract=self.semantic_contract,
            _maybe_answer_result_question=self.handler("result.answer"),
            _looks_like_question=self.predicate("question"),
            _task_has_finished_results=self.task_finished,
        ))
        patch.setattr(dispatch, "conversation_actions_lane", SimpleNamespace(
            handle_sql_query_turn=self.handler("sql"),
            handle_monitoring_schedule_turn=self.handler("schedule"),
        ))
        patch.setattr(dispatch, "strategy_contracts_lane", SimpleNamespace(
            _STRATEGY_MODEL_EVIDENCE_V2_REQUEST_RE=SimpleNamespace(search=self.predicate("evidence.regex")),
        ))
        for name in tuple(dispatch.__dict__):
            if name.startswith("utterance_targets_"):
                patch.setattr(dispatch, name, self.predicate(name))
        patch.setattr(dispatch, "is_explicit_workflow_retry", self.predicate("retry"))
        patch.setattr(dispatch, "latest_unresolved_workflow_failure", self.unresolved_failure)
        patch.setattr(dispatch, "route_semantic_intent", self.semantic_route)
        patch.setattr(dispatch, "agent_autodrive_turn", self.autodrive)
        patch.setattr(dispatch, "responses_lane", SimpleNamespace(join_turn_response=self.response))
        patch.setattr(model_monitoring, "handle_model_monitoring_request", self.handler("typed.monitoring"))
        patch.setattr(workflow_repair_turn, "maybe_handle_command", self.repair)
        patch.setattr(collections_guidance, "maybe_handle_collections_request", self.collections)

    def observe(self, function):
        try:
            result = function(self.runtime, self.repo, self.task, **self.kwargs)
        except BaseException as exc:
            result = None
            error = _exception_contract(exc)
        else:
            error = None
        return {
            "response": result, "exception": error, "events": self.events,
            "messages": self.messages, "model_calls": self.model_calls,
            "inputs_after": {key: deepcopy(value) for key, value in self.kwargs.items() if key != "agent_client"},
            "task_after": vars(self.task),
            "original_runtime_after": self.runtime_view(self.runtime),
        }


def _exception_contract(exc):
    if exc is None:
        return None
    return {
        "type": f"{type(exc).__module__}.{type(exc).__qualname__}",
        "message": str(exc), "args": exc.args,
        "cause": _exception_contract(exc.__cause__),
        "context": _exception_contract(exc.__context__),
        "suppress_context": exc.__suppress_context__,
    }


def _observe(monkeypatch, config, *, frozen):
    recorder = _Recorder(config)
    with monkeypatch.context() as patch:
        recorder.install(patch)
        if frozen:
            namespace = dispatch.__dict__.copy()
            exec(compile("from __future__ import annotations\n" + FROZEN_SOURCE,
                         str(FIXTURE_ROOT / "dispatch_driver_turn.py.txt"), "exec"), namespace)
            function = namespace["_dispatch_driver_turn"]
        else:
            function = dispatch._dispatch_driver_turn
        return recorder.observe(function)


def _case(name, **config):
    return pytest.param(config, id=name)


_CONTROL_VALUES = {
    "selection": ["field-a"], "dedup_strategies": {"field-a": "latest"},
    "adjust_params": {"threshold": 0.25}, "expected_step_id": "step",
    "expected_plan_id": "plan", "expected_plan_status": "validated",
    "expected_plan_revision": 0, "expected_plan_fingerprint": "plan-fingerprint",
    "expected_step_fingerprint": "step-fingerprint", "confirmation_source": "human",
}
_DRIVER_ROUTES = {
    "typed-ui": {"inputs": {"ui_action": "confirm_gate"}},
    "retry": {"retry": True, "failure": True},
    "feature-answer": {"task_type": "feature_analysis", "feature.state": True, "feature_answer": True},
    "vintage-answer": {"task_type": "vintage", "vintage_answer": True},
    "specialized": {"task_type": "modeling", "semantic": True, "specialized": True},
    "semantic-current": {"semantic": True, "intent": "current_workflow"},
    "fallback": {},
}

CASES = []
for route, route_config in _DRIVER_ROUTES.items():
    for ending, ending_config in {
        "manual": {"client": False},
        "normal": {},
        "auto": {"inputs": {"auto_accept_enabled": True}},
        "auto-no-client": {"client": False, "inputs": {"auto_accept_enabled": True}},
        "clarification": {"inputs": {"auto_accept_enabled": True}, "driver_result": {"status": "clarification_required", "exact": []}},
        "error": {"inputs": {"auto_accept_enabled": True}, "driver_result": {"status": "error", "exact": []}},
        "driver-exception": {"fault": "driver"},
        "auto-exception": {"inputs": {"auto_accept_enabled": True}, "fault": "auto"},
        "mutable-input": {"mutate_controls": True},
    }.items():
        config = {**route_config, **ending_config}
        config["inputs"] = {**_CONTROL_VALUES, **route_config.get("inputs", {}), **ending_config.get("inputs", {})}
        CASES.append(_case(route + "/" + ending, expect="driver", **config))

for key, route in [("model_monitoring_request", "monitoring"), ("labeling_request", "labeling"),
                   ("portfolio_request", "portfolio"), ("strategy_request", "strategy")]:
    CASES.append(_case("structured/" + route, inputs={key: {"exact": [1]}, "ui_action": "confirm_gate"},
                       returns={"typed." + route: {}}, expect="typed." + route, last="typed." + route))
    CASES.append(_case("structured/" + route + "-none-still-handled", inputs={key: {"exact": [1]}},
                       last="typed." + route))
    CASES.append(_case("structured/" + route + "-exception", inputs={key: {"exact": [1]}},
                       fault="typed." + route))
CASES.extend([
    _case("structured-first-wins", inputs={key: {"source": key} for key in
          ("model_monitoring_request", "labeling_request", "portfolio_request", "strategy_request")},
          returns={"typed.monitoring": {"exact": "monitoring"}}, last="typed.monitoring"),
    _case("labeling-before-recovery", returns={"labeling.confirm": {}}, last="labeling.confirm"),
    _case("repair-first", returns={"repair": {}}, last="repair"),
    _case("repair-bypass", inputs={"recovery_bypass": True}, returns={"recovery": {}}, last="recovery"),
    _case("recovery-first", returns={"recovery": {}}, last="recovery"),
    _case("retry-without-failure", retry=True, expect="driver"),
    _case("feature-no-answer", task_type="feature_analysis", **{"feature.state": True}, expect="driver"),
    _case("strategy-answer", returns={"strategy.answer": {}}, last="strategy.answer"),
    _case("project-answer", returns={"project.answer": {}}, last="project.answer"),
    _case("project-command-skips-answer", utterance_targets_strategy_project_context=True, expect="driver"),
    _case("strategy-command-skips-answer", **{"strategy.intent": True}, expect="driver"),
    _case("collections-before-semantic", semantic=True, returns={"collections": {}}, last="collections"),
    _case("result-before-semantic", semantic=True, returns={"result.answer": {}}, last="result.answer"),
    _case("reads-after-early-effects", mutate_messages_at=["labeling.confirm", "repair", "recovery", "strategy.answer"]),
    _case("empty-user-text", semantic=True, inputs={"user_text": "  "}, expect="driver"),
    _case("none-user-text", semantic=True, inputs={"user_text": None}, expect="driver"),
    _case("active-plan-skips-semantic", semantic=True, active_plan=True, expect="driver"),
    _case("open-gate-skips-semantic", semantic=True, open_gate=True, expect="driver"),
])
for pending in ("pending.transform", "pending.strategy", "pending.nan"):
    CASES.append(_case(pending, semantic=True, **{pending: True}, expect="driver"))
for field in ("selection", "dedup_strategies", "adjust_params", "expected_step_id"):
    CASES.append(_case("repair-controls/" + field, inputs={field: _CONTROL_VALUES[field]}, returns={"recovery": {}}, last="recovery"))
for specialized in (False, True):
    for name, config in {
        "snapshot-unavailable": {"snapshots": [None]},
        "snapshot-error": {"fault": "snapshot"},
        "snapshot-stop": {"fault": "snapshot", "base_exception": True},
        "snapshot-changed": {"snapshots": ["before", "after"]},
        "snapshot-after-unavailable": {"snapshots": ["before", None]},
    }.items():
        CASES.append(_case(("specialized/" if specialized else "semantic/") + name,
                           semantic=True, specialized=specialized, **config))
CASES.extend([
    _case("specialized-route-none", semantic=True, specialized=True, intake_route=None, last="clarification"),
    _case("specialized-route-error", semantic=True, specialized=True, fault="specialized.route"),
    _case("semantic-contract-error", semantic=True, fault="semantic.contract", last="clarification"),
    _case("semantic-contract-stop", semantic=True, fault="semantic.contract", base_exception=True),
    _case("semantic-route-error", semantic=True, fault="semantic.route"),
    _case("semantic-rejected", semantic=True, accepted=False, last="clarification"),
    _case("semantic-rejected-result-question", semantic=True, accepted=False, question=True, finished=True, last="clarification"),
    _case("semantic-unknown-falls-through", semantic=True, intent="future-unknown-intent", expect="driver"),
])
for intent, handler in {
    "adhoc_query": "adhoc", "adhoc_confirm": "adhoc", "adhoc_reject": "adhoc", "adhoc_revise": "adhoc",
    "dataset_transform": "dataset.transform", "dataset_export": "dataset.export", "dataset_analysis": "dataset.analysis",
    "strategy_sample_binding": "strategy.binding", "strategy_workflow": "strategy.request",
    "sql_query": "sql", "monitoring_schedule": "schedule",
}.items():
    CASES.append(_case("semantic/" + intent, semantic=True, intent=intent, returns={handler: {}}, last=handler))
    CASES.append(_case("semantic/" + intent + "-not-ready", semantic=True, intent=intent, last="clarification"))
for intent in ("dataset_join", "risk_profitability", "risk_vtg_terminal", "risk_standard_vintage"):
    CASES.append(_case("semantic/" + intent, semantic=True, intent=intent, expect="driver"))
for handler in ("dataset.transform", "dataset.export", "dataset.analysis", "strategy.request", "adhoc"):
    CASES.append(_case("lexical/" + handler, returns={handler: {}}, last=handler))
for name in (name for name in dispatch.__dict__ if name.startswith("utterance_targets_") and name != "utterance_targets_strategy_project_context"):
    CASES.append(_case("lexical/" + name, **{name: True}, returns={"strategy.request": {}}, last="strategy.request"))
CASES.append(_case("lexical/evidence-regex", **{"evidence.regex": True}, returns={"strategy.request": {}}, last="strategy.request"))
for name, config in {
    "labeling.confirm": {}, "repair": {}, "recovery": {}, "plan.read": {},
    "feature.state": {"task_type": "feature_analysis"},
    "feature.target": {"task_type": "feature_analysis", "feature.state": True},
    "vintage.answer": {}, "strategy.answer": {}, "project.answer": {},
    "pending.transform": {}, "pending.strategy": {}, "pending.nan": {},
    "collections": {}, "specialized.pending": {"semantic": True},
    "result.answer": {}, "dataset.transform": {}, "dataset.export": {},
    "dataset.analysis": {}, "strategy.request": {}, "adhoc": {},
    "registry.lookup": {}, "response.read": {"inputs": {"auto_accept_enabled": True}},
}.items():
    CASES.append(_case("exception/" + name, fault=name, **config))


def test_frozen_dispatch_source_and_signature_are_exact():
    assert hashlib.sha256(FROZEN_SOURCE.encode()).hexdigest() == FROZEN_MANIFEST["function_sha256"]
    frozen = ast.parse(FROZEN_SOURCE).body[0]
    assert hashlib.sha256(ast.dump(frozen, include_attributes=False).encode()).hexdigest() == FROZEN_MANIFEST["function_ast_sha256"]
    current_tree = ast.parse(Path(dispatch.__file__).read_text())
    current = next(node for node in current_tree.body if isinstance(node, ast.FunctionDef) and node.name == "_dispatch_driver_turn")
    # Later reviewed workflows added optional typed requests. Every original
    # argument, annotation, position and default must still match the freeze.
    extensions = {
        "model_diagnostic_request", "feature_preprocessing_request", "feature_diagnostic_request",
        "post_loan_request", "reject_inference_request", "calibration_request",
        "bad_definition_request", "feature_factory_request",
    }
    names = [arg.arg for arg in current.args.kwonlyargs]
    assert extensions <= set(names)
    original_request = current.args.kwonlyargs[names.index("model_monitoring_request")]
    for i in reversed(range(len(names))):
        if names[i] in extensions:
            arg = current.args.kwonlyargs.pop(i)
            assert ast.dump(arg.annotation) == ast.dump(original_request.annotation)
            default = current.args.kw_defaults.pop(i)
            assert isinstance(default, ast.Constant) and default.value is None
    assert ast.dump(current.args, include_attributes=False) == ast.dump(frozen.args, include_attributes=False)
    functions = {node.name: node for node in current_tree.body if isinstance(node, ast.FunctionDef)}
    for name, expected in FROZEN_MANIFEST["unchanged_functions_ast_sha256"].items():
        assert hashlib.sha256(ast.dump(functions[name], include_attributes=False).encode()).hexdigest() == expected


@pytest.mark.parametrize("config", CASES)
def test_dispatch_matches_frozen_responses_effects_and_failures(monkeypatch, config):
    before = _observe(monkeypatch, config, frozen=True)
    after = _observe(monkeypatch, config, frozen=False)
    assert after == before
    events = [name for name, _ in after["events"]]
    if config.get("expect"):
        assert config["expect"] in events
    if config.get("last"):
        assert events[-1] == config["last"]
    if config.get("fault") and (
        config["fault"] not in {"snapshot", "semantic.contract"} or config.get("base_exception")
    ):
        assert after["exception"] is not None
    else:
        assert after["exception"] is None
