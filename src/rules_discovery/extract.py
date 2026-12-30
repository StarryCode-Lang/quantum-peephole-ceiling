"""Extraction, canonicalization and exact unitary verification of candidate rules."""

from __future__ import annotations

import difflib
from collections import Counter, defaultdict
from typing import Sequence

from .gates import Gate, canonicalize_ports, seq_str
from .simulator import unitary, overlap, unitary_fingerprint

BACKEND_NAME_MAP = {
    "tzap_O1": "tzap_O1",
    "tzap_O3": "tzap_O3",
    "pytket_fpo": "pytket_fpo",
    "qiskit_O3": "qiskit_O3",
    "pyzx": "pyzx",
}


def _cx_count(seq: Sequence[Gate]) -> int:
    return sum(1 for g in seq if g[0] == "cx")


def _slice_fingerprints(W: Sequence[Gate], lengths=range(2, 9), max_slices: int = 96, min_k: int = 2):
    """Compute balanced-budget sub-slice canonical forms and unitary fingerprints."""
    n = len(W)
    buckets: dict[int, list] = {2: [], 3: [], 4: []}
    for L in lengths:
        for i in range(0, max(0, n - L + 1)):
            seg = W[i:i + L]
            fa_map: dict[int, int] = {}
            can_seg = []
            fa_order = []
            for g in seg:
                nq = []
                for q in g[1]:
                    if q not in fa_map:
                        fa_map[q] = len(fa_map)
                        fa_order.append(q)
                    nq.append(fa_map[q])
                can_seg.append((g[0], tuple(nq), g[2]))
            k2 = len(fa_map)
            if k2 < min_k or k2 > 4:
                continue
            buckets[k2].append((i, i + L, tuple(can_seg), k2, tuple(fa_order)))

    # Balanced quotas per local support size (favor 3 and 4 qubit slices)
    quotas = {2: max_slices // 5, 3: (max_slices * 2) // 5, 4: max_slices - max_slices // 5 - (max_slices * 2) // 5}
    chosen = []
    for k2, quota in quotas.items():
        lst = buckets[k2]
        if not lst:
            continue
        if len(lst) <= quota:
            chosen.extend(lst)
        else:
            stride = len(lst) / quota
            chosen.extend(lst[int(j * stride)] for j in range(quota))

    out = []
    for (i1, i2, can_seg, k2, fa_order) in chosen:
        fp_can = unitary_fingerprint(can_seg, k2)
        out.append((i1, i2, can_seg, fp_can, k2, fa_order))
    return out


def extract_candidates_from_pair(
    window_gates: list[Gate],
    out_gates: list[Gate],
    n_win: int,
    orig_qubits: list[int],
    backend_name: str,
    max_per_window: int = 80,
) -> tuple[list[dict], dict]:
    """Extract verified equivalent lhs->rhs candidates from (window, optimized window)."""
    stats = Counter()
    W = list(window_gates)
    P = list(out_gates)
    if overlap(unitary(W, n_win), unitary(P, n_win)) < 1.0 - 1e-9:
        stats["rejected_non_equivalent_window"] += 1
        return [], dict(stats)

    # Map (fp, k2) -> list of (j_start, j_end, can_rhs, fa_order)
    rhs_by_fp: dict[tuple[str, int], list] = defaultdict(list)
    for (j1, j2, can_seg, fp, k2, fa_order) in _slice_fingerprints(P, lengths=range(2, 11), max_slices=120, min_k=2):
        rhs_by_fp[(fp, k2)].append((j1, j2, can_seg, fa_order))

    cand_sources: list[tuple] = []

    # A. Unitary-fingerprint matched sub-slices (exact by construction, double-checked below)
    for (i1, i2, can_lhs, fp, k2, fa_order) in _slice_fingerprints(W, lengths=range(2, 9), max_slices=90):
        matches = rhs_by_fp.get((fp, k2))
        if not matches:
            continue
        # Choose up to 3 distinct rhs matches per lhs (prefer shortest and structurally distinct)
        uniq_rhs = []
        seen_r = set()
        for m in matches:
            rt = m[2]
            if rt == can_lhs or rt in seen_r:
                continue
            seen_r.add(rt)
            uniq_rhs.append(m)
        uniq_rhs.sort(key=lambda m: (len(m[2]), m[2]))
        for m in uniq_rhs[:3]:
            lhs_win_labels = [(g[0], tuple(fa_order[q] for q in g[1]), g[2]) for g in can_lhs]
            rhs_win_labels = [(g[0], tuple(m[3][q] for q in g[1]), g[2]) for g in m[2]]
            cand_sources.append((lhs_win_labels, rhs_win_labels, None))

    # B. LCP/LCS core slice (mathematically guaranteed equivalent, even when not found in sub-slice sampling)
    lcp = 0
    lim = min(len(W), len(P))
    while lcp < lim and W[lcp] == P[lcp]:
        lcp += 1
    lcs = 0
    while lcs < lim - lcp and W[len(W) - 1 - lcs] == P[len(P) - 1 - lcs]:
        lcs += 1
    c_i1, c_i2 = lcp, len(W) - lcs
    c_j1, c_j2 = lcp, len(P) - lcs
    if 1 <= c_i2 - c_i1 <= 10 and c_j2 - c_j1 <= 10 and (c_i2 - c_i1) + (c_j2 - c_j1) <= 16:
        S_old = W[c_i1:c_i2]
        S_new = P[c_j1:c_j2]
        cand_sources.append((S_old, S_new, None))
        # Explicit conjugation context from L and R around the core
        if c_i1 > 0 and (c_j2 < len(P) or True):
            Lg = W[c_i1 - 1:c_i1]
            R_opts = [list(Lg)]
            if c_j2 < len(P):
                R_opts.append(P[c_j2:c_j2 + 1])
            for Rg in R_opts:
                lhs_e = Lg + S_old
                rhs_e = S_new + Rg
                if len(lhs_e) <= 10 and len(rhs_e) <= 10:
                    cand_sources.append((lhs_e, rhs_e, {"L": Lg, "S_old": S_old, "S_new": S_new, "R": Rg}))
        if c_i2 < len(W):
            Rg = W[c_i2:c_i2 + 1]
            l_opts = [list(Rg)]
            if c_j1 > 0:
                l_opts.append(P[c_j1 - 1:c_j1])
            for Lg2 in l_opts:
                lhs_e = S_old + Rg
                rhs_e = Lg2 + S_new
                if len(lhs_e) <= 10 and len(rhs_e) <= 10:
                    cand_sources.append((lhs_e, rhs_e, {"L": Lg2, "S_old": S_old, "S_new": S_new, "R": Rg}))

    out_rules = []
    seen_local = set()
    for lhs_raw, rhs_raw, conj in cand_sources:
        if not lhs_raw or len(lhs_raw) > 10 or len(rhs_raw) > 10:
            continue
        key0 = (tuple(lhs_raw), tuple(rhs_raw))
        if key0 in seen_local:
            continue
        seen_local.add(key0)
        if tuple(lhs_raw) == tuple(rhs_raw):
            continue
        lhs_c, rhs_c, k, order = canonicalize_ports(lhs_raw, rhs_raw)
        if k < 2 or k > 4:
            stats["rejected_k_out_of_range"] += 1
            continue
        if len(lhs_c) < 2 and len(rhs_c) != 0:
            stats["rejected_trivial_short_lhs"] += 1
            continue
        cost_delta = len(rhs_c) - len(lhs_c)
        cx_delta = _cx_count(rhs_c) - _cx_count(lhs_c)
        if cost_delta > 0:
            stats["rejected_cost_increase"] += 1
            continue
        if cost_delta == 0 and seq_str(lhs_c) >= seq_str(rhs_c):
            stats["rejected_noncanonical_equal_cost"] += 1
            continue
        try:
            ov = overlap(unitary(lhs_c, k), unitary(rhs_c, k))
        except Exception:
            stats["rejected_sim_error"] += 1
            continue
        if ov < 1.0 - 1e-10:
            stats["rejected_unitary_mismatch"] += 1
            continue

        ow = [orig_qubits[u] for u in order if u < len(orig_qubits)]
        span = (max(ow) - min(ow) + 1) if ow else k
        non_adj = span > k

        n_rz_l = sum(1 for g in lhs_c if g[0] == "rz")
        if conj is not None:
            w2p = {w: p for p, w in enumerate(order)}
            def remap_clean(seq):
                return [[g[0], [w2p[q] for q in g[1]], g[2]] for g in seq]
            family = "conjugation"
            orig_conj = {
                "L": remap_clean(conj["L"]),
                "S_old": remap_clean(conj["S_old"]),
                "S_new": remap_clean(conj["S_new"]),
                "R": remap_clean(conj["R"]),
            }
        else:
            orig_conj = None
            if backend_name == "pyzx":
                family = "zx_identity"
            elif n_rz_l >= 0.6 * len(lhs_c) and len(lhs_c) >= 3:
                family = "phase_identity"
            elif k <= 2 and len(lhs_c) <= 4:
                family = "quartz_motif"
            else:
                family = "block_opt"

        rule = {
            "num_qubits": k,
            "lhs": [[g[0], list(g[1]), g[2]] for g in lhs_c],
            "rhs": [[g[0], list(g[1]), g[2]] for g in rhs_c],
            "cost_delta": cost_delta,
            "cx_delta": cx_delta,
            "family": family,
            "source_backend": BACKEND_NAME_MAP.get(backend_name, backend_name),
            "proof_overlap": ov,
            "max_gate_overlap_check": "unitary_exact_up_to_global_phase",
            "non_adjacent": bool(non_adj),
            "span": int(span),
        }
        if orig_conj is not None:
            rule["original_conjugation"] = orig_conj
        out_rules.append(rule)
        stats["extracted_candidates"] += 1
        if len(out_rules) >= max_per_window:
            break
    return out_rules, dict(stats)
