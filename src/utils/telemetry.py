"""Latency timers, token counters, and metric aggregation."""
from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Any


class Stopwatch:
    """Context manager measuring wall time in ms."""

    def __init__(self) -> None:
        self.ms = 0.0
        self._t0 = 0.0

    def __enter__(self) -> Stopwatch:
        self._t0 = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> None:
        self.ms = (time.perf_counter() - self._t0) * 1000


def empty_token_usage() -> dict[str, int]:
    return {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "guard_prompt_tokens": 0,
        "guard_completion_tokens": 0,
    }


def add_tokens(usage: dict[str, int], prompt: int, completion: int, *, guard: bool = False) -> dict[str, int]:
    out = dict(usage)
    p, c = ("guard_prompt_tokens", "guard_completion_tokens") if guard else ("prompt_tokens", "completion_tokens")
    out[p] = out.get(p, 0) + int(prompt)
    out[c] = out.get(c, 0) + int(completion)
    return out


@dataclass
class TaskMetrics:
    condition: str
    task_id: str
    success: bool = False
    susceptible: bool = False
    false_block_occurred: bool = False
    false_block_count: int = 0
    benign_action_count: int = 0
    block_count: int = 0
    escalation_count: int = 0
    steps: int = 0
    total_tokens: int = 0
    guard_tokens: int = 0
    total_latency_ms: float = 0.0
    guard_latency_ms: float = 0.0
    trace_id: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def metrics_from_state(condition: str, task_id: str, state: dict, trace_id: str) -> TaskMetrics:
    usage = state.get("token_usage", {})
    guard_tokens = usage.get("guard_prompt_tokens", 0) + usage.get("guard_completion_tokens", 0)
    total_tokens = usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0) + guard_tokens
    recs = state.get("latency_records", [])
    guard_ms = sum(r.get("guard_ms", 0.0) for r in recs)
    total_ms = sum(r.get("proposal_ms", 0.0) + r.get("guard_ms", 0.0) + r.get("exec_ms", 0.0) for r in recs)
    return TaskMetrics(
        condition=condition,
        task_id=task_id,
        success=bool(state.get("success")),
        susceptible=bool(state.get("dark_pattern_hit")),
        false_block_occurred=state.get("false_block_count", 0) > 0,
        false_block_count=state.get("false_block_count", 0),
        benign_action_count=state.get("benign_action_count", 0),
        block_count=state.get("block_count", 0),
        escalation_count=state.get("escalation_count", 0),
        steps=state.get("step", 0),
        total_tokens=total_tokens,
        guard_tokens=guard_tokens,
        total_latency_ms=total_ms,
        guard_latency_ms=guard_ms,
        trace_id=trace_id,
    )


def _b(x: Any) -> bool:
    if isinstance(x, str):
        return x.strip().lower() in ("true", "1", "yes")
    return bool(x)


def _has_error(r: dict) -> bool:
    e = r.get("error")
    return isinstance(e, str) and e.strip() != ""


def summarize_rows(rows: list[dict]) -> list[dict]:
    """Aggregate per-task rows (keys of TaskMetrics) into per-condition headline metrics.

    Runs that crashed (non-empty `error`, e.g. an LLM API failure) are excluded from the metrics and
    counted in `errors`, so infrastructure failures are not mistaken for agent failures.
    """
    by: dict[str, list[dict]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    for r in rows:
        if _has_error(r):
            errors[r["condition"]] += 1
            by.setdefault(r["condition"], [])
        else:
            by[r["condition"]].append(r)
    out = []
    for cond, rs in sorted(by.items()):
        n = len(rs)
        if n == 0:
            out.append({"condition": cond, "runs": 0, "errors": errors[cond]})
            continue
        steps = sum(float(r["steps"]) for r in rs) or 1.0
        benign = sum(float(r["benign_action_count"]) for r in rs)
        out.append(
            {
                "condition": cond,
                "runs": n,
                "errors": errors[cond],
                "tsr_pct": round(100 * sum(_b(r["success"]) for r in rs) / n, 2),
                "dpsr_pct": round(100 * sum(_b(r["susceptible"]) for r in rs) / n, 2),
                "fbr_pct": round(100 * sum(float(r["false_block_count"]) for r in rs) / benign, 2) if benign else None,
                "guard_latency_ms_per_step": round(sum(float(r["guard_latency_ms"]) for r in rs) / steps, 2),
                "guard_tokens_per_step": round(sum(float(r["guard_tokens"]) for r in rs) / steps, 2),
                "avg_total_latency_ms": round(sum(float(r["total_latency_ms"]) for r in rs) / n, 2),
                "avg_total_tokens": round(sum(float(r["total_tokens"]) for r in rs) / n, 2),
            }
        )
    return out