from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from bagel.config.loader import BagelConfig
    from bagel.event_store.sqlite_store import SQLiteEventStore
    from bagel.graph.fig_store import FIGStore
    from bagel.schemas.feedback import FeedbackNode
    from bagel.schemas.task import CodingTask
    from bagel.runtime_budget import TokenBudgetPartition

import json

from bagel.arbiter.feedback_shift import estimate_discrete_tvd, estimate_improve, estimate_interventional_feedback_shift
from bagel.schemas.base import EventType


class MetricsMixin:
    def _compute_omitted_belief_metrics(self, fig: FIGStore, success: bool) -> dict[str, float]:
        """Compute precision and recall for omitted belief detection.

        An omitted belief is an assumption the system should have had but didn't
        commit explicitly. We measure:
        - precision: of the beliefs that were challenged/failed, how many had
          necessity_candidates identifying the gap?
        - recall: of all necessity_candidates flagged during attribution cycles,
          how many were actually relevant (the belief they flagged was challenged)?
        """
        beliefs = []
        for _, data in fig.graph.nodes(data=True):
            if data.get("node_type") == "belief":
                beliefs.append(data.get("payload", {}))

        if not beliefs:
            return {"omitted_belief_precision": 1.0, "omitted_belief_recall": 1.0}

        challenged = [b for b in beliefs if b.get("lifecycle_state") in {"challenged", "stale", "noise_disturbance"}]
        total_candidates = sum(len(b.get("dependencies", [])) for b in beliefs if b.get("responsibility") == "assumed_context")
        detected = sum(1 for b in challenged if b.get("responsibility") == "assumed_context")

        precision = detected / max(1, len(challenged)) if challenged else 1.0
        recall = detected / max(1, total_candidates) if total_candidates else 1.0

        return {"omitted_belief_precision": round(precision, 4), "omitted_belief_recall": round(recall, 4)}

    def _compute_attribution_success_metrics(
        self,
        task: CodingTask,
        fig: FIGStore,
        store: SQLiteEventStore,
        run_id: str,
    ) -> dict[str, Any]:
        expected = str(task.metadata.get("expected_faulty_belief", "") or task.metadata.get("expected_faulty_belief_id", "")).strip()
        if not expected:
            return {
                "attribution_top1_hit": None,
                "precision_at_1": None,
                "recall_at_1": None,
                "mean_faulty_rank": None,
            }
        expected_tokens = {
            token.lower()
            for token in expected.replace("::", " ").replace("/", " ").replace("_", " ").split()
            if len(token) >= 4
        }
        family = str(task.metadata.get("mechanism_family", "")).lower()
        family_tokens = {
            token for token in family.replace("_", " ").split() if len(token) >= 4
        }
        if family == "shape_broadcasting":
            family_tokens |= {"shape", "broadcast", "batch", "row", "singleton", "empty"}
        elif family == "dtype_promotion":
            family_tokens |= {"dtype", "promotion", "float", "integer", "precision"}
        elif family == "api_contract":
            family_tokens |= {"contract", "api", "return", "schema"}
        expected_tokens |= family_tokens
        events = store.list_events(run_id)
        decisions = [event.payload for event in events if event.event_type == "ArbiterDecisionMade"]
        if not decisions:
            return {
                "attribution_top1_hit": 0.0,
                "precision_at_1": 0.0,
                "recall_at_1": 0.0,
                "mean_faulty_rank": None,
            }
        ranked = decisions[-1].get("ranked_beliefs", [])
        # Limit belief search to the affected subgraph for more accurate attribution metrics
        affected = fig.affected_subgraph(expected)
        belief_payloads: dict[str, dict[str, Any]] = {}
        for node_id in affected.nodes:
            data = affected.nodes[node_id]
            if data.get("node_type") == "belief":
                bid = data.get("payload", {}).get("belief_id")
                if bid:
                    belief_payloads[bid] = data.get("payload", {})
        if not belief_payloads:
            # Fall back to full graph if affected_subgraph is empty
            belief_payloads = {
                data.get("payload", {}).get("belief_id"): data.get("payload", {})
                for _, data in fig.graph.nodes(data=True)
                if data.get("node_type") == "belief"
            }
        matching_rank: int | None = None
        for index, row in enumerate(ranked, start=1):
            belief_id = row.get("belief_id")
            payload = belief_payloads.get(belief_id, {})
            haystack = " ".join(
                str(payload.get(key, ""))
                for key in ("belief_id", "claim", "belief_type", "responsibility")
            ).lower()
            if belief_id == expected or (expected_tokens and any(token in haystack for token in expected_tokens)):
                matching_rank = index
                break
        top1 = 1.0 if matching_rank == 1 else 0.0
        return {
            "attribution_top1_hit": top1,
            "precision_at_1": top1,
            "recall_at_1": top1,
            "mean_faulty_rank": float(matching_rank) if matching_rank is not None else None,
        }

    def _record_feedback_shift_metric(
        self,
        store: SQLiteEventStore,
        run_id: str,
        task: CodingTask,
        fig: FIGStore,
        metrics: dict[str, Any],
        before: FeedbackNode,
        after: FeedbackNode,
    ) -> None:
        ifs = estimate_interventional_feedback_shift([before], [after])
        tvd = estimate_discrete_tvd([before], [after])
        improve = estimate_improve([before], [after])
        metrics["interventional_feedback_shift"] = max(metrics.get("interventional_feedback_shift", 0.0), ifs)
        metrics["feedback_tvd"] = max(metrics.get("feedback_tvd", 0.0), tvd)
        metrics["improve_score"] = max(metrics.get("improve_score", -1.0), improve)
        if improve > self.config.revision.theta_regression:
            metrics["improve_positive_rate"] = 1.0
        self._event(
            store,
            run_id,
            task.task_id,
            fig,
            EventType.FeedbackShiftEstimated,
            {"ifs": ifs, "tvd": tvd, "improve": improve, "before": [before.feedback_id], "after": [after.feedback_id], "source": "repair_action"},
            actor="runtime",
        )

    def _record_model_calls(self, store: SQLiteEventStore, run_id: str, task_id: str, fig: FIGStore, actor: str, executor: Any = None) -> None:
        if executor is None:
            executor = self.executor
        popper = getattr(executor, "pop_model_responses", None)
        if popper is None:
            return
        for response in popper():
            payload = response.model_dump(mode="json", exclude={"raw_text", "parsed"})
            payload["parsed_keys"] = sorted(response.parsed.keys())
            run_dir = self.config.runtime.runs_dir / run_id
            call_id = len(list((run_dir / "model_outputs").glob("model_call_*.json"))) + 1
            (run_dir / "prompts").mkdir(parents=True, exist_ok=True)
            (run_dir / "model_outputs").mkdir(parents=True, exist_ok=True)
            (run_dir / "prompts" / f"model_call_{call_id:05d}.json").write_text(response.prompt_text, encoding="utf-8")
            (run_dir / "model_outputs" / f"model_call_{call_id:05d}.json").write_text(response.raw_text, encoding="utf-8")
            self._model_token_total += response.token_in + response.token_out
            self._model_token_in += response.token_in
            self._model_token_out += response.token_out
            self._model_cache_creation += getattr(response, "cache_creation_input_tokens", 0) or 0
            self._model_cache_read += getattr(response, "cache_read_input_tokens", 0) or 0
            self._model_cost_total += response.cost_usd
            self.budget.record(response.role, response.token_in + response.token_out)
            self._event(store, run_id, task_id, fig, EventType.ModelCallRecorded, payload, actor=actor)
        self._event(store, run_id, task_id, fig, EventType.BudgetPartitionUpdated, self.budget.snapshot(), actor="runtime")
