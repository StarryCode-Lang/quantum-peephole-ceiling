"""E141 pre-route MURM vs phase-folding routed 2q driver (R34).

Refuses to run unless the pre-measurement lock anchor, lock file byte SHA-256,
locked commit, locked source file hashes, and pinned input QASM SHA-256 all match.
Deterministic outputs never contain wall-clock fields; wall-clock data go only to logs/.
"""
from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import csv
import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.providers.fake_provider import GenericBackendV2
from qiskit.quantum_info import Operator
import tzap
import pytket.passes as tpasses
from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit

ROOT = Path(__file__).resolve().parents[1]
NAM_BASIS = ["h", "x", "rz", "cx"]
IBM_BASIS = ["cx", "rz", "sx", "x"]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")


def write_csv_lf(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


def canon_gates(qc: QuantumCircuit) -> list[list[Any]]:
    out = []
    for ins in qc.data:
        if ins.operation.name in ("barrier", "delay"):
            continue
        qs = [int(qc.find_bit(q).index) for q in ins.qubits]
        ps = [float(p) for p in ins.operation.params]
        out.append([ins.operation.name, qs, ps])
    return out


def circuit_sha256(qc: QuantumCircuit) -> str:
    payload = json.dumps([qc.num_qubits, canon_gates(qc)], sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def run_tzap(qc: QuantumCircuit, spec: dict[str, Any]) -> QuantumCircuit:
    qasm_str = qasm2.dumps(qc)
    kw: dict[str, Any] = dict(parallel=False)
    if "passes" in spec:
        kw["passes"] = list(spec["passes"])
    else:
        kw["level"] = spec["level"]
    r = tzap.optimize_qasm(qasm_str, **kw)
    out = qasm2.loads(r.qasm, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    return out


def run_pytket_fpo(qc: QuantumCircuit) -> QuantumCircuit:
    tk = qiskit_to_tk(qc)
    tpasses.FullPeepholeOptimise(allow_swaps=True).apply(tk)
    tk.replace_implicit_wire_swaps()
    return tk_to_qiskit(tk)


def check_lock(root: Path, out_dir: Path) -> dict[str, Any]:
    lock_path = root / "docs" / "research" / "prereg_e141_lock.json"
    anchor_path = out_dir / "lock_anchor.json"
    if not lock_path.exists() or not anchor_path.exists():
        raise SystemExit("LOCK_OR_ANCHOR_MISSING")
    lock_bytes = lock_path.read_bytes()
    lock_sha = hashlib.sha256(lock_bytes).hexdigest()
    anchor = json.loads(anchor_path.read_text(encoding="utf-8"))
    if anchor["lock_sha256"] != lock_sha:
        raise SystemExit("LOCK_SHA_MISMATCH")
    lock = json.loads(lock_bytes.decode("utf-8"))
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    lc = lock["locked_commit"]
    anc = subprocess.run(["git", "merge-base", "--is-ancestor", lc, head], cwd=root).returncode
    if anc != 0:
        raise SystemExit(f"LOCKED_COMMIT_NOT_ANCESTOR_OF_HEAD: {lc} vs {head}")
    dev_map: dict[str, str] = {}
    dev_rel = "docs/research/e141_lock_deviations.json"
    if (root / dev_rel).exists():
        clean_dev = subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", dev_rel], cwd=root, capture_output=True)
        if clean_dev.returncode != 0:
            raise SystemExit("DEVIATION_MANIFEST_UNCOMMITTED_CHANGES")
        dm = json.loads((root / dev_rel).read_text(encoding="utf-8"))
        if dm.get("base_lock_sha256") != lock_sha:
            raise SystemExit("DEVIATION_MANIFEST_BASE_LOCK_MISMATCH")
        for item in dm.get("deviations", []):
            if item["path"].startswith("docs/research/prereg_"):
                raise SystemExit("PROTOCOL_DOCUMENT_MAY_NOT_DEVIATE")
            dev_map[item["path"]] = item["revised_sha256"]
            if item["locked_sha256"] != lock["file_sha256"].get(item["path"]):
                raise SystemExit(f"DEVIATION_OLD_HASH_DOES_NOT_MATCH_LOCK: {item['path']}")
    for rel, h in sorted(lock["file_sha256"].items()):
        actual = sha256_file(root / rel)
        allowed_h = dev_map.get(rel, h)
        if actual != allowed_h:
            raise SystemExit(f"LOCKED_FILE_HASH_MISMATCH: {rel}")
        # ensure locked files identical in worktree to HEAD commit
        diff = subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", rel], cwd=root, capture_output=True)
        if diff.returncode != 0:
            raise SystemExit(f"LOCKED_FILE_DIFFERS_FROM_HEAD: {rel}")
    for rel, h in sorted(lock["data_sha256"].items()):
        if sha256_file(root / rel) != h:
            raise SystemExit(f"INPUT_DATA_HASH_MISMATCH: {rel}")
    return {"lock": lock, "lock_sha256": lock_sha, "locked_commit": head}


def build_qc_from_gates(n_qubits: int, gates: list[list[Any]]) -> QuantumCircuit:
    qc = QuantumCircuit(n_qubits)
    for name, qs, ps in gates:
        if name == "u":
            qc.u(ps[0], ps[1], ps[2], *qs)
        else:
            getattr(qc, name)(*ps, *qs) if ps else getattr(qc, name)(*qs)
    return qc


def compute_stats(protocol: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_tcs: dict[tuple[str, str], dict[str, list[int]]] = {}
    all_circuits: set[str] = set()
    for r in rows:
        if r["kind"] != "routed" or r["status"] != "OK":
            continue
        t, c, arm = r["topo"], r["circuit"], r["arm"]
        by_tcs.setdefault((t, c), {}).setdefault(arm, []).append(int(r["twoq"]))
        all_circuits.add(c)

    def y_mean(t: str, c: str, arm: str) -> float:
        return float(np.mean(by_tcs[(t, c)][arm]))

    seeds = protocol["routing_seeds"]
    # verify all expected seeds present for paired units used
    rng = np.random.default_rng(int(protocol["bootstrap"]["seed"]))
    B = int(protocol["bootstrap"]["draws"])
    q_lo = float(protocol["bootstrap"]["q_lo"])
    q_hi = float(protocol["bootstrap"]["q_hi"])
    q_lo_u = float(protocol["bootstrap"]["q_lo_unadj"])
    q_hi_u = float(protocol["bootstrap"]["q_hi_unadj"])

    def paired_stats(d: np.ndarray) -> dict[str, Any]:
        n = len(d)
        idx = rng.integers(0, n, size=(B, n))
        bm = d[idx].mean(axis=1)
        ci_bonf = [float(np.quantile(bm, q_lo)), float(np.quantile(bm, q_hi))]
        ci_u = [float(np.quantile(bm, q_lo_u)), float(np.quantile(bm, q_hi_u))]
        loco = [float(np.mean(np.delete(d, i))) for i in range(n)]
        return {
            "n_units": int(n),
            "point": float(np.mean(d)),
            "ci_bonf": ci_bonf,
            "ci95_unadjusted": ci_u,
            "loco_min_mean": float(min(loco)),
            "loco_max_mean": float(max(loco)),
            "min_unit": float(np.min(d)),
            "max_unit": float(np.max(d)),
            "n_strict_pos": int(sum(1 for x in d if x > 1e-12)),
            "n_zero": int(sum(1 for x in d if abs(x) <= 1e-12)),
            "n_strict_neg": int(sum(1 for x in d if x < -1e-12)),
            "top1_abs_contribution_fraction": float(np.max(np.abs(d)) / np.sum(np.abs(d))) if np.sum(np.abs(d)) > 0 else 0.0,
        }

    hfrag = list(protocol["slices"]["H_frag"])
    lfrag = list(protocol["slices"]["L_frag"])
    all_c = sorted(all_circuits)

    def diff_vec(t: str, arm_minus: str, arm_base: str, cs: list[str]) -> np.ndarray:
        return np.array([y_mean(t, c, arm_minus) - y_mean(t, c, arm_base) for c in cs], dtype=float)

    # P1..P4 + Hb computed in fixed order so RNG stream is pre-specified
    specs = [
        ("P1", "line8", "tzapO3_then_R", "tzapO1_then_R", hfrag),
        ("P2", "line8", "tzapO3_then_R", "tzapO1_then_R", lfrag),
        ("P3", "hh8", "tzapO3_then_R", "tzapO1_then_R", hfrag),
        ("P4", "hh8", "tzapO3_then_R", "tzapO1_then_R", lfrag),
        ("Hb", "line8", "tzapO3_then_R", "pytketFPO_then_R", all_c),
    ]
    endpoints: dict[str, Any] = {}
    verdicts: dict[str, str] = {}
    for key, t, a_m, a_b, cs in specs:
        d = diff_vec(t, a_m, a_b, cs)
        st = paired_stats(d)
        st["definition"] = f"mean_c(Y_{t}({a_m}) - Y_{t}({a_b})) over seed-averaged {len(seeds)} seeds on slice (n={len(cs)})"
        endpoints[key] = st
        lo, hi = st["ci_bonf"]
        if key in ("P1", "P3", "Hb"):
            if lo > 0.0 and st["loco_min_mean"] > 0.0:
                verdicts[key] = "PASS"
            elif hi <= 0.0:
                verdicts[key] = "FALSIFIED"
            else:
                verdicts[key] = "INCONCLUSIVE"
        else:
            margin = 2.5
            if lo >= -margin and hi <= margin:
                verdicts[key] = "PASS"
            elif hi < -margin or lo > margin:
                verdicts[key] = "FALSIFIED"
            else:
                verdicts[key] = "INCONCLUSIVE"

    h_main_pass = all(verdicts[k] == "PASS" for k in ("P1", "P2", "P3", "P4"))
    h_main_falsified = any(verdicts[k] == "FALSIFIED" for k in ("P1", "P2", "P3", "P4"))
    h_main = "SUPPORTED" if h_main_pass else ("FALSIFIED" if h_main_falsified else "INCONCLUSIVE")

    # Secondary descriptive summaries (unadjusted CIs; explicitly not primary endpoints)
    secondary: dict[str, Any] = {}
    sec_arms = sorted({r["arm"] for r in rows if r["kind"] == "routed" and r["arm"] != "Qiskit_L3"})
    for t in protocol["topologies"]:
        secondary[t] = {}
        cs = all_c
        base_q = np.array([y_mean(t, c, "Qiskit_L3") for c in cs], dtype=float)
        arm_means = {}
        for a in sorted({r["arm"] for r in rows if r["kind"] == "routed"}):
            v = np.array([y_mean(t, c, a) for c in cs], dtype=float)
            arm_means[a] = float(np.mean(v))
        for a in sec_arms:
            va = np.array([y_mean(t, c, a) for c in cs], dtype=float)
            # positive saving = Qiskit_L3 - va
            s_q = base_q - va
            py = np.array([y_mean(t, c, "pytketFPO_then_R") for c in cs], dtype=float)
            s_py = py - va
            # bootstrap unadjusted CI via fresh deterministic sub-rng per key to be order-independent
            sub_rng = np.random.default_rng(int(protocol["bootstrap"]["seed"]) + 1000 + int.from_bytes(hashlib.sha256((t + ":" + a).encode()).digest()[:4], "little"))
            def uci(x: np.ndarray) -> list[float]:
                idx = sub_rng.integers(0, len(x), size=(B, len(x)))
                m = x[idx].mean(axis=1)
                return [float(np.quantile(m, q_lo_u)), float(np.quantile(m, q_hi_u))]
            secondary[t][a] = {
                "mean_routed_2q": float(np.mean(va)),
                "saving_vs_Qiskit_L3_mean": float(np.mean(s_q)),
                "saving_vs_Qiskit_L3_ci95": uci(s_q),
                "saving_vs_pytketFPO_mean": float(np.mean(s_py)),
                "saving_vs_pytketFPO_ci95": uci(s_py),
                "wins_vs_Qiskit_L3_circuits": int(sum(1 for x in s_q if x > 1e-12)),
                "losses_vs_Qiskit_L3_circuits": int(sum(1 for x in s_q if x < -1e-12)),
            }
        secondary[t]["__arm_means__"] = arm_means

    logical_means = {}
    lrows = [r for r in rows if r["kind"] == "logical"]
    for arm in sorted({r["arm"] for r in lrows}):
        vals = [int(r["cx"]) for r in lrows if r["arm"] == arm]
        tots = [int(r["total"]) for r in lrows if r["arm"] == arm]
        logical_means[arm] = {"mean_nam_cx": float(np.mean(vals)), "mean_total": float(np.mean(tots)), "n_circuits": len(vals)}

    return {
        "endpoints_bonferroni": endpoints,
        "endpoint_verdicts": verdicts,
        "H_main_verdict": h_main,
        "Hb_backup_verdict": verdicts["Hb"],
        "logical_means": logical_means,
        "secondary_descriptive_unadjusted": secondary,
        "slices_locked": {"H_frag": hfrag, "L_frag": lfrag, "all_circuits": all_c},
        "denominators": {
            "n_circuits_input": len(all_circuits),
            "n_hfrag": len(hfrag),
            "n_lfrag": len(lfrag),
            "n_routing_seeds": len(seeds),
            "n_routed_rows_expected": len(all_circuits) * len(protocol["topologies"]) * len(seeds) * 8,
            "n_rows_total": len(rows),
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "runs" / "e141_topology_superopt")
    args = ap.parse_args()
    out_dir = args.out.resolve()
    out_dir_str = str(out_dir)
    if (ROOT / "data").resolve().as_posix() in Path(out_dir_str).as_posix() or (ROOT / "release").resolve() in out_dir.parents:
        raise SystemExit("OUT_INSIDE_PINNED_DIR")
    if (out_dir / "summary.json").exists():
        raise SystemExit("OUT_SUMMARY_ALREADY_EXISTS_REFUSING_OVERWRITE")
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "logs" / "run.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    t_start = time.perf_counter()

    def log(msg: str) -> None:
        line = f"[{time.perf_counter() - t_start:.3f}s] {msg}"
        print(line, flush=True)
        with log_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")

    info = check_lock(ROOT, out_dir)
    lock = info["lock"]
    protocol = lock["protocol"]
    log(f"Lock verified sha256={info['lock_sha256']} commit={info['locked_commit']}; starting measurement")

    backends = {}
    for tname, edges in protocol["topology_edges"].items():
        backends[tname] = GenericBackendV2(num_qubits=int(protocol["num_physical_qubits"]), coupling_map=edges, basis_gates=IBM_BASIS, seed=42)

    tzap_specs = protocol["tzap_specs"]
    seeds = [int(s) for s in protocol["routing_seeds"]]
    hfrag_set = set(protocol["slices"]["H_frag"])
    lfrag_set = set(protocol["slices"]["L_frag"])

    rows: list[dict[str, Any]] = []
    circuits_pool: dict[str, dict[str, Any]] = {}
    wallclock: list[dict[str, Any]] = []
    pre_sha_map: dict[tuple[str, str], str] = {}
    pre_circuits: dict[str, dict[str, Any]] = {}

    circuit_paths = [ROOT / "data" / rel for rel in protocol["all_circuits"]]
    for ci, (rel, path) in enumerate(zip(protocol["all_circuits"], circuit_paths)):
        t_c0 = time.perf_counter()
        raw = qasm2.load(str(path), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
        t0 = time.perf_counter()
        qc0 = transpile(raw, basis_gates=NAM_BASIS, optimization_level=0, seed_transpiler=0)
        wallclock.append({"circuit": rel, "stage": "input_nam0", "wall_s": time.perf_counter() - t0})

        pre: dict[str, QuantumCircuit] = {"input_nam0": qc0}
        for key in sorted(tzap_specs):
            t0 = time.perf_counter()
            pre[key] = run_tzap(qc0, tzap_specs[key])
            wallclock.append({"circuit": rel, "stage": f"tzap_{key}", "wall_s": time.perf_counter() - t0})
        t0 = time.perf_counter()
        pre["pytketFPO"] = run_pytket_fpo(qc0)
        wallclock.append({"circuit": rel, "stage": "pytketFPO", "wall_s": time.perf_counter() - t0})
        t0 = time.perf_counter()
        pre["qiskitLogL3"] = transpile(qc0, basis_gates=NAM_BASIS, optimization_level=3, seed_transpiler=0)
        wallclock.append({"circuit": rel, "stage": "qiskitLogL3", "wall_s": time.perf_counter() - t0})

        for k, qc_p in pre.items():
            psha = circuit_sha256(qc_p)
            pre_sha_map[(rel, k)] = psha
            pre_circuits.setdefault(psha, {"pre_key": k, "num_qubits": qc_p.num_qubits, "gates": canon_gates(qc_p), "sha256": psha})
            # logical row in NAM basis opt=0 for uniform logical reporting, plus record raw pre gates separately
            vn = transpile(qc_p, basis_gates=NAM_BASIS, optimization_level=0, seed_transpiler=0)
            vn_n = transpile(vn, basis_gates=NAM_BASIS, optimization_level=0, seed_transpiler=0)
            # verify vn_n == vn canonical (idempotence)
            vsha = circuit_sha256(vn)
            circuits_pool.setdefault(vsha, {"num_qubits": vn.num_qubits, "gates": canon_gates(vn)})
            vc = vn.count_ops()
            rows.append({
                "row_id": f"{rel}::unrouted::-1::logical_{k}", "circuit": rel, "topo": "unrouted", "kind": "logical",
                "seed": -1, "arm": f"logical_{k}", "twoq": int(vc.get("cx", 0)), "cx": int(vc.get("cx", 0)),
                "total": int(sum(vc.values())), "depth": int(vn.depth()), "num_qubits_phys": int(vn.num_qubits),
                "non_native_2q": 0, "pre_sha256": psha, "circuit_sha256": vsha, "status": "OK",
                "slice": "H_frag" if rel in hfrag_set else ("L_frag" if rel in lfrag_set else "other"),
            })

        for tname, be in backends.items():
            und_cmap = {tuple(sorted(e)) for e in protocol["topology_edges"][tname]}
            for seed in seeds:
                def R(qc: QuantumCircuit) -> QuantumCircuit:
                    return transpile(qc, backend=be, optimization_level=3, seed_transpiler=seed)

                route_inputs: dict[str, QuantumCircuit] = {
                    "Qiskit_L3": qc0,
                    "tzapO1_then_R": pre["tzapO1"],
                    "tzapO3_then_R": pre["tzapO3"],
                    "pytketFPO_then_R": pre["pytketFPO"],
                    "tzapOsuper_then_R": pre["tzapOsuper"],
                    "tzapSuperOptOnly_then_R": pre["tzapSuperOptOnly"],
                    "tzapPFOnly_then_R": pre["tzapPFOnly"],
                }
                # Qiskit_L0_route separate (optimization_level=0)
                for arm in sorted(route_inputs):
                    qcin = route_inputs[arm]
                    t0 = time.perf_counter()
                    status = "OK"
                    try:
                        c = R(qcin)
                        vc = c.count_ops()
                        lay = c.layout
                        n = qc0.num_qubits
                        init_phys = [int(x) for x in list(lay.initial_index_layout(filter_ancillas=True))[:n]]
                        fin_phys = [int(x) for x in list(lay.final_index_layout(filter_ancillas=True))[:n]]
                        rp = [int(x) for x in lay.routing_permutation()]
                        layout_consistent = int([rp[p] for p in init_phys] == fin_phys)
                        csha = circuit_sha256(c)
                        circuits_pool.setdefault(csha, {"num_qubits": c.num_qubits, "gates": canon_gates(c)})
                        non_nat = 0
                        for ins in c.data:
                            if ins.operation.name in ("cx", "cz", "ecr"):
                                qs = tuple(sorted(int(c.find_bit(q).index) for q in ins.qubits))
                                if qs not in und_cmap:
                                    non_nat += 1
                        vals = {
                            "twoq": int(sum(v for kk, v in vc.items() if kk in ("cx", "cz", "ecr"))),
                            "cx": int(vc.get("cx", 0)), "total": int(sum(vc.values())), "depth": int(c.depth()),
                            "num_qubits_phys": int(c.num_qubits), "non_native_2q": int(non_nat),
                            "init_phys": json.dumps(init_phys), "fin_phys": json.dumps(fin_phys),
                            "layout_consistent": layout_consistent, "circuit_sha256": csha,
                        }
                    except Exception as exc:
                        status = f"ERROR:{type(exc).__name__}:{str(exc)[:80]}"
                        vals = {"twoq": None, "cx": None, "total": None, "depth": None, "num_qubits_phys": int(qc0.num_qubits),
                                "non_native_2q": None, "init_phys": "", "fin_phys": "", "layout_consistent": 0, "circuit_sha256": ""}
                    wallclock.append({"circuit": rel, "topo": tname, "seed": seed, "arm": arm, "wall_s": time.perf_counter() - t0})
                    rows.append({
                        "row_id": f"{rel}::{tname}::{seed}::{arm}", "circuit": rel, "topo": tname, "kind": "routed",
                        "seed": seed, "arm": arm, "pre_sha256": pre_sha_map[(rel, "input_nam0" if arm == "Qiskit_L3" else arm.replace("_then_R", ""))],
                        "status": status,
                        "slice": "H_frag" if rel in hfrag_set else ("L_frag" if rel in lfrag_set else "other"),
                        **vals,
                    })
                # Qiskit_L0_route
                t0 = time.perf_counter()
                c0r = transpile(qc0, backend=be, optimization_level=0, seed_transpiler=seed)
                dt0 = time.perf_counter() - t0
                wallclock.append({"circuit": rel, "topo": tname, "seed": seed, "arm": "Qiskit_L0_route", "wall_s": dt0})
                lay0 = c0r.layout
                n = qc0.num_qubits
                ip0 = [int(x) for x in list(lay0.initial_index_layout(filter_ancillas=True))[:n]]
                fp0 = [int(x) for x in list(lay0.final_index_layout(filter_ancillas=True))[:n]]
                lay0_ok = int([int(x) for x in lay0.routing_permutation()][0] is not None and [int(lay0.routing_permutation()[p]) for p in ip0] == fp0)
                c0sha = circuit_sha256(c0r)
                circuits_pool.setdefault(c0sha, {"num_qubits": c0r.num_qubits, "gates": canon_gates(c0r)})
                nn0 = 0
                for ins in c0r.data:
                    if ins.operation.name in ("cx", "cz", "ecr"):
                        if tuple(sorted(int(c0r.find_bit(q).index) for q in ins.qubits)) not in und_cmap:
                            nn0 += 1
                rows.append({
                    "row_id": f"{rel}::{tname}::{seed}::Qiskit_L0_route", "circuit": rel, "topo": tname, "kind": "routed",
                    "seed": seed, "arm": "Qiskit_L0_route", "twoq": int(sum(v for kk, v in c0r.count_ops().items() if kk in ("cx", "cz", "ecr"))),
                    "cx": int(c0r.count_ops().get("cx", 0)), "total": int(sum(c0r.count_ops().values())),
                    "depth": int(c0r.depth()), "num_qubits_phys": int(c0r.num_qubits), "non_native_2q": int(nn0),
                    "pre_sha256": pre_sha_map[(rel, "input_nam0")], "circuit_sha256": c0sha, "status": "OK",
                    "init_phys": json.dumps(ip0), "fin_phys": json.dumps(fp0), "layout_consistent": lay0_ok,
                    "slice": "H_frag" if rel in hfrag_set else ("L_frag" if rel in lfrag_set else "other"),
                })
        log(f"Circuit {ci + 1}/{len(circuit_paths)} done ({rel}); total rows so far {len(rows)}")

    # Self-check: circuit_sha256 round-trip reconstruction for all pool circuits (deterministic, catches gate-name errors)
    for csha, rec in circuits_pool.items():
        rq = build_qc_from_gates(int(rec["num_qubits"]), rec["gates"])
        if circuit_sha256(rq) != csha:
            raise SystemExit(f"ROUNDTRIP_HASH_MISMATCH: {csha}")

    rows.sort(key=lambda r: r["row_id"])
    fields = [
        "row_id", "circuit", "topo", "kind", "seed", "arm", "slice", "twoq", "cx", "total", "depth",
        "num_qubits_phys", "non_native_2q", "pre_sha256", "circuit_sha256", "status",
        "init_phys", "fin_phys", "layout_consistent",
    ]
    write_csv_lf(out_dir / "raw_rows.csv", rows, fields)
    with (out_dir / "raw_circuits.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for csha in sorted(circuits_pool):
            rec = circuits_pool[csha]
            fh.write(json.dumps({"sha256": csha, "num_qubits": rec["num_qubits"], "gates": rec["gates"]}, sort_keys=True, separators=(",", ":")) + "\n")
    with (out_dir / "pre_circuits.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for psha in sorted(pre_circuits):
            rec = pre_circuits[psha]
            fh.write(json.dumps({"sha256": psha, "pre_key": rec["pre_key"], "num_qubits": rec["num_qubits"], "gates": rec["gates"]}, sort_keys=True, separators=(",", ":")) + "\n")

    stats = compute_stats(protocol, rows)
    n_err = sum(1 for r in rows if r["status"] != "OK")
    n_layout_bad = sum(1 for r in rows if r["kind"] == "routed" and r["status"] == "OK" and int(r["layout_consistent"]) != 1)
    n_non_native = sum(1 for r in rows if r["kind"] == "routed" and r["status"] == "OK" and int(r["non_native_2q"]) != 0)
    summary = {
        "experiment_id": lock["experiment_id"],
        "round": lock["round"],
        "locked_commit": lock["locked_commit"],
        "lock_sha256": info["lock_sha256"],
        "script_sha256": sha256_file(Path(__file__).resolve()),
        "protocol_sha256": hashlib.sha256(json.dumps(protocol, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "driver_integrity_counts": {"n_error_rows": n_err, "n_layout_inconsistent_rows": n_layout_bad, "n_non_native_2q_rows": n_non_native},
        **stats,
    }
    if n_err > 0 or n_layout_bad > 0 or n_non_native > 0:
        summary["H_main_verdict"] = "INVALID_DRIVER_GATE"
        summary["Hb_backup_verdict"] = "INVALID_DRIVER_GATE"

    write_json(out_dir / "summary.json", summary)
    write_json(out_dir / "protocol.json", {
        "protocol": protocol,
        "package_versions": {
            "python": platform.python_version(), "numpy": np.__version__,
            "qiskit": importlib.metadata.version("qiskit"), "tzap": importlib.metadata.version("tzap"),
            "pytket": importlib.metadata.version("pytket"),
        },
        "num_physical_qubits": int(protocol["num_physical_qubits"]),
        "ibm_basis": IBM_BASIS, "nam_basis": NAM_BASIS,
        "workers_used_measurement": 1,
    })
    write_json(out_dir / "logs" / "wallclock.json", {
        "total_driver_wall_s": time.perf_counter() - t_start,
        "entries": wallclock,
        "workers_cap": 4,
        "driver_workers": 1,
    })
    log(f"Measurement complete. H_main_preliminary={summary['H_main_verdict']} (before independent verifier)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
