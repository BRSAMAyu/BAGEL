from __future__ import annotations

import json
from pathlib import Path

from scripts.analyze_bagel_health_check import build_report


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def test_health_check_reports_variant_metrics_and_sensitivity(tmp_path: Path) -> None:
    provider_root = tmp_path / "provider"
    phase_a = provider_root / "phase_a_official"
    phase_a.mkdir(parents=True, exist_ok=True)
    (phase_a / "preds.json").write_text(
        json.dumps(
            {
                "task-1": {"model_patch": "diff --git a/a.py b/a.py\n+++ b/a.py\n"},
                "task-2": {"model_patch": "diff --git a/b.py b/b.py\n+++ b/b.py\n"},
            }
        ),
        encoding="utf-8",
    )

    full_rows = [
        {
            "instance_id": "task-1",
            "exit_status": "Submitted",
            "patch_chars": 80,
            "model_patch": "diff --git a/a.py b/a.py\n+++ b/a.py\n",
            "bagel": {
                "belief_activation_rate": 1.0,
                "belief_extraction_stats": {"action_derived": 2, "ok": 0, "invalid": 0, "missing": 0, "model_extraction_failed": 0},
                "revision_decision_count": 1,
                "correction_feedback_count": 1,
                "validation_gate_block_count": 0,
                "controlled_rollback_count": 0,
            },
        },
        {
            "instance_id": "task-2",
            "exit_status": "Submitted",
            "patch_chars": 90,
            "model_patch": "diff --git a/b.py b/b.py\n+++ b/b.py\n",
            "bagel": {
                "belief_activation_rate": 1.0,
                "belief_extraction_stats": {"action_derived": 3, "ok": 0, "invalid": 0, "missing": 0, "model_extraction_failed": 0},
                "revision_decision_count": 2,
                "correction_feedback_count": 2,
                "validation_gate_block_count": 1,
                "controlled_rollback_count": 0,
            },
        },
    ]
    no_corr_rows = [
        {
            "instance_id": "task-1",
            "exit_status": "Submitted",
            "patch_chars": 81,
            "model_patch": "diff --git a/a.py b/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a\n+b\n",
            "bagel": {
                "belief_activation_rate": 1.0,
                "belief_extraction_stats": {"action_derived": 2, "ok": 0, "invalid": 0, "missing": 0, "model_extraction_failed": 0},
                "revision_decision_count": 0,
                "correction_feedback_count": 0,
                "validation_gate_block_count": 0,
                "controlled_rollback_count": 0,
            },
        },
        {
            "instance_id": "task-2",
            "exit_status": "LimitsExceeded",
            "patch_chars": 0,
            "model_patch": "",
            "bagel": {
                "belief_activation_rate": 1.0,
                "belief_extraction_stats": {"action_derived": 1, "ok": 0, "invalid": 0, "missing": 0, "model_extraction_failed": 0},
                "revision_decision_count": 0,
                "correction_feedback_count": 0,
                "validation_gate_block_count": 0,
                "controlled_rollback_count": 0,
            },
        },
    ]

    _write_jsonl(provider_root / "phase_b_full" / "predictions_task_records.jsonl", full_rows)
    _write_jsonl(provider_root / "phase_b_no_corrective_feedback" / "predictions_task_records.jsonl", no_corr_rows)

    report = build_report(provider_root)

    assert report["variants"]["full"]["submitted_rate"] == 1.0
    assert report["variants"]["no_corrective_feedback"]["submitted_rate"] == 0.5
    assert report["pairwise_action_sensitivity_vs_full"]["no_corrective_feedback"]["comparable_tasks"] == 1.0
    assert report["pairwise_action_sensitivity_vs_full"]["no_corrective_feedback"]["action_sensitivity_rate"] == 1.0
    assert report["phase_a_patch_alignment"]["full"]["baseline_patch_alignment_rate"] == 1.0
