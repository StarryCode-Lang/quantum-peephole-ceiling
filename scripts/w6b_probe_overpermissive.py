import sys, json, collections
sys.path.insert(0, '.')
sys.path.insert(0, 'scripts')
from pathlib import Path
import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator
from src.optimisation.certified_landscape import StateGate, _commutes

LIB = Path('data/v13/e43_quartz_rule_import/generation_a/rule_library.json')
lib = json.loads(LIB.read_text(encoding='utf-8'))
sel = [r for r in lib['rules'] if 'source' in r and r.get('rule_family') == 'quartz_v1'
       and r.get('symbolic_status') == 'PASS' and int(r.get('cost_delta', 0)) < 0
       and int(r.get('source_gate_count', 0)) >= 3]
sel.sort(key=lambda r: r['rule_id'])
cache = {}


def U(g, n):
    k = (g.name, tuple(g.qubits), None if g.angle is None else round(float(g.angle), 12), n)
    if k in cache:
        return cache[k]
    qc = QuantumCircuit(n)
    if g.name == 'h':
        qc.h(g.qubits[0])
    elif g.name == 'x':
        qc.x(g.qubits[0])
    elif g.name == 'rz':
        qc.rz(float(g.angle or 0.0), g.qubits[0])
    elif g.name == 'cx':
        qc.cx(*g.qubits)
    m = Operator(qc).data
    cache[k] = m
    return m


def mc(a, b, n):
    return bool(np.allclose(U(a, n) @ U(b, n), U(b, n) @ U(a, n), atol=1e-12))


def ops(rule):
    labels = list(rule['source'].get('parameter_labels') or [])
    ang = {l: 0.11 + 0.07 * i for i, l in enumerate(sorted(set(labels)))}
    out = []
    i = 0
    for o in rule['source']['operations']:
        nm = str(o['name'])
        q = tuple(int(x) for x in o['qubits'])
        a = None
        if nm == 'rz':
            l = labels[i] if i < len(labels) else 'rz_default'
            i += 1
            a = ang.get(l, 0.11)
        out.append(StateGate(nm, q, a))
    return out


bad = collections.Counter()
examples = {}
for rule in sel:
    o = ops(rule)
    L = len(o)
    nq = max(int(rule['source']['num_qubits']), max(max(g.qubits) for g in o) + 1)
    cq = sorted({q for g in o for q in g.qubits})
    for k in range(1, L):
        for nm in ('h', 'x', 'rz'):
            a = 0.37 if nm == 'rz' else None
            for q in cq:
                f = StateGate(nm, (q,), a)
                if _commutes(f, o[k - 1]) is None or _commutes(f, o[k]) is None:
                    continue
                if not (mc(f, o[k - 1], nq) and mc(f, o[k], nq)):
                    continue
                for j in list(range(1, k)) + list(range(k + 2, L + 1)):
                    g = o[j - 1]
                    eng = _commutes(f, g) is not None
                    mat = mc(f, g, nq)
                    if eng and not mat:
                        key = (nm, q, g.name, tuple(g.qubits), _commutes(f, g)[0])
                        bad[key] += 1
                        examples.setdefault(key, (rule['rule_id'], k, j))
print('engine-says-commute but matrix-says-NOT:', sum(bad.values()))
for k, v in bad.most_common(20):
    print(v, k, examples[k])
