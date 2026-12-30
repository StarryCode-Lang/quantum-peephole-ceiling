"""Refresh PyZX_full_reduce logical rows using the direct PyZX-gate converter and re-summarize."""
from __future__ import annotations
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from baselines.circuit_methods import b64_encode_qc
from baselines.load_suite import load_suite_circuit
from baselines.run_circuits import (
    IsolatedWorkerPool, WORK_DIR, OUT_DIR, load_ckpt_rows, write_csv_from_rows, summarize_circuits,
)
from qiskit import transpile


def main():
    manifest = json.loads((ROOT / "baselines" / "benchmark_suite_v1.json").read_text(encoding="utf-8"))
    ckpt = WORK_DIR / "circuit_ckpt.jsonl"
    ckpt_map = load_ckpt_rows(ckpt)
    pool = IsolatedWorkerPool(2, WORK_DIR)
    t0 = time.perf_counter()

    def one(entry):
        bid = entry["bench_id"]
        qc = load_suite_circuit(entry, ROOT)
        qc_ref = transpile(qc, basis_gates=["cx", "h", "x", "rz"], optimization_level=0)
        res, err = pool.call("pyzx_logical", {"qc_ref_b64": b64_encode_qc(qc_ref), "entry": entry}, timeout_s=25.0)
        if res is not None and res.get("rows"):
            prow = res["rows"][0]
        else:
            prow = {
                "method": "PyZX_full_reduce", "topo": "logical", "seed": "",
                "status": "timeout" if err == "timeout" else f"failed:{err}",
                "cx_count": "", "depth": "", "num_gates_total": "", "wall_ms": "",
                "equiv_ok": "", "equiv_method": "", "equiv_overlap": "",
                "pyzx_timeout": 1 if err == "timeout" else 0,
                "error": "" if err == "timeout" else (err or "")[:200],
            }
        # normalize flags into all expected keys via run_circuits helper
        from baselines.run_circuits import normalize_row
        nprow = normalize_row(entry, prow)
        return bid, nprow

    try:
        updated = 0
        old_bad_sigs = ("cannot use non-builtin custom instruction", "'swap' is not defined", "cannot import name 'library'")

        def needs_refresh(bid):
            rows = ckpt_map.get(bid, [])
            pz = [r for r in rows if r["method"] == "PyZX_full_reduce"]
            if not pz:
                return True
            err = str(pz[0].get("error", ""))
            return any(s in err for s in old_bad_sigs)

        todo_entries = [e for e in manifest if needs_refresh(e["bench_id"])]
        print(f"[repair_pyzx] refreshing {len(todo_entries)} circuits with broken old-code PyZX rows", flush=True)
        with ThreadPoolExecutor(max_workers=2) as ex:
            for bid, nprow in ex.map(one, todo_entries):
                rows = ckpt_map.get(bid, [])
                rows = [r for r in rows if r["method"] != "PyZX_full_reduce"] + [nprow]
                ckpt_map[bid] = rows
                with open(ckpt, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps({"bench_id": bid, "rows": rows}) + "\n")
                updated += 1
                if updated % 20 == 0:
                    print(f"[repair_pyzx] updated {updated}/240 in {time.perf_counter()-t0:.0f}s", flush=True)
    finally:
        pool.close()

    # rewrite clean ckpt (last-wins dedup) and full CSV
    clean_map = load_ckpt_rows(ckpt)
    with open(ckpt, "w", encoding="utf-8", newline="\n") as f:
        for e in manifest:
            bid = e["bench_id"]
            if bid in clean_map:
                f.write(json.dumps({"bench_id": bid, "rows": clean_map[bid]}) + "\n")
    flat = []
    for e in manifest:
        flat.extend(clean_map.get(e["bench_id"], []))
    write_csv_from_rows(flat, OUT_DIR / "circuit_baselines.csv")
    summarize_circuits()
    ok_pz = sum(1 for r in flat if r["method"] == "PyZX_full_reduce" and r["status"] == "ok")
    print(f"[repair_pyzx] done: PyZX ok={ok_pz}/240, total CSV rows={len(flat)}", flush=True)


if __name__ == "__main__":
    main()
