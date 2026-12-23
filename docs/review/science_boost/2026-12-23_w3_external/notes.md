# 第 32 轮 W3 备选 · E133：9 个被阻挡 L≥5 窗的端到端 depth 验证（NB-5）

**日期**：2026-12-23 · 归属 W3 外部效度 / 备选实验 Q-R32-1b（carry-over NB-5）
**输入**：`docs/review/science_boost/2026-12-15_w3_external/blocked_occurrences_l5.csv`
**驱动**：`e133_blocked_l5_depth.py`

## 0. 结论

**9 个被阻挡窗（全部 `qasmbench::basis_trotter_n4`，同一规则 `quartz_v1:136_2:18363beb3fa8->2d13569313c6:from_anchor`，
L=5）在端到端地平线搜索上，语法臂与语义臂逐行完全相同**：18/18 行（9 窗 × 2 水平线）两臂均
`EXACT_ESCAPE`，`escape_depth = 1`，`measured_saving = 2`（h=2 的 9 行）或 `3`（h=3 的 9 行），
`best_differs = 0`、`depth_differs = 0`。

⇒ **第 31 轮「L≥5 上被阻挡 9 条 ⇒ 外部效度边界被证伪」只在「交换域 T-10'' 构造路线」层成立**。

**但该检验对「语义移动集改变端到端搜索」假设是零功效/空效的（W6 红队指出，主控采纳）**：
这 9 个窗的根级引擎拒绝对中，矩阵 oracle 在 9 窗上接受的语义独有交换为 **0 条（exact 0、phase 0）**
⇒ 两臂根节点动作集**完全相同**；两臂又都已在**最小可能深度 1** 逃逸（saving 2/3，均 `EXACT_ESCAPE`）
⇒ `depth_differs = 0` 是结构上的必然。**因此本轮不能写「语义移动集对 blocked L≥5 端到端无影响」**，
只能写「这 9 个被阻挡窗本身不受语义独有交换影响，端到端 best/depth 两臂一致；『实际编译决策受语义缺口
影响』在这些窗上未观测到差异（检验无区分力）」。

## 1. 口径与自检

| 项 | 值 |
|---|---|
| 窗 | 9 个（blocked_occurrences_l5.csv），全部 `qasmbench::basis_trotter_n4`，宽 16/32，start 442/3026/425/1224/2125/3009/3808 |
| 双臂 | 语法：冻结 `_commutes`；语义：oracle 包装（exact 或相差全局相位，D1） |
| 预算 | `state_budget=20000`，`time_budget_seconds=30.0`，`rule_scope=e44_core_v1`，horizons (2, 3) |
| 冻结行复现 | 语法臂 vs `data/v18/e107_effect_size_law/window_effect.csv`：**18/18 一致** |
| 截断 | 两臂均 0 截断（18/18 行 `EXACT_*`，resource COMPLETE） |
| 窗口级统计 | `best_differs_rows=0`、`depth_differs_rows=0`；最大深度 1；`rows_syn_depth_gt_Hprime = 0`（H'=8 或 5） |

## 2. 限制

- **单电路**（1/54）、**单规则**、9 窗；不得写成语料级现象。
- 该 9 窗来自 W3 的 `rule_scope=full` L≥5 普查；未覆盖 L≥6（规则库源长度上限 5）。
- 本轮只做 horizon 2/3；更远地平线未测。
- 与 NB-4 的区别：NB-4 针对构造实例（模式自身 + 单个 filler）在 H'+1 的首次逃逸；本项针对真实窗的搜索。

## 3. 复现命令

```bash
cd C:/Users/Saturn/Desktop/Q-research
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w3_external/e133_blocked_l5_depth.py
```
