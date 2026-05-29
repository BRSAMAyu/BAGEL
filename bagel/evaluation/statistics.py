from __future__ import annotations

import math
import random
from typing import Any, Sequence


def bootstrap_ci(
    values: list[float] | Sequence[float],
    n_bootstrap: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float]:
    """Calculate the bootstrap percentile confidence interval for the mean.

    Parameters
    ----------
    values : list of float
        The sample data.
    n_bootstrap : int, optional
        Number of bootstrap resamples (default 1000).
    alpha : float, optional
        Significance level (default 0.05 for 95% CI).
    seed : int, optional
        Random seed for reproducibility.

    Returns
    -------
    tuple of (lower_bound, upper_bound)
    """
    if not values:
        return 0.0, 0.0

    rng = random.Random(seed)
    n = len(values)
    means = []

    for _ in range(n_bootstrap):
        # Sample with replacement
        sample = rng.choices(values, k=n)
        means.append(sum(sample) / n)

    means.sort()
    # Percentile method
    low_idx = int((alpha / 2) * n_bootstrap)
    high_idx = int((1 - alpha / 2) * n_bootstrap)

    # Ensure indices are within bounds
    low_idx = max(0, min(low_idx, n_bootstrap - 1))
    high_idx = max(0, min(high_idx, n_bootstrap - 1))

    return means[low_idx], means[high_idx]


def normal_cdf(x: float) -> float:
    """Standard normal cumulative distribution function."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def inv_normal_cdf(p: float) -> float:
    """Inverse standard normal cumulative distribution function using binary search."""
    if p <= 0:
        return -10.0
    if p >= 1:
        return 10.0
    low, high = -10.0, 10.0
    for _ in range(40):
        mid = (low + high) / 2
        if normal_cdf(mid) < p:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def mcnemar_test(pairs: list[tuple[bool, bool]]) -> tuple[float, float]:
    """Perform McNemar's test for paired binary outcomes.

    Parameters
    ----------
    pairs : list of tuple (agent_a_success, agent_b_success)
        Each tuple represents the outcome of two agents on the same task.

    Returns
    -------
    chi2 : float
        McNemar's test statistic (with continuity correction).
    p_value : float
        Two-sided p-value.
    """
    # Contingency Table:
    #                 Agent B Success   Agent B Fail
    # Agent A Success       a                b (discordant)
    # Agent A Fail          c (discordant)   d
    b = 0
    c = 0
    for a_suc, b_suc in pairs:
        if a_suc and not b_suc:
            b += 1
        elif not a_suc and b_suc:
            c += 1

    discordant_sum = b + c
    if discordant_sum == 0:
        return 0.0, 1.0

    # Edwards continuity correction
    chi2 = (abs(b - c) - 1.0) ** 2 / discordant_sum if abs(b - c) > 0 else 1.0 / discordant_sum

    # If sample size of discordant pairs is small, use exact binomial test
    if discordant_sum < 25:
        # Binomial distribution with p = 0.5, exact two-sided p-value
        k = min(b, c)
        p_val = 0.0
        for i in range(k + 1):
            p_val += math.comb(discordant_sum, i) * (0.5 ** discordant_sum)
        p_value = min(1.0, 2.0 * p_val)
    else:
        # 1 degree of freedom Chi-squared approximation (Z^2 is Chi2 with 1 dof)
        # Z = sqrt(chi2)
        z = math.sqrt(chi2)
        p_value = 2.0 * (1.0 - normal_cdf(z))

    return chi2, p_value


def paired_win_loss_tie(
    bagel_results: list[dict[str, Any] | Any],
    baseline_results: list[dict[str, Any] | Any],
) -> dict[str, int]:
    """Calculate paired win/loss/tie outcomes between BAGEL and baseline.

    Assumes items can be matched by task_id and run_idx.
    """
    bagel_map = {}
    for r in bagel_results:
        tid = getattr(r, "task_id", None) or r.get("task_id")
        run_idx = 0
        if isinstance(r, dict):
            run_idx = r.get("metrics", {}).get("run_idx", 0) if isinstance(r.get("metrics"), dict) else r.get("run_idx", 0)
        else:
            metrics = getattr(r, "metrics", None)
            run_idx = metrics.get("run_idx", 0) if isinstance(metrics, dict) else getattr(r, "run_idx", 0)
        success = getattr(r, "success", None)
        if success is None and isinstance(r, dict):
            success = r.get("success")
        if tid is not None:
            bagel_map[(tid, run_idx)] = success

    wins = 0
    losses = 0
    ties = 0

    for r in baseline_results:
        tid = getattr(r, "task_id", None) or r.get("task_id")
        run_idx = 0
        if isinstance(r, dict):
            run_idx = r.get("metrics", {}).get("run_idx", 0) if isinstance(r.get("metrics"), dict) else r.get("run_idx", 0)
        else:
            metrics = getattr(r, "metrics", None)
            run_idx = metrics.get("run_idx", 0) if isinstance(metrics, dict) else getattr(r, "run_idx", 0)

        if tid is None or (tid, run_idx) not in bagel_map:
            continue
        base_success = getattr(r, "success", None)
        if base_success is None and isinstance(r, dict):
            base_success = r.get("success")

        bagel_success = bagel_map[(tid, run_idx)]

        if bagel_success and not base_success:
            wins += 1
        elif not bagel_success and base_success:
            losses += 1
        else:
            ties += 1

    return {"win": wins, "loss": losses, "tie": ties}


def cohens_d(group_a: list[float], group_b: list[float]) -> float:
    """Compute Cohen's d effect size between two groups.

    d = (mean(A) - mean(B)) / pooled_std
    """
    n_a = len(group_a)
    n_b = len(group_b)
    if n_a < 2 or n_b < 2:
        return 0.0

    mean_a = sum(group_a) / n_a
    mean_b = sum(group_b) / n_b

    var_a = sum((x - mean_a) ** 2 for x in group_a) / (n_a - 1)
    var_b = sum((x - mean_b) ** 2 for x in group_b) / (n_b - 1)

    pooled_std = math.sqrt(((n_a - 1) * var_a + (n_b - 1) * var_b) / (n_a + n_b - 2))
    if pooled_std == 0.0:
        return 0.0

    return (mean_a - mean_b) / pooled_std


def power_analysis(
    effect_size: float,
    alpha: float = 0.05,
    power: float = 0.80,
) -> int:
    """Determine minimum sample size per group for two-sample independent t-test.

    n = 2 * ((Z_(1-alpha/2) + Z_power) / d)^2
    """
    if effect_size <= 0.0:
        return 999999

    z_alpha = inv_normal_cdf(1 - alpha / 2)
    z_power = inv_normal_cdf(power)

    n = 2.0 * ((z_alpha + z_power) / effect_size) ** 2
    return max(2, math.ceil(n))
