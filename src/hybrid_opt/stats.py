"""Circuit-clustered statistical comparison utilities."""
from __future__ import annotations

from typing import Any, Iterable

import numpy as np


def compare_paired_clusters(
    per_cluster_values: dict[str, dict[str, float]],
    method: str,
    baseline: str,
    n_boot: int = 10000,
    seed: int = 12345,
) -> dict[str, Any]:
    """Compare method vs baseline on matched circuit clusters.

    ``per_cluster_values[cluster_id] = {method: val, baseline: val, ...}``.
    Positive reduction means ours has lower 2q count.
    """
    ids = sorted(
        cid for cid, d in per_cluster_values.items()
        if method in d and baseline in d and d[method] is not None and d[baseline] is not None
    )
    if not ids:
        return {"n_clusters": 0, "method": method, "baseline": baseline}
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
            p_wilcox = float(wilcoxon(delta, zero_method="wilcox", alternative="two-sided").pvalue)
            p_sign = float(binomtest(w, nz, 0.5, alternative="two-sided").pvalue)
    except Exception:
        pass

    rel_pcts = 100.0 * delta / np.where(np.abs(base) > 1e-12, base, 1.0)
    return {
        "n_clusters": n,
        "method": method,
        "baseline": baseline,
        "ours_mean": float(ours.mean()),
        "base_mean": float(base.mean()),
        "mean_reduction": float(delta.mean()),
        "mean_rel_reduction_pct": float(rel_pcts.mean()),
        "aggregate_rel_reduction_pct": float(100.0 * (base.mean() - ours.mean()) / base.mean()) if base.mean() else 0.0,
        "W": w, "T": t, "L": l,
        "bootstrap95_ci_reduction": [float(ci_low), float(ci_high)],
        "wilcoxon_p_two_sided": p_wilcox,
        "sign_test_p_two_sided": p_sign,
    }


def aggregate_rows_to_circuit_means(
    rows: Iterable[dict[str, Any]],
    value_field: str = "twoq_native",
    group_field: str = "id",
) -> dict[str, dict[str, list[float]]]:
    """Group rows by circuit id then topology/method -> mean values."""
    grouped: dict[str, dict[str, list[float]]] = {}
    for r in rows:
        if r.get(value_field) is None:
            continue
        cid = str(r[group_field])
        key = f"{r.get('topo', 'all')}::{r.get('method', '')}"
        grouped.setdefault(cid, {}).setdefault(key, []).append(float(r[value_field]))
    return grouped
