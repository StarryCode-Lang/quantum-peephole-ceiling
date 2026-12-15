# W3（外部效度）第 31 轮：把 blocked-gap 普查扩到 L≥5

日期 2026-12-15。脚本 `w3_l5_census.py`（普查）+ `w3_summarize.py`（汇总）。
产物全部在 `docs/review/science_boost/2026-12-15_w3_external/`。只读 `data/`、`release/`、`docs/manuscript/`，未改 `src/`。

## 0. 结论（先说结果）

**Q-R31-3 的答案：会。第 30 轮「这是理论缺陷、在真实语料上不出现」的判断被证伪。**

在 **L≥5** 上，真实语料里出现了 **9 个被外侧模式门阻挡的出现**（9 个窗口），
**语义 oracle 与引擎关系一致（9 = 9）**。第 30 轮的外部效度结论必须改写为：
**实际编译决策会受影响**（至少在 `T-10'` 的交换域可达性判据上）。

## 1. 数字

面板与第 30 轮完全相同（e107 冻结 cell 集合，17,893 格，missing 0 / extra 0，54/54 电路 PASS）。

| 量 | L≥5（本轮新证据） |
|---|---|
| 规则模式数 | 938（`quartz_v1`，源长度全部 ≥5） |
| 窗口数 | 17,893 |
| 含 L≥5 出现的窗口 | 3,863（21.59%） |
| 出现总数 | 495,043 |
| 假设成立（引擎 / 语义） | 677 / 694 |
| **唯一可能发生阻挡的结构**（假设成立 + 存在非空 at-risk gap） | **80 出现 / 80 窗口（占全部窗口 0.447%）** |
| **被外侧模式门阻挡** | **9 出现 / 9 窗口** |
| 占 at-risk 窗口的比例 | **11.25%** |
| 截断（200,000 上限） | 0 |
| 语义 oracle 未知门对 | 0 |

按 gap 位置 `k`（仅 at-risk 出现，即唯一可能阻挡的结构）：

| L | gap k | 非空 gap 的出现 | 被阻挡 |
|---|---|---|---|
| 5 | 1 | 9 | 0 |
| 5 | **2** | **17** | **9** |
| 5 | 3 | 63 | 0 |

按面板：

| 面板 | 窗口 | 出现 | 假设成立 | at-risk | **阻挡** |
|---|---|---|---|---|---|
| mqt | 10,971 | 246,324 | 634 | 38 | **0** |
| qasmbench | 6,922 | 248,719 | 43 | 42 | **9** |

按 width：4→0、6→0、8→0、16→**2**、32→**7**（阻挡）；at-risk 分别 0/3/9/27/41。

## 2. 9 条阻挡实例

**全部 9 条来自同一个电路 `qasmbench::basis_trotter_n4`、同一条规则、同一个 L=5 模式**：

- 规则 ID：`quartz_v1:136_2:18363beb3fa8->2d13569313c6:from_anchor`
- 模式：`cx(0,1) · rz(P0)(1) · cx(1,0) · h(1) · cx(0,1)`（L=5）
- 模板→实际比特：0→1，1→2
- 阻挡位置：**gap k=2**（`s_2 = rz` 与 `s_3 = cx(2,1)` 之间）
- 分类：gap1 = `LONGER_SIDE_BLOCKED`，gap2 = **`BOTH_BLOCKED`**，gap3/4 = `EMPTY_GAP`
- `H' = 8`（gaps `[3,2,0,0]`）或 `H' = 5`（gaps `[2,1,0,0]`）

最小 witness（`basis_trotter_n4`，width 16，start 442，positions `[5,9,12,13,14]`，gaps `[3,2,0,0]`，`H'=8`）：

```
h[2] rz(-1.5708)[2] rz(1.51942)[2] cx[1,2] cx[2,1] cx[1,2] | rz(-0.034804)[1] rz(-3.14159)[1] rz(-0.785398)[1] | rz(-0.0758374)[2] rz(-3.14159)[2] rz(0.785398)[2] | cx[2,1] h[2] cx[1,2] rz(-1.5708)[2]
```

gap 2 内的两个门是 `rz(-3.14159)[2]`、`rz(0.785398)[2]`。它们与 `s_2 = rz(-0.0758374)[2]`（同轴旋转）
和 `s_3 = cx[2,1]`（控制位上的 rz）都交换 ⇒ **假设成立**；但左路要越过 `s_1 = cx[1,2]`（rz 落在目标位，不交换），
右路要越过 `s_4 = h[2]` 与 `s_5 = cx[1,2]`（同样不交换）⇒ **两路都关闭**。
全部 9 条 listing 在 `blocked_occurrences_l5.csv`。

## 3. 与第 30 轮 L≤4 口径的回归：逐数字一致

`regression` 模式（`rule_scope='e44_core_v1'`，L≥3，127 个模式）在同一面板上重跑，
13 个量与第 30 轮**全部相同**（`round30_regression_table.csv`，`all_match = true`）：
17,893 窗口 / 10,470 含 L≥3 / 7,494 假设成立 / 1,637 假设成立且有 gap /
**227 at-risk 窗口** / **0 阻挡** / 1,060,235 出现 / 44,755 假设成立 / 0 blocked / 0 near-side blocked /
521 forced-side 出现 / 422 forced-side 窗口 / 0 截断。

因此本轮唯一的自变量确实是**源长度带**，不是语料、不是规则库文件、不是实现。

## 4. 口径变更（已登记 D1–D5，见 `protocol.json`）

- **D1** 增加 5 类外侧阻挡标签（`BOTH_BLOCKED` / `SHORTER_SIDE_BLOCKED` / `LONGER_SIDE_BLOCKED` /
  `TIE_ONE_SIDE_BLOCKED` / `NO_OUTER_BLOCKER`，另加 `MIXED_ROUTES_BLOCK_MOVE_BLOCKED` 与 `EMPTY_GAP`）。
  阻挡定义**未变**。
- **D2** 为取得 L≥5，`rule_scope` 从 `e44_core_v1` 放宽到 `full`。**规则库文件未换**（同一 sha256），
  这**不是**换规则库，也**不是**换实现。
- **D3** 出现枚举改为「门驱动 join」（938 模式 × O(n!/(n-k)!) 扫描在预算内不可行）。
  守卫：自检 `fast_matcher_equals_round30_reference` 在真实窗口上逐出现比对快/慢两套枚举器，**0 不一致**。
- **D4** 增加**矩阵语义 oracle**（对易子范数 ≤ 1e-9），并作为**阻挡判定的权威口径**；
  引擎 `_commutes` 结果同时报告以保持与第 30 轮可比。本轮两者给出**相同的 9**。
  自检 `semantic_oracle_table`（10 组手算对）与 `semantic_oracle_strictly_more_permissive_than_engine`
  （`rz(0.0)` vs `h`、`rz(0.0)` vs cx 目标位、`cx` vs `cx` 同控同靶 三处保守拒绝全部翻转为可交换）均通过。
- **D5** census CSV 增加 `window_listing` / `at_risk_*` / `taxonomy_*` 列。

## 5. 必须同时说清的限定

1. **9 条全部来自单一电路**（`basis_trotter_n4`，QASMBench 24 个实例中的 1 个）。
   独立采样单位是电路实例（54 个），所以这是**单电路发现**，不是语料级现象：
   MQT 面板 38 个 at-risk 出现 **0 阻挡**；QASMBench 其余 23 个电路 0 阻挡。
   不能声称「外侧阻挡在真实语料上普遍存在」，只能说「它确实在真实语料上发生，且第 30 轮的
   『不出现』结论不成立」。
2. **本普查不跑任何搜索**，因此「被阻挡」只说明 `T-10'` 的**交换域**路线关闭，
   不断言全动作空间不可达，也不断言 depth。**「实际编译决策会受影响」目前只在
   「交换域可达性判据会低估」这一层成立**，端到端 depth 影响需 W2 的语义 oracle 实验。
3. **未覆盖**：
   - 项目自有的 E39/E44/E46 面板（127 冻结 + 416 新样本的来源）**未**纳入；
   - 只测了 `quartz_v1` 族 L≥5 的 938 个模式；L=6+ 的模式在库里不存在（源长度分布上限为 5）；
   - 面板只覆盖 e107 的两个外部语料，其他语料上的比率无界。
4. `stratified_l5_taxonomy_*.csv` 的计数是**全部出现**（含假设不成立的），
   不能直接读成阻挡风险；阻挡风险只看 `stratified_l5_by_L_and_gap.csv`（已限定 at-risk）。

## 6. 自检

9 项，**0 失败**：`regression_pattern_count`(127)、`l5_pattern_count`、`l5_all_len_ge_5`、
`semantic_oracle_table`、`semantic_oracle_strictly_more_permissive_than_engine`、
`in_scope_counterexample_detected`、`l5_detector_can_see_a_blocked_occurrence`
（在真实库模式上构造出可被分类器判为阻挡的 L≥5 出现）、
`at_risk_gap_positions_match_round30_at_L4`、`frozen_e107_cell_set_match`、
`fast_matcher_equals_round30_reference`。
`windows_cap_truncated = 0`，`at_risk_rows_capped = 0`，语义 oracle 未知门对 0。

## 7. 失败项 / 未执行项

- 无自检失败。
- **未做**：端到端 depth 影响验证（需认证引擎重跑，超出本轮 40 分钟预算）。
- **未做**：对 `basis_trotter_n4` 之外的电路做定向搜索以估计真实发生率。
- **未做**：第二轮语料 / 第二个规则库（brief 明确禁止声称）。

## 8. 可执行复核命令

```
cd C:/Users/Saturn/Desktop/Q-research
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w3_external/w3_l5_census.py --modes regression,l5 --matcher-check-cells 25
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w3_external/w3_summarize.py
# 单条 witness 复核
.venv/Scripts/python.exe -c "import csv;print(list(csv.DictReader(open('docs/review/science_boost/2026-12-15_w3_external/blocked_occurrences_l5.csv',encoding='utf-8')))[0])"
```

墙钟：普查约 19 分钟（1 worker）。
