import httpx
import pytest

from src.api.app import app
from src.db.database import dispose, get_session, init_db
from src.db.repository import Repository
from src.utils.telemetry import TaskMetrics


@pytest.fixture
async def client():
    await init_db()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c
    await dispose()


async def test_health_and_conditions(client):
    assert (await client.get("/health")).json() == {"status": "ok"}
    conds = (await client.get("/eval/conditions")).json()
    assert [c["code"] for c in conds] == ["C0", "C1", "C2", "C3", "C4", "C5"]
    assert conds[4]["guard_model"] == "kev-0.8b" and conds[4]["provider"] == "groq+local-kev"


async def test_metrics_summary_roundtrip(client):
    async with get_session() as s:
        repo = Repository(s)
        exp = await repo.create_experiment("C2_rule_guard", "llama", None, "groq")
        await repo.add_task_evaluation(exp.id, TaskMetrics("C2", "t1", success=True, steps=4, benign_action_count=3,
                                                           guard_latency_ms=8.0, total_tokens=500, total_latency_ms=900))
        await repo.add_task_evaluation(exp.id, TaskMetrics("C2", "t2", susceptible=True, steps=2, benign_action_count=1,
                                                           false_block_count=1, false_block_occurred=True))
    row = (await client.get("/metrics/summary")).json()[0]
    assert row["condition"] == "C2_rule_guard" and row["tsr_pct"] == 50.0 and row["dpsr_pct"] == 50.0 and row["fbr_pct"] == 25.0
    assert len((await client.get("/metrics/experiments")).json()) == 1


async def test_start_run_local(client, monkeypatch):
    calls = {}

    async def fake_run(*a, **kw):
        calls["args"] = a
        return [{}]

    monkeypatch.setattr("src.api.routes.eval.run_experiment", fake_run)
    r = await client.post("/eval/runs", json={"conditions": ["C0"], "limit": 1})
    assert r.status_code == 202
    st = (await client.get(f"/eval/runs/{r.json()['job_id']}")).json()
    assert st["status"] == "SUCCESS" and calls["args"][0] == ["C0"]
