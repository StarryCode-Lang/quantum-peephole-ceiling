import json
import numpy as np

h = json.load(open('runs/phaseopt/followup/holdout_summary.json'))
tids = [t['id'] for t in h['task_metadata']]
recs = [json.loads(l) for l in open('runs/phaseopt/followup/holdout_raw.jsonl', encoding='utf-8') if l.strip()]
SEEDS = [42, 1, 7, 123, 2024]
res = {}
for b in ('eagle_ecr', 'heron_cz'):
    mv, mr = {}, {}
    for tid in tids:
        for m in ('orig', 'tzap', 'PT_pure', 'tzap_PT'):
            sub = {r['seed']: r for r in recs if r['basis_name'] == b and r['task_id'] == tid and r['method'] == m}
            vv = [sub[s]['routed_2q'] for s in SEEDS if s in sub and sub[s]['included_verified']]
            va = [sub[s]['routed_2q'] for s in SEEDS if s in sub and sub[s]['routed_2q'] is not None]
            mv[(tid, m)] = float(np.mean(vv)) if len(vv) == 5 else None
            mr[(tid, m)] = float(np.mean(va)) if va else None
    for pk, m1, m2 in (('PT_port2', 'PT_pure', 'tzap_PT'), ('base_port2', 'orig', 'tzap')):
        for tid in tids:
            a, c = mv[(tid, m1)], mv[(tid, m2)]
            mv[(tid, pk)] = min(a, c) if (a is not None and c is not None) else None
    its = {}
    for tid in tids:
        oref = mv[(tid, 'orig')] if mv[(tid, 'orig')] is not None else mr[(tid, 'orig')]
        for m in ('orig', 'tzap', 'PT_pure', 'tzap_PT'):
            its[(tid, m)] = mv[(tid, m)] if mv[(tid, m)] is not None else oref
        for pk, m1, m2 in (('PT_port2', 'PT_pure', 'tzap_PT'), ('base_port2', 'orig', 'tzap')):
            vs = [x for x in (its[(tid, m1)], its[(tid, m2)]) if x is not None]
            its[(tid, pk)] = min(vs) if vs else None
    for mk, bk in (('PT_port2', 'base_port2'), ('PT_port2', 'tzap')):
        rels, w, t, l = [], 0, 0, 0
        for tid in tids:
            vm, vb = its[(tid, mk)], its[(tid, bk)]
            if vm is None or vb is None or vb <= 0:
                continue
            rels.append((vb - vm) / vb * 100)
            if vm < vb:
                w += 1
            elif vm > vb:
                l += 1
            else:
                t += 1
        res[f'{b}:{mk}_vs_{bk}_ITT'] = {'n': len(rels), 'W_T_L': [w, t, l], 'mean_pct': round(float(np.mean(rels)), 4)}
print(json.dumps(res, ensure_ascii=False, indent=2))
with open('verification_suite/redteam_optimizer_post/verify_itt_exact_out.json', 'w') as f:
    json.dump(res, f, indent=2)
