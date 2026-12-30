"""Windows-spawn-safe parallel experiment runner with true per-task timeout and resume.

Design
------
* Uses ``multiprocessing.get_context('spawn')`` with persistent worker processes (one task queue
  per slot). Worker loop functions are module-level (pickle-safe).
* Task functions are resolved from ``(module, qualname)`` or string ``"module:qualname"`` or a
  module-level callable — never inline lambdas that fail to pickle under Windows ``spawn``.
* TRUE timeout enforcement: if a busy slot exceeds its task timeout, that specific child process
  is ``kill()``ed (other slots' tasks are completely unaffected) and immediately replaced by a fresh
  worker. Timed-out tasks are recorded with ``status == 'TIMEOUT'`` and count in the ITT denominator
  (never silently dropped).
* Crashed worker processes (exitcode != 0 without a result) are recorded as ``status == 'CRASHED'``
  and replaced with fresh workers.
* Atomic/checkpoint-safe output: ONLY the main process writes the JSONL checkpoint (append + flush,
  optional fsync). Existing ``task_id``s in the checkpoint file are skipped on resume, so re-running
  an interrupted batch is idempotent and never duplicates work or changes completed results.
"""

from __future__ import annotations

import importlib
import json
import os
import time
import traceback
from collections import deque
from multiprocessing.context import BaseContext
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

import multiprocessing as mp


# ---------------------------------------------------------------------------
# Built-in top-level self-test task functions (importable for spawn)
# ---------------------------------------------------------------------------


def _selftest_square(x: int, scale: float = 1.0) -> dict[str, float]:
    return {"square": x * x * scale}


def _selftest_sleep(seconds: float) -> dict[str, float]:
    time.sleep(seconds)
    return {"slept": seconds}


def _selftest_fail(msg: str = "boom") -> Any:
    raise RuntimeError(msg)


# ---------------------------------------------------------------------------
# Pickling and JSON safety helpers
# ---------------------------------------------------------------------------


def _func_ref(fn: Any) -> tuple[str, str]:
    """Convert callable or 'module:func' string into a picklable (module, qualname) tuple."""
    if isinstance(fn, str):
        if ":" not in fn:
            raise ValueError("string func must be 'module:qualname'")
        mod, qual = fn.split(":", 1)
        return mod, qual
    if isinstance(fn, tuple) and len(fn) == 2:
        return str(fn[0]), str(fn[1])
    mod = getattr(fn, "__module__", None)
    qual = getattr(fn, "__qualname__", None)
    if mod is None or qual is None or "<locals>" in qual or mod == "__main__":
        raise ValueError(
            f"task function {fn!r} is not spawn-picklable (must be module-level, or pass 'module:qualname')"
        )
    return str(mod), str(qual)


def _resolve_func(mod: str, qual: str) -> Callable[..., Any]:
    obj: Any = importlib.import_module(mod)
    for part in qual.split("."):
        obj = getattr(obj, part)
    return obj


def _json_safe(obj: Any) -> Any:
    """Convert common scientific Python objects into JSON-serializable primitives."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        if isinstance(obj, float) and (obj != obj or obj in (float("inf"), float("-inf"))):
            return str(obj)
        return obj
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_json_safe(v) for v in obj]
    try:
        import numpy as np

        if isinstance(obj, np.ndarray):
            return _json_safe(obj.tolist())
        if isinstance(obj, np.generic):
            return _json_safe(obj.item())
    except Exception:
        pass
    try:
        json.dumps(obj)
        return obj
    except Exception:
        return repr(obj)


def _slot_worker_main(task_q: Any, result_q: Any, worker_tag: int) -> None:
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(k, "1")
    # Ready handshake: task timeout clock starts ONLY after worker process is booted and waiting.
    result_q.put({"__ready__": True, "worker_pid": os.getpid()})
    while True:
        spec = task_q.get()
        if spec is None or (isinstance(spec, dict) and spec.get("__shutdown__")):
            return
        task_id = spec["task_id"]
        t0 = time.perf_counter()
        try:
            fn = _resolve_func(spec["fn_ref"][0], spec["fn_ref"][1])
            args = spec.get("args") or ()
            kwargs = spec.get("kwargs") or {}
            val = fn(*args, **kwargs)
            res = {
                "task_id": task_id,
                "status": "OK",
                "result": _json_safe(val),
                "error": "",
                "elapsed_s": round(time.perf_counter() - t0, 6),
            }
        except Exception as e:
            res = {
                "task_id": task_id,
                "status": "ERROR",
                "result": None,
                "error": f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}",
                "elapsed_s": round(time.perf_counter() - t0, 6),
            }
        result_q.put(res)


class _Slot:
    def __init__(self, ctx: BaseContext, result_q: Any, tag: int, respawn_every: int = 500):
        self.ctx = ctx
        self.result_q = result_q
        self.tag = tag
        self.respawn_every = respawn_every
        self.proc: Any = None
        self.task_q: Any = None
        self.busy_spec: Optional[dict[str, Any]] = None
        self.start_time: float = 0.0
        self.tasks_served = 0
        self.ready = False
        self.boot_start = 0.0
        self.boot_failures = 0
        self.spawn()

    def spawn(self) -> None:
        self.task_q = self.ctx.Queue(maxsize=2)
        self.proc = self.ctx.Process(target=_slot_worker_main, args=(self.task_q, self.result_q, self.tag), daemon=True)
        self.proc.start()
        self.tasks_served = 0
        self.ready = False
        self.boot_start = time.perf_counter()

    def assign(self, spec: dict[str, Any]) -> None:
        self.busy_spec = spec
        self.start_time = time.perf_counter()
        self.task_q.put(spec)

    def release(self) -> None:
        self.busy_spec = None
        self.tasks_served += 1
        if self.tasks_served >= self.respawn_every:
            self.kill_and_respawn()

    def kill_and_respawn(self) -> None:
        try:
            self.task_q.close()
        except Exception:
            pass
        if self.proc is not None and self.proc.is_alive():
            self.proc.kill()
        if self.proc is not None:
            self.proc.join(timeout=5)
        self.busy_spec = None
        self.spawn()

    def shutdown(self) -> None:
        try:
            if self.proc is not None and self.proc.is_alive():
                self.task_q.put(None)
        except Exception:
            pass
        for p in [self.proc]:
            if p is not None:
                p.join(timeout=3)
                if p.is_alive():
                    p.kill()
                    p.join(timeout=3)


def _normalize_task(task: Any, idx: int, default_timeout: float) -> dict[str, Any]:
    if isinstance(task, dict):
        if "task_id" not in task:
            task = {**task, "task_id": f"task_{idx:06d}"}
        spec = dict(task)
        if "fn_ref" not in spec:
            spec["fn_ref"] = _func_ref(spec.pop("fn"))
        else:
            spec["fn_ref"] = tuple(spec["fn_ref"])
        spec.setdefault("args", ())
        spec.setdefault("kwargs", {})
        spec["timeout"] = float(spec.get("timeout", default_timeout))
        return spec
    if isinstance(task, (tuple, list)) and len(task) >= 1:
        fn = task[0]
        args = task[1] if len(task) > 1 else ()
        kwargs = task[2] if len(task) > 2 else {}
        return {
            "task_id": f"task_{idx:06d}",
            "fn_ref": _func_ref(fn),
            "args": tuple(args),
            "kwargs": dict(kwargs),
            "timeout": float(default_timeout),
        }
    raise ValueError(f"unsupported task specification: {task!r}")


def load_completed_task_ids(checkpoint_path: str | Path) -> dict[str, dict[str, Any]]:
    """Read JSONL checkpoint, tolerating trailing partial lines; deduplicate by first record."""
    p = Path(checkpoint_path)
    out: dict[str, dict[str, Any]] = {}
    if not p.exists():
        return out
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue  # tolerate crash-truncated last line
            tid = rec.get("task_id")
            if tid is not None and tid not in out:
                out[str(tid)] = rec
    return out


class ParallelRunner:
    """Parallel runner with hard per-task timeout, crash recovery, and idempotent JSONL resume.

    Parameters
    ----------
    max_workers : int, optional
        Worker slots (default ``min(8, os.cpu_count() or 4)``; callers can pass any value).
    task_timeout : float
        Default wall-clock timeout per task in seconds (individual task dicts may override ``timeout``).
    checkpoint_path : str or Path, optional
        JSONL output file written ONLY by the main process. If it exists, already-recorded
        ``task_id``s are skipped (resume / ITT idempotency).
    max_tasks_per_slot : int
        Recycle worker process after this many completed tasks (bounds memory growth).

    Usage
    -----
    >>> tasks = [{"task_id": "t1", "fn": "src.benchmarks.runner:_selftest_square", "args": (3,)}]
    >>> runner = ParallelRunner(max_workers=2, task_timeout=30, checkpoint_path="runs/.../out.jsonl")
    >>> records = runner.run(tasks)
    """

    def __init__(
        self,
        max_workers: Optional[int] = None,
        task_timeout: float = 300.0,
        checkpoint_path: Optional[str | Path] = None,
        max_tasks_per_slot: int = 500,
        fsync_every: int = 50,
    ):
        self.max_workers = int(max_workers) if max_workers else min(8, os.cpu_count() or 4)
        self.task_timeout = float(task_timeout)
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else None
        self.max_tasks_per_slot = int(max_tasks_per_slot)
        self.fsync_every = max(1, int(fsync_every))

    def run(self, tasks: Iterable[Any]) -> list[dict[str, Any]]:
        """Execute tasks, skipping already-checkpointed task_ids, returning all records in input order.

        Note: previously checkpointed tasks are returned by reading their JSONL records so the
        returned list corresponds to ``tasks`` input order; any requested task not in checkpoint
        is executed now.
        """
        task_list = list(tasks)
        specs = [_normalize_task(t, i, self.task_timeout) for i, t in enumerate(task_list)]
        # Detect duplicate task_ids in input (reject to keep resume semantics unambiguous)
        ids = [s["task_id"] for s in specs]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate task_id values in input task list")

        done_map = load_completed_task_ids(self.checkpoint_path) if self.checkpoint_path else {}
        todo = [s for s in specs if str(s["task_id"]) not in done_map]

        if todo:
            if self.checkpoint_path:
                self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            ctx = mp.get_context("spawn")
            result_q = ctx.Queue()
            slots = [_Slot(ctx, result_q, tag=i, respawn_every=self.max_tasks_per_slot) for i in range(self.max_workers)]
            pending_q: deque[dict[str, Any]] = deque(todo)
            fh = open(self.checkpoint_path, "a", encoding="utf-8") if self.checkpoint_path else None
            writes_since_fsync = 0
            try:
                while pending_q or any(sl.busy_spec is not None for sl in slots):
                    # Assign to idle, booted-and-ready slots (timeout clock starts here, not during spawn bootstrap)
                    for sl in slots:
                        if sl.busy_spec is None and sl.ready and pending_q:
                            sl.assign(pending_q.popleft())

                    # Poll result queue (non-blocking)
                    got_any = False
                    while True:
                        try:
                            msg = result_q.get_nowait()
                        except Exception:
                            break
                        if msg.get("__ready__"):
                            for sl in slots:
                                if sl.proc is not None and sl.proc.pid == msg.get("worker_pid"):
                                    sl.ready = True
                                    sl.boot_failures = 0
                                    break
                            got_any = True
                            continue
                        tid = msg["task_id"]
                        matched = False
                        for sl in slots:
                            if sl.busy_spec is not None and str(sl.busy_spec["task_id"]) == str(tid):
                                msg["itt_included"] = True
                                msg["checkpointed_at"] = time.time()
                                if fh is not None:
                                    fh.write(json.dumps(msg, ensure_ascii=False) + "\n")
                                    fh.flush()
                                    writes_since_fsync += 1
                                    if writes_since_fsync >= self.fsync_every:
                                        os.fsync(fh.fileno())
                                        writes_since_fsync = 0
                                done_map[str(tid)] = msg
                                sl.release()
                                matched = True
                                break
                        if not matched:
                            # Late message from a previously killed/restarted worker: ignore (ITT already recorded).
                            pass
                        got_any = True

                    # Check timeouts, crashed busy slots, and dead/stuck bootstrap slots
                    now = time.perf_counter()
                    for sl in slots:
                        if sl.busy_spec is None:
                            if not sl.ready and sl.proc is not None:
                                if not sl.proc.is_alive() or (now - sl.boot_start) > 180.0:
                                    sl.boot_failures += 1
                                    if sl.boot_failures > 5:
                                        raise RuntimeError("worker process failed to bootstrap after multiple retries")
                                    sl.kill_and_respawn()
                            continue
                        elapsed = now - sl.start_time
                        timeout_s = float(sl.busy_spec["timeout"])
                        if elapsed > timeout_s:
                            rec = {
                                "task_id": str(sl.busy_spec["task_id"]),
                                "status": "TIMEOUT",
                                "result": None,
                                "error": f"task exceeded hard wall-clock timeout of {timeout_s}s (process killed)",
                                "elapsed_s": round(elapsed, 4),
                                "itt_included": True,
                                "checkpointed_at": time.time(),
                            }
                            if fh is not None:
                                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                fh.flush()
                            done_map[rec["task_id"]] = rec
                            sl.kill_and_respawn()
                        elif not sl.proc.is_alive():
                            rec = {
                                "task_id": str(sl.busy_spec["task_id"]),
                                "status": "CRASHED",
                                "result": None,
                                "error": f"worker process exited unexpectedly with exitcode={sl.proc.exitcode}",
                                "elapsed_s": round(elapsed, 4),
                                "itt_included": True,
                                "checkpointed_at": time.time(),
                            }
                            if fh is not None:
                                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                fh.flush()
                            done_map[rec["task_id"]] = rec
                            sl.kill_and_respawn()

                    if not got_any:
                        time.sleep(0.01)
            finally:
                if fh is not None:
                    try:
                        os.fsync(fh.fileno())
                    except Exception:
                        pass
                    fh.close()
                for sl in slots:
                    sl.shutdown()

        return [done_map[str(s["task_id"])] for s in specs if str(s["task_id"]) in done_map]
