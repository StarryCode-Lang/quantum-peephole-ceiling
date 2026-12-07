import csv, json
from collections import defaultdict, Counter

rows = []
preds = {}
for r in json.load(open('data/v19/e117_oos_effect_prediction/predictions.json', encoding='utf-8'))['rows']:
    preds[(r['cell'], int(r['width']), int(r['start']))] = r
for r in csv.DictReader(open('data/v19/e117_oos_effect_prediction/measurements.csv', newline='', encoding='utf-8')):
    h = int(r['horizon'])
    p = preds[(r['cell'], int(r['width']), int(r['start']))]
    r['pred'] = int(p['pred_h%d' % h])
    r['meas'] = int(r['measured_saving'])
    r['width'] = int(r['width'])
    rows.append(r)
g = defaultdict(lambda: [0, 0])
for r in rows:
    k = (r['cell'].split('::')[0], r['cell'].split('::')[1].split('_')[0], r['width'])
    g[k][1] += 1
    g[k][0] += (r['pred'] == r['meas'])
w = sorted(((v[0] / v[1], k, v[1]) for k, v in g.items()))[:6]
print('regression worst (family,size,width):')
for x in w:
    print('  ', round(x[0], 6), x[1], 'n=', x[2])

rows2 = []
pr = {}
for r in json.load(open('docs/review/science_boost/2026-12-07_w2_main/predictions_new.json', encoding='utf-8'))['rows']:
    pr[(r['cell'], int(r['width']), int(r['start']))] = r
for r in csv.DictReader(open('docs/review/science_boost/2026-12-07_w2_main/measurements_new.csv', newline='', encoding='utf-8')):
    h = int(r['horizon'])
    p = pr[(r['cell'], int(r['width']), int(r['start']))]
    r['pred'] = int(p['pred_closure_h%d' % h])
    r['meas'] = int(r['measured_saving'])
    r['width'] = int(r['width'])
    rows2.append(r)
g2 = defaultdict(lambda: [0, 0])
for r in rows2:
    k = (r['cell'].split('::')[0], r['cell'].split('::')[1].split('_')[0], r['width'])
    g2[k][1] += 1
    g2[k][0] += (r['pred'] == r['meas'])
w2 = sorted(((v[0] / v[1], k, v[1]) for k, v in g2.items()))[:6]
print('confirmatory worst (family,size,width):')
for x in w2:
    print('  ', round(x[0], 6), x[1], 'n=', x[2])
print('confirmatory statuses', Counter(r['status'] for r in rows2))
print('confirmatory blank meas', sum(1 for r in rows2 if r['measured_saving'] == ''))
print('confirmatory over', sum(1 for r in rows2 if r['pred'] > r['meas']))
print('regression over', sum(1 for r in rows if r['pred'] > r['meas']))
