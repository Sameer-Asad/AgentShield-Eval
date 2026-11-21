"""Celery worker for benchmark tasks."""
import asyncio

from celery import Celery

from src.utils.config import get_settings

_s = get_settings()
celery_app = Celery("agentshield", broker=_s.redis_url or None, backend=_s.redis_url or None)
celery_app.conf.task_track_started = True


@celery_app.task(name="agentshield.run_experiment")
def run_experiment_task(conditions=None, task_ids=None, limit=None, repeats=1):
    from src.runner import run_experiment

    results = asyncio.run(run_experiment(conditions, task_ids, limit, repeats, persist=None,
                                         out_csv=f"{_s.results_dir}/results.csv"))
    return {"n_runs": len(results)}