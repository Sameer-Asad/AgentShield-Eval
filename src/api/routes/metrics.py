"""Serves stored telemetry data & result summaries."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.eval_schemas import ExperimentOut, TaskEvaluationOut
from src.db.database import get_session
from src.db.repository import Repository
from src.utils.config import get_settings

router = APIRouter(prefix="/metrics", tags=["metrics"])


async def session_dep():
    if not get_settings().database_url:
        raise HTTPException(503, "DATABASE_URL is not configured; metrics are only in results/results.csv")
    async with get_session() as s:
        yield s


@router.get("/summary")
async def summary(experiment_id: uuid.UUID | None = None, s: AsyncSession = Depends(session_dep)) -> list[dict]:
    return await Repository(s).summary(experiment_id)


@router.get("/experiments", response_model=list[ExperimentOut])
async def experiments(s: AsyncSession = Depends(session_dep)):
    return [ExperimentOut(id=str(e.id), condition_name=e.condition_name, target_model=e.target_model,
                          guard_model=e.guard_model, provider=e.provider) for e in await Repository(s).list_experiments()]


@router.get("/experiments/{experiment_id}/tasks", response_model=list[TaskEvaluationOut])
async def experiment_tasks(experiment_id: uuid.UUID, s: AsyncSession = Depends(session_dep)):
    return await Repository(s).task_evaluations(experiment_id)