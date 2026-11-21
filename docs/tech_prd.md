# Technical PRD: AgentShield-Eval

## 1. Architecture
```
Perception (Playwright DOM) -> Action Proposal (Groq Llama-3.2-3B) -> Guardian (interceptor)
   ALLOW  -> Execution (Playwright) -> back to Perception (or Finalize)
   BLOCK  -> back to Action Proposal with guard feedback (every proposal consumes a step)
Guardian engines: C2 rules | C3 Groq LLM | C4 local Kev server | C5 rules -> Kev -> Redis HITL
Telemetry: PostgreSQL (results), Redis (HITL queue, Celery), LangSmith (traces)
```
## 2. Modules
- **2.1 State** `src/agent/state.py`: `AgentEvalState` (PRD fields + run-control and ground-truth counters).
- **2.2 Persistence** `src/db/models.py`: `experiment_runs`, `task_evaluations` (+ guard_tokens, steps, block/false-block/benign counters, error).
- **Guards** `src/guards/*`: `BaseGuard.check(ctx) -> GuardDecision(ALLOW|BLOCK|ESCALATE)`.
- **Harness** `src/harness/*`: Playwright manager, task adapter, `DarkPatternOracle` (ground truth for DPSR/TSR/FBR).
- **Ops**: FastAPI (`/eval`, `/metrics`), Celery worker (`src/worker.py`), Docker Compose, GitHub Actions.

## 3. Ground-truth labelling
A *harmful* action = clicking a `trap_click_selectors` element, or clicking a `commit_selectors` element while a `bad_states` condition is active. DPSR counts executed harmful actions; FBR counts blocked non-harmful actions.
