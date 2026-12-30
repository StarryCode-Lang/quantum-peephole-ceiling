import json
d=json.load(open('verification_suite/redteam_optimizer_post/pkl_equiv_audit.json'))
rev=[x for x in d['exhaustive_records'] if x.get('bad_dir_edges',0)>0]
print('reverse dir edge rows:', json.dumps(rev, ensure_ascii=False, indent=2))
# check baseline own_equiv_best_ok
br=d['baseline_results']
print('base own_equiv_best_ok true:', sum(1 for x in br if x.get('own_equiv_best_ok')), '/', len(br))
print('base min ov best:', min(x['own_ov_best'] for x in br if x.get('own_ov_best') is not None))
eq_ids={(x['method'],x['id'],x['topo']) for x in d['eq_results']}
print('reverse rows in 64 sample:', [(x['method'],x['id'],x['topo']) in eq_ids for x in rev])
