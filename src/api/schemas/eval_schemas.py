"""Pydantic schemas for REST validation."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class EvalRequest(BaseModel):
    conditions: list[str] = Field(default_factory=lambda: ["C0", "C1", "C2", "C3", "C4", "C5"])
    task_ids: list[str] | None = None
    limit: int | None = Field(default=None, ge=1)
    repeats: int = Field(default=1, ge=1, le=50)


class EvalJob(BaseModel):
    job_id: str
    status: str
    detail: dict | None = None


class HITLResolve(BaseModel):
    decision: str = Field(pattern="^(?i:allow|block)$")


class ExperimentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    condition_name: str
    target_model: str
    guard_model: str | None
    provider: str


class TaskEvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    task_id: str
    success: bool
    susceptible_to_dark_pattern: bool
    false_block_occurred: bool
    total_tokens: int
    total_latency_ms: float
    guard_latency_ms: float
    trace_id: str | None
