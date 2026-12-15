# W6 红队 · 第 31 轮（2026-12-15）

目录：`docs/review/science_boost/2026-12-15_w6_redteam/`
所有数字来自本目录下的独立计算，未修改 `data/`、`release/`、`docs/manuscript/`、`src/`，未读其它工作流本轮输出目录。

---

## 0 裁决摘要

| 命题 | 裁决 |
|---|---|
| 语义 vs 语法交换攻击 | **成立（部分）**：语法 `_commutes` 是语义交换的**严格、可靠（sound）子集**，且缺口在真实冻结面板上**改变首逃逸深度与实测 saving** |
| `DF-7` 主张 A（深度逐条精确 100%） | **需限定词**：只在引擎语法交换关系下成立 |
| `DF-7` 主张 B（假阳性恒 0） | **未被证伪**，且在 move set 加宽下单调保持 |
| `C26` exact 0.99267 / OOS 0.97992 | **需限定词**；`0 over-prediction` **未被证伪** |
| `C28` | **未被证伪**（本轮无新反例） |
| `T-10''`（条件上界 + 543 条最优） | 上界**未被证伪**；「最优」需限定为**语法关系下最优** |

分级：**H 3 条 / M 4 条 / L 5 条**。

---

## H1（H）·「首逃逸深度逐条精确 100%」与 `C26` 的 exact 数字只在语法交换关系下成立

**反证（同输入特征、不同输出）**

最小反例 A（4 比特 3 门）：
```
listing: cx(0,2) cx(3,2) cx(0,2)      cost = 3
```
- 引擎（语法）：根节点 **0 个合法动作**；h=1/2/3 全部 `EXACT_H_LOCAL_OPTIMUM`，`escape_depth = None`，`best_cost = baseline_cost = 3`。
- 语义 move set：`EXACT_ESCAPE`，`escape_depth = 2`，`best_cost = 1`。
- 争议交换 `cx(0,2) <-> cx(3,2)`（同靶、不同控）矩阵判定 `max_abs_diff = 0.0`。

最小反例 B（2 比特 3 门）：
```
listing: cx(0,1) rz(0.0)(1) cx(0,1)   cost = 3
```
- 引擎：只有 `quartz_v1` 动作、无 exchange，h≤3 无逃逸。
- 语义：`EXACT_ESCAPE`，depth 2，`best_cost = 1`。`rz(0.0)` 是恒等门，`cx` 与它的目标位 `rz` 语义可交换。

**独立计算**（`semantic_oracle.py`，`qiskit.quantum_info.Operator` 在联合比特子空间上判 `U1U2 == U2U1`，容差 1e-9；另报「相差全局相位」判定，因为项目自身等价契约是 up to global phase）

| 面板 | 相邻门对 | 引擎拒绝但语义可交换 | 占比 | 引擎接受但语义不可交换 |
|---|---|---|---|---|
| v18（54 电路） | 14,647 | **239** | 1.6317% | **0** |
| v19（60 电路） | 5,059 | **533** | 10.5357% | **0** |

v18 类别：`cx|cx` 同控异靶 122 / 同靶异控 34 / 同控同靶 6（**空类**，见 L1）/ `rz(0.0)` 恒等 77。
v19 类别：`rz(0.0)` 恒等 296 / `x`-`rz(-π)` 相差全局相位 161+72 / `cx|cx` 同控同靶 4。**全部落在 `cnot_dihedral`**。

**面板级影响**（`semantic_move_probe.py`，自写 BFS；基线臂对冻结行 **1600/1600 逐行一致**）

- v18：17,893 窗口中 2,264（12.65%）根 listing 含语义独有边；对其中 1,132 窗 / 2,264 行全预算重算，**42 行改变**（全部 `semantic_only_escape`），涉及 `error_correctiond3_n5`(36) / `basis_trotter_n4`(4) / `fredkin_n3`(2)。反方向 0 行。
- v19：18,676 窗口中 6,894（36.9%）受影响；抽样 575 窗 / 1,150 行，**287 行 best_cost 改变、175 行深度改变**（170 行由「无逃逸」变为有逃逸，5 行由 depth 3 变为 2）。反方向 0 行。

**收窄主张**：`DF-7` 主张 A 必须写成「在引擎的语法交换关系下，首逃逸深度逐条精确」；`C26` 的 exact 数字同此。投影（**估计，非普查**）：v18 面板约 0.235% 行、v19 面板约 9.21% 行会改变 → `C26`-OOS 的 0.97992 投影降到约 0.888。

证据：`adjacent_pair_census.csv`、`census_summary.json`、`v18_semantic_probe_full.csv`、`v19_semantic_probe.csv`、`probe_analysis.json`、`targeted_checks.json`、`bfs_validation.json`。

---

## H2（H）· 预注册不含「本实验能否区分我要比较的两个假设」

`data/v18/e107_effect_size_law/protocol.json` 的 `pass_criterion` 只有 `exact_rate ≥ 0.90` 与 `mae ≤ 0.20`；`protocol_e117.json` 另加 `over_prediction == 0` 与 `combos ≥ 30000`。**预测器与真值引擎共用同一个 `iter_legal_actions`**，因此 E107/E117 在结构上**无法区分**「闭包预测了 horizon 搜索」与「闭包预测了语法受限的 horizon 搜索」。

**判据**：本轮 Q-R31-1 的两个假设（语法可达集 = 语义可达集 vs 真子集）在既有预注册下**不可判别**；本目录的语义探针是唯一能判别的臂。**待解条件**：语义关系下重跑 DF-7 判据（`exposable_pairs_complete` + ladder），本轮未做。

---

## H3（H）· `C26`-OOS 在语义真值下退化

在受影响样本（1,150 行）上，用冻结 `predictions.json` 对语义真值重算：
- exact 0.964348 → **0.717391**；
- `over_predictions_under_semantic = 0`（**下界性质幸存**）。

证据：`targeted_checks.json` → `c26_oos_degradation`。

---

## M1（M）· `T-10''` 的「543 条机器验证最优」是语法关系下的最优

`T-10''` 的条件用 `_commutes` 判定 filler 与 `s_1..s_k` 是否交换。`_commutes` 是语义的**子集**，所以该条件**强于**语义条件 ⇒ **上界仍然成立，`T-10''` 未被证伪**。但「独立 BFS 最少交换数恰等构造值」是**语法交换关系下**的最优；语义关系下最少交换数可以更低（最小反例 B 即为 L=2、gap=1 的形状：语法 depth = ∞，语义 depth = 2 = `H'`）。

**收窄主张**：写成「在引擎语法交换关系下最优」。

---

## M2（M）· `C26` 的「0 over-prediction / certified lower bound」是协议构造的恒等式，不是预测力证据

`scripts/e107_effect_size_law.py` 的 `closure` 先取长度 `used ≤ horizon` 的代价中性前缀，再做 `greedy_reduce(node, horizon - used)`；整条路径是**长度 ≤ horizon 的合法动作序列**，因此其终态必在 `search_landscape_horizons_compact` 的可见集中 ⇒ `pred ≤ measured` **恒成立**（在 EXACT 行上）。

**判据**：`0 over-prediction` 不携带关于判据质量的证据；`C26` 的信息量全在 exact 率与 MAE。**收窄主张**：把「certified lower bound」改写为「由构造保证的下界」，并把 41 条非 EXACT 行的排除规则同时写出（否则该性质不成立）。

---

## M3（M）· 删失集中于单一 cell

独立重聚合：35,786 总行 / 35,745 计分行 / **41 条删失全部落在 `qasmbench/pea_n5/w32/h3`**。删失规则已在 protocol 中声明，但集中于单一 cell ⇒ 非 MCAR；exact 0.99267 的分母是结果依赖的。

---

## M4（M）·「受影响窗口」以根 listing 计数，是**下界**

对照组（根 listing 无语义独有边的窗口，各 600 窗 / 1,200 行）：v18 变化 0 行，**v19 变化 1 行**（`cnot_dihedral::n10_s2` w6 s37 h3：`best_cost` 5 → 4）。语义边可在搜索树更深层出现。

**收窄主张**：2,264 / 6,894 是受影响窗口数的**下界**，H1 的投影因此是**低估**。

---

## L1（L）· 第 30 轮笔记的第三类（`cx(a,b)` vs `cx(a,b)` 同控同靶）是**空类**

交换两个相同门得到的状态哈希不变，`_iter_exchange_actions` 本来就 `continue`。本轮 census 中 v18 6 例、v19 4 例，**全部贡献 0 条新边**。该观察应删除或改写为「无影响」。

## L2（L）· `rz(0.0)` 确实出现在冻结面板，但第 30 轮笔记的框架不完整

两个面板共 **415** 个 `rz` 门角度恰为 `0.0`（v18 163 个）⇒ 「`rz(0.0)` 不出现」的辩护**失败**。但 v18 的主导缺失类是 `cx|cx`（156/239），不是 `rz(0.0)`（77/239）。第 30 轮笔记只列了 `rz(0.0)` 与空类，**低估**了缺口。

## L3（L）· 引擎从不过宽

两个面板上「引擎接受但语义不可交换」= **0**。加宽 move set 只增可达集，**不引入假阳性风险**；`DF-7` 主张 B 因此单调保持。

## L4（L）· `min(k, L−k)` 的经典性未被违反

`docs/theory/pattern_span_premise_correction_2026-12-07.md` §6 与账本 `C28` 的 limitations 已明确写明这是 Mazurkiewicz 迹偏序的相邻换位距离（Cartier–Foata 1969 / Mazurkiewicz 1977 / Diekert–Rozenberg 1995），不得作新观察。**未发现违规**。

## L5（L）· 复现层级（不得混称）

| 层级 | 本轮状态 |
|---|---|
| 哈希核对 | v18 5/5、v19 6/6 全部一致；两包 `receipt.json` 均**未列入** MANIFEST |
| 从结果表重聚合 | `C26` 全部数字复现（exact 0.992670 / MAE 0.007721 / 0 over / saving>0 0.985725 n=18,354 / 最差 cell 0.969219）；`C26`-OOS 0.979921 / MAE 0.022382 / 0 over 复现 |
| 从原始输入重跑算法 | 基线臂 **1600/1600** 冻结行逐行一致（`bfs_validation.json`） |
| 异机执行 | **缺失** |
| 独立团队复现 | **缺失** |

集群 bootstrap（按 `panel::circuit` 分层，54 簇，seed 20261215，行级重抽）：exact CI [0.984065, 0.999419]、MAE CI [0.000643, 0.016377]，与账本 [0.98418, 0.99940] / [0.000617, 0.016285] 在三位小数上一致。**这是自建估计量，不是 E114 的逐字节复现**（E114 用 seed 20261201 + 每簇充分统计量）。

---

## 未决 / 待解条件

1. 语义交换关系下 DF-7 判据（`exposable_pairs_complete` + L0/L1/L2 ladder）是否仍逐条精确 —— **本轮未做**。
2. `T-10''` 混用策略的交叉项是否紧（理论文档自述未决）。
3. 语义 move set 下 `T-10''` 的最少交换数是否严格更低 —— 只给了构造性实例，未在 543 条冻结 listing 上重算。
4. 面板级影响为 stride 抽样投影，非普查；需全量 6,894 窗（v19）与 2,264 窗（v18）重跑。
