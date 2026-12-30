"""Subprocess worker loop for isolated circuit baseline execution with hard timeout support.

Protocol: JSON line on stdin {req_id, op, payload} -> one JSON line on stdout {req_id, ok, result|error}.
Stdout is reserved strictly for protocol messages; library prints redirected to stderr.
"""
import contextlib
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main():
    from baselines.circuit_methods import dispatch_op

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception as e:
            sys.stdout.write(json.dumps({"req_id": None, "ok": False, "error": f"bad json: {e}"}) + "\n")
            sys.stdout.flush()
            continue
        rid = msg.get("req_id")
        try:
            with contextlib.redirect_stdout(sys.stderr):
                res = dispatch_op(msg["op"], msg["payload"])
            sys.stdout.write(json.dumps({"req_id": rid, "ok": True, "result": res}) + "\n")
            sys.stdout.flush()
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            sys.stdout.write(json.dumps({"req_id": rid, "ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
