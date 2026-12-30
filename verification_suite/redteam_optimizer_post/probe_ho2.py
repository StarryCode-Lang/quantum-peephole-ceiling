import json
h=json.load(open('runs/phaseopt/followup/holdout_summary.json'))
c=h['by_basis']['eagle_ecr']['comparisons']
for k,v in c.items():
    print(k, {kk: (vv.get('n'), vv.get('W_T_L'), vv.get('mean_rel_pct') or vv.get('mean_rel_change_pct') or list(vv.items())[:3]) for kk,vv in v.items() if isinstance(vv,dict)})
