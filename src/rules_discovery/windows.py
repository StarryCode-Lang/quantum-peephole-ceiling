"""Seed circuit collection and 2-4 qubit local active window extraction."""

from __future__ import annotations

import glob
import json
import math
import os
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Sequence

from .gates import Gate, make_gate, seq_str
from .qasm_io import parse_qasm_gates, circuit_to_core_gates
from .simulator import unitary_fingerprint


def _grow_qubit_subset(
    qubits: Sequence[int], adj: dict[int, set[int]], k: int, rng: random.Random
) -> list[int]:
    if not qubits:
        return []
    seed = rng.choice(list(qubits))
    chosen = [seed]
    frontier = set(adj.get(seed, ()))
    while len(chosen) < k:
        cand = [q for q in frontier if q not in chosen]
        if cand:
            nxt = rng.choice(cand)
        else:
            rem = [q for q in qubits if q not in chosen]
            if not rem:
                break
            nxt = rng.choice(rem)
        chosen.append(nxt)
        frontier |= set(adj.get(nxt, ()))
    return sorted(chosen)


def extract_windows_from_circuit(
    circuit_gates: Sequence[Gate],
    n_wires: int,
    rng: random.Random,
    n_windows: int,
    source_tag: str,
    lengths=(5, 26),
) -> list[dict]:
    adj: dict[int, set[int]] = defaultdict(set)
    touched = set()
    for name, qs, _ in circuit_gates:
        touched.update(qs)
        if len(qs) == 2:
            adj[qs[0]].add(qs[1])
            adj[qs[1]].add(qs[0])
    qubits = sorted(touched)
    if len(qubits) < 2:
        return []
    out = []
    for _ in range(n_windows * 3):
        if len(out) >= n_windows:
            break
        k = rng.choices([2, 3, 4], weights=[0.22, 0.45, 0.33])[0]
        if len(qubits) < k:
            continue
        qs = _grow_qubit_subset(qubits, adj, k, rng)
        qset = set(qs)
        local_idx = {q: i for i, q in enumerate(qs)}
        local_gates: list[Gate] = []
        for name, gqs, ang in circuit_gates:
            if all(q in qset for q in gqs):
                local_gates.append(make_gate(name, [local_idx[q] for q in gqs], ang))
        if len(local_gates) < 4:
            continue
        L = min(len(local_gates), rng.randint(lengths[0], lengths[1]))
        start = 0 if len(local_gates) <= L else rng.randint(0, len(local_gates) - L)
        seg = local_gates[start : start + L]
        # Skip pure single-qubit trivial sequences with <2 gates on 2+ wires? Keep variety; dedup later.
        span = max(qs) - min(qs) + 1
        out.append(
            {
                "gates": seg,
                "n": k,
                "orig_qubits": qs,
                "span": span,
                "source": source_tag,
            }
        )
    return out


def _random_structured_circuit(
    kind: str, n: int, length: int, rng: random.Random
) -> list[Gate]:
    gates: list[Gate] = []
    cliff_ang = [
        math.pi / 2,
        -math.pi / 2,
        math.pi / 4,
        -math.pi / 4,
        3 * math.pi / 4,
        -3 * math.pi / 4,
        math.pi,
    ]
    t_ang = [math.pi / 4, -math.pi / 4, math.pi / 8, -math.pi / 8, math.pi / 2]
    generic_ang = [0.3, -0.5, 0.7, 1.1, -0.35, math.pi / 3, 2 * math.pi / 5]
    for _ in range(length):
        if kind == "cnot_dihedral":
            name = rng.choice(["cx", "rz", "rz", "x", "h"])
        elif kind == "clifford_t":
            name = rng.choice(["h", "cx", "rz", "rz"])
        elif kind == "phase_block":
            name = rng.choice(["cx", "cx", "rz"])
        else:  # pauli / general rotations
            name = rng.choice(["cx", "rz", "h", "x"])
        if name == "cx" and n >= 2:
            a, b = rng.sample(range(n), 2)
            gates.append(make_gate("cx", [a, b]))
        elif name == "rz":
            if kind == "cnot_dihedral":
                ang = rng.choice([math.pi / 2, -math.pi / 2, math.pi])
            elif kind == "clifford_t":
                ang = rng.choice(t_ang)
            elif kind == "phase_block":
                ang = rng.choice(cliff_ang + [math.pi / 8, -math.pi / 8])
            else:
                ang = rng.choice(t_ang + generic_ang)
            q = rng.randrange(n)
            gates.append(make_gate("rz", [q], ang))
        else:
            q = rng.randrange(n)
            gates.append(make_gate(name, [q]))
    return gates


def build_window_corpus(
    seed: int = 20261230, n_mining_target: int = 3400, n_holdout: int = 240
):
    rng = random.Random(seed)
    candidates: list[dict] = []

    # 1. Benchmark QASM files (188)
    bench_files = sorted(glob.glob("data/benchmarks/**/*.qasm", recursive=True))
    for f in bench_files:
        try:
            if os.path.getsize(f) > 2_000_000:
                continue
            text = "\n".join(
                Path(f)
                .read_text(encoding="utf-8", errors="ignore")
                .splitlines()[:20000]
            )
            gates, nq = parse_qasm_gates(text, decompose=True, max_gates=6000)
            if nq >= 2 and len(gates) >= 6:
                nwin = 8 if nq <= 12 else 12
                for _w in extract_windows_from_circuit(
                    gates, nq, rng, nwin, "bench_qasm"
                ):
                    _w["origin_circuit"] = str(f)
                    candidates.append(_w)
        except Exception:
            continue

    # 2. QASMBench QASM files (subset spread across sizes)
    qb_files = sorted(glob.glob("runs/corpus_raw/qasmbench/**/*.qasm", recursive=True))
    rng.shuffle(qb_files)
    used_qb = 0
    for f in qb_files:
        if used_qb >= 150:
            break
        try:
            if os.path.getsize(f) > 500_000:
                continue
            text = "\n".join(
                Path(f)
                .read_text(encoding="utf-8", errors="ignore")
                .splitlines()[:12000]
            )
            gates, nq = parse_qasm_gates(text, decompose=True, max_gates=5000)
            if 2 <= nq <= 40 and 10 <= len(gates):
                for _w in extract_windows_from_circuit(gates, nq, rng, 10, "qasmbench"):
                    _w["origin_circuit"] = str(f)
                    candidates.append(_w)
                used_qb += 1
        except Exception:
            continue

    # 3. MQTBench circuits
    mqt_used = 0
    try:
        import sys, pkgutil, importlib

        if "runs/vendor" not in sys.path:
            sys.path.insert(0, "runs/vendor")
        import mqt.bench.benchmarks as b

        for m in pkgutil.walk_packages(b.__path__, prefix=b.__name__ + "."):
            try:
                importlib.import_module(m.name)
            except Exception:
                pass
        from mqt.bench.benchmarks._registry import registered_benchmarks

        reg = registered_benchmarks()
        names = sorted(reg.keys())
        rng.shuffle(names)
        for name in names[:45]:
            info = reg[name]
            for nq in (4, 5):
                try:
                    qc = info.factory(nq)
                    gates, nq2 = circuit_to_core_gates(qc)
                    if len(gates) >= 5:
                        for _w in extract_windows_from_circuit(
                            gates, nq2, rng, 8, f"mqtbench:{name}"
                        ):
                            _w["origin_circuit"] = f"mqtbench:{name}:{nq2}"
                            candidates.append(_w)
                        mqt_used += 1
                        break
                except Exception:
                    continue
    except Exception as e:
        print("MQTBench load warning:", e)

    # 4. Random structured circuits (including non-contiguous wire placements)
    kinds = ["cnot_dihedral", "clifford_t", "phase_block", "pauli"]
    for i in range(280):
        kind = kinds[i % len(kinds)]
        n_w = rng.choice([3, 4, 5, 6])
        G = _random_structured_circuit(kind, n_w, rng.randint(18, 45), rng)
        for _w in extract_windows_from_circuit(G, n_w, rng, 10, f"rand:{kind}"):
            _w["origin_circuit"] = f"rand:{kind}:instance{i}"
            candidates.append(_w)

    rng.shuffle(candidates)
    # Deduplicate by exact sequence on k qubits; limit per unitary fingerprint to avoid redundancy.
    seen_seq = set()
    fp_counts: Counter = Counter()
    uniq = []
    for w in candidates:
        key = (w["n"], tuple(w["gates"]))
        if key in seen_seq:
            continue
        seen_seq.add(key)
        fp = unitary_fingerprint(tuple(w["gates"]), w["n"])
        if fp_counts[fp] >= 3:
            continue
        fp_counts[fp] += 1
        w["u_fp"] = fp
        w.setdefault("origin_circuit", f"unknown:{w['source']}:{w['n']}")
        uniq.append(w)

    # Circuit-level group split: all windows from the same source circuit go to the same side,
    # eliminating sibling-window / source-circuit leakage between mining and held-out.
    origins = sorted({w["origin_circuit"] for w in uniq})
    rng.shuffle(origins)
    holdout_origin_set = set()
    n_h_est = 0
    target_h_win = max(n_holdout * 2, int(len(uniq) * 0.14))
    origin_counts = Counter(w["origin_circuit"] for w in uniq)
    for o in origins:
        holdout_origin_set.add(o)
        n_h_est += origin_counts[o]
        if n_h_est >= target_h_win and len(holdout_origin_set) >= 20:
            break
    holdout, mining = [], []
    for w in uniq:
        if w["origin_circuit"] in holdout_origin_set and len(holdout) < n_holdout:
            holdout.append(w)
        elif (
            w["origin_circuit"] not in holdout_origin_set
            and len(mining) < n_mining_target
        ):
            mining.append(w)
    holdout_fp_final = {w["u_fp"] for w in holdout}
    holdout_origin_final = {w["origin_circuit"] for w in holdout}
    mining = [
        w
        for w in mining
        if w["u_fp"] not in holdout_fp_final
        and w["origin_circuit"] not in holdout_origin_final
    ]

    def serialize(ws):
        return [
            {
                "idx": i,
                "gates": [[g[0], list(g[1]), g[2]] for g in w["gates"]],
                "n": w["n"],
                "orig_qubits": w["orig_qubits"],
                "span": w["span"],
                "source": w["source"],
                "u_fp": w["u_fp"],
                "origin_circuit": w["origin_circuit"],
            }
            for i, w in enumerate(ws)
        ]

    meta = {
        "n_candidates": len(candidates),
        "n_unique": len(uniq),
        "n_mining": len(mining),
        "n_holdout": len(holdout),
        "mqt_circuits_used": mqt_used,
        "qasmbench_circuits_used": used_qb,
        "bench_files_total": len(bench_files),
        "n_distribution_mining": dict(Counter(w["n"] for w in mining)),
        "n_distribution_holdout": dict(Counter(w["n"] for w in holdout)),
        "source_distribution_mining": dict(
            Counter(w["source"].split(":")[0] for w in mining)
        ),
        "fp_overlap_mining_holdout": len(
            holdout_fp_final & {w["u_fp"] for w in mining}
        ),
    }
    return serialize(mining), serialize(holdout), meta
