import json, hashlib
from pathlib import Path

OUT = Path('docs/review/science_boost/2026-12-07_w6b_redteam')
s = json.loads((OUT / 'summary.json').read_text(encoding='utf-8'))
att = json.loads((OUT / 'attacks.json').read_text(encoding='utf-8'))
sev = {}
for a in att['attacks']:
    sev[a['severity']] = sev.get(a['severity'], 0) + 1
s['attacks'] = {
    'total': len(att['attacks']),
    'by_severity': dict(sorted(sev.items())),
    'ids_by_severity': {k: [a['id'] for a in att['attacks'] if a['severity'] == k]
                        for k in ('H', 'M', 'L')},
    'most_severe': 'A1',
}
s['positive_verifications'] = [v['id'] for v in att['positive_verifications']]
s['verdict'] = {
    'core_claim_holds': 1,
    'statement': (
        "The T-10' upper bound does fail under its own stated hypothesis: 454 BOTH_BLOCKED "
        "placements on 161 distinct frozen-library rules are provably non-closable under an "
        "independent exhaustive exact-unitary exchange oracle. However the headline "
        "'200/210 rules affected' over-counts by 29 rules (LONGER_SIDE_BLOCKED preserves the "
        "bound); the correct figures are 171/210 for a bound-violating placement and 161/210 "
        "for depth = infinity. The published 32/31 L=4 certification is not reproducible from "
        "the pre-registered driver (which would certify 38), and the driver's MANIFEST step "
        "cannot run in the shared output directory."),
}


def sha(p: Path) -> str:
    d = hashlib.sha256()
    with p.open('rb') as fh:
        for c in iter(lambda: fh.read(1 << 20), b''):
            d.update(c)
    return d.hexdigest()


(OUT / 'summary.json').write_text(
    json.dumps(s, indent=2, sort_keys=True) + '\n', encoding='utf-8', newline='')
files = sorted(p for p in OUT.iterdir() if p.is_file() and p.name != 'MANIFEST.json')
man = {'experiment_id': s['experiment_id'], 'files': {p.name: sha(p) for p in files}}
(OUT / 'MANIFEST.json').write_text(
    json.dumps(man, indent=2, sort_keys=True) + '\n', encoding='utf-8', newline='')
print('attacks', sev)
print('files', [p.name for p in files])
