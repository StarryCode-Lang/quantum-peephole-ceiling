# W1 理论 / 第 31 轮（2026-12-15）— notes

产物目录：`docs/review/science_boost/2026-12-15_w1_theory/`
预注册：`protocol.json`（sha256 `6d13dde1a988887e6bfa26576b4182a2c9baaf59b1a83c36ea7d0d3bd137b0e1`，在第一次计算之前落盘，见 `protocol.json.sha256.txt`）

## 1. 任务 A：三向交叉验证（45 个共同实例）

| 判据 | 实现来源 | 判定方式 |
|---|---|---|
| `DF-7` | 本项目矩阵 oracle | 排序 BFS，仅允许交换**相邻且精确酉可交换**（`Operator`，atol 1e-12），**不共享**引擎动作枚举 |
| `ITEN-2.3` | **自行独立实现**（Iten et al., arXiv:1909.05270 / ACM TQC 3(1) 2022, DOI:10.1145/3498325, Lemma 2.3） | 规范化成 DAG，**只对语义不可交换的门对加边**（不用引擎语法 `_commutes`），DFS 求传递闭包 `Succ`，再枚举闭包的线性扩展判连续 |
| `HG-HONG` | **自实现最小替代**（Hong et al., arXiv:2610.29095 / DAC'26, DOI:10.1145/3770743.3804087） | 超节点 = 交换图极大团；依赖关系用 **Floyd–Warshall**（与 ITEN 的 DFS 闭包不同算法）；模板匹配 = 序凸性 / 被困门检验 |

**结果**：`three_way_instances.csv`，45/45 三向一致（一致率 **1.0**），**0 条不一致**。
`df7_vs_iten_agree = 45`，`df7_vs_hg_agree = 45`。

**Lemma 2.3 的独立验证**（`iten_lemma23_pairs.csv`）：把 `[i,j]_C = 0 ⟺ G_j ∉ Succ(G_i,G)` 逐对与 `DF-7` 的可达排序集合比对，
**546/546 对一致，0 对不一致**。

**最小反例族**（listing `H(0) X(1) Z(0) X(2) H(0)`，标记模式 `H(0) X(1) X(2) H(0)`，`L=4, gaps=(0,1,0), H'=3`）：
- `DF-7`：**不可达**；`ITEN-2.3`：**不可达**；`HG-HONG`：**不可达**。
- 机制与 W5 预期一致：DAG 中存在 `H(0)→Z(0)→H(0)` 两条不可交换边，`Z(0)` 被困。
- ⇒ **`DF-7` 的「假阳性恒 0」未被证伪**（`summary.json` 中 `df7_false_positive_claim.refuted = 0`）。

**附带观察（经典，非新结果）**：45/45 实例上「模式门须保持相对次序（strict）」与「只需连续（weak）」判定相同。
这是偏序集序凸性的直接推论，**不得**当作新观察。

### 已知失败项 / 修正记录（如实）

1. **`HG-HONG` 第一版实现有缺陷，已修正**。第一版把不可交换边加成了**双向**（未按初始次序取 `i<j`），
   导致 16/45 实例误判（`df7_vs_hg_agree` 仅 29/45）。修正为只加 `i<j` 的边后 45/45。
   该缺陷**只影响自实现的第三判据**，不影响 `DF-7` 与 `ITEN-2.3` 的结论。
2. **Hong et al. 的公开实现未获取**。`HG-HONG` 是**自实现最小替代**，**不得**被引用为原作者实现。
   其判据（序凸性）与 `DF-7`/`ITEN-2.3` 在数学上同源，因此它的价值是「第三个独立实现」，不是「第三个不同判据」。
3. **冻结面板电路未纳入共同实例集**。`data/v18/e107_effect_size_law/` 与 `data/v19/e117_oos_effect_prediction/`
   目录下**没有 `.qasm`、也没有门级 listing**（只有 `window_effect.csv` / `measurements.csv` 聚合表，
   列为 `panel,circuit,window_width,window_start,horizon,...`）。因此 `REAL` 族 29 个实例是**从冻结规则库
   `data/v13/e43_quartz_rule_import/generation_a/rule_library.json` 按第 30 轮口径（`source_ops` + `build_listing`）
   重建的真实规则 listing**，不是面板 `.qasm` 窗口。**这是本轮未覆盖的部分。**
4. **`HG-HONG` 的极大团是暴力枚举**（`n ≤ 8`），不可扩展到更大 listing。

## 2. 任务 B：引擎认证

驱动：`w1_engine_certify.py`。**确定性修正**：`time_budget_seconds=None`（第 30 轮登记的 60.0 s 墙钟预算会破坏确定性），
只用 `state_budget` 限界。

### 2.1 59 条 `SHORTER_SIDE_BLOCKED`（`shorter_side_blocked_certification.csv`）

- 认证 **59/59**，全部 `resource_status = COMPLETE`（`state_budget = 200,000`）。
- **`depth > H'` 的条数 = 30**（全部 `H' = 3`，引擎在 `H'` 处 `EXACT_H_LOCAL_OPTIMUM`、无逃逸、`COMPLETE`，
  且在 `H'+1 = 4` 处 `EXACT_ESCAPE`，`escape_depth = 4`）。即这 30 条是**有限深度 4 > H' = 3** 的实例。
- 其余 **29 条在 `H' = 3` 处即 `EXACT_ESCAPE`（`escape_depth ≤ 3`）**，**界成立**。

> **对第 30 轮表述的更正（重要）**：第 30 轮写「`SHORTER_SIDE_BLOCKED` 59 条可闭合（有限深度 > H'）」。
> 引擎认证后**只有 30/59** 满足 `depth > H'`；另 29 条 `depth ≤ H'`。
> 原因：矩阵 oracle 的「可闭合」只说明**定理的构造路线**被挡，不排除**更便宜的替代路线**。
> 第 30 轮把「构造被挡」当成了「深度超界」，这一条必须改写。

### 2.2 19 条 `TRUNCATED`（`truncated_recertification.csv`）

- 以 `state_budget = 1,000,000` 重跑，**19/19 全部 `resource_status = COMPLETE`**（第 30 轮的截断全部消除）。
- **13 条 `bound_violated = 1`**（`H' = 3` 处无逃逸且 `COMPLETE`），**6 条 `escape_depth = 3 ≤ H'`**（界成立）。
- 13 条违例的 `predicted_class` 全为 `BOTH_BLOCKED`（矩阵 oracle 判不可闭合），
  故 `depth = ∞` 的跨越论证适用；**不得**仅凭有限视野穷尽搜索声称 `depth = ∞`。
- ⇒ 第 30 轮的「19 条 `TRUNCATED` 只低估违例数」得到量化：**低估 13 条**。

## 3. 未产生新定理

本轮**没有**产生需要登记的新定理，因此**没有**向 `docs/theory/THEOREM_REGISTRY.md` 追加任何行。
（`T-10''` 的条件上界已在第 30 轮登记，本轮只是对它做独立交叉验证。）

## 4. 相关工作表述须改（W5 发现）

W5 报告 **Felsner & Reuter, "The Linear-Extension-Diameter of a Poset", SIAM J. Discrete Math. 12(3) 1999, 360–373**：
两线性扩展间的最少相邻交换数 = 次序相反的元素对数（`led(P)` = 线性扩展图直径）。
⇒ 第 30 轮「没有任何先前工作覆盖 commutation closure 步数界」**不成立**，必须改写。
本目录的 `three_way_instances.csv` 中 `df7_min_swaps_strict` 列即为 G(P) 上到「模式门连续」最近线性扩展的
**精确 BFS 图距离**，可直接用于与 `Φ = 1 + Σ_k g_k·min(k,L−k)` 的逐条等价/差异测试。

## 5. 可执行复核命令

```bash
cd C:/Users/Saturn/Desktop/Q-research

# 0. 预注册（先于任何计算）
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w1_theory/w1_write_protocol.py

# 1. 任务 A：三向交叉验证（45 实例，约 3 s）
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w1_theory/w1_threeway.py

# 2. 任务 B：引擎认证（59 SS + 19 TRUNCATED，约 50 s；可复现，state_budget 限界）
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w1_theory/w1_engine_certify.py

# 3. 小样本快速自检
W1_LIMIT=3 .venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w1_theory/w1_engine_certify.py

# 4. 重建 MANIFEST（最后一步，跳过目录与自身）
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w1_theory/w1_build_manifest.py
```

## 6. 引用纪律（本轮必须同时写下）

- **不得**写「`T-10'` 的上界已证」或「543 条 0 违例」——上界在定理假设下已被证伪（第 30 轮）。
- **不得**把「只查相邻交换性不够」当作新观察（Cartier–Foata 1969 / Mazurkiewicz 1977 / Diekert–Rozenberg 1995；
  本轮新增 Felsner–Reuter 1999）。
- `depth = ∞` 只能由**跨越论证**给出，**不得**由有限视野穷尽搜索推出。
- **不得**声称「标记模式不可闭合」蕴含「listing 无逃逸」。
- 引擎 `_commutes` 是语法分类器且**过保守**（`rz` angle-blind），引擎可达集是语义可达集的**真子集**；
  本轮全部可达性结论以**矩阵 oracle** 为主。
- 外部效度：已测真实语料上被外侧模式门阻挡的出现数为 **0**（第 30 轮 W3）；
  且 `L ≥ 5` 被 `e44_core_v1` 的源长度上限排除，结论不可外推到源长度 ≥5 的规则库。
