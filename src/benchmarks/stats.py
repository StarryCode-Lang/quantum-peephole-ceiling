"""Statistical analysis toolkit for multi-circuit quantum optimization benchmarks.

Includes:
  * Circuit-level cluster bootstrap (vectorized resampling, percentile and BCa intervals).
  * Wilcoxon signed-rank test and exact binomial sign test (ties handled explicitly).
  * Holm-Bonferroni multiple comparison correction.
  * Win/Tie/Loss (W/T/L) counts with explicit ``lower_is_better`` convention.
  * Top-1 / Top-3 positive-gain concentration and leave-one-circuit-out (LOCO) sensitivity.
  * Input sanity warnings (``small_sample_warning`` flag + ``warnings.warn``) when cluster count
    is small (``n_clusters < 8``) or bootstrap CI degenerates to zero width under extreme values.

Conventions:
  * In ``compare_methods(a, b)``, ``diff = a - b`` (or ``gain = b - a`` documented per field).
  * In ``wtl_counts(a, b, lower_is_better=True)``, a win (``W``) means ``a < b - tie_tol`` when
    minimizing cost; set ``lower_is_better=False`` when comparing quality scores (higher is better).
"""

from __future__ import annotations

import math
import warnings
from typing import Any, Callable, Iterable, Optional, Sequence

import numpy as np
from scipy import stats as sp_stats

DEFAULT_BOOTSTRAP_B = 5000


def _cluster_aggregate(
    values: np.ndarray, cluster_ids: Optional[Sequence[Any]]
) -> tuple[np.ndarray, np.ndarray]:
    """Aggregate per-observation values into cluster means ``m_g`` and cluster sizes ``n_g``.

    If ``cluster_ids`` is None, each observation is its own cluster (n_g = 1).
    """
    v = np.asarray(values, dtype=np.float64).ravel()
    if cluster_ids is None:
        return v.copy(), np.ones(len(v), dtype=np.int64)
    cids = list(cluster_ids)
    if len(cids) != len(v):
        raise ValueError(f"cluster_ids length {len(cids)} != values length {len(v)}")
    # Preserve deterministic first-appearance order of clusters
    index_of: dict[Any, int] = {}
    sums: list[float] = []
    cnts: list[int] = []
    for val, cid in zip(v, cids):
        idx = index_of.get(cid)
        if idx is None:
            index_of[cid] = len(sums)
            sums.append(float(val))
            cnts.append(1)
        else:
            sums[idx] += float(val)
            cnts[idx] += 1
    sums_arr = np.asarray(sums, dtype=np.float64)
    cnts_arr = np.asarray(cnts, dtype=np.int64)
    return sums_arr / cnts_arr, cnts_arr


def _cluster_sum_count(
    values: np.ndarray, cluster_ids: Optional[Sequence[Any]]
) -> tuple[np.ndarray, np.ndarray]:
    v = np.asarray(values, dtype=np.float64).ravel()
    if cluster_ids is None:
        return v.copy(), np.ones(len(v), dtype=np.int64)
    cids = list(cluster_ids)
    index_of: dict[Any, int] = {}
    sums: list[float] = []
    cnts: list[int] = []
    for val, cid in zip(v, cids):
        idx = index_of.get(cid)
        if idx is None:
            index_of[cid] = len(sums)
            sums.append(float(val))
            cnts.append(1)
        else:
            sums[idx] += float(val)
            cnts[idx] += 1
    return np.asarray(sums, dtype=np.float64), np.asarray(cnts, dtype=np.int64)


def _bca_bounds(
    boot: np.ndarray, observed: float, jack: np.ndarray, ci: float
) -> tuple[float, float, dict[str, float]]:
    n_boot = len(boot)
    alpha_low = (1.0 - ci) / 2.0
    alpha_high = 1.0 - alpha_low
    # Bias correction z0
    prop = np.mean(boot < observed)
    prop = float(np.clip(prop, 1.0 / (2 * n_boot), 1.0 - 1.0 / (2 * n_boot)))
    z0 = float(sp_stats.norm.ppf(prop))

    # Acceleration a from jackknife leave-one-cluster-out estimates
    jm = float(np.mean(jack)) if len(jack) else observed
    diff = jm - jack if len(jack) else np.array([0.0])
    denom = 6.0 * float(np.sum(diff**2)) ** 1.5
    a = float(np.sum(diff**3)) / denom if denom > 1e-30 else 0.0

    def adj_alpha(alpha: float) -> float:
        za = float(sp_stats.norm.ppf(alpha))
        num = z0 + za
        den = 1.0 - a * num
        if den <= 1e-12:
            den = 1e-12
        return float(sp_stats.norm.cdf(z0 + num / den))

    a1 = float(np.clip(adj_alpha(alpha_low), 1e-6, 0.999999))
    a2 = float(np.clip(adj_alpha(alpha_high), 0.000001, 0.999999))
    lo, hi = np.quantile(boot, [a1, a2])
    return (
        float(lo),
        float(hi),
        {"z0": z0, "a": a, "alpha_low_eff": a1, "alpha_high_eff": a2},
    )


def cluster_bootstrap(
    values: Sequence[float],
    cluster_ids: Optional[Sequence[Any]] = None,
    B: int = DEFAULT_BOOTSTRAP_B,
    seed: int = 42,
    ci: float = 0.95,
    method: str = "percentile",
    weighting: str = "equal_cluster",
) -> dict[str, Any]:
    """Vectorized cluster bootstrap for a mean statistic.

    Parameters
    ----------
    values : sequence of float
        Per-observation metric values.
    cluster_ids : sequence, optional
        Cluster (e.g. circuit id) label for each observation. If omitted, each row is a cluster.
    B : int
        Number of bootstrap resamples (default 5,000). Resampling is vectorized in chunks.
    method : ``'percentile'`` or ``'bca'``
        Confidence interval method (percentile default, BCa optional).
    weighting : ``'equal_cluster'`` or ``'observation'``
        ``'equal_cluster'`` computes mean of per-cluster means (each cluster/circuit has equal
        weight); ``'observation'`` computes ratio-of-sums ``sum(all obs) / count(all obs)`` with
        clusters resampled together (preserves unequal cluster size correlation).

    Returns
    -------
    dict with ``mean``, ``ci_low``, ``ci_high``, ``method``, ``B``, ``n_clusters``, ``n_obs``,
    ``bootstrap_std``, ``small_sample_warning`` (bool), ``small_sample_reasons`` (list[str]).
    """
    v = np.asarray(values, dtype=np.float64).ravel()
    if len(v) == 0:
        raise ValueError("cluster_bootstrap received empty values")
    if not np.all(np.isfinite(v)):
        raise ValueError("cluster_bootstrap values must be finite")
    n_obs = len(v)
    rng = np.random.default_rng(seed)
    G = len(set(cluster_ids)) if cluster_ids is not None else n_obs

    if weighting == "equal_cluster":
        cl_means, _ = _cluster_aggregate(v, cluster_ids)
        G = len(cl_means)
        obs = float(np.mean(cl_means))
        # Vectorized resample in chunks
        boot = np.empty(B, dtype=np.float64)
        chunk = 1000
        pos = 0
        while pos < B:
            b = min(chunk, B - pos)
            idx = rng.integers(0, G, size=(b, G))
            boot[pos : pos + b] = cl_means[idx].mean(axis=1)
            pos += b
        # Leave-one-cluster-out jackknife
        if G > 1:
            tot = float(np.sum(cl_means))
            jack = (tot - cl_means) / (G - 1)
        else:
            jack = np.array([obs])
    else:
        s_g, n_g = _cluster_sum_count(v, cluster_ids)
        G = len(s_g)
        obs = float(np.sum(s_g) / np.sum(n_g))
        boot = np.empty(B, dtype=np.float64)
        chunk = 1000
        pos = 0
        while pos < B:
            b = min(chunk, B - pos)
            idx = rng.integers(0, G, size=(b, G))
            boot[pos : pos + b] = s_g[idx].sum(axis=1) / n_g[idx].sum(axis=1)
            pos += b
        tot_s, tot_n = float(np.sum(s_g)), int(np.sum(n_g))
        jack = (tot_s - s_g) / np.maximum(1, tot_n - n_g) if G > 1 else np.array([obs])

    alpha = (1.0 - ci) / 2.0
    p_lo, p_hi = np.quantile(boot, [alpha, 1.0 - alpha])
    p_lo, p_hi = float(p_lo), float(p_hi)
    if method.lower() == "bca":
        lo, hi, bca_info = _bca_bounds(boot, obs, jack, ci)
    elif method.lower() == "percentile":
        lo, hi, bca_info = p_lo, p_hi, {}
    else:
        raise ValueError(
            f"unknown bootstrap method {method}; use 'percentile' or 'bca'"
        )

    ci_width = max(0.0, hi - lo)
    med = float(np.median(v))
    extreme_dom = (abs(float(np.max(np.abs(v)))) > 20.0 * (abs(med) + 1e-12)) or (
        float(np.ptp(v)) > 0 and len(set(np.round(v, 12))) <= 2 and n_clusters_lt(G, 30)
    )
    reasons: list[str] = []
    if G < 8:
        reasons.append(f"n_clusters={G} < 8 (low statistical power)")
    if ci_width < 1e-15:
        # A zero-width bootstrap CI estimates zero uncertainty — degenerate (constant/extreme sample).
        reasons.append(
            f"degenerate zero-width bootstrap CI (width={ci_width:.3e}, bootstrap variance estimate is zero; extreme_dom={extreme_dom})"
        )
    small_warn = bool(reasons)
    if small_warn:
        warnings.warn(
            f"cluster_bootstrap small sample warning: {'; '.join(reasons)}",
            UserWarning,
            stacklevel=2,
        )

    return {
        "mean": float(obs),
        "ci_low": float(lo),
        "ci_high": float(hi),
        "ci_low_percentile": p_lo,
        "ci_high_percentile": p_hi,
        "ci_width": ci_width,
        "method": method.lower(),
        "weighting": weighting,
        "B": int(B),
        "ci_level": float(ci),
        "n_clusters": int(G),
        "n_obs": int(n_obs),
        "bootstrap_std": float(np.std(boot, ddof=1)) if B > 1 else 0.0,
        "small_sample_warning": small_warn,
        "small_sample_reasons": reasons,
        "bca_info": bca_info,
    }


def n_clusters_lt(G: int, k: int) -> bool:
    return G < k


def wilcoxon_signed_rank(
    a: Sequence[float],
    b: Optional[Sequence[float]] = None,
    alternative: str = "two-sided",
    tie_tol: float = 0.0,
) -> dict[str, Any]:
    """Wilcoxon signed-rank test for paired samples (or one-sample vs 0 if ``b`` is None)."""
    va = np.asarray(a, dtype=np.float64).ravel()
    vb = np.asarray(b, dtype=np.float64).ravel() if b is not None else np.zeros_like(va)
    if len(va) != len(vb):
        raise ValueError("paired arrays must have equal length")
    d = va - vb
    if tie_tol > 0:
        mask = np.abs(d) > tie_tol
        d_eff = d[mask]
    else:
        d_eff = d
    n_nonzero = int(np.sum(d_eff != 0))
    if len(d_eff) == 0 or n_nonzero == 0:
        return {
            "test": "wilcoxon",
            "p_value": 1.0,
            "statistic": 0.0,
            "n": len(d_eff),
            "note": "all_zero_differences",
        }
    res = sp_stats.wilcoxon(d_eff, alternative=alternative, zero_method="wilcox")
    return {
        "test": "wilcoxon",
        "p_value": float(res.pvalue),
        "statistic": float(res.statistic),
        "n": int(len(d_eff)),
        "n_nonzero": n_nonzero,
        "alternative": alternative,
    }


def exact_sign_test(
    a: Sequence[float],
    b: Optional[Sequence[float]] = None,
    tie_tol: float = 1e-12,
    p0: float = 0.5,
    alternative: str = "two-sided",
) -> dict[str, Any]:
    """Exact two-sided binomial sign test ignoring ties (``|a - b| <= tie_tol``)."""
    va = np.asarray(a, dtype=np.float64).ravel()
    vb = np.asarray(b, dtype=np.float64).ravel() if b is not None else np.zeros_like(va)
    if len(va) != len(vb):
        raise ValueError("paired arrays must have equal length")
    d = va - vb
    n_plus = int(np.sum(d > tie_tol))
    n_minus = int(np.sum(d < -tie_tol))
    n_ties = int(len(d) - n_plus - n_minus)
    n_eff = n_plus + n_minus
    if n_eff == 0:
        return {
            "test": "exact_sign",
            "p_value": 1.0,
            "n": int(len(d)),
            "n_plus": n_plus,
            "n_minus": n_minus,
            "n_ties": n_ties,
            "n_effective": 0,
            "note": "all_ties",
        }
    res = sp_stats.binomtest(n_plus, n_eff, p=p0, alternative=alternative)
    return {
        "test": "exact_sign",
        "p_value": float(res.pvalue),
        "n": int(len(d)),
        "n_plus": n_plus,
        "n_minus": n_minus,
        "n_ties": n_ties,
        "n_effective": n_eff,
        "alternative": alternative,
    }


def holm_bonferroni(pvalues: Sequence[float], alpha: float = 0.05) -> dict[str, Any]:
    """Holm-Bonferroni step-down multiple comparison correction.

    Returns monotone Holm-adjusted p-values (each in [0, 1]) and boolean rejection flags at ``alpha``.
    """
    p = np.asarray(pvalues, dtype=np.float64).ravel()
    m = len(p)
    if m == 0:
        return {"adjusted_pvalues": [], "reject": [], "alpha": float(alpha), "m": 0}
    if np.any(p < 0) or np.any(p > 1):
        raise ValueError("p-values must lie in [0, 1]")
    order = np.argsort(p, kind="mergesort")  # ascending p values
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


def wtl_counts(
    a: Sequence[float],
    b: Optional[Sequence[float]] = None,
    tie_tol: float = 1e-12,
    lower_is_better: bool = True,
) -> dict[str, Any]:
    """Win/Tie/Loss counts for method A vs baseline B (or vs 0 if ``b`` is None).

    ``W`` (win) = improvement of A over B: for ``lower_is_better=True``, ``a < b - tie_tol``;
    for ``lower_is_better=False`` (higher score is better), ``a > b + tie_tol``.
    """
    va = np.asarray(a, dtype=np.float64).ravel()
    vb = np.asarray(b, dtype=np.float64).ravel() if b is not None else np.zeros_like(va)
    if len(va) != len(vb):
        raise ValueError("paired arrays must have equal length")
    if lower_is_better:
        w = int(np.sum(va < vb - tie_tol))
        l = int(np.sum(va > vb + tie_tol))
    else:
        w = int(np.sum(va > vb + tie_tol))
        l = int(np.sum(va < vb - tie_tol))
    t = int(len(va) - w - l)
    n = int(len(va))
    return {
        "W": w,
        "T": t,
        "L": l,
        "n": n,
        "win_rate": w / n if n else 0.0,
        "lower_is_better": bool(lower_is_better),
        "tie_tol": float(tie_tol),
    }


def top1_top3_concentration(
    gains: Sequence[float], item_ids: Optional[Sequence[Any]] = None
) -> dict[str, Any]:
    """Concentration of positive gains in the top 1 and top 3 items.

    Only strictly positive gains contribute to the denominator ``total_positive_gain``.
    If there are no positive gains, shares are ``0.0`` and ``has_positive_gain=False``.
    """
    g = np.asarray(gains, dtype=np.float64).ravel()
    ids = list(item_ids) if item_ids is not None else list(range(len(g)))
    pos_mask = g > 0
    pos_total = float(np.sum(g[pos_mask]))
    order = np.argsort(-g, kind="mergesort")  # descending gains
    pos_order = [i for i in order if g[i] > 0]
    top1_sum = float(g[pos_order[:1]].sum()) if pos_order else 0.0
    top3_sum = float(g[pos_order[:3]].sum()) if pos_order else 0.0
    return {
        "total_positive_gain": pos_total,
        "sum_gain_all": float(np.sum(g)),
        "mean_gain_all": float(np.mean(g)) if len(g) else 0.0,
        "top1_share_of_positive": (top1_sum / pos_total) if pos_total > 0 else 0.0,
        "top3_share_of_positive": (top3_sum / pos_total) if pos_total > 0 else 0.0,
        "top1_items": [ids[i] for i in pos_order[:1]],
        "top3_items": [ids[i] for i in pos_order[:3]],
        "num_positive": int(len(pos_order)),
        "num_total": int(len(g)),
        "has_positive_gain": pos_total > 0,
    }


def loco_analysis(values: Sequence[float]) -> dict[str, Any]:
    """Leave-one-circuit-out (LOCO) mean sensitivity analysis.

    Returns jackknife LOCO min/max range, jackknife standard error and 95% normal interval
    for the mean, plus ``small_sample_warning`` when ``n < 8``.
    """
    v = np.asarray(values, dtype=np.float64).ravel()
    n = len(v)
    if n == 0:
        raise ValueError("loco_analysis needs non-empty values")
    if n == 1:
        return {
            "full_mean": float(v[0]),
            "loco_min": float(v[0]),
            "loco_max": float(v[0]),
            "loco_ci_low": float(v[0]),
            "loco_ci_high": float(v[0]),
            "jackknife_se": 0.0,
            "n": 1,
            "small_sample_warning": True,
        }
    tot = float(np.sum(v))
    loo = (tot - v) / (n - 1)
    loo_mean = float(np.mean(loo))
    # Standard jackknife variance: ((n-1)/n) * sum((theta_(-i) - mean_jack)^2)
    jvar = float((n - 1) / n * np.sum((loo - loo_mean) ** 2))
    jse = math.sqrt(max(0.0, jvar))
    full_mean = float(np.mean(v))
    lo_min, lo_max = float(np.min(loo)), float(np.max(loo))
    reasons = []
    if n < 8:
        reasons.append(f"n={n} < 8 circuits for LOCO")
    if lo_max - lo_min < 1e-15 and lo_min != full_mean:
        reasons.append("LOCO range degenerate")
    small_warn = bool(n < 8)
    if small_warn:
        warnings.warn(
            f"loco_analysis small sample warning: {', '.join(reasons)}",
            UserWarning,
            stacklevel=2,
        )
    return {
        "full_mean": full_mean,
        "loco_mean_avg": loo_mean,
        "loco_min": lo_min,
        "loco_max": lo_max,
        "loco_ci_low": full_mean - 1.96 * jse,
        "loco_ci_high": full_mean + 1.96 * jse,
        "jackknife_se": jse,
        "n": int(n),
        "small_sample_warning": small_warn,
    }


def compare_methods(
    a: Sequence[float],
    b: Sequence[float],
    cluster_ids: Optional[Sequence[Any]] = None,
    B: int = DEFAULT_BOOTSTRAP_B,
    seed: int = 42,
    ci: float = 0.95,
    method: str = "percentile",
    tie_tol: float = 1e-9,
    lower_is_better: bool = True,
    item_ids: Optional[Sequence[Any]] = None,
    family_pvalues: Optional[Sequence[float]] = None,
) -> dict[str, Any]:
    """One-stop statistical comparison bundle for paired per-instance metrics A vs B.

    ``diff = a - b`` is the primary difference statistic (so for ``lower_is_better=True`` a negative
    mean difference favors A; ``gain_for_a = b - a`` is positive when A improves over B).
    Includes cluster bootstrap CI (percentile or BCa), Wilcoxon, exact sign test, W/T/L,
    positive-gain concentration and LOCO sensitivity on A's gain ``b - a``.

    Test unit and multiple-comparison policy
    ----------------------------------------
    * When ``cluster_ids`` is provided, repeated observations belonging to the same circuit are
      first aggregated to cluster means (``_cluster_aggregate``) and the primary
      ``wilcoxon`` / ``sign_test`` / ``holm_pvalues_wilcoxon_sign`` results are computed on those
      cluster-level means (``test_unit='cluster_mean'``); treating multiple topology rows of the
      same circuit as independent samples is thus avoided. The observation-level Wilcoxon result is
      retained for reference only in ``wilcoxon_obs_level_reference_only``.
    * The built-in Holm correction (``holm_pvalues_wilcoxon_sign``) covers only the two tests
      computed inside this function (Wilcoxon and exact sign test, m=2). It is NOT a family-wise
      correction across methods/topologies/circuits. Pass ``family_pvalues`` with every p-value of
      a larger pre-specified family to additionally obtain full-family Holm adjusted p-values in
      ``family_holm_adjusted_p`` (computed with :func:`holm_bonferroni` at ``alpha = 1 - ci``).
    """
    va = np.asarray(a, dtype=np.float64).ravel()
    vb = np.asarray(b, dtype=np.float64).ravel()
    if len(va) != len(vb) or len(va) == 0:
        raise ValueError("compare_methods requires non-empty equal-length arrays")
    diff = va - vb
    gain_for_a = vb - va

    bs_mean = cluster_bootstrap(
        diff, cluster_ids=cluster_ids, B=B, seed=seed, ci=ci, method=method
    )
    # Cluster bootstrap of gain_for_a has opposite sign CI: -ci_high, -ci_low (exact symmetry).
    wtl = wtl_counts(va, vb, tie_tol=tie_tol, lower_is_better=lower_is_better)

    # Observation-level tests (kept for reference / backwards compatibility without clusters).
    wil_obs = wilcoxon_signed_rank(va, vb)
    sgn_obs = exact_sign_test(va, vb, tie_tol=max(tie_tol, 1e-12))

    if cluster_ids is not None:
        cl_a, _ = _cluster_aggregate(va, cluster_ids)
        cl_b, _ = _cluster_aggregate(vb, cluster_ids)
        va_test, vb_test = cl_a, cl_b
        test_unit = "cluster_mean"
    else:
        va_test, vb_test = va, vb
        test_unit = "observation"
    wil = wilcoxon_signed_rank(va_test, vb_test)
    sgn = exact_sign_test(va_test, vb_test, tie_tol=max(tie_tol, 1e-12))

    conc = top1_top3_concentration(gain_for_a, item_ids=item_ids)
    loco = loco_analysis(gain_for_a)

    # Cluster-level paired gain for LOCO when cluster_ids has repeated observations per cluster:
    if cluster_ids is not None:
        c_gains, _ = _cluster_aggregate(gain_for_a, cluster_ids)
        loco_cluster = loco_analysis(c_gains)
    else:
        loco_cluster = loco

    bs_gain = cluster_bootstrap(
        gain_for_a, cluster_ids=cluster_ids, B=B, seed=seed, ci=ci, method=method
    )
    # Holm-Bonferroni across the two tests computed here (Wilcoxon and exact sign-test) only.
    holm = holm_bonferroni([wil["p_value"], sgn["p_value"]], alpha=1.0 - ci)
    family_holm: Optional[dict[str, Any]] = None
    if family_pvalues is not None:
        family_holm = holm_bonferroni(
            [float(p) for p in family_pvalues], alpha=1.0 - ci
        )

    small_warn = bool(
        bs_mean["small_sample_warning"]
        or bs_gain["small_sample_warning"]
        or loco["small_sample_warning"]
    )
    return {
        "n_obs": int(len(va)),
        "n_clusters": int(bs_mean["n_clusters"]),
        "mean_a": float(np.mean(va)),
        "mean_b": float(np.mean(vb)),
        "mean_diff_a_minus_b": float(bs_mean["mean"]),
        "mean_gain_for_a": float(bs_gain["mean"]),
        "gain_ci_low": float(bs_gain["ci_low"]),
        "gain_ci_high": float(bs_gain["ci_high"]),
        "gain_ci_method": method,
        "ci_level": float(ci),
        "W": wtl["W"],
        "T": wtl["T"],
        "L": wtl["L"],
        "wtl": wtl,
        "test_unit": test_unit,
        "wilcoxon": wil,
        "sign_test": sgn,
        "wilcoxon_obs_level_reference_only": wil_obs,
        "sign_test_obs_level_reference_only": sgn_obs,
        "holm_pvalues_wilcoxon_sign": holm["adjusted_pvalues"],
        "holm_reject": holm["reject"],
        "family_holm_adjusted_p": (
            family_holm["adjusted_pvalues"] if family_holm is not None else None
        ),
        "family_holm_reject": family_holm["reject"]
        if family_holm is not None
        else None,
        "family_holm_m": family_holm["m"] if family_holm is not None else None,
        "top1_top3": conc,
        "loco": loco,
        "loco_cluster_level": loco_cluster,
        "small_sample_warning": small_warn,
    }
