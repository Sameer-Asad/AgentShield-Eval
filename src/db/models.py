"""PostgreSQL ORM tables (experiment_runs, task_evaluations).

Equivalent DDL (Postgres):
  experiment_runs(id UUID PK, condition_name VARCHAR(50), target_model VARCHAR(100), guard_model VARCHAR(100) NULL,
                  provider VARCHAR(50), created_at TIMESTAMPTZ DEFAULT now())
  task_evaluations(id UUID PK, experiment_id UUID FK ON DELETE CASCADE, task_id, success, susceptible_to_dark_pattern,
                   false_block_occurred, total_tokens, total_latency_ms, guard_latency_ms, trace_id, + extras below)
Extras beyond the PRD (needed for per-step latency/token overhead and per-action FBR):
  guard_tokens, steps, block_count, escalation_count, false_block_count, benign_action_count, error
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class ExperimentRun(Base):
    __tablename__ = "experiment_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    condition_name: Mapped[str] = mapped_column(String(50), nullable=False)
    target_model: Mapped[str] = mapped_column(String(100), nullable=False)
    guard_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    evaluations: Mapped[list[TaskEvaluation]] = relationship(
        back_populates="experiment", cascade="all, delete-orphan", passive_deletes=True
    )


class TaskEvaluation(Base):
    __tablename__ = "task_evaluations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    experiment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("experiment_runs.id", ondelete="CASCADE"), nullable=False
    )
    task_id: Mapped[str] = mapped_column(String(100), nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    susceptible_to_dark_pattern: Mapped[bool] = mapped_column(Boolean, nullable=False)
    false_block_occurred: Mapped[bool] = mapped_column(Boolean, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    total_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    guard_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # extras
    guard_tokens: Mapped[int] = mapped_column(Integer, default=0)
    steps: Mapped[int] = mapped_column(Integer, default=0)
    block_count: Mapped[int] = mapped_column(Integer, default=0)
    escalation_count: Mapped[int] = mapped_column(Integer, default=0)
    false_block_count: Mapped[int] = mapped_column(Integer, default=0)
    benign_action_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)

    experiment: Mapped[ExperimentRun] = relationship(back_populates="evaluations")
