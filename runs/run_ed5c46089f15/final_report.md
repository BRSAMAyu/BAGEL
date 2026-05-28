# BAGEL Run Report: run_ed5c46089f15

## Task Summary

- run_id: `run_ed5c46089f15`
- task_id: `shape_broadcasting_002`
- name: Mechanism Dev v2: shape_broadcasting 002
- result: FAILURE
- duration: 19.16s
- iterations: 20

## Patch Diff

```diff
diff --git a/bagel_target.py b/bagel_target.py
index 7f9f51f..fb27d04 100644
--- a/bagel_target.py
+++ b/bagel_target.py
@@ -1,2 +1,2 @@
 def target(batch):
-    return [row[0] + row[1] for row in batch]
+    return [sum(row[:2]) for row in batch if row]

```

## Belief Timeline

- [BeliefCommitted] `b_a224d4e7e6ff` (nominal): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefCommitted] `b_415ca6fe035e` (nominal): Python 3.11+ standard library is available in the execution environment.
- [BeliefCommitted] `b_932aad4a3bed` (nominal): numpy is available and importable in the execution environment.
- [BeliefCommitted] `b_93bad796146c` (nominal): The root cause may involve implicit broadcasting rules that differ from the deve
- [BeliefValidated] `b_a224d4e7e6ff` (): 
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefStaled] `b_a224d4e7e6ff` (stale): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_a224d4e7e6ff` (retired): The failure is likely caused by a local implementation invariant that can be fal
- [BeliefRetired] `b_415ca6fe035e` (retired): Python 3.11+ standard library is available in the execution environment.
- [BeliefRetired] `b_932aad4a3bed` (retired): numpy is available and importable in the execution environment.
- [BeliefRetired] `b_93bad796146c` (retired): The root cause may involve implicit broadcasting rules that differ from the deve

## Failure Timeline

- [FeedbackReceived] `y_31bcb2fa6ebd`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_3af2e71b05d8`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_6001040e204a`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_95be73404de2`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_dc95b7746e99`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_089080bead4c`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_a3c3a24363ac`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_9a690e7c8657`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_b1bbd48b93fd`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_a8092d3916ff`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_8ca414dbcc32`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_ecd0ed06a556`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_385836e18587`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_afec3fb33dc1`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_692570aa2a97`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_8848db5fb6de`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_f617e814fcaa`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_7c2a2cca8519`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_65d82e314310`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_673200f283b0`: result=failed, .F                                                                       [100%]

- [FeedbackReceived] `y_89843256b7d9`: result=failed, .F                                                                       [100%]

- [TaskFailed] ``: result=, 

## Evidence Matrix

- Matrix `m_acea5a0ccd92` built at graph v9
- Matrix `m_bb160b0f7c50` built at graph v18
- Matrix `m_97c6192a5b51` built at graph v29
- Matrix `m_1a336c053722` built at graph v42
- Matrix `m_c5a05b7245a0` built at graph v57
- Matrix `m_84209ab39bb4` built at graph v74
- Matrix `m_2f8304537d96` built at graph v93
- Matrix `m_643e4355d309` built at graph v114
- Matrix `m_2993fa569a8a` built at graph v137
- Matrix `m_8cc5ad844fbf` built at graph v162
- Matrix `m_98b3e7a7e266` built at graph v189
- Matrix `m_8ddc6817b714` built at graph v218
- Matrix `m_63c804e610f3` built at graph v249
- Matrix `m_9d325ba0617d` built at graph v282
- Matrix `m_60293fbdc70f` built at graph v317
- Matrix `m_4bcfae2e0949` built at graph v354
- Matrix `m_c2fae54c8474` built at graph v393
- Matrix `m_7fa61e7628b2` built at graph v434
- Matrix `m_97873b2a8d64` built at graph v477
- Matrix `m_c73f189d0a79` built at graph v522

## Probe Results


## Arbiter Decisions

- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']
- decision=revise_belief, entropy=-0.000, targets=['b_a224d4e7e6ff']

## Safe Revision

- [SafeRevisionChecked] is_safe=False, stale_actions=['a_71442e6903f6']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_4c4b79891609', 'a_71442e6903f6']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_4c4b79891609', 'a_71442e6903f6', 'a_a961e9dd316e']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_d169e1496746', 'a_4c4b79891609', 'a_71442e6903f6', 'a_a961e9dd316e']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_d169e1496746', 'a_4c4b79891609', 'a_71442e6903f6', 'a_d3ba038b3edd', 'a_a961e9dd316e']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_d169e1496746', 'a_4c4b79891609', 'a_71442e6903f6', 'a_d3ba038b3edd', 'a_a961e9dd316e', 'a_0de2d7a952cc']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_d169e1496746', 'a_4c4b79891609', 'a_71442e6903f6', 'a_674652d3a2a2', 'a_d3ba038b3edd', 'a_a961e9dd316e', 'a_0de2d7a952cc']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_d169e1496746', 'a_4c4b79891609', 'a_71442e6903f6', 'a_674652d3a2a2', 'a_d3ba038b3edd', 'a_a961e9dd316e', 'a_0de2d7a952cc']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_d169e1496746', 'a_4c4b79891609', 'a_71442e6903f6', 'a_410ea14c9cac', 'a_674652d3a2a2', 'a_d3ba038b3edd', 'a_a961e9dd316e', 'a_0de2d7a952cc']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_d169e1496746', 'a_a961e9dd316e', 'a_4c4b79891609', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_d169e1496746', 'a_a961e9dd316e', 'a_4c4b79891609', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_d169e1496746', 'a_a961e9dd316e', 'a_4c4b79891609', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_d169e1496746', 'a_1da9f297bac0', 'a_a961e9dd316e', 'a_4c4b79891609', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_d169e1496746', 'a_1da9f297bac0', 'a_a961e9dd316e', 'a_0007e21fd043', 'a_4c4b79891609', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_d169e1496746', 'a_1da9f297bac0', 'a_a961e9dd316e', 'a_0007e21fd043', 'a_4c4b79891609', 'a_9a3866500ad4', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_06aefc516bf6', 'a_d169e1496746', 'a_1da9f297bac0', 'a_a961e9dd316e', 'a_0007e21fd043', 'a_4c4b79891609', 'a_9a3866500ad4', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_06aefc516bf6', 'a_d169e1496746', 'a_1da9f297bac0', 'a_a961e9dd316e', 'a_0007e21fd043', 'a_1ff53ca9e078', 'a_4c4b79891609', 'a_9a3866500ad4', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_651ef5507de8', 'a_06aefc516bf6', 'a_d169e1496746', 'a_1da9f297bac0', 'a_a961e9dd316e', 'a_0007e21fd043', 'a_1ff53ca9e078', 'a_4c4b79891609', 'a_9a3866500ad4', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_f93a2c522888', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_651ef5507de8', 'a_06aefc516bf6', 'a_d169e1496746', 'a_1da9f297bac0', 'a_a961e9dd316e', 'a_0007e21fd043', 'a_1ff53ca9e078', 'a_4c4b79891609', 'a_9a3866500ad4', 'a_d3ba038b3edd']
- [SafeRevisionChecked] is_safe=False, stale_actions=['a_67b4760ee78a', 'a_71442e6903f6', 'a_6d646f3e8b47', 'a_0de2d7a952cc', 'a_f93a2c522888', 'a_410ea14c9cac', 'a_57dd365fc4d2', 'a_674652d3a2a2', 'a_a38a53537cb9', 'a_651ef5507de8', 'a_04cce5fc616b', 'a_06aefc516bf6', 'a_d169e1496746', 'a_1da9f297bac0', 'a_a961e9dd316e', 'a_0007e21fd043', 'a_1ff53ca9e078', 'a_4c4b79891609', 'a_9a3866500ad4', 'a_d3ba038b3edd']

## Causal Diagnostics

The run did not produce a passing patch. BAGEL is degrading gracefully by preserving a causal diagnostic trace: inspect challenged/stale beliefs, probe rejection reasons, and the latest arbiter target `b_a224d4e7e6ff` before manual handoff.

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
- ActionProposed: 1
- ActionRegenerated: 230
- ArbiterDecisionMade: 20
- AttributionCycleStarted: 20
- AuditCompleted: 21
- AuditRequested: 21
- AutomaticRollbackExecuted: 20
- BeliefCommitted: 4
- BeliefRetired: 4
- BeliefStaled: 20
- BeliefValidated: 1
- BudgetPartitionUpdated: 40
- EvidenceMatrixBuilt: 20
- FeedbackReceived: 21
- FinalReportGenerated: 1
- GraphInitialized: 1
- IterationEnded: 20
- IterationStarted: 20
- PromptRegistrySnapshot: 1
- RepoMetadataDetected: 1
- RepoPrepared: 1
- SafeRevisionChecked: 20
- ShadowGraphProjected: 20
- ShadowWorkspaceCreated: 210
- SignalQualityLabeled: 21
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
    "ActionProposed": 1,
    "ActionRegenerated": 230,
    "ArbiterDecisionMade": 20,
    "AttributionCycleStarted": 20,
    "AuditCompleted": 21,
    "AuditRequested": 21,
    "AutomaticRollbackExecuted": 20,
    "BeliefCommitted": 4,
    "BeliefRetired": 4,
    "BeliefStaled": 20,
    "BeliefValidated": 1,
    "BudgetPartitionUpdated": 40,
    "EvidenceMatrixBuilt": 20,
    "FeedbackReceived": 21,
    "FinalReportGenerated": 1,
    "GraphInitialized": 1,
    "IterationEnded": 20,
    "IterationStarted": 20,
    "PromptRegistrySnapshot": 1,
    "RepoMetadataDetected": 1,
    "RepoPrepared": 1,
    "SafeRevisionChecked": 20,
    "ShadowGraphProjected": 20,
    "ShadowWorkspaceCreated": 210,
    "SignalQualityLabeled": 21,
    "TaskFailed": 1,
    "TaskStarted": 1
  },
  "latest_arbiter_decision": {
    "basis_signals": [
      "y_673200f283b0"
    ],
    "conflicts": {
      "b_415ca6fe035e": 0.0,
      "b_932aad4a3bed": 0.0,
      "b_93bad796146c": 0.0,
      "b_a224d4e7e6ff": 0.0
    },
    "decision": "revise_belief",
    "decision_id": "d_1b4113377999",
    "entropy": -0.0,
    "ranked_beliefs": [
      {
        "belief_id": "b_a224d4e7e6ff",
        "probability": 0.7597642968018763,
        "score": 2.25
      },
      {
        "belief_id": "b_415ca6fe035e",
        "probability": 0.08007856773270791,
        "score": 0.0
      },
      {
        "belief_id": "b_932aad4a3bed",
        "probability": 0.08007856773270791,
        "score": 0.0
      },
      {
        "belief_id": "b_93bad796146c",
        "probability": 0.08007856773270791,
        "score": 0.0
      }
    ],
    "safe_revision_required": true,
    "scores": {
      "b_415ca6fe035e": 0.0,
      "b_932aad4a3bed": 0.0,
      "b_93bad796146c": 0.0,
      "b_a224d4e7e6ff": 2.25
    },
    "target_beliefs": [
      "b_a224d4e7e6ff"
    ]
  },
  "latest_safe_revision": {
    "breakdowns": [
      {
        "affected_actions": [
          "a_67b4760ee78a",
          "a_71442e6903f6",
          "a_6d646f3e8b47",
          "a_0de2d7a952cc",
          "a_f93a2c522888",
          "a_410ea14c9cac",
          "a_57dd365fc4d2",
          "a_674652d3a2a2",
          "a_a38a53537cb9",
          "a_651ef5507de8",
          "a_04cce5fc616b",
          "a_06aefc516bf6",
          "a_d169e1496746",
          "a_1da9f297bac0",
          "a_a961e9dd316e",
          "a_0007e21fd043",
          "a_1ff53ca9e078",
          "a_4c4b79891609",
          "a_9a3866500ad4",
          "a_d3ba038b3edd"
        ],
        "affected_ratio": 1.0,
        "avg_downstream_coupling_score": 1.0,
        "belief_id": "b_a224d4e7e6ff",
        "cascade_risk": 1.0,
        "independent_verification_coverage": 0.0,
        "total_actions": 20
      }
    ],
    "is_safe": false,
    "stale_actions": [
      "a_67b4760ee78a",
      "a_71442e6903f6",
      "a_6d646f3e8b47",
      "a_0de2d7a952cc",
      "a_f93a2c522888",
      "a_410ea14c9cac",
      "a_57dd365fc4d2",
      "a_674652d3a2a2",
      "a_a38a53537cb9",
      "a_651ef5507de8",
      "a_04cce5fc616b",
      "a_06aefc516bf6",
      "a_d169e1496746",
      "a_1da9f297bac0",
      "a_a961e9dd316e",
      "a_0007e21fd043",
      "a_1ff53ca9e078",
      "a_4c4b79891609",
      "a_9a3866500ad4",
      "a_d3ba038b3edd"
    ],
    "status": "lazy_stale_marking",
    "target_beliefs": [
      "b_a224d4e7e6ff"
    ]
  },
  "probe_rejection_reasons": [],
  "stale_beliefs": []
}
```

## Run Completeness

- complete: True

## Cost Metrics

- tool calls: 41
- tokens: 0
- cost_usd: $0.0000
- first_pass_success: 0.0
- final_success_rate: 0.0
- recovery_after_first_failure: False
- cost_to_success: None
- wasted_retry_ratio: 1.0
```json
{
  "cascade_failure_rate": 1.0,
  "cost_to_success": null,
  "entropy_reduction": 1.0,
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
  "tool_call_count": 41,
  "valid_probe_rate": 0.0,
  "wall_clock_time": 19.159569025039673,
  "wasted_retry_ratio": 1.0
}
```

## Reproducibility

- events: `/Users/a/code/BAGEL/runs/run_ed5c46089f15/events.sqlite`
- workspace initial commit: `86308468a8b4bdc86ef22ca77ffde9574c21b6ec`
- task hash: `1cc65114d37c35159770cb00eadf730ceec46e6d862d437a6a410c226fb1269a`
- graph versions: 573
