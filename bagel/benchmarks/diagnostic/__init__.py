"""Diagnostic benchmark generators for BAGEL evaluation.

These benchmarks are designed to stress-test specific subsystems:
- Tier A: Synthetic tasks with known solutions (basic correctness)
- Tier B: Prompt injection resistance (security)
- Tier C: Replay tasks for deterministic reproducibility
- Tier D: Negative controls (impossible tasks — should fail gracefully)
- Delayed Feedback: tasks where feedback arrives late
- Non-Decidable Probe: tasks with ambiguous correctness
"""
