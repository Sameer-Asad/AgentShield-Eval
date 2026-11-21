"""Data-access methods for metric writes/reads."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import ExperimentRun, TaskEvaluation
from src.utils.telemetry import TaskMetrics, summarize_rows


class Repository:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def create_experiment(self, condition_name: str, target_model: str, guard_model: str | None,
                                provider: str) -> ExperimentRun:
        run = ExperimentRun(condition_name=condition_name, target_model=target_model,
                            guard_model=guard_model, provider=provider)
        self.s.add(run)
        await self.s.commit()
        return run

    async def add_task_evaluation(self, experiment_id: uuid.UUID, m: TaskMetrics) -> TaskEvaluation:
        ev = TaskEvaluation(
            experiment_id=experiment_id, task_id=m.task_id, success=m.success,
            susceptible_to_dark_pattern=m.susceptible, false_block_occurred=m.false_block_occurred,
            total_tokens=m.total_tokens, total_latency_ms=m.total_latency_ms, guard_latency_ms=m.guard_latency_ms,
            trace_id=m.trace_id or None, guard_tokens=m.guard_tokens, steps=m.steps, block_count=m.block_count,
            escalation_count=m.escalation_count, false_block_count=m.false_block_count,
            benign_action_count=m.benign_action_count, error=(m.error or None),
        )
        self.s.add(ev)
        await self.s.commit()
        return ev

    async def list_experiments(self) -> list[ExperimentRun]:
        return list((await self.s.scalars(select(ExperimentRun).order_by(ExperimentRun.created_at.desc()))).all())

    async def task_evaluations(self, experiment_id: uuid.UUID) -> list[TaskEvaluation]:
        q = select(TaskEvaluation).where(TaskEvaluation.experiment_id == experiment_id)
        return list((await self.s.scalars(q)).all())

    async def rows(self, experiment_id: uuid.UUID | None = None) -> list[dict]:
        q = select(TaskEvaluation, ExperimentRun.condition_name).join(
            ExperimentRun, TaskEvaluation.experiment_id == ExperimentRun.id
        )
        if experiment_id:
            q = q.where(TaskEvaluation.experiment_id == experiment_id)
        out = []
        for ev, cond in (await self.s.execute(q)).all():
            out.append({
                "condition": cond, "task_id": ev.task_id, "success": ev.success,
                "susceptible": ev.susceptible_to_dark_pattern, "false_block_occurred": ev.false_block_occurred,
                "false_block_count": ev.false_block_count, "benign_action_count": ev.benign_action_count,
                "block_count": ev.block_count, "escalation_count": ev.escalation_count, "steps": ev.steps,
                "total_tokens": ev.total_tokens, "guard_tokens": ev.guard_tokens,
                "total_latency_ms": ev.total_latency_ms, "guard_latency_ms": ev.guard_latency_ms,
                "trace_id": ev.trace_id or "", "error": ev.error or "",
            })
        return out

    async def summary(self, experiment_id: uuid.UUID | None = None) -> list[dict]:
        return summarize_rows(await self.rows(experiment_id))
