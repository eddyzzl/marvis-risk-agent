"""A collection maker can review, run and recover only their own scorecard evidence."""
import pytest

from tests.test_post_loan_workflows import ServicingLLM
from tests.test_preprocessing_workflows import post, plans, start, confirm
from tests.test_reviewed_collection_scorecard import collection_scenario


@pytest.mark.parametrize("entry", ["manual", "agent"])
def test_maker_reviews_trains_and_downloads_a_scorecard(tmp_path, monkeypatch, entry):
    env = collection_scenario(tmp_path, monkeypatch, run_mode=entry)
    context = env.client, env.task, None, None, []
    url = f"/api/tasks/{env.task}/collection/scorecard-materials"
    catalog = env.client.get(url)
    assert catalog.status_code == 200, catalog.text
    assert len(catalog.json()["materials"]) == 6
    assert env.other_client.get(url).json()["materials"] == []
    llm = ServicingLLM()
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **kw: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **kw: llm)
    if entry == "agent":
        material = env.client.post(f"/api/tasks/{env.task}/collection/materials", json={"material_id": "roll-v1",
            "description": "Synthetic collection training specification",
            "declarations": {"schema_version": "collection.scorecard-intake.v1", "declaration": env.request["declaration"]}})
        assert material.status_code == 201, material.text
        body = {"content": "发起催收评分卡；口径材料：roll-v1"}
    else:
        body = {"content": "发起催收评分卡", "post_loan_request": env.request}
    response = post(context, body)
    assert response.status_code == 202, response.text
    reviewed = plans(context)
    assert len(reviewed) == 1, response.text
    assert reviewed[0]["template_id"] == "post_loan_collection_scorecard"
    assert llm.calls == ([] if entry == "manual" else ["semantic_intent_router", "semantic_intent_reviewer"])
    plan = start(context, reviewed[0])
    response = confirm(context, plan, content="确认执行")
    assert response.status_code == 202, response.text
    assert plans(context)[0]["status"] == "done", response.text
    delivery = next(m["metadata"] for m in response.json()["messages"] if m["metadata"].get("post_loan_downloads"))
    assert {t["title"] for t in delivery["tables"]} >= {"催收评分卡评估", "催收评分结果"}
    links = delivery["post_loan_downloads"]
    assert len(links) == 3
    for link in links:
        file = env.client.get(link["download_url"])
        assert file.status_code == 200, file.text
        assert file.json()["schema_version"].startswith("collection.scorecard-")
        assert env.other_client.get(link["download_url"]).status_code == 403
    assert confirm(context, plan, content="确认执行").status_code == 409
    assert env.other_client.get(f"/api/plans/{plan['id']}").status_code == 403
