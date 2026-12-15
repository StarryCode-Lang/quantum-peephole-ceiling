# W6 红队 · 第 31 轮 · 可执行复核命令

工作目录：`C:/Users/Saturn/Desktop/Q-research`
解释器：`.venv/Scripts/python.exe`（Python 3.12.16，qiskit 2.4.1，numpy 1.26.4）
本目录：`docs/review/science_boost/2026-12-15_w6_redteam/`

所有脚本只读 `data/`、`src/`、`scripts/`、`docs/theory/`、`docs/review/claim_evidence_live.csv`，
只在本目录写文件。单进程，无并行。

## 1 独立语义交换 oracle（不共享引擎动作枚举）

```bash
.venv/Scripts/python.exe -c "
import sys; sys.path.insert(0,'docs/review/science_boost/2026-12-15_w6_redteam')
from semantic_oracle import semantic_commutes
# cx(0,2) vs cx(3,2): same target, different controls
print(semantic_commutes(('cx',(0,2),None), ('cx',(3,2),None)))
# cx(0,1) vs rz(0.0) on the target
print(semantic_commutes(('cx',(0,1),None), ('rz',(1,),0.0)))
# negative control: cx(0,1) vs h(0)
print(semantic_commutes(('cx',(0,1),None), ('h',(0,),None)))
"
```
期望：前两条 `(True, True, 0.0, 0.0)`；第三条 `(False, False, ...)`。

## 2 最小反例（4 比特 3 门 / 2 比特 3 门）

```bash
.venv/Scripts/python.exe -c "
import sys
sys.path.insert(0,'.'); sys.path.insert(0,'scripts')
sys.path.insert(0,'docs/review/science_boost/2026-12-15_w6_redteam')
import semantic_move_probe as probe
from experiments.e45_development_grid.run import RULE_LIBRARY
from src.optimisation.certified_landscape import LandscapeState, StateGate, iter_legal_actions
probe.RULE_LIBRARY = RULE_LIBRARY
st = LandscapeState(4,(StateGate('cx',(0,2)),StateGate('cx',(3,2)),StateGate('cx',(0,2))))
print('engine root actions', [(a.rule_id,a.location,a.cost_delta) for a in iter_legal_actions(st,RULE_LIBRARY,'e44_core_v1')])
for h in (1,2,3):
    print(h, probe.bfs(st,h,False), probe.bfs(st,h,True))
"
```
期望：引擎根动作 `[]`；h=1/2/3 语法 `EXACT_H_LOCAL_OPTIMUM` / `best_cost=3`；语义 `EXACT_ESCAPE` / `escape_depth=2` / `best_cost=1`。

## 3 相邻门对普查（v18 + v19）

```bash
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w6_redteam/census_adjacent_pairs.py
```
输出 `adjacent_pair_census.csv`、`census_summary.json`。
期望：`engine_only_occurrences = 0`（引擎从不过宽）。

## 4 独立 BFS 对齐冻结行（基线臂校验）

```bash
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w6_redteam/validate_bfs.py
```
输出 `bfs_validation.json`。期望 `rows_checked = 1600`、`mismatches = 0`。

## 5 语义边探针

```bash
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w6_redteam/semantic_move_probe.py \
  --panel v18 --limit 1200 --seconds 900 \
  --out docs/review/science_boost/2026-12-15_w6_redteam/v18_semantic_probe_full.csv

.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w6_redteam/semantic_move_probe.py \
  --panel v19 --limit 600 --seconds 600 \
  --out docs/review/science_boost/2026-12-15_w6_redteam/v19_semantic_probe.csv
```
窗口选取是**结果盲**的：按排序后的 (circuit, width, start) 取固定 stride，只保留根 listing 含语义独有相邻交换的窗口。

## 6 分析与重聚合

```bash
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w6_redteam/analyse_probes.py
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w6_redteam/reaggregate.py
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w6_redteam/targeted_checks.py
```
输出 `probe_analysis.json`、`reaggregation.json`、`targeted_checks.json`。

## 7 冻结包哈希核对

```bash
.venv/Scripts/python.exe -c "
import json,hashlib,pathlib
for d in ('data/v18/e107_effect_size_law','data/v19/e117_oos_effect_prediction'):
    p=pathlib.Path(d); m=json.loads((p/'MANIFEST.json').read_text(encoding='utf-8'))
    bad=[n for n,e in m['files'].items() if hashlib.sha256((p/n).read_bytes()).hexdigest()!=e]
    print(d,'mismatched',bad)
"
```
期望：两包均 `[]`。注意两包的 `receipt.json` 未列入 MANIFEST。

## 8 本目录 MANIFEST

```bash
.venv/Scripts/python.exe -c "
import json,hashlib,pathlib
p=pathlib.Path('docs/review/science_boost/2026-12-15_w6_redteam')
m=json.loads((p/'MANIFEST.json').read_text(encoding='utf-8'))
bad=[n for n,e in m['files'].items() if hashlib.sha256((p/n).read_bytes()).hexdigest()!=e]
print('mismatched',bad)
"
```

## 已知限制（复现时必须一并读）

- 面板级影响是 stride 抽样投影，**不是普查**；v18 覆盖 1,132/2,264 受影响窗，v19 覆盖 575/6,894。
- 「受影响窗口」以根 listing 计数，是**下界**（对照组 v19 仍有 1/1,200 行变化）。
- `semantic_move_probe.bfs` 复用引擎的 `iter_legal_actions`（quartz + pair + 语法 exchange），**只替换相邻交换关系**这一个变量；语义判定本身由 `semantic_oracle.py` 独立给出。
- 集群 bootstrap 是自建估计量（seed 20261215，行级重抽），不是 E114 的逐字节复现。
- 本轮**未**重跑 DF-7 判据（`exposable_pairs_complete` / ladder）在语义关系下的表现。
