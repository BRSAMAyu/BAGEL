from __future__ import annotations

import math
from bagel.evaluation.statistics import (
    bootstrap_ci,
    cohens_d,
    inv_normal_cdf,
    mcnemar_test,
    normal_cdf,
    paired_win_loss_tie,
    power_analysis,
)


def test_normal_distribution():
    # Mean of standard normal is 0, CDF(0) should be 0.5
    assert math.isclose(normal_cdf(0.0), 0.5, abs_tol=1e-5)
    assert normal_cdf(-1.95996) < 0.026
    assert normal_cdf(1.95996) > 0.974

    assert math.isclose(inv_normal_cdf(0.5), 0.0, abs_tol=1e-3)
    assert math.isclose(inv_normal_cdf(0.975), 1.96, abs_tol=1e-2)


def test_bootstrap_ci():
    # Given a constant array, the mean is always the constant, so bounds should be that constant
    data = [5.0] * 10
    low, high = bootstrap_ci(data, n_bootstrap=100)
    assert math.isclose(low, 5.0)
    assert math.isclose(high, 5.0)

    # Standard distribution
    data = [1.0, 2.0, 3.0, 4.0, 5.0]
    low, high = bootstrap_ci(data, n_bootstrap=500, alpha=0.05, seed=42)
    assert low < 3.0
    assert high > 3.0


def test_mcnemar_test():
    # b = 15, c = 2, large enough for Z-approx
    # discordant_sum = 17
    # chi2 = (abs(15 - 2) - 1)^2 / 17 = 12^2 / 17 = 144 / 17 = 8.47
    pairs = [(True, False)] * 15 + [(False, True)] * 2 + [(True, True)] * 10 + [(False, False)] * 10
    chi2, p_val = mcnemar_test(pairs)
    assert math.isclose(chi2, 144 / 17, abs_tol=1e-5)
    assert p_val < 0.01

    # Exact binomial test (discordant < 25)
    # b = 4, c = 0, discordant = 4
    # exact two-sided p-value = 2 * (dbinom(0, 4, 0.5) + dbinom(0, 4, 0.5)) -> but k=0 so p_val = 2 * 0.5^4 = 2 * 0.0625 = 0.125
    pairs_exact = [(True, False)] * 4 + [(False, False)] * 5
    chi2_ex, p_ex = mcnemar_test(pairs_exact)
    assert math.isclose(p_ex, 0.125, abs_tol=1e-5)


def test_paired_win_loss_tie():
    class DummyResult:
        def __init__(self, task_id, success):
            self.task_id = task_id
            self.success = success

    bagel = [DummyResult("t1", True), DummyResult("t2", False), DummyResult("t3", True)]
    baseline = [DummyResult("t1", False), DummyResult("t2", True), DummyResult("t3", True)]

    outcomes = paired_win_loss_tie(bagel, baseline)
    assert outcomes["win"] == 1  # t1: bagel (True) vs baseline (False)
    assert outcomes["loss"] == 1  # t2: bagel (False) vs baseline (True)
    assert outcomes["tie"] == 1  # t3: bagel (True) vs baseline (True)


def test_cohens_d():
    group_a = [2, 4, 4, 4, 5, 5, 7, 9]
    group_b = [1, 2, 2, 2, 3, 3, 4, 5]
    d = cohens_d(group_a, group_b)
    # mean_a = 5.0, mean_b = 2.75
    # pooled standard deviation is around 2.0
    # d is around 1.12
    assert d > 0.8  # Strong effect size


def test_power_analysis():
    n = power_analysis(0.5, alpha=0.05, power=0.80)
    # Expected size is around 63-64 per group for d=0.5
    assert 60 <= n <= 70
