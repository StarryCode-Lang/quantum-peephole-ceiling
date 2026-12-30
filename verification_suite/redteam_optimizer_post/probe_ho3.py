import json
h=json.load(open('runs/phaseopt/followup/holdout_summary.json'))
c=h['by_basis']['eagle_ecr']['comparisons']
print(json.dumps(c['PT_port2_vs_tzap']['mean5_verified'], ensure_ascii=False)[:500])
print('top keys of by_basis eagle:', list(h['by_basis']['eagle_ecr'].keys()))
