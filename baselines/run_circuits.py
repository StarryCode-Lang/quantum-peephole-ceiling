"""End-to-end circuit baseline census runner with hard-timeout isolated worker pool.

Reuses persistent subprocess workers (2 workers recommended; spawned via
IsolatedWorkerPool(n_workers=...)) for heavy methods (pytket FPO, tzap O3, PyZX
full_reduce, Qiskit L3 logical/routed) so a runaway native call can be killed and
replaced cleanly without contaminating denominators.
"""
from __future__ import annotations

import csv
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from qiskit import QuantumCircuit, transpile
from qiskit.transpiler import CouplingMap
from qiskit_ibm_runtime.fake_provider import FakeBrisbane

from baselines.circuit_methods import TOPO_NAMES, SEEDS, b64_encode_qc
from baselines.load_suite import load_suite_circuit

OUT_DIR = ROOT / "baselines" / "pre_overhaul"
WORK_DIR = ROOT / "runs" / "baseline_census"
BASIS = ["cx", "h", "x", "rz"]


def build_topology_edges(ns: list[int], *, force: bool = False) -> dict:
    path = OUT_DIR / "topology_edges.json"
    if path.is_file() and not force:
        raise RuntimeError(f"{path} is locked pre-registered evidence; pass force=True to regenerate.")
    fb = FakeBrisbane()
    fb_edges = list(fb.coupling_map.get_edges())
    # undirected adjacency on physical node labels
    adj: dict[int, set[int]] = defaultdict(set)
    for u, v in fb_edges:
        adj[int(u)].add(int(v))
        adj[int(v)].add(int(u))

    doc = {
        "description": "Fixed N-node coupling maps (symmetric bidirectional edges for line/grid/heavy_hex so all methods use identical CouplingMap). Reconstruct via CouplingMap([tuple(e) for e in edges]).",
        "edge_direction_policy": "symmetric_bidirectional",
        "heavy_hex_source": "FakeBrisbane BFS from node 0 (sorted neighbor order), relabeled to 0..N-1",
        "line": {}, "grid": {}, "ibm_heavy_hex": {},
    }
    for n in sorted(set(int(x) for x in ns)):
        # line
        line_und = [[i, i + 1] for i in range(n - 1)]
        # grid: smallest near-square grid, BFS from corner (0,0)
        cols = int(math.ceil(math.sqrt(n)))
        rows = int(math.ceil(n / cols))
        while rows * cols < n:
            rows += 1
        grid_adj: dict[int, list[int]] = defaultdict(list)
        for r in range(rows):
            for c in range(cols):
                u = r * cols + c
                for dr, dc in ((-1, 0), (0, -1), (0, 1), (1, 0)):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < rows and 0 <= cc < cols:
                        grid_adj[u].append(rr * cols + cc)
        # BFS from 0 with sorted neighbors
        seen = {0}
        q = [0]
        order = []
        while q and len(order) < n:
            u = q.pop(0)
            order.append(u)
            for v in sorted(grid_adj[u]):
                if v not in seen:
                    seen.add(v)
                    q.append(v)
        gmap = {orig: i for i, orig in enumerate(order)}
        grid_und_set = set()
        for u in order:
            for v in grid_adj[u]:
                if v in gmap:
                    a, b = gmap[u], gmap[v]
                    grid_und_set.add((min(a, b), max(a, b)))
        grid_und = [list(e) for e in sorted(grid_und_set)]

        # heavy_hex BFS from 0 on undirected adjacency
        seen_h = {0}
        qh = [0]
        order_h = []
        while qh and len(order_h) < n:
            u = qh.pop(0)
            order_h.append(u)
            for v in sorted(adj[u]):
                if v not in seen_h:
                    seen_h.add(v)
                    qh.append(v)
        assert len(order_h) == n, f"heavy hex BFS got {len(order_h)} nodes for n={n}"
        hmap = {orig: i for i, orig in enumerate(order_h)}
        hh_und_set = set()
        for u in order_h:
            for v in adj[u]:
                if v in hmap:
                    a, b = hmap[u], hmap[v]
                    hh_und_set.add((min(a, b), max(a, b)))
        hh_und = [list(e) for e in sorted(hh_und_set)]

        def to_bidir(und):
            out = []
            for a, b in und:
                out.append([a, b])
                out.append([b, a])
            return out

        doc["line"][str(n)] = to_bidir(line_und)
        doc["grid"][str(n)] = to_bidir(grid_und)
        doc["ibm_heavy_hex"][str(n)] = to_bidir(hh_und)

    # Also store metadata about original labels in a sidecar block
    topo_meta = {}
    for n in sorted(set(int(x) for x in ns)):
        topo_meta[str(n)] = "edges verified connected via construction (BFS / line)"
    doc["note"] = topo_meta
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    # verify CouplingMap sizes and connectivity via Qiskit
    for tn in TOPO_NAMES:
        for n in ns:
            cm = CouplingMap([tuple(e) for e in doc[tn][str(n)]])
            assert cm.size() == n or n == 1
    return doc


class WorkerProc:
    def __init__(self, wid: int, log_dir: Path):
        self.wid = wid
        self.log_dir = log_dir
        self.proc: subprocess.Popen | None = None
        self.q: queue.Queue = queue.Queue()
        self.thread: threading.Thread | None = None
        self._start()

    def _start(self):
        logf = open(self.log_dir / f"worker_{self.wid}.stderr.log", "a", encoding="utf-8")
        env = dict(os.environ)
        env["OMP_NUM_THREADS"] = "1"
        env["OPENBLAS_NUM_THREADS"] = "1"
        env["MKL_NUM_THREADS"] = "1"
        env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        self.proc = subprocess.Popen(
            [sys.executable, "-u", str(ROOT / "baselines" / "circuit_worker.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=logf,
            text=True, bufsize=1, env=env, cwd=str(ROOT),
        )
        self._logf = logf
        self.q = queue.Queue()

        def reader(p, q):
            try:
                for ln in p.stdout:
                    try:
                        q.put(json.loads(ln))
                    except Exception:
                        pass
            except Exception:
                pass
            q.put(None)

        self.thread = threading.Thread(target=reader, args=(self.proc, self.q), daemon=True)
        self.thread.start()

    def request(self, op: str, payload: dict, timeout_s: float, req_id: int) -> dict:
        assert self.proc is not None and self.proc.stdin is not None
        self.proc.stdin.write(json.dumps({"req_id": req_id, "op": op, "payload": payload}) + "\n")
        self.proc.stdin.flush()
        try:
            msg = self.q.get(timeout=timeout_s)
        except queue.Empty:
            raise TimeoutError(f"worker {self.wid} op {op} timed out after {timeout_s}s")
        if msg is None:
            raise RuntimeError(f"worker {self.wid} died during op {op}")
        if msg.get("req_id") != req_id:
            raise RuntimeError(f"req_id mismatch got {msg.get('req_id')} expected {req_id}")
        if not msg.get("ok"):
            raise RuntimeError(msg.get("error", "worker error"))
        return msg["result"]

    def kill_and_restart(self):
        try:
            if self.proc is not None:
                self.proc.kill()
                self.proc.wait(timeout=10)
        except Exception:
            pass
        try:
            self._logf.close()
        except Exception:
            pass
        self._start()


class IsolatedWorkerPool:
    """Thread-safe pool with hard kill-on-timeout and lazy respawn."""

    def __init__(self, n_workers: int, log_dir: Path):
        self.n_workers = n_workers
        self.log_dir = log_dir
        self._lock = threading.Lock()
        self._req_counter = 0
        self._avail: queue.Queue[WorkerProc] = queue.Queue()
        self.workers = [WorkerProc(i, log_dir) for i in range(n_workers)]
        for w in self.workers:
            self._avail.put(w)

    def call(self, op: str, payload: dict, timeout_s: float) -> tuple[dict | None, str | None]:
        w = self._avail.get(timeout=max(600.0, timeout_s * 2))
        with self._lock:
            self._req_counter += 1
            rid = self._req_counter
        try:
            res = w.request(op, payload, timeout_s, rid)
            self._avail.put(w)
            return res, None
        except TimeoutError as e:
            w.kill_and_restart()
            self._avail.put(w)
            return None, "timeout"
        except Exception as e:
            # worker crash or protocol error: restart worker and report error (do not auto-retry to avoid loops)
            w.kill_and_restart()
            self._avail.put(w)
            return None, f"worker_error:{type(e).__name__}:{str(e)[:150]}"

    def close(self):
        for w in self.workers:
            try:
                if w.proc is not None:
                    w.proc.kill()
                    w.proc.wait(timeout=10)
            except Exception:
                pass
            try:
                w._logf.close()
            except Exception:
                pass


def fail_rows_for_method(method: str, status: str, err: str, n_seeds: bool, flag_key: str | None = None) -> list[dict]:
    rows = []
    if n_seeds:
        for tn in TOPO_NAMES:
            for s in SEEDS:
                flags = {flag_key: 1} if flag_key else {}
                rows.append({
                    "method": method, "topo": tn, "seed": s, "status": status,
                    "cx_count": "", "depth": "", "num_gates_total": "", "wall_ms": "",
                    "equiv_ok": "", "equiv_method": "", "equiv_overlap": "",
                    "error": err[:200], **flags,
                })
    else:
        flags = {flag_key: 1} if flag_key else {}
        rows.append({
            "method": method, "topo": "logical", "seed": "", "status": status,
            "cx_count": "", "depth": "", "num_gates_total": "", "wall_ms": "",
            "equiv_ok": "", "equiv_method": "", "equiv_overlap": "",
            "error": err[:200], **flags,
        })
    return rows


CSV_FIELDS = [
    "bench_id", "source_class", "family", "num_qubits",
    "method", "topo", "seed", "status", "cx_count", "depth", "num_gates_total", "wall_ms",
    "equiv_ok", "equiv_method", "equiv_overlap",
    "tzap_timeout", "fpo_timeout", "pyzx_timeout", "error",
]


def normalize_row(bench_entry: dict, r: dict) -> dict:
    out = {k: r.get(k, "") for k in CSV_FIELDS}
    out["bench_id"] = bench_entry["bench_id"]
    out["source_class"] = bench_entry["source_class"]
    out["family"] = bench_entry["family"]
    out["num_qubits"] = bench_entry["num_qubits"]
    for k in ("tzap_timeout", "fpo_timeout", "pyzx_timeout"):
        if out[k] == "" or out[k] is None:
            out[k] = 0
    return out


def run_circuit_task(entry: dict, topo_edges: dict, pool: IsolatedWorkerPool, circuit_budget_s: float = 360.0) -> list[dict]:
    bid = entry["bench_id"]
    t_c0 = time.perf_counter()
    budget_exhausted = False

    def budget_left(cap_s: float) -> float:
        rem = circuit_budget_s - (time.perf_counter() - t_c0)
        return max(0.0, min(cap_s, rem))

    qc = load_suite_circuit(entry, ROOT)
    qc_ref = transpile(qc, basis_gates=BASIS, optimization_level=0)
    ref_b64 = b64_encode_qc(qc_ref)
    rows: list[dict] = []

    # 1) fast logical + Qiskit routed (bounded timeout)
    tb1 = budget_left(180.0)
    if tb1 < 5.0:
        res, err = None, "timeout"
    else:
        res, err = pool.call("fast_logical_and_qiskit_routed", {"qc_ref_b64": ref_b64, "entry": entry, "topo_edges": topo_edges}, timeout_s=tb1)
    if res is None:
        rows.extend(fail_rows_for_method("orig", f"failed:{err}", err or "timeout", False))
        rows.extend(fail_rows_for_method("Qiskit_L3_logical", f"failed:{err}", err or "timeout", False))
        rows.extend(fail_rows_for_method("Qiskit_L3_routed", f"failed:{err}", err or "timeout", True))
    else:
        rows.extend(res["rows"])

    # 2) tzap logical (bounded timeout — protects against known >150s tzap hangs on large circuits)
    tz_cap = budget_left(40.0)
    if tz_cap < 5.0:
        res, err = None, "timeout"
    else:
        res, err = pool.call("tzap_logical", {"qc_ref_b64": ref_b64, "entry": entry}, timeout_s=tz_cap)
    tz_flag = "tzap_timeout"
    if res is None:
        rows.extend(fail_rows_for_method("tzap_O3_logical", "timeout", err or "timeout", False, tz_flag))
        rows.extend(fail_rows_for_method("tzap_O3_routed", "upstream_tzap_timeout", "tzap timeout/budget", True, tz_flag))
    else:
        rows.extend(res["rows"])
        qc_z_b64 = res.get("qc_b64")
        r_cap = budget_left(150.0)
        if qc_z_b64 and r_cap >= 10.0:
            r2, e2 = pool.call("route_logical_variant", {"qc_ref_b64": ref_b64, "qc_in_b64": qc_z_b64, "variant": "tzap", "topo_edges": topo_edges}, timeout_s=r_cap)
            if r2 is None:
                rows.extend(fail_rows_for_method("tzap_O3_routed", f"failed:{e2}", e2 or "", True))
            else:
                rows.extend(r2["rows"])
        else:
            rows.extend(fail_rows_for_method("tzap_O3_routed", "upstream_tzap_timeout", "circuit budget exhausted", True, tz_flag))

    # 3) pytket FPO logical (bounded timeout; computed ONCE then routed 15 times)
    fpo_cap = budget_left(40.0)
    if fpo_cap < 5.0:
        res, err = None, "timeout"
    else:
        res, err = pool.call("pytket_logical", {"qc_ref_b64": ref_b64, "entry": entry}, timeout_s=fpo_cap)
    if res is None:
        rows.extend(fail_rows_for_method("pytket_FPO_logical", "timeout", err or "timeout", False, "fpo_timeout"))
        rows.extend(fail_rows_for_method("pytket_FPO_routed", "upstream_fpo_timeout", "fpo timeout/budget", True, "fpo_timeout"))
    else:
        rows.extend(res["rows"])
        qc_tk_b64 = res.get("qc_b64")
        r_cap = budget_left(150.0)
        if qc_tk_b64 and r_cap >= 10.0:
            r2, e2 = pool.call("route_logical_variant", {"qc_ref_b64": ref_b64, "qc_in_b64": qc_tk_b64, "variant": "pytket", "topo_edges": topo_edges}, timeout_s=r_cap)
            if r2 is None:
                rows.extend(fail_rows_for_method("pytket_FPO_routed", f"failed:{e2}", e2 or "", True))
            else:
                rows.extend(r2["rows"])
        else:
            rows.extend(fail_rows_for_method("pytket_FPO_routed", "upstream_fpo_timeout", "circuit budget exhausted", True, "fpo_timeout"))

    # 4) PyZX full_reduce (bounded timeout)
    pz_cap = budget_left(25.0)
    if pz_cap < 5.0:
        res, err = None, "timeout"
    else:
        res, err = pool.call("pyzx_logical", {"qc_ref_b64": ref_b64, "entry": entry}, timeout_s=pz_cap)
    if res is None:
        is_to = err == "timeout"
        rows.extend(fail_rows_for_method("PyZX_full_reduce", "timeout" if is_to else f"failed:{err}", err or "", False, "pyzx_timeout" if is_to else None))
    else:
        rows.extend(res["rows"])

    norm = [normalize_row(entry, r) for r in rows]
    # sanity: expect 50 rows (5 logical + 45 routed)
    if len(norm) != 50:
        print(f"[circuits] WARNING {bid} produced {len(norm)} rows instead of 50", flush=True)
    return norm


def write_csv_from_rows(all_rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".csv.tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in all_rows:
            w.writerow(r)
    tmp.replace(path)


def load_ckpt_rows(ckpt_path: Path) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if not ckpt_path.is_file():
        return out
    for line in ckpt_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            bid = obj["bench_id"]
            out[bid] = obj["rows"]
        except Exception:
            continue
    return out


def run_circuits_census(workers: int = 2, circuit_budget_s: float = 360.0) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    entries = json.loads((ROOT / "baselines" / "benchmark_suite_v1.json").read_text(encoding="utf-8"))
    ns = sorted({int(e["num_qubits"]) for e in entries})
    topo_path = OUT_DIR / "topology_edges.json"
    # Read-only load of locked topology_edges.json (never rewrite pre-registered denominator evidence)
    topo_doc = json.loads(topo_path.read_text(encoding="utf-8"))
    topo_edges = {k: topo_doc[k] for k in TOPO_NAMES}
    print(f"[circuits] loaded locked topology_edges.json for Ns={ns}", flush=True)

    ckpt = WORK_DIR / "circuit_ckpt.jsonl"
    existing = load_ckpt_rows(ckpt)
    todo = [e for e in entries if e["bench_id"] not in existing]
    print(f"[circuits] {len(existing)} circuits already checkpointed, {len(todo)} remaining", flush=True)

    pool = IsolatedWorkerPool(n_workers=workers, log_dir=WORK_DIR)
    lock = threading.Lock()
    done_count = [0]
    t_start = time.perf_counter()
    print(f"[circuits] running with workers={workers}, circuit_budget_s={circuit_budget_s}", flush=True)

    def task(entry):
        bid = entry["bench_id"]
        try:
            rows = run_circuit_task(entry, topo_edges, pool, circuit_budget_s=circuit_budget_s)
        except Exception as e:
            rows = [normalize_row(entry, r) for r in (
                fail_rows_for_method(m, "task_exception", f"{type(e).__name__}:{e}", False)
                for m in ["orig", "Qiskit_L3_logical", "tzap_O3_logical", "pytket_FPO_logical", "PyZX_full_reduce"]
            ) + sum((
                fail_rows_for_method(m, "task_exception", f"{type(e).__name__}:{e}", True)
                for m in ["Qiskit_L3_routed", "tzap_O3_routed", "pytket_FPO_routed"]
            ), [])]
        with lock:
            with open(ckpt, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"bench_id": bid, "rows": rows}) + "\n")
            existing[bid] = rows
            done_count[0] += 1
            dc = done_count[0]
            if dc % 5 == 0 or dc == len(todo):
                flat = []
                for e2 in entries:
                    if e2["bench_id"] in existing:
                        flat.extend(existing[e2["bench_id"]])
                write_csv_from_rows(flat, OUT_DIR / "circuit_baselines.csv")
            elapsed = time.perf_counter() - t_start
            ok_cx = sum(1 for r in rows if r["status"] == "ok" and r["cx_count"] != "")
            print(f"[circuits] finished {bid} (N={entry['num_qubits']}, {entry['family']}) rows_ok={ok_cx}/{len(rows)} progress={dc}/{len(todo)} elapsed={elapsed:.0f}s", flush=True)

    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(task, e) for e in todo]
            for f in futs:
                f.result()
    finally:
        pool.close()

    # final full CSV in manifest order
    final_map = load_ckpt_rows(ckpt)
    flat = []
    for e in entries:
        flat.extend(final_map.get(e["bench_id"], []))
    write_csv_from_rows(flat, OUT_DIR / "circuit_baselines.csv")
    summarize_circuits()
    print(f"[circuits] CSV written ({len(flat)} rows) and summary computed.", flush=True)


def _num(x):
    if x is None or x == "" or x == "None":
        return None
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except Exception:
        return None


def fam_group(fam: str) -> str:
    f = fam.lower()
    if "qaoa" in f:
        return "qaoa"
    if "grover" in f:
        return "grover"
    if "vqe" in f or "variational" in f or "su2" in f or "two_local" in f or "real_amp" in f:
        return "vqe"
    if "draper" in f or "adder" in f or "cdkm" in f or "bigadder" in f:
        return "adder"
    if "qft" in f:
        return "qft"
    if "multiplier" in f or "multiply" in f:
        return "multiplier"
    if "ising" in f:
        return "ising"
    if "random" in f or "clifford" in f or "dihedral" in f or "trotter" in f:
        return "random_or_pauli_synth"
    return fam.split("_")[0] if fam else "other"


def wtl_from_pairs(pairs: list[tuple[float, float]]) -> dict:
    w = sum(1 for a, b in pairs if a < b - 1e-9)  # lower cx is better -> a wins when a < b
    t = sum(1 for a, b in pairs if abs(a - b) <= 1e-9)
    l = sum(1 for a, b in pairs if a > b + 1e-9)
    n = len(pairs)
    return {
        "W": w, "T": t, "L": l, "n_compared": n,
        "win_rate_pct": (100.0 * w / n) if n else None,
        "non_loss_rate_pct": (100.0 * (w + t) / n) if n else None,
    }


def summarize_circuits() -> dict:
    import statistics
    csv_path = OUT_DIR / "circuit_baselines.csv"
    with open(csv_path, "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    manifest = json.loads((ROOT / "baselines" / "benchmark_suite_v1.json").read_text(encoding="utf-8"))
    fam_by_bid = {e["bench_id"]: e["family"] for e in manifest}
    fg_by_bid = {e["bench_id"]: fam_group(e["family"]) for e in manifest}

    logical_methods = ["orig", "Qiskit_L3_logical", "tzap_O3_logical", "pytket_FPO_logical", "PyZX_full_reduce"]
    routed_methods = ["Qiskit_L3_routed", "tzap_O3_routed", "pytket_FPO_routed"]

    by_key = {(r["bench_id"], r["method"], r["topo"], str(r["seed"])): r for r in rows}

    logical_summary = {}
    for m in logical_methods:
        sub = [r for r in rows if r["method"] == m and r["topo"] == "logical"]
        ok_rows = [r for r in sub if r["status"] == "ok" and _num(r["cx_count"]) is not None]
        ok_eq_rows = [r for r in ok_rows if r["equiv_ok"] != "0"]
        cx_all_ok = [float(r["cx_count"]) for r in ok_rows]
        cx_ok_eq = [float(r["cx_count"]) for r in ok_eq_rows]
        status_counts = dict(Counter(r["status"] for r in sub))
        logical_summary[m] = {
            "n_attempted": len(sub), "n_ok": len(ok_rows), "n_ok_and_equiv_passed": len(ok_eq_rows),
            "n_timeout": sum(1 for r in sub if r["status"] == "timeout"),
            "n_failed_or_error": sum(1 for r in sub if r["status"] not in ("ok", "timeout")),
            "n_equiv_unverified": sum(1 for r in ok_rows if r["equiv_ok"] == ""),
            "n_equiv_failed": sum(1 for r in ok_rows if r["equiv_ok"] == "0"),
            "status_counts": status_counts,
            "cx_mean_on_ok": float(np_mean(cx_all_ok)) if cx_all_ok else None,
            "cx_median_on_ok": float(statistics.median(cx_all_ok)) if cx_all_ok else None,
            "cx_mean_on_ok_equiv_ok": float(np_mean(cx_ok_eq)) if cx_ok_eq else None,
            "depth_mean_on_ok": float(np_mean([float(r["depth"]) for r in ok_rows if _num(r["depth"]) is not None])) if cx_all_ok else None,
            "total_gates_mean_on_ok": float(np_mean([float(r["num_gates_total"]) for r in ok_rows if _num(r["num_gates_total"]) is not None])) if cx_all_ok else None,
            "wall_ms_mean_on_ok": float(np_mean([float(r["wall_ms"]) for r in ok_rows if _num(r["wall_ms"]) is not None])) if cx_all_ok else None,
            "wall_ms_median_on_ok": float(statistics.median([float(r["wall_ms"]) for r in ok_rows if _num(r["wall_ms"]) is not None])) if cx_all_ok else None,
        }

    # Common-ok logical comparison sets for fair pairwise and oracle comparisons
    opt_log_methods = ["Qiskit_L3_logical", "tzap_O3_logical", "pytket_FPO_logical", "PyZX_full_reduce"]
    common_log_bids = []
    for e in manifest:
        bid = e["bench_id"]
        ok = True
        for m in opt_log_methods:
            r = by_key.get((bid, m, "logical", ""))
            if not r or r["status"] != "ok" or r["equiv_ok"] == "0" or _num(r["cx_count"]) is None:
                ok = False
                break
        if ok:
            common_log_bids.append(bid)

    for m in logical_methods:
        sub = [by_key[(b, m, "logical", "")] for b in common_log_bids]
        logical_summary[m]["cx_mean_on_common4opt_ok_set"] = float(np_mean([float(r["cx_count"]) for r in sub])) if sub else None
        logical_summary[m]["cx_median_on_common4opt_ok_set"] = float(statistics.median([float(r["cx_count"]) for r in sub])) if sub else None

    # routed per circuit aggregates (5-seed mean and best-of-5)
    per_circ_routed = {}  # (method, topo) -> {bid: {'mean5':..., 'best5':..., 'n_ok_seeds':...}}
    for m in routed_methods:
        for tn in TOPO_NAMES:
            per_circ_routed[(m, tn)] = {}
            for e in manifest:
                bid = e["bench_id"]
                vals = []
                for s in SEEDS:
                    r = by_key.get((bid, m, tn, str(s)))
                    if r and r["status"] == "ok" and r["equiv_ok"] != "0" and _num(r["cx_count"]) is not None:
                        vals.append(float(r["cx_count"]))
                per_circ_routed[(m, tn)][bid] = {
                    "mean5": float(np_mean(vals)) if vals else None,
                    "best5": float(min(vals)) if vals else None,
                    "n_ok_seeds": len(vals),
                }

    routed_summary = {}
    for tn in TOPO_NAMES:
        routed_summary[tn] = {}
        # common circuits where all 3 routed methods have all 5 ok seeds (strict common set)
        common_full5 = [
            e["bench_id"] for e in manifest
            if all(per_circ_routed[(m, tn)][e["bench_id"]]["n_ok_seeds"] == 5 for m in routed_methods)
        ]
        common_any = [
            e["bench_id"] for e in manifest
            if all(per_circ_routed[(m, tn)][e["bench_id"]]["n_ok_seeds"] >= 1 for m in routed_methods)
        ]
        for m in routed_methods:
            vals_mean_all = [v["mean5"] for v in per_circ_routed[(m, tn)].values() if v["mean5"] is not None]
            vals_best_all = [v["best5"] for v in per_circ_routed[(m, tn)].values() if v["best5"] is not None]
            vals_mean_common = [per_circ_routed[(m, tn)][b]["mean5"] for b in common_full5]
            vals_best_common = [per_circ_routed[(m, tn)][b]["best5"] for b in common_full5]
            m_rows = [r for r in rows if r["method"] == m and r["topo"] == tn]
            n_rows_timeout = sum(1 for r in m_rows if r["status"] == "timeout")
            n_rows_upstream_timeout = sum(1 for r in m_rows if r["status"].startswith("upstream_"))
            n_rows_failed_or_error = sum(1 for r in m_rows if r["status"] not in ("ok", "timeout") and not r["status"].startswith("upstream_"))
            n_circuits_with_timeout = sum(
                1 for e in manifest
                if any(by_key.get((e["bench_id"], m, tn, str(s)), {}).get("status", "missing").startswith(("timeout", "upstream_")) for s in SEEDS)
            )
            routed_summary[tn][m] = {
                "n_attempted_circuits_ITT": len(manifest),
                "n_circuits_with_any_ok_seed": len(vals_mean_all),
                "n_circuits_with_all5_ok_seeds": sum(1 for v in per_circ_routed[(m, tn)].values() if v["n_ok_seeds"] == 5),
                "n_circuits_with_any_timeout": n_circuits_with_timeout,
                "n_seed_rows_total": len(m_rows),
                "n_seed_rows_ok": sum(1 for r in m_rows if r["status"] == "ok"),
                "n_seed_rows_timeout": n_rows_timeout,
                "n_seed_rows_upstream_timeout": n_rows_upstream_timeout,
                "n_seed_rows_failed_or_error": n_rows_failed_or_error,
                "n_seed_rows_equiv_unverified": sum(1 for r in m_rows if r["status"] == "ok" and r["equiv_ok"] == ""),
                "n_seed_rows_equiv_ok1": sum(1 for r in m_rows if r["status"] == "ok" and r["equiv_ok"] == "1"),
                "mean5_cx_mean_over_circuits_all_ok": float(np_mean(vals_mean_all)) if vals_mean_all else None,
                "mean5_cx_median_over_circuits_all_ok": float(statistics.median(vals_mean_all)) if vals_mean_all else None,
                "best5_cx_mean_over_circuits_all_ok": float(np_mean(vals_best_all)) if vals_best_all else None,
                "best5_cx_median_over_circuits_all_ok": float(statistics.median(vals_best_all)) if vals_best_all else None,
                "mean5_cx_mean_on_common_all3_ok": float(np_mean(vals_mean_common)) if vals_mean_common else None,
                "best5_cx_mean_on_common_all3_ok": float(np_mean(vals_best_common)) if vals_best_common else None,
            }

        # oracle best-of-baselines across the 3 routed methods
        oracle_mean5_common = []
        oracle_best5_common = []
        for b in common_any:
            ms = [per_circ_routed[(m, tn)][b]["mean5"] for m in routed_methods]
            bs = [per_circ_routed[(m, tn)][b]["best5"] for m in routed_methods]
            oracle_mean5_common.append(min(x for x in ms if x is not None))
            oracle_best5_common.append(min(x for x in bs if x is not None))
        routed_summary[tn]["oracle_best_of_3_routed"] = {
            "n_circuits_compared_common_any_ok": len(common_any),
            "n_circuits_compared_common_all5_ok": len(common_full5),
            "oracle_of_mean5_cx_mean": float(np_mean(oracle_mean5_common)) if oracle_mean5_common else None,
            "oracle_of_mean5_cx_median": float(statistics.median(oracle_mean5_common)) if oracle_mean5_common else None,
            "oracle_of_best5_cx_mean": float(np_mean(oracle_best5_common)) if oracle_best5_common else None,
            "oracle_of_best5_cx_median": float(statistics.median(oracle_best5_common)) if oracle_best5_common else None,
        }

    # Win matrices routed (tzap vs Qiskit L3 etc.) overall and per family group, using mean5 and best5 on common pairs
    win_matrices = {}
    pair_specs = [
        ("tzap_O3_routed", "Qiskit_L3_routed", "tzap_O3_routed vs Qiskit_L3_routed"),
        ("pytket_FPO_routed", "Qiskit_L3_routed", "pytket_FPO_routed vs Qiskit_L3_routed"),
        ("tzap_O3_routed", "pytket_FPO_routed", "tzap_O3_routed vs pytket_FPO_routed"),
    ]
    for tn in TOPO_NAMES:
        win_matrices[tn] = {}
        for m1, m2, label in pair_specs:
            for agg in ("mean5", "best5"):
                overall_pairs = []
                by_fg: dict[str, list] = defaultdict(list)
                for e in manifest:
                    b = e["bench_id"]
                    v1 = per_circ_routed[(m1, tn)][b][agg]
                    v2 = per_circ_routed[(m2, tn)][b][agg]
                    if v1 is not None and v2 is not None:
                        overall_pairs.append((v1, v2))
                        by_fg[fg_by_bid[b]].append((v1, v2))
                per_fg_out = {}
                for fg, plist in sorted(by_fg.items()):
                    rec = wtl_from_pairs(plist)
                    # also compute logical cx W/T/L on same circuits for logic-vs-route divergence
                    lm_pairs = []
                    for e in manifest:
                        if fg_by_bid[e["bench_id"]] != fg:
                            continue
                        b = e["bench_id"]
                        rl1 = by_key.get((b, m1.replace("_routed", "_logical"), "logical", ""))
                        rl2 = by_key.get((b, m2.replace("_routed", "_logical"), "logical", ""))
                        if rl1 and rl2 and rl1["status"] == "ok" and rl2["status"] == "ok" and _num(rl1["cx_count"]) is not None and _num(rl2["cx_count"]) is not None:
                            lm_pairs.append((float(rl1["cx_count"]), float(rl2["cx_count"])))
                    rec["n_family_circuits_total_in_suite"] = sum(1 for e in manifest if fg_by_bid[e["bench_id"]] == fg)
                    if m1 == "tzap_O3_routed" and m2 == "Qiskit_L3_routed":
                        lw = wtl_from_pairs(lm_pairs)  # note: logical lower cx better; W here means tzap logical cx < qiskit logical cx
                        rec["logical_tzap_cx_vs_qiskit_cx_WTL"] = lw
                    per_fg_out[fg] = rec
                win_matrices[tn][f"{label} [{agg}]"] = {
                    "overall": wtl_from_pairs(overall_pairs),
                    "by_family_group": per_fg_out,
                }

    # Logical W/T/L of tzap vs Qiskit L3 and oracle summary
    log_wtl_tz_vs_qiskit_pairs = []
    for b in common_log_bids:
        r1 = by_key[(b, "tzap_O3_logical", "logical", "")]
        r2 = by_key[(b, "Qiskit_L3_logical", "logical", "")]
        log_wtl_tz_vs_qiskit_pairs.append((float(r1["cx_count"]), float(r2["cx_count"])))

    oracle_log_vals = []
    for b in common_log_bids:
        cxs = [float(by_key[(b, m, "logical", "")]["cx_count"]) for m in opt_log_methods]
        oracle_log_vals.append(min(cxs))
    oracle_incl_orig_vals = []
    for b in common_log_bids:
        cxs = [float(by_key[(b, m, "logical", "")]["cx_count"]) for m in opt_log_methods + ["orig"]]
        oracle_incl_orig_vals.append(min(cxs))

    # Pre-stored evidence: tzap wins logically on a family but loses on routed (win_rate < qiskit)
    logic_win_routed_loss = []
    for tn in TOPO_NAMES:
        d = win_matrices[tn][f"tzap_O3_routed vs Qiskit_L3_routed [mean5]"]["by_family_group"]
        for fg, rec in d.items():
            lw = rec.get("logical_tzap_cx_vs_qiskit_cx_WTL")
            if not lw or lw["n_compared"] < 3 or rec["n_compared"] < 3:
                continue
            l_tz_win_frac = lw["win_rate_pct"] / 100.0
            r_tz_win_frac = rec["win_rate_pct"] / 100.0
            if l_tz_win_frac > r_tz_win_frac and l_tz_win_frac >= 0.4:
                logic_win_routed_loss.append({
                    "topology": tn, "family_group": fg,
                    "n_common": rec["n_compared"], "logical_n": lw["n_compared"],
                    "logical_tzap_win_pct": lw["win_rate_pct"], "routed_tzap_win_pct": rec["win_rate_pct"],
                    "routed_tzap_WTL": [rec["W"], rec["T"], rec["L"]],
                    "mean_tzap_minus_qiskit_logical_cx": None,
                })

    # Subset summaries: (1) strict verified common routed subset, (2) N<=10 statevector-verified subset
    def _routed_block_for_bids(bid_list):
        out = {}
        for tn in TOPO_NAMES:
            out[tn] = {"methods": {}, "wtl": {}}
            for m in routed_methods:
                mvals = [per_circ_routed[(m, tn)][b]["mean5"] for b in bid_list if per_circ_routed[(m, tn)][b]["mean5"] is not None]
                bvals = [per_circ_routed[(m, tn)][b]["best5"] for b in bid_list if per_circ_routed[(m, tn)][b]["best5"] is not None]
                out[tn]["methods"][m] = {
                    "n_circuits_with_value": len(mvals),
                    "mean5_cx_mean": float(np_mean(mvals)) if mvals else None,
                    "best5_cx_mean": float(np_mean(bvals)) if bvals else None,
                    "mean5_cx_median": float(statistics.median(mvals)) if mvals else None,
                    "best5_cx_median": float(statistics.median(bvals)) if bvals else None,
                }
            for m1, m2, label in pair_specs:
                for agg in ("mean5", "best5"):
                    pairs = [
                        (per_circ_routed[(m1, tn)][b][agg], per_circ_routed[(m2, tn)][b][agg])
                        for b in bid_list
                        if per_circ_routed[(m1, tn)][b][agg] is not None and per_circ_routed[(m2, tn)][b][agg] is not None
                    ]
                    out[tn]["wtl"][f"{label} [{agg}]"] = wtl_from_pairs(pairs)
            # logical CX on the same subset
            out[tn]["logical_cx_means_on_subset"] = {}
            for m in ["orig", "Qiskit_L3_logical", "tzap_O3_logical", "pytket_FPO_logical"]:
                lvals = [float(by_key[(b, m, "logical", "")]["cx_count"]) for b in bid_list if by_key.get((b, m, "logical", "")) and by_key[(b, m, "logical", "")]["status"] == "ok" and by_key[(b, m, "logical", "")]["equiv_ok"] != "0" and _num(by_key[(b, m, "logical", "")]["cx_count"]) is not None]
                out[tn]["logical_cx_means_on_subset"][m] = float(np_mean(lvals)) if lvals else None
        return out

    verified_bids_by_topo = {}
    for tn in TOPO_NAMES:
        verified_bids_by_topo[tn] = [
            e["bench_id"] for e in manifest
            if all(
                all(
                    (by_key.get((e["bench_id"], m, tn, str(s))) is not None
                     and by_key[(e["bench_id"], m, tn, str(s))]["status"] == "ok"
                     and by_key[(e["bench_id"], m, tn, str(s))]["equiv_ok"] == "1"
                     and by_key[(e["bench_id"], m, tn, str(s))]["equiv_method"].startswith("aer_sv_real_probes_"))
                    for s in SEEDS
                )
                for m in routed_methods
            )
        ]
    verified_subset_summary = {
        "definition": "Per topology, circuits where all 3 routed methods have all 5 seeds status=ok, equiv_ok=1 AND equiv_method starting with 'aer_sv_real_probes_' (genuine 4-probe statevector equivalence via explicit initialize() prepended in Aer, cross-checked vs exact Operator/Statevector). Also reports logical CX means on the same circuits.",
        "by_topology": {
            tn: {
                "n_circuits": len(verified_bids_by_topo[tn]),
                "num_qubits_min_max": ([min(int(next(e['num_qubits'] for e in manifest if e['bench_id'] == b)) for b in bs), max(int(next(e['num_qubits'] for e in manifest if e['bench_id'] == b)) for b in bs)] if bs else None),
                **_routed_block_for_bids(bs)[tn],
            }
            for tn, bs in verified_bids_by_topo.items()
        },
    }

    le10_bids = [e["bench_id"] for e in manifest if int(e["num_qubits"]) <= 10]
    n_le_10_subset_summary = {
        "definition": "All suite circuits with num_qubits<=10 (all re-run with fixed real-probe verifier). Every status=ok non-orig row in this subset has genuine 4-probe layout-aligned Aer statevector equivalence verification via explicit initialize() prepended (equiv_method='aer_sv_real_probes_4probes_*', equiv_ok=1); orig is self_identity. Also includes the strict all-verified common-pair means/WTL over circuits in N<=10 where all 3 routed methods have all 5 seeds verified.",
        "n_circuits": len(le10_bids),
        **_routed_block_for_bids(le10_bids),
    }

    # Circuit-level "logical tzap CX lower but routed worse" phenomenon (tzap_O3 vs Qiskit_L3)
    logic_lower_route_worse = {}
    for tn in TOPO_NAMES:
        compared = 0
        tz_log_win = 0
        tz_log_win_route_loss = 0
        examples = []
        for e in manifest:
            b = e["bench_id"]
            rl_t = by_key.get((b, "tzap_O3_logical", "logical", ""))
            rl_q = by_key.get((b, "Qiskit_L3_logical", "logical", ""))
            vt = per_circ_routed[("tzap_O3_routed", tn)][b]["mean5"]
            vq = per_circ_routed[("Qiskit_L3_routed", tn)][b]["mean5"]
            if not (rl_t and rl_q and rl_t["status"] == "ok" and rl_q["status"] == "ok" and rl_t["equiv_ok"] != "0" and rl_q["equiv_ok"] != "0"):
                continue
            if _num(rl_t["cx_count"]) is None or _num(rl_q["cx_count"]) is None or vt is None or vq is None:
                continue
            compared += 1
            lc_t, lc_q = float(rl_t["cx_count"]), float(rl_q["cx_count"])
            if lc_t < lc_q:
                tz_log_win += 1
                if vt > vq + 1e-9:
                    tz_log_win_route_loss += 1
                    examples.append({
                        "bench_id": b, "family": e["family"], "num_qubits": int(e["num_qubits"]),
                        "tzap_logical_cx": lc_t, "qiskit_l3_logical_cx": lc_q,
                        "logical_cx_saved": lc_q - lc_t,
                        "tzap_routed_mean5_cx": vt, "qiskit_routed_mean5_cx": vq,
                        "routed_mean5_extra_cx": vt - vq,
                    })
        examples.sort(key=lambda d: d["routed_mean5_extra_cx"], reverse=True)
        logic_lower_route_worse[tn] = {
            "n_circuits_compared_both_ok": compared,
            "n_tzap_logical_cx_lower": tz_log_win,
            "n_logic_lower_but_routed_mean5_worse": tz_log_win_route_loss,
            "pct_of_tzap_logical_wins_that_reverse_after_routing": (100.0 * tz_log_win_route_loss / tz_log_win) if tz_log_win else None,
            "pct_of_all_compared_circuits": (100.0 * tz_log_win_route_loss / compared) if compared else None,
            "top15_representative_circuits_by_routed_excess_cx": examples[:15],
        }

    summary = {
        "metric_convention": {
            "basis_gates": BASIS,
            "note": "All methods measured on {cx,h,x,rz}; 2-qubit gates are all cx. 'orig' is canonical input circuit metrics. Logical baselines Qiskit_L3/tzap_O3/pytket_FPO measured on logical CX (and depth/total gates). Routed arms use Qiskit transpile(coupling_map=cm, basis=['cx','h','x','rz'], optimization_level=3, seed_transpiler=s) on top of respective logical circuits (Qiskit L3 router held fixed across routed arms). 5-seed mean and best-of-5 both reported. EQUIVALENCE VERIFICATION DISCLOSURE: qiskit_aer==0.17.2 silently ignores sim.run(initial_statevector=...), so an earlier verifier version only simulated vacuum |0..0> despite labels aer_statevector_2probes_*/4probes_*. All N<=12 circuits (171 circuits, including all 155 N<=10 circuits) were re-processed with a fixed EquivVerifier that prepends explicit QuantumCircuit.initialize(probe) into each batch circuit before composing the candidate and calling save_statevector (4 probes: 2 basis patterns + 2 Gaussian vectors, overlap>=1-1e-9, cross-checked 40/40 positive agreement vs Qiskit Statevector and 200/200 adversarial negative detection vs exact Operator). Re-verification was non-destructive to ITT statuses/CX: equiv fields were only updated when recomputed cx_count matched the checkpointed row exactly. Verified rows carry equiv_method='aer_sv_real_probes_4probes_*' and equiv_ok=1 (all 155 N<=10 circuits have real-probe verification on all status=ok non-orig rows). Rows not verified with real probes (N>12 'unverified_large_n', and partially verified N<=12 leftovers) have equiv_ok blank; remaining un-reproduced legacy vacuum labels were renamed 'aer_sv_vacuum_only_legacy' with equiv_ok blank. Rows with status!='ok' or equiv_ok==0 never count in CX summaries/oracles/win counts; n_attempted includes every failed/timeout row (denominator = 240 per method-topology). Main routed/ITT tables include unverified N>12 rows with status=ok (label layout-aligned only, NOT unitary-verified); verified_subset_summary and n_le_10_subset_summary give explicit real-probe statevector-verified-only views.",
            "timeout_policy": "Hard process-kill timeouts in isolated workers: tzap logical 45s on earliest circuits, 40s cap thereafter; pytket FPO logical 45s early / 40s cap thereafter; PyZX full_reduce 25s; routing variants capped by remaining circuit budget (up to 150-180s per 15-seed batch job; Qiskit fast_logical_and_qiskit_routed cap 180s). Per-circuit wall budget was 360s on the middle resumed batch and 240s on the final resumed batch (first circuits had job-level caps). Timeout rows have status='timeout' or 'upstream_*_timeout', empty cx_count, and flags tzap_timeout/fpo_timeout/pyzx_timeout set accordingly; they remain in n_attempted (ITT denominator) and are excluded from CX means.",
            "denominator_per_method_topology": len(manifest),
        },
        "logical_baselines": logical_summary,
        "logical_common4opt_ok_set_size": len(common_log_bids),
        "logical_oracle": {
            "n_common": len(common_log_bids),
            "oracle_4optimizers_cx_mean": float(np_mean(oracle_log_vals)) if oracle_log_vals else None,
            "oracle_4optimizers_cx_median": float(statistics.median(oracle_log_vals)) if oracle_log_vals else None,
            "oracle_incl_orig_cx_mean": float(np_mean(oracle_incl_orig_vals)) if oracle_incl_orig_vals else None,
        },
        "logical_wtl_tzap_vs_qiskit_l3_cx": wtl_from_pairs(log_wtl_tz_vs_qiskit_pairs),
        "routed_baselines_by_topology": routed_summary,
        "routed_win_matrices": win_matrices,
        "verified_subset_summary": verified_subset_summary,
        "n_le_10_subset_summary": n_le_10_subset_summary,
        "logic_lower_route_worse_circuit_level": logic_lower_route_worse,
        "pre_stored_logic_win_routed_loss_evidence": logic_win_routed_loss,
    }
    out_path = OUT_DIR / "circuit_baselines_summary.json"
    tmp = out_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(out_path)
    # Also save a copy to runs/baseline_census/final_baseline_summary.json
    run_copy = WORK_DIR / "final_baseline_summary.json"
    run_tmp = run_copy.with_suffix(".json.tmp")
    run_tmp.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    run_tmp.replace(run_copy)
    return summary


def np_mean(vals):
    return sum(vals) / len(vals) if vals else float("nan")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--budget", type=float, default=360.0)
    args = ap.parse_args()
    run_circuits_census(workers=args.workers, circuit_budget_s=args.budget)
