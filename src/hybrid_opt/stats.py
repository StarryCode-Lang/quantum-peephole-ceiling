"""Circuit-clustered statistical comparison utilities."""

from __future__ import annotations

from typing import Any, Optional, Sequence

import numpy as np


def holm_bonferroni(pvalues: Sequence[float], alpha: float = 0.05) -> dict[str, Any]:
    """Holm-Bonferroni step-down correction (monotone adjusted p-values, same as benchmarks.stats)."""
    p = np.asarray([float(x) for x in pvalues], dtype=np.float64).ravel()
    m = len(p)
    if m == 0:
        return {"adjusted_pvalues": [], "reject": [], "alpha": float(alpha), "m": 0}
    if np.any(p < 0) or np.any(p > 1):
        raise ValueError("p-values must lie in [0, 1]")
    order = np.argsort(p, kind="mergesort")
    p_sorted = p[order]
    adj_sorted = np.empty(m, dtype=np.float64)
    running_max = 0.0
    for i in range(m):
        val = min(1.0, (m - i) * p_sorted[i])
        running_max = max(running_max, val)
        adj_sorted[i] = running_max
    adj = np.empty(m, dtype=np.float64)
    adj[order] = adj_sorted
    return {
        "adjusted_pvalues": [float(x) for x in adj],
        "reject": [bool(x <= alpha) for x in adj],
        "alpha": float(alpha),
        "m": m,
    }


def _rank_biserial_details(
    delta: Sequence[float], tie_tol: float = 0.0
) -> dict[str, Any]:
    """Matched-pairs rank-biserial effect size details from signed differences.

    Zero differences are dropped (matching ``scipy.stats.wilcoxon(zero_method='wilcox')``),
    absolute values of the remaining differences are ranked with average ranks for ties,
    ``w_plus`` / ``w_minus`` are the rank sums for positive / negative differences, and
    ``rank_biserial = (w_plus - w_minus) / (w_plus + w_minus)``.
    """
    from scipy.stats import rankdata

    d_all = np.asarray(delta, dtype=np.float64).ravel()
    if tie_tol > 0:
        d = d_all[np.abs(d_all) > tie_tol]
    else:
        d = d_all[d_all != 0]
    n_nonzero = int(len(d))
    if n_nonzero == 0:
        return {
            "rank_biserial": 0.0,
            "w_plus": 0.0,
            "w_minus": 0.0,
            "n_nonzero": 0,
            "n_total": int(len(d_all)),
        }
    ranks = rankdata(np.abs(d), method="average")
    w_plus = float(np.sum(ranks[d > 0]))
    w_minus = float(np.sum(ranks[d < 0]))
    total = w_plus + w_minus
    rb = float((w_plus - w_minus) / total) if total > 0 else 0.0
    return {
        "rank_biserial": rb,
        "w_plus": w_plus,
        "w_minus": w_minus,
        "n_nonzero": n_nonzero,
        "n_total": int(len(d_all)),
    }


def rank_biserial(delta: Sequence[float], tie_tol: float = 0.0) -> float:
    """Matched-pairs rank-biserial correlation for signed differences ``delta``.

    Range [-1, 1]; positive when positive deltas dominate. Drops zero differences and
    uses average ranks for tied magnitudes, consistent with the Wilcoxon signed-rank
    statistic.
    """
    return float(_rank_biserial_details(delta, tie_tol=tie_tol)["rank_biserial"])


def _family_holm_fields(
    family_pvalues: Optional[Sequence[float]], alpha: float
) -> dict[str, Any]:
    if family_pvalues is None:
        return {
            "family_holm_adjusted_p": None,
            "family_holm_reject": None,
            "family_holm_m": None,
            "family_holm_alpha": None,
        }
    holm = holm_bonferroni(family_pvalues, alpha=alpha)
    return {
        "family_holm_adjusted_p": holm["adjusted_pvalues"],
        "family_holm_reject": holm["reject"],
        "family_holm_m": holm["m"],
        "family_holm_alpha": holm["alpha"],
    }


def compare_paired_clusters(
    per_cluster_values: dict[str, dict[str, float]],
    method: str,
    baseline: str,
    n_boot: int = 10000,
    seed: int = 12345,
    family_pvalues: Optional[Sequence[float]] = None,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Compare method vs baseline on matched circuit clusters.

    ``per_cluster_values[cluster_id] = {method: val, baseline: val, ...}``.
    Positive reduction means ours has lower 2q count.

    Adds the matched-pairs rank-biserial effect size (``rank_biserial`` and its
    ``rank_biserial_details``) and, when ``family_pvalues`` is given, full-family Holm
    adjusted p-values (``family_holm_adjusted_p`` with ``family_holm_reject``/``_m``).
    All existing keys are preserved for backwards compatibility.
    """
    ids = sorted(
        cid
        for cid, d in per_cluster_values.items()
        if method in d
        and baseline in d
        and d[method] is not None
        and d[baseline] is not None
    )
    if not ids:
        out = {
            "n_clusters": 0,
            "method": method,
            "baseline": baseline,
            "rank_biserial": None,
            "rank_biserial_details": None,
        }
        out.update(_family_holm_fields(family_pvalues, alpha))
        return out
    ours = np.array([per_cluster_values[c][method] for c in ids], dtype=float)
    base = np.array([per_cluster_values[c][baseline] for c in ids], dtype=float)
    delta = base - ours  # positive = improvement (fewer 2q)
    n = len(ids)
    w = int(np.sum(delta > 1e-9))
    l = int(np.sum(delta < -1e-9))
    t = n - w - l
    nz = n - t
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    boot_means = delta[idx].mean(axis=1)
    ci_low, ci_high = np.percentile(boot_means, [2.5, 97.5])

    p_wilcox = 1.0
    p_sign = 1.0
    try:
        from scipy.stats import wilcoxon, binomtest

        if nz > 0:
            p_wilcox = float(
                wilcoxon(delta, zero_method="wilcox", alternative="two-sided").pvalue
            )
            p_sign = float(binomtest(w, nz, 0.5, alternative="two-sided").pvalue)
    except Exception:
        pass

    rel_pcts = 100.0 * delta / np.where(np.abs(base) > 1e-12, base, 1.0)
    rb_details = _rank_biserial_details(delta)
    out = {
        "n_clusters": n,
        "method": method,
        "baseline": baseline,
        "ours_mean": float(ours.mean()),
        "base_mean": float(base.mean()),
        "mean_reduction": float(delta.mean()),
        "mean_rel_reduction_pct": float(rel_pcts.mean()),
        "aggregate_rel_reduction_pct": float(
            100.0 * (base.mean() - ours.mean()) / base.mean()
        )
        if base.mean()
        else 0.0,
        "W": w,
        "T": t,
        "L": l,
        "bootstrap95_ci_reduction": [float(ci_low), float(ci_high)],
        "wilcoxon_p_two_sided": p_wilcox,
        "sign_test_p_two_sided": p_sign,
        "rank_biserial": float(rb_details["rank_biserial"]),
        "rank_biserial_details": rb_details,
    }
    out.update(_family_holm_fields(family_pvalues, alpha))
    return out
