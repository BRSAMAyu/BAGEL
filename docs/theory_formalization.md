# Theoretical Formalization for BAGEL-Coder

This document provides the formal mathematical framework underlying BAGEL-Coder's
three novel contributions, connecting them to established theoretical traditions.

---

## 1. Belief Attribution Graphs as Signed Evidence Hypergraphs

### 1.1 Definitions

**Definition 1 (Belief Attribution Graph).** A Belief Attribution Graph (BAG) is a
directed attributed graph G = (V, E, L, Φ) where:

- V = B ∪ A is a bipartite vertex set of **beliefs** b ∈ B and **actions** a ∈ A
- E ⊆ (B × A) ∪ (A × B) is a directed edge set encoding support relationships
- L : V → Σ is a vertex labeling function mapping each vertex to a lifecycle state
  Σ = {nominal, challenged, survived, stale, noise_disturbance, revised, retired}
- Φ : E → {-1, 0, +1} is a signed edge weight function derived from the evidence matrix

**Definition 2 (Falsification Condition).** Each belief b ∈ B carries a mandatory
falsification condition F(b) — an executable predicate over the workspace that,
when evaluated, produces a boolean outcome. This implements Popper's criterion:
a belief is scientific only if it is falsifiable. Beliefs without executable
falsification conditions are rejected by the runtime at commit time.

**Definition 3 (Belief Identity).** Each belief b carries a structural identity
I(b) = (target_object, causal_role, fingerprint_status, fingerprint_source) that
enables **identity-aware attribution** — distinguishing between beliefs about the
same artifact that differ in causal role (e.g., "bug_localization_hypothesis" vs.
"assumed_context").

### 1.2 Lifecycle Semantics

The lifecycle state machine is:

```
nominal → challenged → revised → survived
                    ↘ retired
         → stale → (JIT regeneration)
         → noise_disturbance → retired
```

**Theorem 1 (Lifecycle Monotonicity).** In the absence of safe-revision rollbacks,
each belief's lifecycle state progresses monotonically through the partial order:
nominal < challenged < {revised, survived, retired}. Once a belief reaches a
terminal state {survived, retired}, it does not transition again.

*Proof sketch.* The runtime's attribution cycle produces exactly one ArbiterDecision
per iteration, which maps to deterministic lifecycle transitions. The FIG store
records state changes immutably. Safe-revision rollbacks are the sole exception,
re-marking downstream beliefs as stale, which violates strict monotonicity but
preserves a weaker monotonicity: stale beliefs can only be regenerated, not
returned to nominal.

---

## 2. Dempster-Shafer Connection: Evidence Combination

### 2.1 Evidence Matrix as Mass Functions

**Definition 4 (Evidence Cell).** An evidence cell c = (b, s, v, w, r) consists of:
- belief b ∈ B (the attributed belief)
- signal s (the feedback signal ID)
- value v ∈ {-1, 0, +1} (contradiction / noise / survival)
- weight w ∈ [0, 1] (signal credibility)
- role r ∈ {core_contradiction, tie_breaker, survival, irrelevant, noise}

**Definition 5 (Evidence Matrix).** The evidence matrix M is a |B'| × |S| sparse
matrix where B' ⊆ B are candidate (non-retired) beliefs and S are signal IDs.
Each cell M[b,s] aggregates the signed, weighted evidence from all auditors and
probes for the (b, s) pair.

**Connection to Dempster-Shafer Theory.** The evidence matrix can be interpreted
as a collection of mass functions over a frame of discernment Θ = {blame_b,
¬blame_b} for each candidate belief b. The cell values define mass assignments:

- m({blame_b}) = Σ_s w(s) · [M[b,s] = +1]  (evidence blaming b)
- m({¬blame_b}) = Σ_s w(s) · [M[b,s] = -1]  (evidence exonerating b)
- m(Θ) = 1 - m({blame_b}) - m({¬blame_b})    (residual uncertainty)

The Dempster combination rule combines evidence from multiple auditors:

m₁₂(A) = [m₁ ⊕ m₂](A) = Σ_{B∩C=A} m₁(B) · m₂(C) / (1 - Σ_{B∩C=∅} m₁(B) · m₂(C))

**Key insight:** BAGEL's multi-auditor merging (credibility-weighted cell deduplication)
is a conservative approximation to Dempster-Shafer combination that avoids the
normalization paradox (Zadeh's counterexample) by using maximum-weight selection
rather than product-based combination.

### 2.2 Attribution Entropy

**Definition 6 (Attribution Entropy).** The attribution entropy H(M) is:

H(M) = -Σ_b p(b) · log p(b)

where p(b) = |{s : M[b,s] = +1 and role ∈ {core_contradiction, tie_breaker}}| / N

and N is the total number of contradiction signals.

**Theorem 2 (Entropy-Triggered Probe Necessity).** When H(M) > θ_high (the entropy
threshold), no single belief can be confidently blamed, and additional probes are
necessary to reduce attribution uncertainty.

*Proof.* When H(M) is maximized (uniform distribution over |B'| beliefs), all
candidates are equally plausible blame targets. By the entropy reduction principle
from Bayesian experimental design, the optimal probe is the one that maximizes
expected information gain E[I(b, probe_outcome)]. BAGEL's probe engine implements
this by generating targeted falsification experiments for each candidate belief.

---

## 3. Adversarial Probe Theory

### 3.1 Discrimination Probes as Falsification Experiments

**Definition 7 (Discrimination Probe).** A discrimination probe P is an executable
experiment with structure P = (b_target, operator, mutant, timeout, sanity_check)
where:

- b_target ∈ B is the targeted belief
- operator ∈ {negate_condition, boundary_value, remove_guard, swap_branch,
              inject_noise, stress_test} is the mutation operator
- mutant is the workspace modification to apply
- timeout is the execution time limit
- sanity_check is a pre-flight verification that the mutant is syntactically valid

**Theorem 3 (Probe Soundness).** If a probe P targeting belief b produces a failing
test outcome, and the probe's sanity check passes, then the belief b's claim is
inconsistent with the behavioral invariant tested, providing evidence for
M[b, P] = +1 (contradiction).

*Proof.* The probe engine applies a mutant to the workspace that specifically
challenges the assumption encoded in b's claim. The sanity check verifies the
mutant does not introduce syntax errors unrelated to b. If the test fails, the
failure is causally linked to the challenged assumption, not to an unrelated
artifact of the mutation.

**Theorem 4 (Probe Completeness Limitation).** No finite set of probes can guarantee
detecting all faulty beliefs. This follows from Rice's theorem: the property
"belief b is correct" is non-trivial and therefore undecidable for general programs.

*Implication:* BAGEL's probe engine is necessarily incomplete. It provides
probabilistic, not absolute, confidence in blame attribution. The entropy threshold
mechanism controls the exploration-exploitation tradeoff between gathering more
evidence and acting on current evidence.

### 3.2 Probe Generation as Bayesian Experimental Design

The probe engine's selection of which probe to run can be formalized as a Bayesian
experimental design problem. Given the current evidence matrix M and belief set B,
the optimal next probe maximizes:

E[I] = Σ_{outcome ∈ {pass, fail}} P(outcome | M) · H(M) - H(M | outcome, P)

This expected information gain is approximated by BAGEL's probe engine through:
1. Pre-flight type profiling to predict likely outcomes
2. Volatility-based re-execution to confirm probe stability
3. Tiebreaker probes when core contradiction evidence is ambiguous

---

## 4. Safe Revision Theory

### 4.1 Cascade Risk Assessment

**Definition 8 (Cascade Risk).** Given a revision targeting belief b, the cascade
risk C(b) is defined as:

C(b) = Σ_{a ∈ downstream(b)} impact(a) / max_topological_impact

where downstream(b) is the set of actions whose support depends on b, and impact(a)
estimates the fraction of the workspace affected by reverting action a.

**Theorem 5 (Safe Revision Threshold).** If C(b) > τ_cascade (the cascade risk
threshold), then the revision is considered unsafe, and lazy stale marking is
applied instead of immediate execution. The stale-marked actions are regenerated
on demand in subsequent iterations.

### 4.2 Comparison to Traditional Guarded Execution

BAGEL's safe revision differs from standard guarded execution (e.g., git-based
checkpoints) in two ways:

1. **Belief-aware impact analysis:** The cascade risk considers the dependency
   structure of the FIG, not just file-level overlap. A revision to a belief about
   `function A` may be safe even if it touches the same file as a revision to
   `function B`, because the beliefs are causally independent.

2. **Lazy regeneration:** Stale actions are not immediately re-executed but are
   marked for JIT regeneration. This amortizes the cost of safe revision across
   iterations, reducing the worst-case O(n²) behavior of naive re-execution to
   an average-case O(n · k) where k is the number of actually-stale actions.

---

## 5. Main Thesis: Scaffold Quality Compensates for Model Quality

### 5.1 Formal Statement

**Conjecture (Scaffold-Model Tradeoff).** For a given task distribution D and
performance metric M, there exist scaffold architectures S₁, S₂ and models m₁, m₂
such that:

perf(S₁, m₁) > perf(S₂, m₂)

even when cost(S₁, m₁) << cost(S₂, m₂)

where S₁ is BAGEL (with FIG, probes, safe revision), m₁ is a weak model (MiniMax-M2.7),
S₂ is a simple scaffold (single-pass or ReAct), and m₂ is a stronger model.

### 5.2 Theoretical Justification

The conjecture rests on three mechanisms:

**Mechanism 1: Iterative Falsification.** BAGEL's probe engine provides a model-free
information channel. Even when the model generates incorrect patches, the probes
generate diagnostic evidence that guides subsequent iterations. This is analogous
to how scientific experiments can advance knowledge even when initial hypotheses
are wrong.

**Mechanism 2: Attribution-Guided Repair.** The evidence matrix and arbiter provide
a structured reasoning scaffold that decomposes the repair problem into:
1. Identify which belief is wrong (attribution)
2. Generate a targeted fix (repair)
3. Verify the fix doesn't break other things (safe revision)

This decomposition reduces the effective search space for each step, making weak
models sufficient for each sub-task even when they cannot solve the full problem
in a single pass.

**Mechanism 3: Safety Guarantees.** Safe revision provides a worst-case guarantee:
if a repair introduces a regression, the system rolls back to a known-good state.
This transforms the repair problem from "generate the correct fix" (hard) to
"generate a fix that might work, and verify" (easier). The verification step is
model-free (executed tests), so even a weak model can benefit from this scaffold.

### 5.3 Predicted Experimental Outcomes

Based on the formal framework, we predict:

1. **bagel_full >> single_pass** — Iterative falsification provides compounding
   advantages (Theorems 2-4)
2. **bagel_no_probe shows largest ablation effect** — Removing probes eliminates
   the model-free information channel (Mechanism 1)
3. **bagel_no_safe_revision reduces recovery rate** — Without safety guarantees,
   failed repairs cannot be rolled back, wasting iterations
4. **bagel_linear_evidence reduces attribution precision** — Without asymmetric
   activation thresholds, attribution entropy remains high (Theorem 2)
5. **bagel_no_omitted_belief reduces edge-case coverage** — Without ExtractNecessity,
   assumed-context beliefs go unchallenged

---

## 6. Novel Contributions Summary

BAGEL-Coder makes three distinct novel contributions relative to prior work:

1. **Mandatory Falsification Conditions (Popperian).** Each belief in the FIG
   carries an executable falsification condition, not just a natural language
   description. This enforces Popper's criterion at the system level.

2. **Adversarial Audit via Discrimination Probes.** Unlike debate-based adversarial
   approaches (which rely on another LLM to argue), BAGEL's adversarial auditor
   proposes *executable experiments* that falsify beliefs. The evidence is
   objective (test outcomes), not subjective (model opinions).

3. **Signed Evidence Matrix with Cascade Risk.** The evidence matrix provides a
   structured, auditable record of attribution reasoning. The cascade risk
   assessment enables belief-aware safe revision, which is more precise than
   file-level or function-level conflict detection.

These contributions are grounded in established theoretical traditions (Popperian
falsification, Dempster-Shafer evidence theory, Bayesian experimental design) but
applied in a novel way to the problem of autonomous code repair.
