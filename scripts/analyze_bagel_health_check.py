#!/usr/bin/env python3
"""BAGEL mechanism health-check report for SWE-bench scaffold runs.

This script diagnoses whether BAGEL's recovery loop is acting as a meaningful
intervention mechanism instead of only reporting end-to-end resolve rates.

Input layout:
  <provider_root>/
    phase_a_official/preds.json                      (optional baseline patches)
    phase_b_<variant>/predictions_task_records.jsonl (required for each variant)

Example:
  python scripts/analyze_bagel_health_check.py \
    --provider-root runs/swebench_phase_ab_10task/minimax
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        rows.append(json.loads(text))
    return rows


def _safe_div(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def _mean(values: list[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def _patch_touched_files(patch_text: str) -> set[str]:
    files: set[str] = set()
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            files.add(line[len("+++ b/"):].strip())
    return files


def _patch_digest(patch_text: str) -> str:
    return hashlib.sha256((patch_text or "").encode("utf-8")).hexdigest()


@dataclass
class VariantSummary:
    name: str
    total: int
    submitted: int
    limits_exceeded: int
    api_errors: int
    nonempty_patch: int
    activation_mean: float
    invalid_share: float
    missing_share: float
    revisions_mean: float
    corrections_mean: float
    gate_blocks_mean: float
    gate_blocks_per_correction: float
    max_gate_blocks: float
    max_gate_blocks_per_correction: float
    rollback_mean: float
    correction_coverage: float


def _collect_variant_summary(variant_name: str, rows: list[dict[str, Any]]) -> VariantSummary:
    total = len(rows)
    submitted = sum(1 for row in rows if row.get("exit_status") == "Submitted")
    limits_exceeded = sum(1 for row in rows if row.get("exit_status") == "LimitsExceeded")
    api_errors = sum(1 for row in rows if "API" in str(row.get("exit_status", "")))
    nonempty_patch = sum(1 for row in rows if int(row.get("patch_chars", 0) or 0) > 0)

    activation_values: list[float] = []
    invalid_counts: list[int] = []
    missing_counts: list[int] = []
    attempted_counts: list[int] = []
    revisions: list[float] = []
    corrections: list[float] = []
    gate_blocks: list[float] = []
    rollbacks: list[float] = []

    for row in rows:
        bagel = row.get("bagel") or {}
        stats = bagel.get("belief_extraction_stats") or {}
        attempted = sum(int(stats.get(k, 0) or 0) for k in ("ok", "action_derived", "invalid", "missing", "model_extraction_failed"))
        if attempted:
            attempted_counts.append(attempted)
            invalid_counts.append(int(stats.get("invalid", 0) or 0))
            missing_counts.append(int(stats.get("missing", 0) or 0))
            activation_values.append(float(bagel.get("belief_activation_rate", 0.0) or 0.0))
        revisions.append(float(bagel.get("revision_decision_count", 0) or 0))
        corrections.append(float(bagel.get("correction_feedback_count", 0) or 0))
        gate_blocks.append(float(bagel.get("validation_gate_block_count", 0) or 0))
        rollbacks.append(float(bagel.get("controlled_rollback_count", 0) or 0))

    total_attempted = sum(attempted_counts)
    invalid_share = _safe_div(sum(invalid_counts), total_attempted)
    missing_share = _safe_div(sum(missing_counts), total_attempted)
    correction_rows = [c for c in corrections if c > 0]
    gate_per_correction_rows = []
    for idx, c in enumerate(corrections):
        if c > 0:
            gate_per_correction_rows.append(gate_blocks[idx] / c)

    return VariantSummary(
        name=variant_name,
        total=total,
        submitted=submitted,
        limits_exceeded=limits_exceeded,
        api_errors=api_errors,
        nonempty_patch=nonempty_patch,
        activation_mean=_mean(activation_values),
        invalid_share=invalid_share,
        missing_share=missing_share,
        revisions_mean=_mean(revisions),
        corrections_mean=_mean(corrections),
        gate_blocks_mean=_mean(gate_blocks),
        gate_blocks_per_correction=_mean(gate_per_correction_rows),
        max_gate_blocks=max(gate_blocks) if gate_blocks else 0.0,
        max_gate_blocks_per_correction=max(gate_per_correction_rows) if gate_per_correction_rows else 0.0,
        rollback_mean=_mean(rollbacks),
        correction_coverage=_safe_div(len(correction_rows), total),
    )


def _load_phase_a_patches(provider_root: Path) -> dict[str, str]:
    preds_path = provider_root / "phase_a_official" / "preds.json"
    if not preds_path.exists():
        return {}
    preds = _read_json(preds_path)
    return {
        instance_id: str(payload.get("model_patch", "") or "")
        for instance_id, payload in preds.items()
    }


def _pairwise_sensitivity(
    full_rows: list[dict[str, Any]],
    other_rows: list[dict[str, Any]],
) -> dict[str, float]:
    full_map = {row["instance_id"]: row for row in full_rows}
    other_map = {row["instance_id"]: row for row in other_rows}
    shared = sorted(set(full_map) & set(other_map))

    comparable = 0
    patch_changed = 0
    touched_scope_changed = 0

    for instance_id in shared:
        left = full_map[instance_id]
        right = other_map[instance_id]
        if left.get("exit_status") != "Submitted" or right.get("exit_status") != "Submitted":
            continue
        if int(left.get("patch_chars", 0) or 0) <= 0 or int(right.get("patch_chars", 0) or 0) <= 0:
            continue
        comparable += 1
        left_patch = str(left.get("model_patch", "") or "")
        right_patch = str(right.get("model_patch", "") or "")
        if _patch_digest(left_patch) != _patch_digest(right_patch):
            patch_changed += 1
        if _patch_touched_files(left_patch) != _patch_touched_files(right_patch):
            touched_scope_changed += 1

    return {
        "comparable_tasks": float(comparable),
        "action_sensitivity_rate": _safe_div(patch_changed, comparable),
        "targeted_diff_change_rate": _safe_div(touched_scope_changed, comparable),
    }


def _phase_a_alignment(
    variant_rows: list[dict[str, Any]],
    phase_a_patches: dict[str, str],
) -> dict[str, float]:
    comparable = 0
    same_patch = 0
    for row in variant_rows:
        instance_id = row.get("instance_id")
        if not instance_id or instance_id not in phase_a_patches:
            continue
        if row.get("exit_status") != "Submitted":
            continue
        if int(row.get("patch_chars", 0) or 0) <= 0:
            continue
        comparable += 1
        if _patch_digest(str(row.get("model_patch", "") or "")) == _patch_digest(phase_a_patches[instance_id]):
            same_patch += 1
    return {
        "baseline_patch_alignment_rate": _safe_div(same_patch, comparable),
        "comparable_tasks": float(comparable),
    }


def _verdict_from_summary(
    full_summary: VariantSummary | None,
    sensitivity_by_variant: dict[str, dict[str, float]],
) -> list[str]:
    lines: list[str] = []
    if full_summary is None:
        return ["No `full` variant found; cannot produce mechanism verdict."]

    # Q1: belief quality / activation
    if full_summary.activation_mean < 0.80 or full_summary.invalid_share > 0.20:
        lines.append("Q1 Belief quality: weak (activation or validity too low).")
    else:
        lines.append("Q1 Belief quality: acceptable.")

    # Q2/Q3: belief influence & controlled behavior changes via ablation sensitivity
    sensitivity_values = [
        pair["action_sensitivity_rate"]
        for name, pair in sensitivity_by_variant.items()
        if name != "full" and pair["comparable_tasks"] > 0
    ]
    mean_sensitivity = _mean(sensitivity_values)
    if mean_sensitivity < 0.30:
        lines.append("Q2/Q3 Belief->action influence: weak (ablation-induced patch sensitivity < 0.30).")
    else:
        lines.append("Q2/Q3 Belief->action influence: visible.")

    # Q4/Q5: feedback-to-improvement proxy via correction/gate efficiency
    if (
        full_summary.corrections_mean > 0
        and (
            full_summary.max_gate_blocks_per_correction > 5.0
            or full_summary.max_gate_blocks >= 20.0
        )
    ):
        lines.append("Q4/Q5 Recovery efficiency risk: high (validation gate blocks dominate corrections).")
    else:
        lines.append("Q4/Q5 Recovery efficiency: acceptable under current signal.")
    return lines


def _discover_variant_files(provider_root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for child in sorted(provider_root.glob("phase_b_*")):
        record_path = child / "predictions_task_records.jsonl"
        if not record_path.exists():
            continue
        variant = child.name.removeprefix("phase_b_")
        files[variant] = record_path
    return files


def build_report(provider_root: Path) -> dict[str, Any]:
    variant_files = _discover_variant_files(provider_root)
    if not variant_files:
        raise FileNotFoundError(f"No phase_b_* task records found under {provider_root}")

    by_variant_rows = {name: _read_jsonl(path) for name, path in variant_files.items()}
    phase_a_patches = _load_phase_a_patches(provider_root)

    summaries = {
        name: _collect_variant_summary(name, rows)
        for name, rows in by_variant_rows.items()
    }
    full_rows = by_variant_rows.get("full", [])
    sensitivity = {}
    for name, rows in by_variant_rows.items():
        if name == "full":
            continue
        sensitivity[name] = _pairwise_sensitivity(full_rows, rows)

    baseline_alignment = {
        name: _phase_a_alignment(rows, phase_a_patches)
        for name, rows in by_variant_rows.items()
        if phase_a_patches
    }

    full_summary = summaries.get("full")
    verdict = _verdict_from_summary(full_summary, sensitivity)

    return {
        "provider_root": str(provider_root),
        "variants": {
            name: {
                "total_tasks": summary.total,
                "submitted": summary.submitted,
                "submitted_rate": _safe_div(summary.submitted, summary.total),
                "nonempty_patch_rate": _safe_div(summary.nonempty_patch, summary.total),
                "limits_exceeded_rate": _safe_div(summary.limits_exceeded, summary.total),
                "api_error_rate": _safe_div(summary.api_errors, summary.total),
                "belief_activation_rate_mean": summary.activation_mean,
                "belief_invalid_share": summary.invalid_share,
                "belief_missing_share": summary.missing_share,
                "revision_decision_mean": summary.revisions_mean,
                "correction_feedback_mean": summary.corrections_mean,
                "correction_coverage": summary.correction_coverage,
                "validation_gate_blocks_mean": summary.gate_blocks_mean,
                "validation_gate_blocks_per_correction": summary.gate_blocks_per_correction,
                "max_validation_gate_blocks": summary.max_gate_blocks,
                "max_validation_gate_blocks_per_correction": summary.max_gate_blocks_per_correction,
                "controlled_rollback_mean": summary.rollback_mean,
            }
            for name, summary in sorted(summaries.items())
        },
        "pairwise_action_sensitivity_vs_full": sensitivity,
        "phase_a_patch_alignment": baseline_alignment,
        "diagnostic_verdict": verdict,
    }


def _print_markdown(report: dict[str, Any]) -> None:
    print(f"# BAGEL Health Check\n")
    print(f"- Provider root: `{report['provider_root']}`")
    print()
    print("## Variant Summary")
    print("| Variant | Submitted | Nonempty Patch | Activation | Invalid | Revisions | Corrections | Gate/corr(mean/max) |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for name, payload in report["variants"].items():
        print(
            f"| {name} | "
            f"{payload['submitted_rate']:.1%} | "
            f"{payload['nonempty_patch_rate']:.1%} | "
            f"{payload['belief_activation_rate_mean']:.2f} | "
            f"{payload['belief_invalid_share']:.1%} | "
            f"{payload['revision_decision_mean']:.2f} | "
            f"{payload['correction_feedback_mean']:.2f} | "
            f"{payload['validation_gate_blocks_per_correction']:.2f}/{payload['max_validation_gate_blocks_per_correction']:.2f} |"
        )
    print()
    print("## Action Sensitivity (vs full)")
    print("| Variant | Comparable Tasks | Action Sensitivity | Targeted Diff Change |")
    print("| --- | ---: | ---: | ---: |")
    for name, payload in sorted(report["pairwise_action_sensitivity_vs_full"].items()):
        print(
            f"| {name} | "
            f"{int(payload['comparable_tasks'])} | "
            f"{payload['action_sensitivity_rate']:.1%} | "
            f"{payload['targeted_diff_change_rate']:.1%} |"
        )
    if report["phase_a_patch_alignment"]:
        print()
        print("## Phase-A Patch Alignment")
        print("| Variant | Comparable Tasks | Alignment with Phase A |")
        print("| --- | ---: | ---: |")
        for name, payload in sorted(report["phase_a_patch_alignment"].items()):
            print(
                f"| {name} | "
                f"{int(payload['comparable_tasks'])} | "
                f"{payload['baseline_patch_alignment_rate']:.1%} |"
            )
    print()
    print("## Verdict")
    for line in report["diagnostic_verdict"]:
        print(f"- {line}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze BAGEL mechanism health from SWE-bench Phase B task records.")
    parser.add_argument(
        "--provider-root",
        type=Path,
        required=True,
        help="Directory containing phase_b_* folders and optional phase_a_official/preds.json.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional output JSON path for machine-readable report.",
    )
    args = parser.parse_args()

    report = build_report(args.provider_root)
    _print_markdown(report)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nSaved JSON report: {args.json_out}")


if __name__ == "__main__":
    main()
