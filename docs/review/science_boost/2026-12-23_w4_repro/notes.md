# 第 32 轮 W4 · NB-3：`data/v21/` 封存 T-10'' 全层认证（L≤4 + **L=5** 完整层）

**日期**：2026-12-23 · 归属 W4 / carry-over **NB-3** · 门槛 G-T4-4（P0→P1）

## 0. 结论

**新版本 `data/v21/e123_t10prime_premise_audit/` 封存完整 L∈{3,4,5} 认证层，7 条 P1 判据全 PASS。**
第 31 轮 v20 只封了 L≤4 层（81 实例；L=5 仍 P0）。v21 = 81 + 636 = **717 实例**（= 第 30 轮 W1 的 717 实例集，
`(rule_id, gap_k)` 全层，class priority 同一规则），state_budget 200,000，`time_budget_seconds=None`。

| 认证结果 | v21 | 与第 30 轮的关系 |
|---|---|---|
| certified | **717**（pairs 717） | 同 |
| `PREMISE_OK_BOUND_VIOLATED` | **173**（L=4: 18、L=5: 155；BOTH_BLOCKED 170、SHORTER_SIDE_BLOCKED 3） | 第 30 轮 160 + 第 31 轮 13 条 TRUNCATED 复认证 = **173** ✓ |
| `PREMISE_OK_BOUND_HOLDS` | **544** | 538 + 6 = 544 ✓ |
| `TRUNCATED` | **0** | 第 30 轮 19 条截断全部消除（13 违例 + 6 成立）✓ |
| negative probe | **717/717 `CONTROL_BOUND_RESTORED`** | 全层；v20 81/81 |
| applicability domain | 543/543 强条件；construction 543/543 最优（sum g_k min(k,L-k)） | 同 v20 |
| 自检 | 15/15 | 同 v20 |
| oracle reachability agreement | 717/717 | 同 v20 |

**两次独立运行**（独立输出目录）：
`data/v21/e123_t10prime_premise_audit/`（run A，含 `driver_v21.py`、`verifier_v21.py`）与
`data/v21/e123_t10prime_premise_audit_repro_b/`（run B，仅产物）；**共同 8 文件逐字节一致**
（protocol / audit / summary / enumeration / negative / domain / construction / certify_selection）。

## 1. 判据逐条（`checks.json`）

| # | 判据 | 结果 | 证据 |
|---|---|---|---|
| 1 | 三件套两次运行 sha256 完全相同 | **PASS** | `checks.json.hashes`；8/8 共同文件 0 不一致 |
| 2 | 独立 verifier exit 0 | **PASS** | `verifier_run_a.log` exit 0、`verifier_run_b.log` exit 0 |
| 3 | 被破坏的输入触发失败 | **PASS** | `_corrupt_input`：改 `premise_audit.csv` 第 0 行 `oracle_matrix_contiguous`+1 并重写 MANIFEST 哈希 → `verifier_corrupt.log` **exit 1** |
| 4 | 每个驱动用独立输出目录 | **PASS** | A / B 独立；verifier 只读 |
| 5 | MANIFEST 跳过目录 | **PASS** | 驱动用 `path.is_file()`（`__pycache__` 未列入） |
| 6 | 补齐 isolated/states_seen/expanded/pruned/exactness_status | **PASS** | 表头 + verifier 非空检查 |
| 7 | `time_budget_seconds=None` | **PASS** | protocol `oracle_B.time_budget_seconds=null`；verifier 强制 |

## 2. 缺陷登记（不修旧封存，新路径记录）

- **D5**：`summary.json → scope.l5_stratum_certified = false` 是从 v20 继承的**陈旧字面量**（驱动
  `driver_v21.py:771` 硬编码 False）。实际 `certified_lengths=[3,4,5]`、`violated_by_L={"4":18,"5":155}`、
  `pairs_in_scope=717` 均表明 L=5 已认证；verifier 不检查该字段。**引用时以 `certification` 与
  `certified_lengths` 为准，不要引用 `l5_stratum_certified`。** 若需彻底消除，需新版本重封。
- **与第 31 轮 W1 task-B 的数字区别（不是矛盾）**：task-B 的 `SHORTER_SIDE_BLOCKED` 认证是另一批
  59 个实例（W6b `independent_recompute.csv`，filler 角度 0.37），与 v21 的 59 条 selected
  `SHORTER_SIDE_BLOCKED`（filler 角度 0.23、preregistered selection）不同批；3 vs 0 差异来自构造/选择差异。
  v21 才是与第 30 轮 premise_audit 717 集可逐项对账的那一组。
- 其余已知边界：verifier 不重算冻结引擎列（只做一致性）；异机 / 独立团队未达成；证据 tier 声称 **P1（本机）**，
  不声称 P2。

## 3. 复现

```bash
cd C:/Users/Saturn/Desktop/Q-research
# 两次运行（各约 38 min，单进程；本轮并行跑 A/B）
.venv/Scripts/python.exe -u data/v21/e123_t10prime_premise_audit/driver_v21.py \
  --out data/v21/e123_t10prime_premise_audit
.venv/Scripts/python.exe -u data/v21/e123_t10prime_premise_audit/driver_v21.py \
  --out data/v21/e123_t10prime_premise_audit_repro_b
# 判据（写入本目录 checks.json）
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w4_repro/run_checks_v21.py
```

## 4. 复现等级

③ 从原始输入（冻结规则库 + e110/e116 instances）重跑算法、两次运行逐字节一致、独立 verifier exit 0、
破坏输入失败 ⇒ 本机 P1。④ 异机、⑤ 独立团队：**未达成**（外部阻塞）。
