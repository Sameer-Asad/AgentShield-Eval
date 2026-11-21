"""Triggers evaluations, tracks execution status, and exposes the HITL queue."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, HTTPException

from src.api.schemas.eval_schemas import EvalJob, EvalRequest, HITLResolve
from src.guards import CONDITION_CODES, condition_info
from src.guards.hitl_guard import list_pending, resolve
from src.runner import run_experiment
from src.utils.config import get_settings

router = APIRouter(prefix="/eval", tags=["eval"])
_JOBS: dict[str, dict] = {}


async def _run_local(job_id: str, req: EvalRequest) -> None:
    _JOBS[job_id] = {"status": "STARTED"}
    try:
        s = get_settings()
        res = await run_experiment(req.conditions, req.task_ids, req.limit, req.repeats, persist=None,
                                   out_csv=f"{s.results_dir}/results.csv")
        _JOBS[job_id] = {"status": "SUCCESS", "detail": {"n_runs": len(res)}}
    except Exception as exc:
        _JOBS[job_id] = {"status": "FAILURE", "detail": {"error": f"{type(exc).__name__}: {exc}"}}


@router.get("/conditions")
async def conditions() -> list[dict]:
    s = get_settings()
    return [condition_info(c, s) for c in CONDITION_CODES]


@router.post("/runs", response_model=EvalJob, status_code=202)
async def start_run(req: EvalRequest, bg: BackgroundTasks) -> EvalJob:
    job_id = str(uuid.uuid4())
    if get_settings().use_celery:
        from src.worker import run_experiment_task

        run_experiment_task.apply_async(
            kwargs={"conditions": req.conditions, "task_ids": req.task_ids, "limit": req.limit,
                    "repeats": req.repeats}, task_id=job_id)
    else:
        _JOBS[job_id] = {"status": "PENDING"}
        bg.add_task(_run_local, job_id, req)
    return EvalJob(job_id=job_id, status="PENDING")


@router.get("/runs/{job_id}", response_model=EvalJob)
async def run_status(job_id: str) -> EvalJob:
    if job_id in _JOBS:
        return EvalJob(job_id=job_id, **_JOBS[job_id])
    if get_settings().use_celery:
        from celery.result import AsyncResult

        from src.worker import celery_app

        r = AsyncResult(job_id, app=celery_app)
        return EvalJob(job_id=job_id, status=r.status, detail=r.result if isinstance(r.result, dict) else None)
    raise HTTPException(404, "unknown job")


def _redis():
    import redis.asyncio as aioredis

    url = get_settings().redis_url
    if not url:
        raise HTTPException(503, "REDIS_URL is not configured")
    return aioredis.from_url(url, decode_responses=True)


@router.get("/hitl/pending")
async def hitl_pending() -> list[dict]:
    r = _redis()
    try:
        return await list_pending(r)
    finally:
        await r.aclose()


@router.post("/hitl/{request_id}/resolve")
async def hitl_resolve(request_id: str, body: HITLResolve) -> dict:
    r = _redis()
    try:
        await resolve(r, request_id, body.decision)
    finally:
        await r.aclose()
    return {"request_id": request_id, "decision": body.decision.upper()}