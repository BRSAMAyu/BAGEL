"""Observability — centralized metrics collection for production monitoring.

Tracks the key metrics specified in the execution plan §6.9:
  - Model latency (p50/p95/p99)
  - Provider error rate
  - Retry count by reason
  - Fallback model rate
  - Circuit breaker open time
  - Tool success/failure rate
  - Context compaction rate
  - Token/cost per successful task
  - Harmful action prevented count
  - Run recovery success rate

All metrics are collected in-memory and can be exported for inspection.
"""
from __future__ import annotations

import math
import time
from collections import defaultdict
from dataclasses import dataclass, field
from threading import Lock
from typing import Any


@dataclass
class LatencyTracker:
    """Tracks latency percentiles for a named operation."""
    name: str
    _values: list[float] = field(default_factory=list)

    def record(self, duration_ms: float) -> None:
        self._values.append(duration_ms)

    @property
    def count(self) -> int:
        return len(self._values)

    @property
    def mean(self) -> float:
        if not self._values:
            return 0.0
        return sum(self._values) / len(self._values)

    def percentile(self, p: float) -> float:
        if not self._values:
            return 0.0
        sorted_vals = sorted(self._values)
        idx = min(int(math.ceil(p / 100 * len(sorted_vals))) - 1, len(sorted_vals) - 1)
        return sorted_vals[max(0, idx)]

    @property
    def p50(self) -> float:
        return self.percentile(50)

    @property
    def p95(self) -> float:
        return self.percentile(95)

    @property
    def p99(self) -> float:
        return self.percentile(99)


@dataclass
class CounterMetric:
    """A simple counter with labels."""
    _counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def inc(self, label: str = "total") -> None:
        self._counts[label] += 1

    def get(self, label: str = "total") -> int:
        return self._counts.get(label, 0)

    @property
    def total(self) -> int:
        return sum(self._counts.values())

    @property
    def labels(self) -> dict[str, int]:
        return dict(self._counts)


class MetricsCollector:
    """Centralized metrics collector for BAGEL runtime observability.

    Thread-safe. All operations are protected by a lock.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._model_latency: dict[str, LatencyTracker] = {}
        self._tool_latency: dict[str, LatencyTracker] = {}
        self._model_errors = CounterMetric()
        self._retries = CounterMetric()
        self._fallbacks = CounterMetric()
        self._tool_results = CounterMetric()
        self._compactions = CounterMetric()
        self._actions_prevented = CounterMetric()
        self._recoveries = CounterMetric()
        self._circuit_breaker_opens: list[float] = []
        self._tokens_per_task: list[int] = []
        self._cost_per_task: list[float] = []
        self._sandbox_start_times: list[float] = []
        self._start_time = time.time()

    # -- Recording methods --

    def record_model_latency(self, model: str, duration_ms: float) -> None:
        with self._lock:
            if model not in self._model_latency:
                self._model_latency[model] = LatencyTracker(f"model/{model}")
            self._model_latency[model].record(duration_ms)

    def record_model_error(self, provider: str = "unknown") -> None:
        with self._lock:
            self._model_errors.inc(provider)

    def record_retry(self, reason: str = "unknown") -> None:
        with self._lock:
            self._retries.inc(reason)

    def record_fallback(self, from_model: str, to_model: str) -> None:
        with self._lock:
            self._fallbacks.inc(f"{from_model}->{to_model}")

    def record_circuit_breaker_open(self, provider: str) -> None:
        with self._lock:
            self._circuit_breaker_opens.append(time.time())

    def record_tool_result(self, tool: str, success: bool) -> None:
        with self._lock:
            label = f"{tool}/{'success' if success else 'failure'}"
            self._tool_results.inc(label)

    def record_compaction(self, level: str) -> None:
        with self._lock:
            self._compactions.inc(level)

    def record_action_prevented(self, action_type: str) -> None:
        with self._lock:
            self._actions_prevented.inc(action_type)

    def record_recovery(self, action: str, success: bool) -> None:
        with self._lock:
            label = f"{action}/{'success' if success else 'failure'}"
            self._recoveries.inc(label)

    def record_task_completion(self, tokens: int, cost_usd: float) -> None:
        with self._lock:
            self._tokens_per_task.append(tokens)
            self._cost_per_task.append(cost_usd)

    def record_sandbox_start(self, duration_ms: float) -> None:
        with self._lock:
            self._sandbox_start_times.append(duration_ms)

    def record_tool_latency(self, tool: str, duration_ms: float) -> None:
        with self._lock:
            if tool not in self._tool_latency:
                self._tool_latency[tool] = LatencyTracker(f"tool/{tool}")
            self._tool_latency[tool].record(duration_ms)

    # -- Reporting methods --

    def get_model_latency_report(self) -> dict[str, dict[str, float]]:
        with self._lock:
            report = {}
            for model, tracker in self._model_latency.items():
                report[model] = {
                    "count": tracker.count,
                    "mean_ms": round(tracker.mean, 1),
                    "p50_ms": round(tracker.p50, 1),
                    "p95_ms": round(tracker.p95, 1),
                    "p99_ms": round(tracker.p99, 1),
                }
            return report

    def get_error_rate(self) -> dict[str, Any]:
        with self._lock:
            total_errors = self._model_errors.total
            total_latency_entries = sum(t.count for t in self._model_latency.values())
            total_calls = total_errors + total_latency_entries
            rate = total_errors / total_calls if total_calls else 0.0
            return {
                "total_errors": total_errors,
                "total_calls": total_calls,
                "error_rate": round(rate, 4),
                "by_provider": self._model_errors.labels,
            }

    def get_retry_report(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_retries": self._retries.total,
                "by_reason": self._retries.labels,
            }

    def get_fallback_report(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_fallbacks": self._fallbacks.total,
                "by_transition": self._fallbacks.labels,
            }

    def get_tool_report(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_calls": self._tool_results.total,
                "by_tool": self._tool_results.labels,
                "latency": {
                    tool: {
                        "count": t.count,
                        "mean_ms": round(t.mean, 1),
                        "p95_ms": round(t.p95, 1),
                    }
                    for tool, t in self._tool_latency.items()
                },
            }

    def get_compaction_report(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_compactions": self._compactions.total,
                "by_level": self._compactions.labels,
            }

    def get_cost_report(self) -> dict[str, Any]:
        with self._lock:
            if not self._cost_per_task:
                return {"total_cost_usd": 0.0, "avg_per_task": 0.0, "tasks": 0}
            return {
                "total_cost_usd": round(sum(self._cost_per_task), 4),
                "avg_per_task": round(sum(self._cost_per_task) / len(self._cost_per_task), 4),
                "avg_tokens_per_task": round(sum(self._tokens_per_task) / len(self._tokens_per_task)) if self._tokens_per_task else 0,
                "tasks": len(self._cost_per_task),
            }

    def get_safety_report(self) -> dict[str, Any]:
        with self._lock:
            return {
                "actions_prevented": self._actions_prevented.total,
                "by_type": self._actions_prevented.labels,
                "circuit_breaker_opens": len(self._circuit_breaker_opens),
            }

    def get_recovery_report(self) -> dict[str, Any]:
        with self._lock:
            total = self._recoveries.total
            successes = sum(v for k, v in self._recoveries.labels.items() if "/success" in k)
            return {
                "total_attempts": total,
                "successes": successes,
                "success_rate": round(successes / total, 4) if total else 0.0,
                "by_action": self._recoveries.labels,
            }

    def get_full_report(self) -> dict[str, Any]:
        """Generate a comprehensive observability report."""
        return {
            "uptime_seconds": round(time.time() - self._start_time, 1),
            "model_latency": self.get_model_latency_report(),
            "error_rate": self.get_error_rate(),
            "retries": self.get_retry_report(),
            "fallbacks": self.get_fallback_report(),
            "tools": self.get_tool_report(),
            "compaction": self.get_compaction_report(),
            "cost": self.get_cost_report(),
            "safety": self.get_safety_report(),
            "recovery": self.get_recovery_report(),
        }

    def format_report(self) -> str:
        """Format the full report as human-readable text."""
        report = self.get_full_report()
        lines = ["=== BAGEL Observability Report ===", ""]

        # Model latency
        if report["model_latency"]:
            lines.append("Model Latency:")
            for model, stats in report["model_latency"].items():
                lines.append(
                    f"  {model}: {stats['count']} calls, "
                    f"p50={stats['p50_ms']}ms, p95={stats['p95_ms']}ms, p99={stats['p99_ms']}ms"
                )
            lines.append("")

        # Error rate
        err = report["error_rate"]
        if err["total_calls"]:
            lines.append(f"Error Rate: {err['error_rate']:.1%} ({err['total_errors']}/{err['total_calls']})")
            lines.append("")

        # Retries & Fallbacks
        ret = report["retries"]
        fb = report["fallbacks"]
        if ret["total_retries"]:
            lines.append(f"Retries: {ret['total_retries']} total")
            for reason, count in ret["by_reason"].items():
                lines.append(f"  {reason}: {count}")
            lines.append("")
        if fb["total_fallbacks"]:
            lines.append(f"Fallbacks: {fb['total_fallbacks']}")
            lines.append("")

        # Tools
        tools = report["tools"]
        if tools["total_calls"]:
            lines.append(f"Tool Calls: {tools['total_calls']} total")
            lines.append("")

        # Cost
        cost = report["cost"]
        if cost["tasks"]:
            lines.append(f"Cost: ${cost['total_cost_usd']:.4f} across {cost['tasks']} tasks")
            lines.append("")

        # Safety
        safety = report["safety"]
        if safety["actions_prevented"]:
            lines.append(f"Actions Prevented: {safety['actions_prevented']}")
            lines.append("")

        # Recovery
        recovery = report["recovery"]
        if recovery["total_attempts"]:
            lines.append(f"Recovery: {recovery['success_rate']:.1%} success ({recovery['successes']}/{recovery['total_attempts']})")

        return "\n".join(lines)


# Global singleton for convenience
_collector: MetricsCollector | None = None


def get_metrics_collector() -> MetricsCollector:
    global _collector
    if _collector is None:
        _collector = MetricsCollector()
    return _collector
