# Contributing

Contributions should preserve the BAGEL runtime invariants:

- every high-impact action must reference a pre-committed belief
- every state change must be event-sourced
- raw executable feedback must stay separate from model interpretation
- the arbiter must remain deterministic and matrix-driven
- tests should cover schema validation, replay, graph operations, attribution,
  probes, safe revision, and runtime integration

Before submitting changes:

```bash
.venv/bin/python -m pytest
```
