"""Persistent logical-variant cache with original compute-time accounting.

Logical optimization (tzap O1/O3, FPO, PyZX) is topology-independent, so computing
it once per benchmark circuit and reusing it across topologies avoids redundant
work. Crucially, the original logical ``wall_s`` is preserved on every cached
``LogicalResult`` so experiments can charge it to wall-clock budget comparisons.
"""
from __future__ import annotations

import hashlib
import os
import pickle
from typing import Any

from qiskit import QuantumCircuit

from .logical import LogicalResult, fpo_logical, pyzx_logical, tzap_logical


def circuit_hash(qc: QuantumCircuit) -> str:
    key = repr([(i.operation.name, tuple(qc.find_bit(q).index for q in i.qubits), [float(p) for p in i.operation.params if isinstance(p, (int, float))]) for i in qc.data])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:20]


class LogicalCache:
    def __init__(self, cache_dir: str | None = None) -> None:
        self.cache_dir = cache_dir
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)
        self._mem: dict[str, dict[str, LogicalResult]] = {}

    def _path(self, qc: QuantumCircuit) -> str | None:
        if not self.cache_dir:
            return None
        return os.path.join(self.cache_dir, f"{circuit_hash(qc)}.pkl")

    def load(self, qc: QuantumCircuit) -> dict[str, LogicalResult]:
        h = circuit_hash(qc)
        if h in self._mem:
            return self._mem[h]
        p = self._path(qc)
        if p and os.path.exists(p):
            try:
                with open(p, "rb") as f:
                    d = pickle.load(f)
                self._mem[h] = d
                return d
            except Exception:
                pass
        return {}

    def save(self, qc: QuantumCircuit, d: dict[str, LogicalResult]) -> None:
        h = circuit_hash(qc)
        self._mem[h] = d
        p = self._path(qc)
        if p:
            tmp = p + f".{os.getpid()}.tmp"
            with open(tmp, "wb") as f:
                pickle.dump(d, f)
            os.replace(tmp, p)

    def get(
        self,
        qc: QuantumCircuit,
        methods: tuple[str, ...] = ("tzap_O1", "tzap_O3", "FPO", "pzx"),
        tzap_o1_timeout: float = 5.0,
        tzap_o3_timeout: float = 10.0,
        fpo_timeout: float = 25.0,
        pzx_timeout: float = 12.0,
        compute_missing: bool = True,
    ) -> dict[str, LogicalResult]:
        cached = dict(self.load(qc))
        for m in methods:
            if m in cached:
                continue
            if not compute_missing:
                continue
            if m == "tzap_O1":
                res = tzap_logical(qc, "O1", timeout_s=tzap_o1_timeout)
            elif m == "tzap_O3":
                res = tzap_logical(qc, "O3", timeout_s=tzap_o3_timeout)
            elif m == "FPO":
                res = fpo_logical(qc, timeout_s=fpo_timeout)
            elif m == "pzx":
                res = pyzx_logical(qc, timeout_s=pzx_timeout)
            elif m == "pzx_fpo":
                rp = cached.get("pzx") or self.get(qc, ("pzx",))
                if "pzx" not in cached:
                    cached["pzx"] = rp["pzx"]
                if rp["pzx"].ok and rp["pzx"].qc is not None:
                    res = fpo_logical(rp["pzx"].qc, timeout_s=fpo_timeout)
                    res.method = "pzx_fpo"
                    res.wall_s += rp["pzx"].wall_s
                else:
                    res = LogicalResult(None, False, "pzx_failed", "pzx_fpo", 0.0)
            else:
                raise ValueError(f"Unknown cached logical method {m}")
            cached[m] = res
            self.save(qc, cached)
        return cached
