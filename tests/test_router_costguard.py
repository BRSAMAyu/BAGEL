"""Tests for Wave 5D: Model Router and Cost Guard."""
from __future__ import annotations

from bagel.config.loader import BagelConfig, ModelRoleConfig
from bagel.graph.fig_store import FIGStore
from bagel.models.router import HIGH_RISK_PATTERNS, ModelRouter, TaskAnalysis
from bagel.performance.cost_guard import CostAction, CostGuard
from bagel.repo.workspace import Workspace
from bagel.runtime import BagelRuntime
from bagel.schemas.task import CodingTask


# --- TaskAnalysis risk scoring ---

def test_risk_score_low():
    ta = TaskAnalysis(file_count=1, cyclomatic_complexity=2.0)
    assert ta.risk_score < 0.3


def test_risk_score_high():
    ta = TaskAnalysis(
        file_count=8,
        cyclomatic_complexity=15.0,
        touches_public_api=True,
        is_blame_hotspot=True,
        dependency_depth=8,
    )
    assert ta.risk_score > 0.7


def test_risk_score_medium():
    ta = TaskAnalysis(
        file_count=5,
        cyclomatic_complexity=10.0,
        touches_public_api=True,
        dependency_depth=3,
    )
    assert 0.3 <= ta.risk_score <= 0.7


def test_risk_score_zero():
    ta = TaskAnalysis()
    assert ta.risk_score == 0.0


def test_risk_score_clamped():
    ta = TaskAnalysis(file_count=100, cyclomatic_complexity=500.0, dependency_depth=100)
    assert ta.risk_score <= 1.0


# --- ModelRouter ---

def test_router_fast_tier():
    cfg = BagelConfig()
    router = ModelRouter(cfg)
    analysis = TaskAnalysis(file_count=1, cyclomatic_complexity=1.0)
    decision = router.route(analysis)
    assert decision.tier == "fast"
    assert decision.risk_score < 0.3


def test_router_strong_tier():
    cfg = BagelConfig()
    router = ModelRouter(cfg)
    analysis = TaskAnalysis(
        file_count=10,
        cyclomatic_complexity=18.0,
        touches_public_api=True,
        is_blame_hotspot=True,
        dependency_depth=8,
    )
    decision = router.route(analysis)
    assert decision.tier == "strong"


def test_router_hard_rule_auth():
    cfg = BagelConfig()
    router = ModelRouter(cfg)
    analysis = TaskAnalysis(
        description_keywords=["refactor", "authentication", "middleware"],
    )
    decision = router.route(analysis)
    assert decision.tier == "strong"
    assert decision.risk_score == 1.0
    assert "auth" in decision.reason.lower() or "pattern" in decision.reason.lower()


def test_router_hard_rule_payment():
    cfg = BagelConfig()
    router = ModelRouter(cfg)
    analysis = TaskAnalysis(
        file_paths=["src/payment/checkout.py"],
    )
    decision = router.route(analysis)
    assert decision.tier == "strong"


def test_router_hard_rule_not_triggered():
    cfg = BagelConfig()
    router = ModelRouter(cfg)
    analysis = TaskAnalysis(
        file_paths=["src/utils/helpers.py"],
        description_keywords=["format", "date"],
    )
    decision = router.route(analysis)
    assert decision.tier != "strong" or decision.risk_score < 1.0


def test_runtime_model_router_enters_model_config_path(tmp_path):
    cfg = BagelConfig()
    cfg.models["executor"] = ModelRoleConfig(provider="mock", enabled=True, model="fast-model")
    cfg.models["adversarial_auditor"] = ModelRoleConfig(provider="mock", enabled=True, model="strong-model")
    runtime = BagelRuntime(cfg)
    workspace = Workspace(
        root=tmp_path,
        run_dir=tmp_path,
        snapshots_dir=tmp_path,
        logs_dir=tmp_path,
        shadow_graphs_dir=tmp_path,
        sandbox_logs_dir=tmp_path,
        probe_logs_dir=tmp_path,
        artifacts_dir=tmp_path,
        graph_snapshots_dir=tmp_path,
        prompts_dir=tmp_path,
        model_outputs_dir=tmp_path,
        initial_commit="HEAD",
    )
    task = CodingTask(
        task_id="route_auth",
        name="route auth",
        repo_path=tmp_path,
        test_command="python -m pytest -q",
        description="fix authentication token bypass",
        target_files=["src/auth.py"],
    )

    selected = runtime._route_model_config("executor", task, workspace, None, FIGStore(), "run", "initial", {})

    assert selected.model == "strong-model"
    assert runtime.model_router.log.decisions[-1]["tier"] == "strong"


# --- CostGuard ---

def test_cost_guard_continue():
    guard = CostGuard(per_task_limit=5.0, daily_limit=50.0)
    guard.record(0.01, 100, "MiniMax-M2.7", "execution")
    assert guard.check() == CostAction.CONTINUE


def test_cost_guard_pause_task_limit():
    guard = CostGuard(per_task_limit=0.05, daily_limit=50.0)
    guard.record(0.06, 1000, "MiniMax-M2.7", "execution")
    assert guard.check() == CostAction.PAUSE


def test_cost_guard_pause_daily_limit():
    guard = CostGuard(per_task_limit=5.0, daily_limit=0.05)
    guard.record(0.06, 1000, "MiniMax-M2.7", "execution")
    assert guard.check() == CostAction.PAUSE


def test_cost_guard_warn_anomaly():
    guard = CostGuard(per_task_limit=10.0, daily_limit=100.0, anomaly_threshold=3.0)
    # Simulate past tasks averaging $0.10 each
    for _ in range(5):
        guard._task_history.append(0.10)
    # Current task already at $0.50 (5x average)
    guard._task_spend = 0.50
    assert guard.check() == CostAction.WARN


def test_cost_guard_report():
    guard = CostGuard()
    guard.record(0.05, 5000, "MiniMax-M2.7", "execution")
    guard.record(0.03, 3000, "glm-5.1", "audit")
    report = guard.report()
    assert report.total_cost_usd == 0.08
    assert report.total_tokens == 8000
    assert "MiniMax-M2.7" in report.by_model
    assert "glm-5.1" in report.by_model
    assert "execution" in report.by_phase


def test_cost_guard_finish_task():
    guard = CostGuard()
    guard.record(0.05, 1000, "MiniMax-M2.7", "execution")
    guard.finish_task()
    assert len(guard._task_history) == 1
    assert guard._task_spend == 0.0


def test_cost_guard_history_truncation():
    guard = CostGuard()
    for i in range(60):
        guard._task_spend = 0.01 * i
        guard.finish_task()
    assert len(guard._task_history) == 50
