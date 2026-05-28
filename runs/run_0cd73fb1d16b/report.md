# BAGEL Run Report: run_0cd73fb1d16b

## Task Summary

- run_id: `run_0cd73fb1d16b`
- task_id: `api_contract_001`
- name: Mechanism Dev v2: api_contract 001
- result: FAILURE
- duration: 147.40s
- iterations: 20

## Patch Diff

```diff
diff --git a/bagel_target.py b/bagel_target.py
index c3a1ab3..796c8ea 100644
--- a/bagel_target.py
+++ b/bagel_target.py
@@ -1,3 +1,6 @@
 def target(result):
-    score, label = result
+    try:
+        score, label = result
+    except Exception:
+        score, label = result["score"], result["label"]
     return {"score": float(score), "label": label.lower()}

```

## Belief Timeline

- [BeliefCommitted] `b_1a81b1b894f5` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_f179dbe660f3` (nominal): Python 3.11+ standard library is available in the execution environment.
- [BeliefCommitted] `b_10b17415c318` (nominal): numpy is available and importable in the execution environment.
- [BeliefCommitted] `b_7fa5973bd0c0` (nominal): The root cause may involve implicit broadcasting rules that differ from the deve
- [BeliefValidated] `b_1a81b1b894f5` (): 
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_7fa5973bd0c0` (challenged): The root cause may involve implicit broadcasting rules that differ from the deve
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_cea1a45d7278` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_5d0aeef35bf5` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_efebdc4552f9` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_09b7fd139c5e` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_e5e4034040d3` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_b331a6dccc7e` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_460794b14f54` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_b1a305d5ff61` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRevised] `b_1a81b1b894f5` (challenged): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_246414a1a74f` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRevised] `b_f179dbe660f3` (challenged): Python 3.11+ standard library is available in the execution environment.
- [BeliefRetired] `b_1a81b1b894f5` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_f179dbe660f3` (retired): Python 3.11+ standard library is available in the execution environment.
- [BeliefRetired] `b_10b17415c318` (retired): numpy is available and importable in the execution environment.
- [BeliefRetired] `b_7fa5973bd0c0` (retired): The root cause may involve implicit broadcasting rules that differ from the deve
- [BeliefRetired] `b_cea1a45d7278` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_5d0aeef35bf5` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_efebdc4552f9` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_09b7fd139c5e` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_e5e4034040d3` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_b331a6dccc7e` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_460794b14f54` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_b1a305d5ff61` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_246414a1a74f` (retired): The failure is likely caused by a local implementation invariant that can be fal

## Failure Timeline

- [FeedbackReceived] `y_9943b33a58a7`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_84aff4919d64`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_037653c0a4b4`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_2e82ecd05fd2`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_a48addaed9aa`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_f588907257e1`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_29b74d1587e6`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_b8b0709db917`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_1ae09afd456d`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_76bce0b3ff0b`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_d49fb9970bc1`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_9c795be73455`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_15de04037329`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_27b2aa2de65d`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_6e83b62f24be`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_e3ae7f7632fc`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_de68d20d58c4`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_b8018cf01d45`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_19d98f621871`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [FeedbackReceived] `y_17ac4b11bb3d`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_1175d48e21d7`: result=error, error: patch failed: bagel_target.py:1
error: bagel_target.py: patch does not ap
- [TaskFailed] ``: result=, 

## Evidence Matrix

- Matrix `m_c0c6ae1ba56d` built at graph v9
- Matrix `m_c0c6ae1ba56d` built at graph v17
- Matrix `m_1e1af6333579` built at graph v25
- Matrix `m_1e1af6333579` built at graph v37
- Matrix `m_d5960dccf08b` built at graph v43
- Matrix `m_62019413900c` built at graph v49
- Matrix `m_62019413900c` built at graph v61
- Matrix `m_ec2c439b1d49` built at graph v67
- Matrix `m_ba3c3f3d0fbc` built at graph v73
- Matrix `m_ba3c3f3d0fbc` built at graph v85
- Matrix `m_c7281022664e` built at graph v91
- Matrix `m_c2ee01a472c8` built at graph v97
- Matrix `m_c2ee01a472c8` built at graph v109
- Matrix `m_f5332792f05e` built at graph v115
- Matrix `m_0f1ffc0d461c` built at graph v121
- Matrix `m_0f1ffc0d461c` built at graph v133
- Matrix `m_a6019c79eba2` built at graph v139
- Matrix `m_4d84d0cd4c02` built at graph v145
- Matrix `m_4d84d0cd4c02` built at graph v157
- Matrix `m_5d7e4c9e64ed` built at graph v163
- Matrix `m_ea38d30de0d5` built at graph v169
- Matrix `m_ea38d30de0d5` built at graph v181
- Matrix `m_f0ea400d527e` built at graph v187
- Matrix `m_feae3e5deaf0` built at graph v193
- Matrix `m_feae3e5deaf0` built at graph v205
- Matrix `m_726c47b0ec4d` built at graph v211
- Matrix `m_3f54f664e667` built at graph v217
- Matrix `m_3f54f664e667` built at graph v229
- Matrix `m_0bfdf3b9f286` built at graph v235
- Matrix `m_89e5935eedd6` built at graph v241
- Matrix `m_89e5935eedd6` built at graph v253

## Probe Results

- [ProbeProposed] `h_0ba2786a1fb7`
- [ProbeSanityChecked] `h_0ba2786a1fb7`
- [ProbeProposed] `h_b1d813e268c4`
- [ProbeSanityChecked] `h_b1d813e268c4`
- [ProbeProposed] `h_26096e6f6cf1`
- [ProbeSanityChecked] `h_26096e6f6cf1`
- [ProbeExecuted] ``
- [ProbeProposed] `h_58b3a0933a6d`
- [ProbeSanityChecked] `h_58b3a0933a6d`
- [ProbeExecuted] ``
- [ProbeProposed] `h_387b82369025`
- [ProbeSanityChecked] `h_387b82369025`
- [ProbeExecuted] ``
- [ProbeProposed] `h_f5fc486248a4`
- [ProbeSanityChecked] `h_f5fc486248a4`
- [ProbeExecuted] ``
- [ProbeProposed] `h_43f56f42d1d4`
- [ProbeSanityChecked] `h_43f56f42d1d4`
- [ProbeExecuted] ``
- [ProbeProposed] `h_7e6bc6921b5c`
- [ProbeSanityChecked] `h_7e6bc6921b5c`
- [ProbeExecuted] ``
- [ProbeProposed] `h_83df79d50a94`
- [ProbeSanityChecked] `h_83df79d50a94`
- [ProbeExecuted] ``
- [ProbeProposed] `h_99cb6f1cc017`
- [ProbeSanityChecked] `h_99cb6f1cc017`
- [ProbeExecuted] ``
- [ProbeProposed] `h_e95d691fb359`
- [ProbeSanityChecked] `h_e95d691fb359`
- [ProbeExecuted] ``
- [ProbeProposed] `h_5a0c9b7ab1c4`
- [ProbeSanityChecked] `h_5a0c9b7ab1c4`
- [ProbeExecuted] ``
- [ProbeProposed] `h_eb54c62b9f32`
- [ProbeSanityChecked] `h_eb54c62b9f32`
- [ProbeExecuted] ``
- [ProbeProposed] `h_722e579dcddb`
- [ProbeSanityChecked] `h_722e579dcddb`
- [ProbeExecuted] ``
- [ProbeProposed] `h_250ad93dde86`
- [ProbeSanityChecked] `h_250ad93dde86`
- [ProbeExecuted] ``
- [ProbeProposed] `h_18216db00ec1`
- [ProbeSanityChecked] `h_18216db00ec1`
- [ProbeExecuted] ``
- [ProbeProposed] `h_dc955eb34931`
- [ProbeSanityChecked] `h_dc955eb34931`
- [ProbeExecuted] ``
- [ProbeProposed] `h_f0af42f3d330`
- [ProbeSanityChecked] `h_f0af42f3d330`
- [ProbeExecuted] ``
- [ProbeProposed] `h_db234821d495`
- [ProbeSanityChecked] `h_db234821d495`
- [ProbeExecuted] ``
- [ProbeProposed] `h_e074200d972e`
- [ProbeSanityChecked] `h_e074200d972e`
- [ProbeExecuted] ``
- [ProbeProposed] `h_1796411f7f70`
- [ProbeSanityChecked] `h_1796411f7f70`
- [ProbeExecuted] ``
- [ProbeProposed] `h_90dbc877b34e`
- [ProbeSanityChecked] `h_90dbc877b34e`
- [ProbeExecuted] ``
- [ProbeProposed] `h_548b5d41010e`
- [ProbeSanityChecked] `h_548b5d41010e`
- [ProbeExecuted] ``
- [ProbeProposed] `h_e40b449ba4e9`
- [ProbeSanityChecked] `h_e40b449ba4e9`
- [ProbeExecuted] ``
- [ProbeProposed] `h_908d9e7f79ee`
- [ProbeSanityChecked] `h_908d9e7f79ee`
- [ProbeExecuted] ``
- [ProbeProposed] `h_9f33099bc78a`
- [ProbeSanityChecked] `h_9f33099bc78a`
- [ProbeExecuted] ``
- [ProbeProposed] `h_0f5091fe7c7f`
- [ProbeSanityChecked] `h_0f5091fe7c7f`
- [ProbeExecuted] ``
- [ProbeProposed] `h_ba095150ddd2`
- [ProbeSanityChecked] `h_ba095150ddd2`
- [ProbeExecuted] ``
- [ProbeProposed] `h_43a0dbe368d0`
- [ProbeSanityChecked] `h_43a0dbe368d0`
- [ProbeExecuted] ``
- [ProbeProposed] `h_dba7c1cb67a3`
- [ProbeSanityChecked] `h_dba7c1cb67a3`
- [ProbeExecuted] ``
- [ProbeProposed] `h_1cc759ee5ecc`
- [ProbeSanityChecked] `h_1cc759ee5ecc`
- [ProbeExecuted] ``
- [ProbeProposed] `h_b66928a507e9`
- [ProbeSanityChecked] `h_b66928a507e9`
- [ProbeExecuted] ``
- [ProbeProposed] `h_c27426f22c9d`
- [ProbeSanityChecked] `h_c27426f22c9d`
- [ProbeExecuted] ``

## Arbiter Decisions

- decision=trigger_heterogeneous_audit, entropy=1.277, targets=['b_1a81b1b894f5', 'b_7fa5973bd0c0']
- decision=request_probe, entropy=1.362, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=1.590, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=1.776, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=1.932, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=2.067, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=2.186, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=2.293, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=2.389, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=2.477, targets=['b_f179dbe660f3']
- decision=broader_retry, entropy=-0.000, targets=['b_1a81b1b894f5']
- decision=request_probe, entropy=2.557, targets=['b_f179dbe660f3']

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

The run did not produce a passing patch. BAGEL is degrading gracefully by preserving a causal diagnostic trace: inspect challenged/stale beliefs, probe rejection reasons, and the latest arbiter target `b_1a81b1b894f5` before manual handoff.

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
- AuditCompleted: 39
- AuditRequested: 39
- BeliefCommitted: 13
- BeliefRetired: 13
- BeliefRevised: 21
- BeliefValidated: 1
- BudgetPartitionUpdated: 31
- EvidenceMatrixBuilt: 31
- FeedbackReceived: 21
- FinalReportGenerated: 1
- GraphInitialized: 1
- IdentityMismatchAlert: 2
- IterationEnded: 20
- IterationStarted: 20
- ProbeExecuted: 31
- ProbeProposed: 33
- ProbeSanityChecked: 33
- PromptRegistrySnapshot: 1
- RepoMetadataDetected: 1
- RepoPrepared: 1
- SafeRevisionChecked: 20
- ShadowGraphProjected: 20
- SignalQualityLabeled: 52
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
    "AuditCompleted": 39,
    "AuditRequested": 39,
    "BeliefCommitted": 13,
    "BeliefRetired": 13,
    "BeliefRevised": 21,
    "BeliefValidated": 1,
    "BudgetPartitionUpdated": 31,
    "EvidenceMatrixBuilt": 31,
    "FeedbackReceived": 21,
    "FinalReportGenerated": 1,
    "GraphInitialized": 1,
    "IdentityMismatchAlert": 2,
    "IterationEnded": 20,
    "IterationStarted": 20,
    "ProbeExecuted": 31,
    "ProbeProposed": 33,
    "ProbeSanityChecked": 33,
    "PromptRegistrySnapshot": 1,
    "RepoMetadataDetected": 1,
    "RepoPrepared": 1,
    "SafeRevisionChecked": 20,
    "ShadowGraphProjected": 20,
    "SignalQualityLabeled": 52,
    "TaskFailed": 1,
    "TaskStarted": 1
  },
  "latest_arbiter_decision": {
    "basis_signals": [
      "y_17ac4b11bb3d",
      "y_4e76659f9c65",
      "y_4c5d425fad10",
      "y_e06f3cb51b6b"
    ],
    "conflicts": {
      "b_09b7fd139c5e": 2.0,
      "b_10b17415c318": 3.0,
      "b_1a81b1b894f5": 1.5,
      "b_246414a1a74f": 2.0,
      "b_460794b14f54": 2.0,
      "b_5d0aeef35bf5": 2.0,
      "b_7fa5973bd0c0": 2.0,
      "b_b1a305d5ff61": 2.0,
      "b_b331a6dccc7e": 2.0,
      "b_cea1a45d7278": 2.0,
      "b_e5e4034040d3": 2.0,
      "b_efebdc4552f9": 2.0,
      "b_f179dbe660f3": 3.0
    },
    "decision": "request_probe",
    "decision_id": "decision_00041",
    "entropy": 2.5574994025483497,
    "ranked_beliefs": [
      {
        "belief_id": "b_1a81b1b894f5",
        "probability": 0.15881397416299547,
        "score": 3.75
      },
      {
        "belief_id": "b_7fa5973bd0c0",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_cea1a45d7278",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_5d0aeef35bf5",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_efebdc4552f9",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_09b7fd139c5e",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_e5e4034040d3",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_b331a6dccc7e",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_460794b14f54",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_b1a305d5ff61",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_246414a1a74f",
        "probability": 0.07501840950247475,
        "score": 3.0
      },
      {
        "belief_id": "b_f179dbe660f3",
        "probability": 0.045500965406128496,
        "score": 2.5
      },
      {
        "belief_id": "b_10b17415c318",
        "probability": 0.045500965406128496,
        "score": 2.5
      }
    ],
    "safe_revision_required": false,
    "scores": {
      "b_09b7fd139c5e": 3.0,
      "b_10b17415c318": 2.5,
      "b_1a81b1b894f5": 3.75,
      "b_246414a1a74f": 3.0,
      "b_460794b14f54": 3.0,
      "b_5d0aeef35bf5": 3.0,
      "b_7fa5973bd0c0": 3.0,
      "b_b1a305d5ff61": 3.0,
      "b_b331a6dccc7e": 3.0,
      "b_cea1a45d7278": 3.0,
      "b_e5e4034040d3": 3.0,
      "b_efebdc4552f9": 3.0,
      "b_f179dbe660f3": 2.5
    },
    "target_beliefs": [
      "b_f179dbe660f3"
    ]
  },
  "latest_safe_revision": {
    "breakdowns": [],
    "is_safe": true,
    "stale_actions": [],
    "status": "not_applicable",
    "target_beliefs": [
      "b_f179dbe660f3"
    ]
  },
  "probe_rejection_reasons": [
    "invalid_signature: inject_empty_dimension requires operator-specific runtime type",
    "invalid_signature: inject_singleton_dimension requires operator-specific runtime type"
  ],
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
  "wall_clock_time": 147.3997118473053,
  "wasted_retry_ratio": 1.0
}
```

## Reproducibility

- events: `/Users/a/code/BAGEL/runs/run_0cd73fb1d16b/events.sqlite`
- workspace initial commit: `0c0ad7e9deb128f4253dc337813ef92106d71322`
- task hash: `cfd00bbaf591165e1b6296dd2f98feda9df016ca974105888379dc930db86183`
- graph versions: 272
