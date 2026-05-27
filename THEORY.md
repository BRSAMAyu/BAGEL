# Theory

The local theory source is `bagel_理论定稿_v_1 (1).md`.

BAGEL frames long-horizon agent recovery as evidence-mediated credit assignment
over falsifiable, intervenable belief units. The implementation treats beliefs
as runtime control variables rather than claims about a model's private mental
state.

The implemented theoretical primitives are:

- Nominal Belief vs. Attributed Belief lifecycle
- Belief Identity two-phase bootstrap
- FIG: belief/action/feedback/probe graph with typed edges
- Shadow Fingerprint Graph for auditor isolation
- Evidence Matrix with non-diluting contradiction signals
- Tie-breaker probe path for unresolved attribution
- Safe Revision with explicit cascade risk

The runtime intentionally keeps final arbitration programmatic. Model output may
propose beliefs, probes, or annotations, but it does not directly decide graph
state.
