# 第 32 轮 NB-1 · E134：v18 受影响窗的语义普查（全量 2,264 窗）

**日期**：2026-12-23 · 归属 W2 / carry-over **NB-1** · 门槛 G-T4-3
**驱动**：`e134_v18_semantic_census.py`（计数 → 测量 → 报告三阶段）

## 0. 结论

**在第 31 轮定义的 2,264 个 v18 受影响窗口上做全量普查（不再抽样）**：
- 两臂共 4,528 行（窗 × 地平线 2/3）**全部 `EXACT_*`**（语义臂 0 截断，冻结语法臂 0 非 EXACT）。
- 语义臂 **best_cost 更低 = 84 行（1.855%；按电路 cluster bootstrap 2,000 次 95% CI [0.0297%, 4.7848%]）**，
  **反向（语义更高）= 0 行**；总 saving 增益 **155 门**（71 行 +2、13 行 +1；84 行中 1 行 best 降低但 depth 未变）。
  字段 `saving_gain_total=155`（旧版字段 `saving_increase_total=84` 实为行数误标，W6 指出后已修）。
- 语义臂 **首逃逸深度更低 = 83 行**（全部方向向下；深度改变行 83）。
- 改变发生在 **48 / 2,264 窗（2.12%）**、4 / 16 电路：
  `error_correctiond3_n5` 71 行、`basis_trotter_n4` 8、`fredkin_n3` 4、`randomcircuit_n8` 1。
- 第 31 轮的「8/280 = 2.86%」样本估计（state_budget 8000/8 s）被**全预算普查的 84/4,528 = 1.855%** 取代；
  方向结论不变（只降不升）。

## 1. 口径

| 项 | 值 |
|---|---|
| 总体 | v18 E107 唯一窗 17,893（`data/v18/e107_effect_size_law/window_effect.csv`） |
| 受影响窗 | 根 listing 至少一个「引擎拒绝、矩阵 oracle 接受（exact 或相差全局相位，D1）、交换后 `state_hash` 改变」的相邻对：**2,264 窗**（3,046 个根级独有边；16 电路）；phase-inclusive 与 exact-only 计数一致（2,264 / 3,046） |
| 语义臂 | `semantic_move_probe.bfs(semantic=True, state_budget=20000, deadline=None)` |
| 冻结语法臂 | `window_effect.csv`（同引擎、同 state_budget 20,000 / 30 s 预算；E107 protocol） |
| 控制 | 每电路前 2 窗 = 32 窗 / 64 行，基线 BFS vs 冻结行 **0 不一致** |
| 分母 | 4,528 行全为 `EXACT_*`；删失 0 |
| bootstrap | 按电路重抽（16 簇），2,000 次，seed 20261223 |

## 2. 分层

| 宽度 | 行 | best 更低行 | depth 更低下行 |
|---|---|---|---|
| 4 | 330 | 18 | 18 |
| 6 | 528 | 41 | 40 |
| 8 | 714 | 24 | 24 |
| 16 | 1,220 | 1 | 1 |
| 32 | 1,736 | 0 | 0 |

| 电路 | 行 | best 更低行 | depth 更低下行 |
|---|---|---|---|
| qasmbench::error_correctiond3_n5 | 672 | 71 | 71 |
| qasmbench::basis_trotter_n4 | 372 | 8 | 8 |
| qasmbench::fredkin_n3 | 24 | 4 | 4 |
| mqt::randomcircuit_n8 | 522 | 1 | 0 |
| 其余 12 个受影响电路 | — | 0 | 0 |

## 3. 与第 31 轮的关系与限制

- 第 31 轮 W6 的「42/2,264 行改变」是自写 BFS 的 stride 样本估计（v18 面板 1,132 窗? / 2,264 行），
  口径与预算不同；本轮是全量、全预算、oracle 交换集的普查，**以此为准**。
- 「受影响窗」按**根 listing** 定义，是下界：动作后新出现的独有相邻对（动态受影响）不在本普查分母内。
- 只测了 E107 的 5 个宽度与 2 个地平线；不含宽度/地平线之外的外推。
- 语义臂与 E132 共享同一 oracle 与同一 BFS 实现；独立复核由 E132 的 24 行打补丁引擎交叉实现承担（24/24），
  不重复计入。

## 4. 复现命令

```bash
cd C:/Users/Saturn/Desktop/Q-research
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_census/e134_v18_semantic_census.py count
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_census/e134_v18_semantic_census.py measure
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_census/e134_v18_semantic_census.py report
```
