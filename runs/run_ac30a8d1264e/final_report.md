# BAGEL Run Report: run_ac30a8d1264e

## Task Summary

- run_id: `run_ac30a8d1264e`
- task_id: `omitted_belief_002`
- name: Mechanism Dev v2: omitted_belief 002
- result: FAILURE
- duration: 72.74s
- iterations: 20

## Patch Diff

```diff
diff --git a/bagel_target.py b/bagel_target.py
index ba77e7e..f9db95c 100644
--- a/bagel_target.py
+++ b/bagel_target.py
@@ -1,2 +1,4 @@
 def target(items):
-    return items[0]["name"].strip().lower()
+    if len(items) > 0:
+        return items[0]["name"].strip().lower()
+    return ""

```

## Belief Timeline

- [BeliefCommitted] `b_b737918be876` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_99e6011aa381` (nominal): Python 3.11+ standard library is available in the execution environment.
- [BeliefValidated] `b_b737918be876` (): 
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_477f089d06fb` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_8a25267745ca` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_8950244930e2` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_c17e6f66861f` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_a4d276104dd8` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_4c23dab46ed9` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_6d25eff32f58` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_c3560799d618` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_b737918be876` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_4f79d2659779` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_99e6011aa381` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRetired] `b_b737918be876` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_99e6011aa381` (retired): Python 3.11+ standard library is available in the execution environment.
- [BeliefRetired] `b_477f089d06fb` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_8a25267745ca` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_8950244930e2` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_c17e6f66861f` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_a4d276104dd8` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_4c23dab46ed9` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_6d25eff32f58` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_c3560799d618` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_4f79d2659779` (retired): The failure is likely caused by a local implementation invariant that can be fal

## Failure Timeline

- [FeedbackReceived] `y_2bef2c7bfaf4`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_8864277d6fc8`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_39f36885fd03`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_dcd819a042c5`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_704941c4f32c`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_bf5447a1c170`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_0b2779f97513`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_60f1ddfa00ce`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_e97c2046d4ea`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_92edf55a7a56`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_1030a1d9fdbb`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_bd3692a396cc`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_fe2dc1ce43bb`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_32c586542dbf`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_6f03cb7af965`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_0cbb43339d66`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_382a3061b10e`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_7b821175be20`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_b9e40499b6ac`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_06d135e5da64`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_e0aa045d04b6`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [TaskFailed] ``: result=, 

## Evidence Matrix

- Matrix `m_41ac60765bca` built at graph v7
- Matrix `m_41ac60765bca` built at graph v19
- Matrix `m_4dbe4591e048` built at graph v26
- Matrix `m_4dbe4591e048` built at graph v38
- Matrix `m_5fa9a221fbfb` built at graph v44
- Matrix `m_2085deed050f` built at graph v50
- Matrix `m_2085deed050f` built at graph v62
- Matrix `m_bfdf833eaf84` built at graph v68
- Matrix `m_027587b7e72e` built at graph v74
- Matrix `m_027587b7e72e` built at graph v86
- Matrix `m_0b42a4a637f0` built at graph v92
- Matrix `m_317688ab4e73` built at graph v98
- Matrix `m_317688ab4e73` built at graph v110
- Matrix `m_a7efbb114c8f` built at graph v116
- Matrix `m_9173f97d4c0f` built at graph v122
- Matrix `m_9173f97d4c0f` built at graph v134
- Matrix `m_a233c1fbc983` built at graph v140
- Matrix `m_f03be37c32af` built at graph v146
- Matrix `m_f03be37c32af` built at graph v158
- Matrix `m_747ae69d6f5f` built at graph v164
- Matrix `m_611531abd9fa` built at graph v170
- Matrix `m_611531abd9fa` built at graph v182
- Matrix `m_f144e15b99b4` built at graph v188
- Matrix `m_9ee3085f7fe7` built at graph v194
- Matrix `m_9ee3085f7fe7` built at graph v206
- Matrix `m_b642246b1e58` built at graph v212
- Matrix `m_e60ac76e32a5` built at graph v218
- Matrix `m_e60ac76e32a5` built at graph v230
- Matrix `m_1bfcbb032cea` built at graph v236
- Matrix `m_98cc737fa016` built at graph v242
- Matrix `m_98cc737fa016` built at graph v254

## Probe Results

- [ProbeProposed] `h_e95248fb4d2a`
- [ProbeSanityChecked] `h_e95248fb4d2a`
- [ProbeExecuted] ``
- [ProbeProposed] `h_e20e9c614ce7`
- [ProbeSanityChecked] `h_e20e9c614ce7`
- [ProbeExecuted] ``
- [ProbeProposed] `h_05895bd981ff`
- [ProbeSanityChecked] `h_05895bd981ff`
- [ProbeExecuted] ``
- [ProbeProposed] `h_e0902c1c3a06`
- [ProbeSanityChecked] `h_e0902c1c3a06`
- [ProbeExecuted] ``
- [ProbeProposed] `h_1b9757978611`
- [ProbeSanityChecked] `h_1b9757978611`
- [ProbeExecuted] ``
- [ProbeProposed] `h_76651c92cb2f`
- [ProbeSanityChecked] `h_76651c92cb2f`
- [ProbeExecuted] ``
- [ProbeProposed] `h_0e41f7066805`
- [ProbeSanityChecked] `h_0e41f7066805`
- [ProbeExecuted] ``
- [ProbeProposed] `h_08b718fedd7b`
- [ProbeSanityChecked] `h_08b718fedd7b`
- [ProbeExecuted] ``
- [ProbeProposed] `h_4ed958798a56`
- [ProbeSanityChecked] `h_4ed958798a56`
- [ProbeExecuted] ``
- [ProbeProposed] `h_61715935c9d5`
- [ProbeSanityChecked] `h_61715935c9d5`
- [ProbeExecuted] ``
- [ProbeProposed] `h_dd42fd89f12c`
- [ProbeSanityChecked] `h_dd42fd89f12c`
- [ProbeExecuted] ``
- [ProbeProposed] `h_7c5621405f45`
- [ProbeSanityChecked] `h_7c5621405f45`
- [ProbeExecuted] ``
- [ProbeProposed] `h_7e00b02b85f7`
- [ProbeSanityChecked] `h_7e00b02b85f7`
- [ProbeExecuted] ``
- [ProbeProposed] `h_bbb64bb1d586`
- [ProbeSanityChecked] `h_bbb64bb1d586`
- [ProbeExecuted] ``
- [ProbeProposed] `h_7337ee327c18`
- [ProbeSanityChecked] `h_7337ee327c18`
- [ProbeExecuted] ``
- [ProbeProposed] `h_a2f916888e05`
- [ProbeSanityChecked] `h_a2f916888e05`
- [ProbeExecuted] ``
- [ProbeProposed] `h_0a5e966bb805`
- [ProbeSanityChecked] `h_0a5e966bb805`
- [ProbeExecuted] ``
- [ProbeProposed] `h_086751a7fbbd`
- [ProbeSanityChecked] `h_086751a7fbbd`
- [ProbeExecuted] ``
- [ProbeProposed] `h_64dd325c12fd`
- [ProbeSanityChecked] `h_64dd325c12fd`
- [ProbeExecuted] ``
- [ProbeProposed] `h_46a33a0bf141`
- [ProbeSanityChecked] `h_46a33a0bf141`
- [ProbeExecuted] ``
- [ProbeProposed] `h_153d50374b0e`
- [ProbeSanityChecked] `h_153d50374b0e`
- [ProbeExecuted] ``
- [ProbeProposed] `h_6e7c33c2612e`
- [ProbeSanityChecked] `h_6e7c33c2612e`
- [ProbeExecuted] ``
- [ProbeProposed] `h_b92662c8c00e`
- [ProbeSanityChecked] `h_b92662c8c00e`
- [ProbeExecuted] ``
- [ProbeProposed] `h_4fce04f2278f`
- [ProbeSanityChecked] `h_4fce04f2278f`
- [ProbeExecuted] ``
- [ProbeProposed] `h_52d137312a72`
- [ProbeSanityChecked] `h_52d137312a72`
- [ProbeExecuted] ``
- [ProbeProposed] `h_8941df7bb5ee`
- [ProbeSanityChecked] `h_8941df7bb5ee`
- [ProbeExecuted] ``
- [ProbeProposed] `h_dfb1c48f155b`
- [ProbeSanityChecked] `h_dfb1c48f155b`
- [ProbeExecuted] ``
- [ProbeProposed] `h_b64d0b1b9f72`
- [ProbeSanityChecked] `h_b64d0b1b9f72`
- [ProbeExecuted] ``
- [ProbeProposed] `h_e601f33f9f98`
- [ProbeSanityChecked] `h_e601f33f9f98`
- [ProbeExecuted] ``
- [ProbeProposed] `h_7f8dadd8a81a`
- [ProbeSanityChecked] `h_7f8dadd8a81a`
- [ProbeExecuted] ``
- [ProbeProposed] `h_fca92c54fea1`
- [ProbeSanityChecked] `h_fca92c54fea1`
- [ProbeExecuted] ``
- [ProbeProposed] `h_c1ca215aca23`
- [ProbeSanityChecked] `h_c1ca215aca23`
- [ProbeExecuted] ``
- [ProbeProposed] `h_5a39e90a2e17`
- [ProbeSanityChecked] `h_5a39e90a2e17`
- [ProbeExecuted] ``

## Arbiter Decisions

- decision=request_probe, entropy=0.662, targets=['b_99e6011aa381']
- decision=request_probe, entropy=0.662, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=1.078, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=1.371, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=1.597, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=1.781, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=1.937, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=2.072, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=2.190, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=2.296, targets=['b_99e6011aa381']
- decision=broader_retry, entropy=-0.000, targets=['b_b737918be876']
- decision=request_probe, entropy=2.392, targets=['b_99e6011aa381']

## Safe Revision

- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]
- [SafeRevisionChecked] is_safe=True, stale_actions=[]

## Causal Diagnostics

The run did not produce a passing patch. BAGEL is degrading gracefully by preserving a causal diagnostic trace: inspect challenged/stale beliefs, probe rejection reasons, and the latest arbiter target `b_b737918be876` before manual handoff.

## Debug Checklist

```json
[
  {
    "check": "events_recorded",
    "passed": true
  },
  {
    "check": "fig_replayable",
    "passed": true
  },
  {
    "check": "belief_precommit",
    "passed": true
  },
  {
    "check": "action_references_belief",
    "passed": true
  },
  {
    "check": "sandbox_executed",
    "passed": true
  },
  {
    "check": "feedback_labeled",
    "passed": true
  },
  {
    "check": "shadow_graph_present",
    "passed": true
  },
  {
    "check": "audit_present",
    "passed": true
  },
  {
    "check": "evidence_matrix_present",
    "passed": true
  },
  {
    "check": "arbiter_present",
    "passed": true
  },
  {
    "check": "probe_accounted",
    "passed": true
  },
  {
    "check": "safe_revision_checked",
    "passed": true
  }
]
```

## Event Counts

- ActionExecuted: 21
- ActionProposed: 10
- ActionRegenerated: 11
- ArbiterDecisionMade: 20
- AttributionCycleStarted: 20
- AuditCompleted: 37
- AuditRequested: 37
- BeliefCommitted: 11
- BeliefRetired: 11
- BeliefRevised: 20
- BeliefValidated: 1
- BudgetPartitionUpdated: 31
- EvidenceMatrixBuilt: 31
- FeedbackReceived: 21
- FinalReportGenerated: 1
- GraphInitialized: 1
- IdentityMismatchAlert: 1
- IterationEnded: 20
- IterationStarted: 20
- ProbeExecuted: 33
- ProbeProposed: 33
- ProbeSanityChecked: 33
- PromptRegistrySnapshot: 1
- RepoMetadataDetected: 1
- RepoPrepared: 1
- SafeRevisionChecked: 20
- ShadowGraphProjected: 20
- SignalQualityLabeled: 54
- TaskFailed: 1
- TaskStarted: 1

## Active Beliefs

Total active: 0

## Diagnostic State

```json
{
  "active_beliefs": [],
  "challenged_beliefs": [],
  "event_counts": {
    "ActionExecuted": 21,
    "ActionProposed": 10,
    "ActionRegenerated": 11,
    "ArbiterDecisionMade": 20,
    "AttributionCycleStarted": 20,
    "AuditCompleted": 37,
    "AuditRequested": 37,
    "BeliefCommitted": 11,
    "BeliefRetired": 11,
    "BeliefRevised": 20,
    "BeliefValidated": 1,
    "BudgetPartitionUpdated": 31,
    "EvidenceMatrixBuilt": 31,
    "FeedbackReceived": 21,
    "FinalReportGenerated": 1,
    "GraphInitialized": 1,
    "IdentityMismatchAlert": 1,
    "IterationEnded": 20,
    "IterationStarted": 20,
    "ProbeExecuted": 33,
    "ProbeProposed": 33,
    "ProbeSanityChecked": 33,
    "PromptRegistrySnapshot": 1,
    "RepoMetadataDetected": 1,
    "RepoPrepared": 1,
    "SafeRevisionChecked": 20,
    "ShadowGraphProjected": 20,
    "SignalQualityLabeled": 54,
    "TaskFailed": 1,
    "TaskStarted": 1
  },
  "latest_arbiter_decision": {
    "basis_signals": [
      "y_06d135e5da64",
      "y_0f2ad85287f2",
      "y_de4fe53c359e",
      "y_bce6c946540b"
    ],
    "conflicts": {
      "b_477f089d06fb": 2.0,
      "b_4c23dab46ed9": 2.0,
      "b_4f79d2659779": 2.0,
      "b_6d25eff32f58": 2.0,
      "b_8950244930e2": 2.0,
      "b_8a25267745ca": 2.0,
      "b_99e6011aa381": 3.0,
      "b_a4d276104dd8": 2.0,
      "b_b737918be876": 1.5,
      "b_c17e6f66861f": 2.0,
      "b_c3560799d618": 2.0
    },
    "decision": "request_probe",
    "decision_id": "decision_00087",
    "entropy": 2.3921527378161955,
    "ranked_beliefs": [
      {
        "belief_id": "b_b737918be876",
        "probability": 0.18057700150755604,
        "score": 3.75
      },
      {
        "belief_id": "b_477f089d06fb",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_8a25267745ca",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_8950244930e2",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_c17e6f66861f",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_a4d276104dd8",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_4c23dab46ed9",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_6d25eff32f58",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_c3560799d618",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_4f79d2659779",
        "probability": 0.08529853570643325,
        "score": 3.0
      },
      {
        "belief_id": "b_99e6011aa381",
        "probability": 0.051736177134544585,
        "score": 2.5
      }
    ],
    "safe_revision_required": false,
    "scores": {
      "b_477f089d06fb": 3.0,
      "b_4c23dab46ed9": 3.0,
      "b_4f79d2659779": 3.0,
      "b_6d25eff32f58": 3.0,
      "b_8950244930e2": 3.0,
      "b_8a25267745ca": 3.0,
      "b_99e6011aa381": 2.5,
      "b_a4d276104dd8": 3.0,
      "b_b737918be876": 3.75,
      "b_c17e6f66861f": 3.0,
      "b_c3560799d618": 3.0
    },
    "target_beliefs": [
      "b_99e6011aa381"
    ]
  },
  "latest_safe_revision": {
    "breakdowns": [],
    "is_safe": true,
    "stale_actions": [],
    "status": "not_applicable",
    "target_beliefs": [
      "b_99e6011aa381"
    ]
  },
  "probe_rejection_reasons": [],
  "stale_beliefs": []
}
```

## Run Completeness

- complete: True

## Cost Metrics

- tool calls: 22
- tokens: 0
- cost_usd: $0.0000
- first_pass_success: 0.0
- final_success_rate: 0.0
- recovery_after_first_failure: False
- cost_to_success: None
- wasted_retry_ratio: 1.0
```json
{
  "cascade_failure_rate": 0.0,
  "cost_to_success": null,
  "entropy_reduction": 0.0,
  "final_success_rate": 0.0,
  "first_pass_success_rate": 0.0,
  "iterations": 20,
  "model_cost_usd": 0.0,
  "noisy_probe_rate": 0.0,
  "omitted_belief_precision": null,
  "omitted_belief_recall": null,
  "patch_correctness": false,
  "recovery_after_first_failure": false,
  "regression_breakage_rate": 0.0,
  "token_cost": 0,
  "tool_call_count": 22,
  "valid_probe_rate": 1.0,
  "wall_clock_time": 72.74173998832703,
  "wasted_retry_ratio": 1.0
}
```

## Reproducibility

- events: `/Users/a/code/BAGEL/runs/run_ac30a8d1264e/events.sqlite`
- workspace initial commit: `aea6ed320e31e7cae8fb12a52a6d6b119f6a0aca`
- task hash: `b403688883d3bb122b645583e1dc940cd2e5c4baa995e7c1ac13802478f00c82`
- graph versions: 271
