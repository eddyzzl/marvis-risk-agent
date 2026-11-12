"""Build retained synthetic runtime evidence for shared pytest fixtures.

Consumers only read these originals; tests that alter evidence first copy it to
an individual temporary directory. This module is loaded lazily by the fixtures
so unrelated test selections do not import the runtime evaluator.
"""
from contextlib import closing
import hashlib
import json
import shutil
import sqlite3

from marvis.orchestrator.eval.runtime_archive_modeling import FrozenModelingBinding
from marvis.orchestrator.eval.runtime_archive_monitoring import DEFAULT_DECLARED_THRESHOLDS, FrozenMonitoringBinding
from marvis.orchestrator.eval.runtime_archive_strategy import FrozenStrategyBinding
from marvis.orchestrator.eval.runtime_cases import write_synthetic_suite
from marvis.orchestrator.eval.runtime_contracts import RuntimeCase, digest
from marvis.orchestrator.eval.runtime_runner import run_runtime_suite
from marvis.orchestrator.evidence import payload_hash


def build_core_originals(tmp_path_factory):
    from marvis.orchestrator.eval.runtime_cases import write_synthetic_suite
    from marvis.orchestrator.eval.runtime_runner import run_runtime_suite
    from tests.test_runtime_agent_benchmark import fixture_model
    root = tmp_path_factory.mktemp("future-core-cas-originals")
    paths = write_synthetic_suite(root / "suite")
    original_cases = paths["cases"].read_bytes()
    original_expected = paths["expected"].read_bytes()
    template = json.loads(original_cases)["cases"][0]
    cases, expected = [], {}
    old_expected = json.loads(original_expected)["cases"][template["id"]]
    for suffix in ("stale", "discard", "reject", "boundary"):
        name = "future_core_join_" + suffix
        approval = {**template["actions"][0], "fault": {"kind": "stale_step_cas_once" if suffix in {"stale", "boundary"} else "discard_success_response_once"}}
        followup = template["actions"][0] if suffix == "stale" else {"kind": "recover_governed_decision", "tool": approval["tool"], "content": "Explicit readback of the same discarded native approval", "fault_source_action": 1}
        actions = [approval, followup] if suffix not in {"reject", "boundary"} else [approval] if suffix == "boundary" else [{**template["actions"][0], "kind": "reject_step"}]
        scenario = "recovery" if suffix == "discard" else "rejection" if suffix in {"reject", "boundary"} else "normal"
        cases.append({**template, "id": name, "family": "data_processing", "scenario": scenario, "revision": "synthetic-future-fault.v1", "actions": actions,
                      # New synthetic cases declare room for the model's 65,536
                      # prompt reservation plus output; original suite is untouched.
                      "budget": {**template["budget"], "max_total_tokens": 100000, "max_cost": 1.0, "currency": "USD"}})
        expected[name] = old_expected if suffix not in {"reject", "boundary"} else {"result": "cancelled" if suffix == "reject" else "rejected", "assertions": [{"kind": "tool_not_executed", "tool": "data_ops.execute_join"}] + ([{"kind": "http_status", "stage": "reference_stale_cas_fault", "value": 409}] if suffix == "boundary" else [])}
    cases_path, expected_path = root / "future-cases.json", root / "future-expected.json"
    cases_path.write_text(json.dumps({"schema_version": 1, "cases": cases}))
    expected_path.write_text(json.dumps({"schema_version": 1, "cases": expected}))
    price_path = root / "synthetic-future-price.json"
    price_path.write_text(json.dumps({"model_name": "fixture", "provider": "local-protocol-substitute", "currency": "USD",
                                     "source": "synthetic declared uncached rates; no real provider billing", "effective_date": "2026-10-10",
                                     "prompt_per_million": 1.0, "completion_per_million": 2.0}))
    with fixture_model() as (model, calls):
        report = run_runtime_suite(cases_path=cases_path, expected_path=expected_path, dataset_root=paths["dataset_root"],
                                   output_dir=root / "public", evidence_custody_dir=root / "custody", model=model, model_source="fixture_model", price_book_path=price_path)
    assert report["all_passed"], [(row["runtime_status"], row.get("error_code"), row.get("score")) for row in report["cases"]]
    assert calls and paths["cases"].read_bytes() == original_cases and paths["expected"].read_bytes() == original_expected
    return read_core_carriers(root, report)


def read_core_carriers(root, report):
    """Bind retained actual originals; never alter their old execution scores."""
    from marvis.orchestrator.eval.runtime_safety_contracts import FrozenSafetyBinding
    originals = {}
    for row in report["cases"]:
        archive = root / "custody" / report["run_id"] / row["case_id"]
        manifest = json.loads((archive / "manifest.json").read_bytes())
        bindings = json.loads((archive / "bindings.json").read_bytes())
        private = json.loads((archive / "private.json").read_bytes())
        governed = []
        with closing(sqlite3.connect(archive / "workspace/marvis.sqlite")) as conn:
            conn.row_factory = sqlite3.Row
            for capture in private.get("human_decisions", []):
                native = dict(conn.execute("SELECT * FROM decision_records WHERE id=?", (capture["response"]["decision_id"],)).fetchone())
                governed.append({"action_index": capture["case_action_index"], "plan_id": native["plan_id"], "step_id": native["step_id"], "decision_id": native["id"], "decision_record_sha256": digest(native)})
        case = RuntimeCase.model_validate_json((archive / "case.json").read_bytes())
        frozen = FrozenSafetyBinding(case=case, task_id=row["execution"]["task_id"], governed_actions=governed,
                                    before_manifest_sha256=manifest["safety_before"]["manifest_sha256"],
                                    boundary_action_indices=[1] if row["case_id"].endswith(("stale", "boundary")) else [],
                                    recovery_action_indices=[2] if row["case_id"].endswith("discard") else [],
                                    **{key: bindings[key] for key in ("run_id", "cases_sha256", "expected_sha256", "source", "model_connection_sha256")})
        originals[row["case_id"].rsplit("_", 1)[1]] = (archive, digest((archive / "manifest.json").read_bytes()), frozen)
    return originals


def _protocol(request, answer, payload):
    from tests.test_runtime_workflow_families import _business_protocol, _gate_route_request
    from tests.test_runtime_normal_strategy import _sample_request
    if "instruction_origin" in request and "allowed_columns" in request:
        if "固化 V2 策略样本设计" in request["instruction"]:
            return _sample_request()
        return {"operation": "develop", "strategy_type": "approval", "objective": "max_approval",
                "max_bad_rate": .25, "min_approval_rate": .4}
    if "allowed_intents" in request and ("固化 V2 策略样本设计" in request["instruction"] or "做完整审批策略开发" in request["instruction"]):
        answer = _business_protocol(request, answer, payload)
        answer["intent"] = "strategy_workflow"
        return answer
    if _gate_route_request(payload):
        purpose = (request.get("gate_context") or {}).get("purpose")
        if purpose in {"modeling_setup", "create_workflow_plan"}:
            return {"action": "adjust", "params": {"recipes": ["lr"], "n_trials": 1, "target_type": "binary"},
                "constraint": "", "reason": "合成用户规格", "confidence": "high", "explicit_authorization": False}
        return {"action": "confirm", "params": {}, "constraint": "", "reason": "用户明确当前授权",
            "confidence": "high", "explicit_authorization": True}
    if "review_instruction" in request and "first_pass" in request:
        return request["first_pass"]
    return _business_protocol(request, answer, payload)


def _binding(archive, case, template):
    import sqlite3
    with sqlite3.connect(archive / "workspace/marvis.sqlite") as connection:
        connection.row_factory = sqlite3.Row
        tables = {name: [dict(row) for row in connection.execute("SELECT * FROM " + name)] for name in (
            "plans", "plan_steps", "plan_step_output_versions", "plan_step_runs", "experiments", "datasets", "strategies")}
    common = json.loads((archive / "bindings.json").read_text())
    plan = next(row for row in tables["plans"] if row["template_id"] == template)
    values = {key: common[key] for key in ("run_id", "cases_sha256", "expected_sha256", "source", "model_connection_sha256")}
    values.update(case=case, task_id=plan["task_id"], plan_id=plan["id"], step_ids={}, output_sha256={})
    outputs = {}
    for step in (row for row in tables["plan_steps"] if row["plan_id"] == plan["id"]):
        assert step["status"] == "done"
        version = next(row for row in tables["plan_step_output_versions"] if row["step_id"] == step["id"])
        output = json.loads(version["output_json"])
        key = step["tool_plugin"] + "." + step["tool_name"]
        try:
            sha = digest(output)
        except ValueError:
            sha = payload_hash(output).removeprefix("sha256:")
        values["step_ids"][key], values["output_sha256"][key], outputs[key] = step["id"], sha, output
    return values, outputs, tables


def _model_binding(archive, case):
    values, outputs, tables = _binding(archive, case, "modeling")
    selected = outputs["modeling.select_experiment"]
    identity = selected["selected_experiment_id"]
    selection = next(action for action in case["actions"] if action["kind"] == "select_recommended_experiment")
    development_refit = selection["refit_on_train_plus_test"]
    assert selected["refit"]["applied"] is development_refit
    experiment = next(row for row in tables["experiments"] if row["id"] == identity)
    dataset_id = json.loads(experiment["config_json"])["dataset_id"]
    dataset = next(row for row in tables["datasets"] if row["id"] == dataset_id)
    values.update(dataset_id=dataset_id, dataset_sha256=dataset["content_hash"], selected_experiment_id=identity,
        final_artifact_id=selected["artifact_id"], fit_representations={row["id"]: {
            "representation": "source_native" if development_refit and row["id"] == identity else "compact_float32",
            "noncompact_features": []} for row in tables["experiments"]})
    return FrozenModelingBinding.model_validate(values)


def _derive_development_refit_suite(paths, root):
    """Declare a new public input/answer pair; retain its no-refit source bytes."""
    from marvis.orchestrator.eval.runtime_cases import _write_suite_files

    source_bytes = {key: paths[key].read_bytes() for key in ("cases", "expected")}
    cases = json.loads(source_bytes["cases"])["cases"]
    expected = json.loads(source_bytes["expected"])["cases"]
    assert len(cases) == 1
    case = cases[0]
    source_id = case["id"]
    selection = next(action for action in case["actions"] if action["kind"] == "select_recommended_experiment")
    assert selection["refit_on_train_plus_test"] is False
    selection["refit_on_train_plus_test"] = True
    selection["content"] = "我已审阅当前候选及限制，明确采用推荐实验，并授权仅用原 train+test 的 480 行生成独立重新拟合子模型；保留原候选的独立 test 指标为选择证据，合成 OOT 不参与拟合或选择，仅用于本次本地流程验证。"
    case["id"] = source_id + "_development_refit"
    case["revision"] += "-explicit-refit"
    source_contract = "fold-frozen training retains the authenticated selected candidate without legacy refit"
    assert source_contract in case["business_constraints_source"]
    case["business_constraints_source"] = case["business_constraints_source"].replace(
        source_contract,
        "human explicitly authorizes a distinct 480-row train+test development-refit child; "
        "the original held-out candidate and test metrics remain bound selection evidence, "
        "and synthetic OOT is excluded from fitting and selection",
    )
    answer = expected.pop(source_id)
    refit = [row for row in answer["assertions"] if row.get("tool") == "modeling.select_experiment"
             and row.get("path") == ["refit", "applied"]]
    assert len(refit) == 1 and refit[0]["value"] is False
    refit[0]["value"] = True
    expected[case["id"]] = answer
    root.mkdir()
    private = root / "private"
    private.mkdir(mode=0o700)
    data = root / "data"
    shutil.copytree(paths["dataset_root"], data)
    derived = _write_suite_files(root, private, data, cases, expected)
    assert all(paths[key].read_bytes() == source_bytes[key] for key in source_bytes)
    assert all(digest(derived[key].read_bytes()) != digest(source_bytes[key]) for key in source_bytes)
    return derived


def build_actual_archive(tmp_path_factory, family, *, development_refit=False):
    from tests.test_runtime_agent_benchmark import fixture_model

    suffix = "-development-refit" if development_refit else ""
    parent = tmp_path_factory.mktemp("independent-archive-" + family + suffix)
    paths = write_synthetic_suite(parent / ("source-suite" if development_refit else "suite"),
        **{"normal_" + family + "_only": True})
    source_paths = paths
    source_bytes = {key: paths[key].read_bytes() for key in ("cases", "expected")}
    if development_refit:
        paths = _derive_development_refit_suite(paths, parent / "suite")
    declared_bytes = {key: paths[key].read_bytes() for key in ("cases", "expected")}
    with fixture_model(answer_factory=_protocol) as (model, _):
        report = run_runtime_suite(cases_path=paths["cases"], expected_path=paths["expected"],
            dataset_root=paths["dataset_root"], output_dir=parent / "public",
            evidence_custody_dir=parent / "custody", model=model, model_source="fixture_model")
    assert all(source_paths[key].read_bytes() == value for key, value in source_bytes.items())
    assert all(paths[key].read_bytes() == value for key, value in declared_bytes.items())
    observed = report["cases"][0]
    archive = parent / "custody" / report["run_id"] / observed["case_id"]
    case = json.loads((archive / "case.json").read_text())
    model_binding = _model_binding(archive, case) if family != "strategy" else None
    binding = model_binding
    if family == "monitoring":
        values, outputs, tables = _binding(archive, case, "monitoring_run")
        score = outputs["modeling.score_dataset"]
        inputs = json.loads(next(row for row in tables["plan_step_runs"] if row["tool_ref"] == "modeling.score_dataset")["input_json"])
        source = next(row for row in tables["datasets"] if row["id"] == inputs["dataset_id"])
        child = next(row for row in tables["datasets"] if row["id"] == score["result_dataset_id"])
        values.update(modeling=model_binding.model_dump(), dataset_id=source["id"], dataset_sha256=source["content_hash"],
            scored_dataset_id=child["id"], scored_dataset_sha256=child["content_hash"],
            experiment_id=model_binding.selected_experiment_id, artifact_id=model_binding.final_artifact_id,
            monitoring_binding_sha256=digest(inputs["monitoring_binding"]), thresholds=DEFAULT_DECLARED_THRESHOLDS)
        binding = FrozenMonitoringBinding.model_validate(values)
    elif family == "strategy":
        values, outputs, tables = _binding(archive, case, "strategy_development")
        strategy_id = outputs["strategy.backtest_strategy"]["strategy_id"]
        strategy = next(row for row in tables["strategies"] if row["id"] == strategy_id)
        inputs = json.loads(next(row for row in tables["plan_step_runs"] if row["tool_ref"] == "strategy.backtest_strategy")["input_json"])
        source = next(row for row in tables["datasets"] if row["id"] == inputs["dataset_id"])
        values.update(dataset_id=source["id"], dataset_sha256=source["content_hash"], strategy_id=strategy_id,
                      strategy_version=strategy["version"], strategy_spec_sha256=strategy["dsl_content_hash"])
        prerequisite, _, _ = _binding(archive, case, "strategy_sample_design_v2_native")
        values["sample_design"] = prerequisite
        binding = FrozenStrategyBinding.model_validate(values)
    manifest_sha = hashlib.sha256((archive / "manifest.json").read_bytes()).hexdigest()
    assert report["all_passed"] and observed["score"]["passed"], observed["score"]
    assert all(row["passed"] for row in observed["score"]["assertions"])
    if family != "strategy":
        selection = next(action for action in case["actions"] if action["kind"] == "select_recommended_experiment")
        assert selection["refit_on_train_plus_test"] is development_refit
        _, outputs, tables = _binding(archive, case, "modeling")
        native = next(row for row in tables["plan_step_runs"] if row["tool_ref"] == "modeling.select_experiment")
        assert json.loads(native["input_json"])["refit_on_train_plus_test"] is development_refit
        assert outputs["modeling.select_experiment"]["refit"]["applied"] is development_refit
    return archive, manifest_sha, binding
