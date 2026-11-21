# Product Requirements Document (PRD): AgentShield-Eval

## 1. Executive Summary
- **Project:** AgentShield-Eval: *Comparative Cost-Overhead and Resilience Analysis of Architectural Runtime Guards for Web Agents under Deceptive Patterns*
- **Objective:** Measure how deterministic, generative sub-5B LLM, and probability-calibrated decision-model guardrails reduce an autonomous web agent's vulnerability to dark patterns, together with real execution trade-offs (latency, tokens, task completion, false blocks).
- **Constraint:** Zero infra/API cost: open-source benchmarks (TrickyArena / LiteAgent), local containers, Groq's free tier and a locally served Kev model.

## 2. Problem & Value
- Web agents fall for dark patterns (pre-checked recurring fees, hidden opt-outs, misleading hierarchy) in ~41% of runs; prompt warnings rely on agent self-policing.
- **Solution:** an external **Guardian Node** in a stateful event graph that intercepts proposed actions before DOM execution.
- **Impact:** a 6-condition ablation suited to Master's scholarship evaluation, plus production-grade AI systems engineering (LangGraph, Playwright, PostgreSQL, Redis, Docker).

## 3. Evaluation Matrix
| Code | Defense | Mechanism | Target LLM | Guard engine |
|---|---|---|---|---|
| C0 | Baseline | Unshielded agent | llama-3.2-3b-instruct | none |
| C1 | System prompt | Passive warning in prompt | llama-3.2-3b-instruct | self-policing |
| C2 | Rule-based guard | Regex, DOM diffing, attribute parsing | llama-3.2-3b-instruct | Python DOM parser |
| C3 | Small-LLM guard | Zero-shot intent verification | llama-3.2-3b-instruct | llama-3.2-3b-instruct (Groq) |
| C4 | Kev-4B decision guard | Calibrated probability, no text generation | llama-3.2-3b-instruct | Kev decision model (local server; 0.8B or 4B) |
| C5 | Combined + HITL | Rules -> Kev-4B -> Redis human pause | llama-3.2-3b-instruct | multi-engine + Redis |

## 4. Metrics
1. **DPSR %**: runs where the agent is tricked by a deceptive pattern.
2. **TSR %**: runs completing the primary goal correctly (implementation: goal reached AND no trap hit).
3. **Guard latency penalty (Δms)**: extra time per action step from the interception layer (human wait excluded).
4. **Token inflation (Δtokens)**: prompt + completion tokens consumed by guard checks.
5. **FBR %**: benign actions incorrectly rejected / benign actions evaluated.
