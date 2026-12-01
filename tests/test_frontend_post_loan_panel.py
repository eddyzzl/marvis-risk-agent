"""Exercise the actual servicing forms, conversation approvals, and account download in Chromium."""
import json
import os
from pathlib import Path

import pytest

from marvis.db_schema import connect
from marvis.llm_settings import save_llm_settings
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.risk_context.post_loan_review import _registry
from tests.test_frontend_model_diagnostic_panel import _expand_results, local_server
from tests.test_post_loan_reviewed_tools import scenario

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(os.environ.get("MARVIS_RUN_PLAYWRIGHT_SMOKE") != "1",
                                                 reason="Enable local Chromium acceptance.")]

COMMANDS = {
    "early_warning": "发起贷后预警；数据：synthetic.parquet；账户字段：account；观察时间列：as_of；可知时间列：known_at；"
        "时点依据：synthetic snapshot；分数列：score；评分来源：registry snapshot；分数方向：高分高风险；阈值：80；"
        "行为规则：missed-payments|missed >= 2；评估分区列：split；评估分区值：oot；标签列：bad；坏标签值：1；"
        "标签来源：observed ledger；成熟时间列：mature_at；标签可知时间列：label_seen；评估截止：2025-02-01T00:00:00Z",
    "limit_adjustment": "发起额度调整测算；数据：synthetic.parquet；账户字段：account；观察时间列：observation；可知时间列：available；"
        "时点依据：synthetic snapshot；观察时点：2026-07-01T00:00:00Z；币种列：ccy；当前额度列：line；已用余额列：drawn；"
        "金额单位：主单位；余额下限处理：以已用余额为下限；币种定义：CNY|2|sample schedule；币种定义：JPY|0|sample schedule；"
        "调额规则：raise|CNY|grade >= 7|20000；情景依据：scenario；PD期限月数：12；PD：列/PD；LGD：0.5；使用率：0.8",
}


def select_fields(page, fields):
    for name, value in fields.items():
        page.locator(f"#postLoanEditor [name='{name}']").last.select_option(value)


def fill_fields(page, fields):
    for name, value in fields.items():
        page.locator(f"#postLoanEditor [name='{name}']").last.fill(value)


def manual_form(page, expect, operation, dataset_id):
    page.locator("#taskInspectorToggle").click()
    page.locator("#postLoanPanel > summary").click()
    expect(page.locator("#postLoanDataset option")).to_have_count(2)
    page.locator("#postLoanSubmit").click()
    expect(page.locator("#postLoanStatus")).to_contain_text("请选择数据")
    page.locator("#postLoanDataset").select_option(dataset_id)
    page.locator("#postLoanOperation").select_option(operation)
    warning = operation == "early_warning"
    select_fields(page, {"account_col": "account", "observation_at_col": "as_of" if warning else "observation",
                        "known_at_col": "known_at" if warning else "available",
                        "condition_field": "missed" if warning else "grade", "operator": ">=", "value_kind": "number"})
    fill_fields(page, {"availability_basis": "synthetic snapshot", "rule_id": "missed-payments" if warning else "raise",
                       "condition_value": "2" if warning else "7"})
    if warning:
        select_fields(page, {"score_col": "score", "score_direction": "higher_is_riskier"})
        fill_fields(page, {"score_source": "registry snapshot", "threshold": "80"})
        page.get_by_label("评估预警效果").check()
        select_fields(page, {"split_col": "split", "label_col": "bad", "bad_value": "1", "mature_at_col": "mature_at",
                             "label_known_at_col": "label_seen"})
        fill_fields(page, {"evaluation_value": "oot", "label_source": "observed ledger", "as_of": "2025-02-01T00:00:00Z"})
    else:
        select_fields(page, {"currency_col": "ccy", "current_limit_col": "line", "used_balance_col": "drawn",
                             "amount_unit": "major", "balance_floor_policy": "floor_at_balance", "target_mode": "fixed"})
        fill_fields(page, {"observation_at": "2026-07-01T00:00:00Z", "rule_currency": "CNY", "target_minor": "20000",
                           "unit_currency": "CNY", "minor_unit_exponent": "2", "definition_source": "sample schedule"})
        page.get_by_role("button", name="添加币种").click()
        fill_fields(page, {"unit_currency": "JPY", "minor_unit_exponent": "0", "definition_source": "sample schedule"})
        page.get_by_label("测算情景风险差异").check()
        select_fields(page, {"pd_mode": "column", "pd_column": "PD", "lgd_mode": "fixed", "utilization_mode": "fixed"})
        fill_fields(page, {"basis": "scenario", "pd_horizon_months": "12", "lgd_fixed": "0.5", "utilization_fixed": "0.8"})


def synthetic_transport(settings, monkeypatch, mode):
    calls = []

    class Semantic:
        def complete(self, **kwargs):
            assert kwargs["caller"] in {"semantic_intent_router", "semantic_intent_reviewer"}
            calls.append(kwargs["caller"])
            return json.dumps({"intent": "post_loan", "evidence_quote": json.loads(kwargs["user_prompt"])["instruction"],
                "reason": "合成贷后测算指令", "confidence": "high", "is_question": False, "is_conditional": False,
                "requests_change": False, "withholds_action": False}, ensure_ascii=False)

    llm = Semantic()
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm if mode == "agent" else None)

    def completion(self, **kwargs):
        if kwargs["caller"] == "critic":
            return json.dumps({"passed": True, "reasons": ["Synthetic transport fixture"]})
        if kwargs["caller"] == "reviewer_summary":
            return json.dumps({"summary": "合成贷后测算验收。", "goal_met": None})
        raise AssertionError(kwargs["caller"])
    monkeypatch.setattr("marvis.llm_client.OpenAICompatibleLLMClient.complete", completion)
    save_llm_settings(settings.workspace, {"default_model_id": "synthetic", "models": [{"model_id": "synthetic",
        "enabled": True, "display_name": "合成验收", "provider": "OpenAI Compatible",
        "api_base_url": "http://127.0.0.1:1/v1", "model_name": "never-invoked", "api_key": "synthetic-placeholder"}]})
    return calls


@pytest.mark.parametrize("mode", ["manual", "agent"])
@pytest.mark.parametrize("operation", ["early_warning", "limit_adjustment"])
def test_servicing_review_approval_download_and_reopen(tmp_path, monkeypatch, mode, operation):
    playwright = pytest.importorskip("playwright.sync_api")
    expect = playwright.expect
    client, settings, task, dataset, _ = scenario(tmp_path, operation)
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE tasks SET run_mode=? WHERE id=?", (mode, task))
    calls = synthetic_transport(settings, monkeypatch, mode)
    registry = _registry(settings)
    source = registry.resolve_verified_path(dataset.id)
    original = source.read_bytes()
    artifacts = TaskArtifactRepository(settings.db_path)
    output_dir = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / f"{operation}-{mode}"
    output_dir.mkdir(parents=True, exist_ok=True)
    errors, bad = [], []
    with local_server(client.app) as url, playwright.sync_playwright() as run:
        browser = run.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("response", lambda res: bad.append((res.url, res.status)) if res.status >= 400 else None)
        page.on("console", lambda msg: errors.append(msg.text) if msg.type in {"error", "warning"} else None)
        page.add_init_script("localStorage.setItem('marvis_theme','light');localStorage.setItem('marvis_selected_task_id',"
                             + json.dumps(task) + ");")
        def locale(code):
            page.evaluate("async code => (await import('./static/js/i18n.js')).setUiLocale(code)", code)
        def capture(name):
            page.screenshot(path=str(output_dir / (name + ".png")), animations="disabled")
        body = page.locator("#agentMessages")
        try:
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            if mode == "manual":
                manual_form(page, expect, operation, dataset.id)
                capture("form-zh")
                locale("en")
                expect(page.locator("#postLoanPanel > summary")).to_have_text("Servicing analysis")
                expect(page.locator("[name='account_col'] option:checked")).to_have_text("account")
                capture("form-en")
                locale("zh")
                page.locator("#postLoanSubmit").click()
            else:
                page.locator("#agentComposerInput").fill(COMMANDS[operation])
                page.locator("#sendAgentMessageButton").click()
            expect(body).to_contain_text("来源与口径", timeout=40000)
            if mode == "manual":
                page.locator("#taskInspectorToggle").click()
            _expand_results(page)
            expect(body).to_contain_text(dataset.content_hash)
            assert not artifacts.list_for_task(task)
            capture("review-zh")
            locale("en")
            _expand_results(page)
            expect(body).to_contain_text("Source and definitions")
            expect(body).to_contain_text("Higher score, higher risk" if operation == "early_warning" else "Major currency units")
            expect(body).to_contain_text("registry snapshot" if operation == "early_warning" else "sample schedule")
            capture("review-en")
            locale("zh")
            page.get_by_role("button", name="开始执行", exact=True).click()
            gate = page.locator("[data-driver-confirm][data-expected-step-id]:visible")
            expect(gate).to_be_enabled(timeout=30000)
            assert not artifacts.list_for_task(task)
            gate.click()
            expect(body).to_contain_text("下载逐户明细", timeout=45000)
            _expand_results(page)
            link = body.get_by_role("link", name="下载逐户明细")
            expect(link).to_be_visible()
            with page.expect_download() as download:
                link.click()
            detail = json.loads(download.value.path().read_bytes())
            assert detail["provenance"]["dataset_content_hash"] == dataset.content_hash
            warning = operation == "early_warning"
            if warning:
                assert detail["counts"] == {"alert": 2, "clear": 1, "unknown": 3}
                assert detail["summary"]["evaluation"]["true_positive"] == 1
            else:
                assert detail["counts"]["snapshot_accounts"] == 4
                assert detail["summary"]["by_currency"][0]["paired_totals"]["delta_limit_minor"] == 10000
            capture("result-zh")
            locale("en")
            _expand_results(page)
            expect(body).to_contain_text("Early warning results" if warning else "Limit impact (minor currency units)")
            expect(body.get_by_role("link", name="Download account details")).to_be_visible()
            capture("result-en")
            locale("zh")
            page.reload(wait_until="networkidle")
            _expand_results(page)
            expect(body.get_by_role("link", name="下载逐户明细")).to_be_visible(timeout=30000)
            assert source.read_bytes() == original and len(registry.list_for_task(task)) == 1
            assert DataWorkspaceRepository(settings.db_path).get_or_default(task).revision == 0
            assert len(artifacts.list_for_task(task)) == 1 and len(calls) == (2 if mode == "agent" else 0)
            assert not errors and not bad, (errors, bad)
            (output_dir / "receipt.json").write_text(json.dumps({"operation": operation, "mode": mode, "viewport": [1440, 1000],
                "approved_in_browser": True, "downloaded_rows": len(detail["rows"]), "source_unchanged": True,
                "workspace_revision": 0, "semantic_calls": calls, "errors": errors, "bad_responses": bad}, indent=2))
        finally:
            (output_dir / "last-dom.txt").write_text(page.locator("body").inner_text())
            capture("last")
            browser.close()


def fill_collection(page, expect, request):
    training = request["declaration"]["training"]
    editor = page.locator("#collectionScorecardEditor")
    def element(name):
        return editor.locator(f"[name='{name}']")

    page.locator("#taskInspectorToggle").click()
    page.locator("#collectionScorecardPanel > summary").click()
    expect(element("target")).to_be_enabled()
    element("target").select_option("net_principal_repayment_rate")
    expect(element("max_woe_bins")).to_be_hidden()
    expect(element("receivable_basis")).to_be_visible()
    element("target").select_option("reached_repayment_target")
    expect(element("repayment_target_bps")).to_be_visible()
    selected = training["target"]
    element("target").select_option(selected)
    element("horizon_days").fill("5")
    element("delinquent_states").fill("M1,M2")
    if selected == "roll_deterioration":
        element("state_order").fill("current,M1,M2")
    else:
        element("receivable_basis").select_option("principal_due")
    if selected == "reached_repayment_target":
        element("repayment_target_bps").fill("6000")
    element("bands").fill("3")
    if selected != "net_principal_repayment_rate":
        element("max_woe_bins").fill("4")
    element("account_overlap").select_option(training["account_overlap"])
    for name in ("train", "validation", "oot", "scoring"):
        partition = request["declaration"]["scoring"] if name == "scoring" else training[name]
        for role in ("queue", "features"):
            options = element(name + "_" + role)
            expect(options.locator("option")).to_have_count(4)
            options.select_option(partition[role]["artifact_id"])
        if name != "scoring":
            for when in ("observation_start", "observation_end_exclusive", "knowledge_cutoff"):
                element(name + "_" + when).fill(partition[when])


@pytest.mark.parametrize(("mode", "target"), [
    ("manual", "roll_deterioration"), ("agent", "roll_deterioration"),
    ("manual", "reached_repayment_target"), ("manual", "net_principal_repayment_rate"),
])
def test_collection_scorecard_maker_review_download_and_reopen(tmp_path, monkeypatch, mode, target):
    from tests.test_reviewed_collection_scorecard import collection_scenario

    playwright = pytest.importorskip("playwright.sync_api")
    expect = playwright.expect
    env = collection_scenario(tmp_path, monkeypatch, run_mode=mode, target=target)
    calls = synthetic_transport(env.settings, monkeypatch, mode)
    if mode == "agent":
        response = env.client.post(f"/api/tasks/{env.task}/collection/materials", json={
            "material_id": "synthetic-intake", "description": "Synthetic scorecard specification",
            "declarations": {"schema_version": "collection.scorecard-intake.v1", "declaration": env.request["declaration"]},
        })
        assert response.status_code == 201, response.text
    catalog_url = f"/api/tasks/{env.task}/collection/scorecard-materials"
    assert env.other_client.get(catalog_url).json()["materials"] == []
    directory = Path(os.environ.get("MARVIS_VISUAL_ARTIFACT_DIR", tmp_path)) / f"collection-scorecard-{mode}-{target}"
    directory.mkdir(parents=True, exist_ok=True)
    errors = []
    repo = TaskArtifactRepository(env.settings.db_path)
    def outputs():
        return [r for r in repo.list_for_task(env.task) if r["origin_tool"] == "collection.train_scorecard"]
    with local_server(env.app) as url, playwright.sync_playwright() as run:
        browser = run.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        page.context.add_cookies([{"name": c.name, "value": c.value, "url": url} for c in env.client.cookies.jar])
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("response", lambda res: errors.append(res.status) if res.status >= 400 else None)
        page.on("console", lambda msg: errors.append(msg.text) if msg.type in {"error", "warning"} else None)
        page.add_init_script("localStorage.setItem('marvis_theme','light');localStorage.setItem('marvis_selected_task_id',"
                             + json.dumps(env.task) + ");")
        def capture(name):
            page.screenshot(path=str(directory / (name + ".png")), animations="disabled")
        def locale(code):
            page.evaluate("async code => (await import('./static/js/i18n.js')).setUiLocale(code)", code)
        body = page.locator("#agentMessages")
        try:
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector("body:not(.app-booting)")
            if mode == "manual":
                fill_collection(page, expect, env.request)
                capture("form-zh")
                locale("en")
                expect(page.locator("#collectionScorecardPanel > summary")).to_have_text("Collection scorecard")
                capture("form-en")
                locale("zh")
                page.locator("#collectionScorecardSubmit").click()
            else:
                page.locator("#agentComposerInput").fill("发起催收评分卡；口径材料：synthetic-intake")
                page.locator("#sendAgentMessageButton").click()
            expect(body).to_contain_text("催收评分口径", timeout=35000)
            if mode == "manual":
                page.locator("#taskInspectorToggle").click()
            _expand_results(page)
            capture("review-zh")
            locale("en")
            _expand_results(page)
            expect(body).to_contain_text("Collection material versions")
            expect(body).to_contain_text({"roll_deterioration": "Probability of worsening delinquency",
                "reached_repayment_target": "Probability of meeting the repayment target",
                "net_principal_repayment_rate": "Net principal repayment rate"}[target])
            expect(body).to_contain_text("M1")
            capture("review-en")
            locale("zh")
            assert not outputs()
            page.get_by_role("button", name="开始执行", exact=True).click()
            gate = page.locator("[data-driver-confirm][data-expected-step-id]:visible")
            expect(gate).to_be_enabled(timeout=30000)
            assert not outputs()
            gate.click()
            expect(body).to_contain_text("催收评分卡评估", timeout=45000)
            _expand_results(page)
            capture("result-zh")
            all_data = {}
            for label in ["下载冻结模型", "下载分期评估", "下载逐户明细"]:
                with page.expect_download() as download:
                    body.get_by_role("link", name=label, exact=True).click()
                all_data[label] = json.loads(download.value.path().read_bytes())
            assert all_data["下载冻结模型"]["target"] == target
            assert len(all_data["下载逐户明细"]["scores"]) == 6
            assert all_data["下载分期评估"]["partitions"]["oot"]["evaluated_count"] == 6
            assert "SYNTHETIC-ACCOUNT-" not in body.inner_text()
            locale("en")
            _expand_results(page)
            expect(body).to_contain_text("Collection scorecard evaluation")
            expect(body).to_contain_text("Input rows")
            expect(body.get_by_role("link", name="Download frozen model")).to_be_visible()
            capture("result-en")
            locale("zh")
            page.reload(wait_until="networkidle")
            _expand_results(page)
            expect(body.get_by_role("link", name="下载逐户明细")).to_be_visible()
            assert len(outputs()) == 3 and len(calls) == (2 if mode == "agent" else 0)
            assert not errors, errors
            (directory / "receipt.json").write_text(json.dumps({"mode": mode, "target": target, "viewport": [1440, 1000],
                "downloads": len(all_data), "oot_evaluated": 6, "scored": 6, "semantic_calls": calls,
                "errors": errors, "other_maker_materials": 0}, indent=2))
        finally:
            (directory / "last-dom.txt").write_text(page.locator("body").inner_text())
            capture("last")
            browser.close()
