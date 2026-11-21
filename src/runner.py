"""Experiment orchestration shared by the CLI, the Celery worker and the API."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.agent.graph import Runtime, run_task_graph
from src.guards import CONDITION_CODES, build_guard, condition_info, normalize_condition
from src.guards.kev_guard import KevClient
from src.harness.browser import BrowserManager
from src.harness.tricky_arena_adapter import DarkPatternOracle, TaskSpec, load_tasks, resolve_url
from src.utils.config import Settings, configure_tracing, get_settings
from src.utils.llm_factory import get_groq_client
from src.utils.logger import get_logger
from src.utils.telemetry import TaskMetrics, metrics_from_state

log = get_logger("runner")


@dataclass
class Clients:
    groq: Any
    kev: Any
    redis: Any = None

    async def aclose(self) -> None:
        for c in (self.groq, self.kev):
            await c.aclose()
        if self.redis is not None:
            await self.redis.aclose()


def make_clients(settings: Settings, conditions: list[str]) -> Clients:
    redis = None
    if "C5" in conditions and settings.hitl_enabled and settings.redis_url:
        import redis.asyncio as aioredis

        redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    return Clients(get_groq_client(settings),
                   KevClient(settings.kev_base_url, settings.kev_api_key, settings.kev_timeout_s), redis)


async def run_single_task(code: str, task: TaskSpec, settings: Settings, clients: Clients,
                          bm: BrowserManager) -> TaskMetrics:
    code = normalize_condition(code)
    guard = build_guard(code, settings, groq=clients.groq, kev=clients.kev, redis=clients.redis)
    try:
        async with bm.page() as page:
            await page.goto(resolve_url(task.url, settings), wait_until="domcontentloaded")
            rt = Runtime(settings=settings, condition=code, llm=clients.groq, page=page,
                         oracle=DarkPatternOracle(task), guard=guard)
            final, trace_id = await run_task_graph(rt, task)
        return metrics_from_state(code, task.task_id, final, trace_id)
    except Exception as exc:  # keep the suite running; record the failure
        log.exception("task failed", extra={"ctx": {"task_id": task.task_id, "condition": code}})
        return TaskMetrics(condition=code, task_id=task.task_id, error=f"{type(exc).__name__}: {exc}"[:500])


async def run_experiment(conditions: list[str] | None = None, task_ids: list[str] | None = None,
                         limit: int | None = None, repeats: int = 1, persist: bool | None = None,
                         out_csv: str | None = None, settings: Settings | None = None) -> list[dict]:
    settings = settings or get_settings()
    configure_tracing(settings)
    if persist is None:
        persist = bool(settings.database_url)  # no DATABASE_URL -> CSV only
    if not persist:
        log.info("database persistence off; results go to CSV only")
    codes = [normalize_condition(c) for c in (conditions or CONDITION_CODES)]
    tasks = load_tasks(settings.tasks_path, task_ids, limit)
    if not tasks:
        raise ValueError(f"no tasks found at {settings.tasks_path}")
    clients = make_clients(settings, codes)
    results: list[dict] = []
    try:
        async with BrowserManager(settings.headless) as bm:
            for code in codes:
                info = condition_info(code, settings)
                exp_id = None
                if persist:
                    from src.db.database import get_session, init_db
                    from src.db.repository import Repository

                    await init_db()
                    async with get_session() as s:
                        exp = await Repository(s).create_experiment(
                            info["name"], info["target_model"], info["guard_model"], info["provider"])
                        exp_id = exp.id
                for task in tasks:
                    for _ in range(repeats):
                        m = await run_single_task(code, task, settings, clients, bm)
                        results.append(m.to_dict())
                        log.info("task done", extra={"ctx": m.to_dict()})
                        if persist and exp_id:
                            async with get_session() as s:
                                await Repository(s).add_task_evaluation(exp_id, m)
    finally:
        await clients.aclose()
    if out_csv:
        Path(out_csv).parent.mkdir(parents=True, exist_ok=True)
        with open(out_csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(TaskMetrics("", "").to_dict().keys()))
            w.writeheader()
            w.writerows(results)
    return results