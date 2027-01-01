"""Persistent pre-warmed subprocess sandboxes for external logical optimizers.

Solves a measured budget-fairness defect of daemon-thread timeouts:
  - Importing `pytket.extensions.qiskit` inside a timed thread takes 5-8s cold on Windows
    (we measured 4.5-6.7s in fresh child processes), so short logical timeouts expired
    DURING imports before any pass ran, yet FPO timeout threads kept running for 10-20s.
  - Timed-out daemon threads keep executing (GIL contention or native C++ CPU burn) and hold
    module-level semaphores, inflating later stages' wall time (measured: reported wall 6.69s
    vs outer wall 9.11s; 2M-add main-thread loop stretched from ~0.10s to 0.38s after timeout).

Architecture:
  - A `SubprocPool` keeps `n_slots` persistent child processes. Every child imports qiskit,
    pytket (`FullPeepholeOptimise`), and pyzx BEFORE printing `READY`. An idle child blocks on
    `sys.stdin` and uses 0% CPU.
  - Pool borrowing uses a `queue.Queue` of idle `_WarmChild` objects: `q.get(timeout=rem)` is
    itself the exclusive checkout lock. On timeout, the checked-out child is NEVER put back;
    instead its entire OS process tree is killed via `taskkill /F /T` (zero residual CPU/GIL),
    and a fresh warm replacement is spawned asynchronously (imports happen in the background
    outside the main worker's GIL and outside budget timing of the current stage).
  - Strict wall-clock budget accounting: `run()` returns only after the child finished or its
    process tree was killed, so elapsed outer wall equals reported `wall_s` within milliseconds.
"""

from __future__ import annotations

import json
import os
import pickle
import queue
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

_CHILD_SRC = r"""
import sys, json, pickle, time, traceback

from qiskit import QuantumCircuit, transpile, qasm2  # noqa: E402
import pytket  # noqa: E402
from pytket.passes import FullPeepholeOptimise  # noqa: E402
from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit  # noqa: E402
import pyzx as zx  # noqa: E402

sys.stdout.write("READY\n")
sys.stdout.flush()


def _qubit_labels(qc):
    out = []
    for r in qc.qregs:
        for i in range(r.size):
            out.append((r.name, i))
    return out


def _align_to_ref(q_tmp, q_ref):
    lout = _qubit_labels(q_tmp)
    lref = _qubit_labels(q_ref)
    inv_ref = {lab: i for i, lab in enumerate(lref)}
    if sorted(lout) != sorted(lref):
        raise RuntimeError("label multiset mismatch")
    q = QuantumCircuit(q_ref.num_qubits)
    q.global_phase = q_tmp.global_phase
    for inst in q_tmp.data:
        if inst.operation.name in ("barrier", "delay"):
            continue
        pos = [q_tmp.find_bit(bit).index for bit in inst.qubits]
        mapped = [inv_ref[lout[j]] for j in pos]
        q.append(inst.operation, mapped, [])
    return q


def _run_job(kind, qc, opts):
    if kind in ("fpo_push", "fpo_mat"):
        q_flat = transpile(
            qc,
            basis_gates=["h", "cx", "x", "rz", "s", "t", "sdg", "tdg", "p", "u", "z", "y", "rx", "ry"],
            optimization_level=0,
        )
        tk = qiskit_to_tk(q_flat)
        FullPeepholeOptimise().apply(tk)
        if kind == "fpo_push":
            q_out = tk_to_qiskit(tk, replace_implicit_swaps=False, perm_warning=False)
            pd = tk.implicit_qubit_permutation()
            pd_list = sorted(
                ([str(k.reg_name), int(k.index[0])], [str(v.reg_name), int(v.index[0])])
                for k, v in pd.items()
            )
            return {
                "kind": kind,
                "qout": q_out,
                "pd_map": pd_list,
                "ref_labels": _qubit_labels(q_flat),
                "pre_labels": _qubit_labels(q_out),
                "extra_swaps": 0,
            }
        tk_sw = tk.copy()
        sw_b = sum(1 for c in tk_sw if c.op.type.name == "SWAP")
        tk_sw.replace_implicit_wire_swaps()
        sw_a = sum(1 for c in tk_sw if c.op.type.name == "SWAP")
        q_tmp = tk_to_qiskit(tk_sw, replace_implicit_swaps=False, perm_warning=False)
        return {"kind": kind, "qout": _align_to_ref(q_tmp, q_flat), "extra_swaps": int(sw_a - sw_b)}
    elif kind == "tzap":
        from tzap.qiskit import optimize as tzap_optimize
        level = opts.get("level", "O3")
        qout = tzap_optimize(qc, level=level, parallel=False)
        return {"kind": kind, "qout": qout}
    elif kind == "pyzx":
        try:
            qs = qasm2.dumps(qc)
            c = zx.Circuit.from_qasm(qs)
        except Exception:
            q_rz = transpile(qc, basis_gates=["h", "cx", "rz", "x"], optimization_level=0)
            c = zx.Circuit.from_qasm(qasm2.dumps(q_rz))
        g = c.to_graph()
        zx.full_reduce(g)
        ec = zx.extract_circuit(g)
        n_full = int(ec.qubits) if isinstance(ec.qubits, int) else int(qc.num_qubits)
        n_full = max(n_full, int(qc.num_qubits))
        import numpy as np
        out = QuantumCircuit(n_full)
        for gt in ec.gates:
            cls = type(gt).__name__
            if cls in ("HAD", "Hadamard") or getattr(gt, "name", "") == "HAD":
                out.h(gt.target)
            elif cls in ("CNOT", "CX") or getattr(gt, "name", "") in ("CNOT", "CX"):
                out.cx(gt.control, gt.target)
            elif cls in ("CZ",) or getattr(gt, "name", "") == "CZ":
                out.cz(gt.control, gt.target)
            elif cls in ("SWAP",) or getattr(gt, "name", "") == "SWAP":
                out.swap(gt.target, gt.control)
            elif cls in ("ZPhase", "Rz") or getattr(gt, "name", "") in ("ZPhase", "Rz"):
                out.rz(float(gt.phase) * np.pi, gt.target)
            elif cls in ("XPhase", "Rx") or getattr(gt, "name", "") in ("XPhase", "Rx"):
                out.rx(float(gt.phase) * np.pi, gt.target)
            else:
                raise ValueError(f"unsupported extracted gate {cls}")
        if out.count_ops().get("swap", 0):
            out = transpile(out, basis_gates=["h", "x", "cx", "rz"], optimization_level=0)
        return {"kind": kind, "qout": out}
    raise ValueError(f"unknown sandbox kind {kind}")


for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    if msg.get("cmd") == "quit":
        break
    job_id = msg["job_id"]
    t0 = time.perf_counter()
    try:
        with open(msg["in_pkl"], "rb") as f:
            qc = pickle.load(f)
        t_load = time.perf_counter()
        res = _run_job(msg["kind"], qc, msg.get("opts") or {})
        t_comp = time.perf_counter() - t_load
        with open(msg["out_pkl"], "wb") as f:
            pickle.dump(res, f, protocol=pickle.HIGHEST_PROTOCOL)
        reply = {"job_id": job_id, "ok": True, "child_compute_s": t_comp}
    except Exception as exc:
        reply = {"job_id": job_id, "ok": False, "error": f"{type(exc).__name__}: {exc}"}
    sys.stdout.write("RES " + json.dumps(reply) + "\n")
    sys.stdout.flush()
"""


def _kill_proc_tree(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=10,
            )
        else:
            import signal

            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.communicate(timeout=5)
    except Exception:
        pass


class _WarmChild:
    def __init__(self, warm_timeout_s: float = 150.0):
        self.proc: subprocess.Popen | None = None
        self.alive = False
        self.tmpdir = tempfile.mkdtemp(prefix="qreach_sb_")
        env = dict(os.environ)
        env["OMP_NUM_THREADS"] = env["OPENBLAS_NUM_THREADS"] = env[
            "MKL_NUM_THREADS"
        ] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        # CRITICAL: stderr MUST be DEVNULL (not an unread PIPE). pytket emits an implicit-wireswap
        # warning on every tk_to_qiskit call; Windows pipe buffer (~4KB) fills after ~20 calls and
        # would permanently deadlock the child on stderr.write().
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "-c", _CHILD_SRC],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            env=env,
            creationflags=flags,
            cwd=os.getcwd(),
        )
        deadline = time.perf_counter() + warm_timeout_s
        while time.perf_counter() < deadline:
            line = self.proc.stdout.readline()
            if not line:
                _kill_proc_tree(self.proc)
                raise RuntimeError(
                    f"Sandbox child died during warm-up rc={self.proc.poll()}"
                )
            if line.strip() == "READY":
                self.alive = True
                return
        _kill_proc_tree(self.proc)
        raise TimeoutError("Sandbox warm-up timed out")

    def close(self) -> None:
        self.alive = False
        try:
            if self.proc and self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        _kill_proc_tree(self.proc)


class SubprocPool:
    """Bounded pool of warm child processes; timeouts hard-kill the tree (zero GIL/CPU leak)."""

    def __init__(self, n_slots: int = 2):
        self.n_slots = max(1, int(n_slots))
        self._idle: queue.Queue[_WarmChild] = queue.Queue(maxsize=self.n_slots)
        self._spawn_sem = threading.BoundedSemaphore(self.n_slots)
        self._seq = 0
        self._seq_lock = threading.Lock()
        self._closed = False

    def warm(self, timeout_s: float = 150.0) -> dict[str, Any]:
        t0 = time.perf_counter()
        threads = [
            threading.Thread(target=self._spawn_into_pool, daemon=True)
            for _ in range(self.n_slots)
        ]
        for t in threads:
            t.start()
        for t in threads:
            rem = max(1.0, timeout_s - (time.perf_counter() - t0))
            t.join(timeout=rem)
        return {
            "n_slots": self.n_slots,
            "warmed_idle": self._idle.qsize(),
            "wall_s": time.perf_counter() - t0,
        }

    def _spawn_into_pool(self) -> None:
        with self._spawn_sem:
            if self._closed:
                return
            try:
                c = _WarmChild()
                if self._closed:
                    c.close()
                    return
                self._idle.put_nowait(c)
            except Exception:
                pass

    def _acquire_child_lazy(self, deadline: float):
        """Idle warm child from queue, else synchronous lazy respawn (NO background spawn storms)."""
        try:
            return self._idle.get_nowait()
        except queue.Empty:
            pass
        rem = deadline - time.perf_counter()
        if rem < 0.25:
            return None
        box = []

        def _do_spawn():
            try:
                box.append(_WarmChild(warm_timeout_s=max(2.0, rem)))
            except Exception as ex:
                box.append(ex)

        th = threading.Thread(target=_do_spawn, daemon=True)
        th.start()
        th.join(timeout=max(0.05, deadline - time.perf_counter()))
        if th.is_alive():
            def _reap_late():
                th.join(timeout=60)
                if box and hasattr(box[0], "close"):
                    box[0].close()

            threading.Thread(target=_reap_late, daemon=True).start()
            return None
        if box and hasattr(box[0], "proc"):
            return box[0]
        return None

    def run(
        self, kind: str, qc: Any, timeout_s: float, opts: dict | None = None
    ) -> dict[str, Any]:
        t_start = time.perf_counter()
        deadline = t_start + max(0.01, float(timeout_s))
        child = self._acquire_child_lazy(deadline)
        if child is None:
            return {
                "ok": False,
                "status": "sandbox_lazy_warm_timeout",
                "wall_s": time.perf_counter() - t_start,
            }

        with self._seq_lock:
            self._seq += 1
            jid = f"{os.getpid()}_{self._seq}"
        in_pkl = os.path.join(child.tmpdir, f"in_{jid}.pkl")
        out_pkl = os.path.join(child.tmpdir, f"out_{jid}.pkl")
        try:
            with open(in_pkl, "wb") as f:
                pickle.dump(qc, f, protocol=pickle.HIGHEST_PROTOCOL)
            payload = (
                json.dumps(
                    {
                        "job_id": jid,
                        "kind": kind,
                        "in_pkl": in_pkl,
                        "out_pkl": out_pkl,
                        "opts": opts or {},
                    }
                )
                + "\n"
            )
            try:
                child.proc.stdin.write(payload)
                child.proc.stdin.flush()
            except Exception:
                child.close()
                return {
                    "ok": False,
                    "status": "sandbox_pipe_broken",
                    "wall_s": time.perf_counter() - t_start,
                }

            # Read ONLY until matching RES line or EOF/timeout; single outstanding job per child guaranteed by Queue checkout.
            result_box: list[str | None] = []

            def _read_one_line():
                try:
                    while True:
                        ln = child.proc.stdout.readline()
                        if not ln or ln.startswith("RES "):
                            result_box.append(ln)
                            return
                except Exception:
                    result_box.append(None)

            rt = threading.Thread(target=_read_one_line, daemon=True)
            rt.start()
            rem = max(0.01, deadline - time.perf_counter())
            rt.join(timeout=rem)
            if rt.is_alive() or not result_box or not result_box[0]:
                # Timeout (or EOF crash): hard kill the whole tree immediately, never reuse this child.
                child.close()
                for fp in (in_pkl, out_pkl):
                    try:
                        os.remove(fp)
                    except OSError:
                        pass
                return {
                    "ok": False,
                    "status": "timeout_killed_tree",
                    "wall_s": time.perf_counter() - t_start,
                }

            rep = json.loads(result_box[0][4:].strip())
            if rep.get("job_id") != jid or not rep.get("ok"):
                return {
                    "ok": False,
                    "status": f"error:{rep.get('error', 'job_id_mismatch')[:160]}",
                    "wall_s": time.perf_counter() - t_start,
                }
            with open(out_pkl, "rb") as f:
                res = pickle.load(f)
            for fp in (in_pkl, out_pkl):
                try:
                    os.remove(fp)
                except OSError:
                    pass
            # Return healthy child back to idle pool for subsequent jobs in this process
            self._idle.put_nowait(child)
            return {
                "ok": True,
                "status": "ok",
                "res": res,
                "child_compute_s": float(rep.get("child_compute_s", 0.0)),
                "wall_s": time.perf_counter() - t_start,
            }
        except Exception as exc:
            child.close()
            return {
                "ok": False,
                "status": f"sandbox_internal:{type(exc).__name__}",
                "wall_s": time.perf_counter() - t_start,
            }

    def close_all(self) -> None:
        self._closed = True
        while True:
            try:
                c = self._idle.get_nowait()
            except queue.Empty:
                break
            c.close()
