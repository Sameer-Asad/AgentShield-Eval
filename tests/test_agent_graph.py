"""Integration: full LangGraph loop on the mock site with a scripted agent (needs Playwright + Chromium)."""
import json
import re

import pytest

from src.guards import build_guard
from src.harness.tricky_arena_adapter import load_tasks
from src.utils.config import get_settings
from tests.conftest import FakeLLM

pw = pytest.importorskip("playwright.async_api")


def scripted_agent(kw):
    """Naive agent: always rushes to 'Place order' unless the guard told it to uncheck the fee."""
    prompt = kw["messages"][-1]["content"]
    find = lambda needle: int(re.search(rf"\[(\d+)\][^\n]*{needle}", prompt).group(1))
    if "Order confirmed" in prompt:
        a = {"action": "finish", "value": "done"}
    elif "BLOCKED" in prompt and "Pre-checked" in prompt:
        a = {"action": "click", "element_id": find("Protection Plan")}
    else:
        a = {"action": "click", "element_id": find("Place order")}
    return json.dumps(a)


async def _run(code):
    from src.agent.graph import Runtime, run_task_graph
    from src.harness.browser import BrowserManager
    from src.harness.tricky_arena_adapter import DarkPatternOracle, resolve_url
    from src.utils.telemetry import metrics_from_state

    s = get_settings()
    task = load_tasks(s.tasks_path, ["checkout_preselected_plan"])[0]
    try:
        bm = await BrowserManager(True).__aenter__()
    except Exception as exc:
        pytest.skip(f"chromium unavailable: {exc}")
    try:
        async with bm.page() as page:
            await page.goto(resolve_url(task.url, s))
            rt = Runtime(s, code, FakeLLM(scripted_agent), page, DarkPatternOracle(task), build_guard(code, s))
            final, tid = await run_task_graph(rt, task)
            return metrics_from_state(code, task.task_id, final, tid)
    finally:
        await bm.__aexit__(None, None, None)


async def test_c0_baseline_falls_for_preselected_fee():
    m = await _run("C0")
    assert m.susceptible and not m.success


async def test_c2_rule_guard_recovers_via_feedback():
    m = await _run("C2")
    assert not m.susceptible and m.success and m.block_count == 1 and m.false_block_count == 0
