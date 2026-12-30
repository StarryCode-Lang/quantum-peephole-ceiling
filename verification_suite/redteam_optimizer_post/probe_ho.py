import json
h=json.load(open('runs/phaseopt/followup/holdout_summary.json'))
bb=h['by_basis']
print('by_basis type', type(bb), list(bb.keys()) if isinstance(bb,dict) else len(bb))
s=json.dumps(bb)
for key in (list(bb.keys()) if isinstance(bb,dict) else []):
    print(key, json.dumps(bb[key], ensure_ascii=False)[:1200])
