# 第 32 轮 W2 主攻 · E132：语义交换关系下 E117 越样本效应量定律

**日期**：2026-12-23（第 32 轮）· **问题** Q-R32-1
**预注册**：`protocol.json` sha256 `4b694756…`（`protocol.sha256.txt`；冻结 09:15:25，先于任何确认性输出）
**驱动**：`driver_e132_semantic_oos.py`（当前 sha `75076244…`；冻结时 `94b87e…`，见 `DEVIATIONS.md` D3）
**偏差**：`DEVIATIONS.md` D1–D4（**必读**；D1 是主终点预测器的实现修正，发生在测量之后）
**红队**：`archive:pre-cleanup-2026-12-23/docs/research/2026-12-23_w6_redteam/attacks.md`（独立只读复核，H1/M2/L1；本文件 §5 逐条回应）

## 0. 结论（按可被证伪的强度排序）

1. **语义移动集下效应量定律的形式仍过 E117 的 ≥0.90 门——两个预测器版本都过。**
   - **预注册版**预测器（`P_semantic` = 矩阵**精确**交换的 closure，D1 前，测量前已锁定）对语义真值：
     **exact = 0.940437**（W6 独立 bootstrap CI **[0.927228, 0.952676]**，全在 0.90 上方）。
   - **D1 修正版**（`P_semantic` = oracle **精确或相差全局相位**交换，与真值移动集一致）；对同一语义真值：
     **exact = 0.979792**（设计加权；cluster bootstrap 95% CI **[0.972033, 0.987102]**；未加权 0.981771）。
   - 冻结（语法）预测对冻结（语法）真值（同一样本）：0.979962（CI [0.971210, 0.987836]；已发表 0.979921，37,352 行）。
   ⇒ **「语义真值会推翻 0.90 门」没有被观测到**；预注册 `survive_if`（≥0.90）在预注册预测器下已触发。
2. **但已发表口径的精确数字只在语法真值下成立**：冻结预测 × 语义真值 = **0.893720**
   （CI [0.873645, 0.911751]；未加权 0.905208）——点估计 <0.90，CI 跨 0.90 ⇒ 按预注册判据
   **inconclusive**。不得写「已发表定律在语义真值下不变」；可写「在语义移动集下用相应语义预测器，
   exact 为 0.9798（预注册预测器 0.9404），均过 0.90 门」。
3. **语义真值把 measured saving 系统性抬高**：设计加权 **8.79%** 行（CI [7.01%, 10.71%]；未加权 150/1,920 = 7.81%）
   在语义下 saving **增大**，**0 行减小**；均值 1.537 → 1.6484（+7.25%）。改变**全在 `cnot_dihedral`**
   （该族加权 15.62% 行）；`iqp`、`theorem7` 全 0。
4. **0 over-prediction 保持**（全切片 0），但它是「闭包路径 ⊆ 合法路径」的结构恒等式（W6 M2），不作预测力证据。
5. **`cnot_dihedral` 的增益集中在 68 行**：这些行 phase 预测比 exact-only 预测多 1–4 个 saving
   （依赖 `x ↔ rz(±π)` 这类**相差全局相位**的交换；在项目全局相位不敏感的等价契约下 sound，但是扩大的移动关系，
   且预测与真值共享同一 `semantic_oracle`）。W6 的对应攻击成立，已在报告中限定。

## 1. 设计与口径

| 项 | 值 |
|---|---|
| 面板 | v19 E117 越样本面板：3 族 × 4 尺寸 × 5 种子 = 60 电路，宽 4/6/8/16，地平线 2/3 |
| 总体 | 18,676 窗 / 37,352 行（全 `EXACT_*`） |
| 抽样 | 12 层 = family × width；n_h：cnot 120、iqp 80、theorem7 40（每宽）→ **960 窗 / 1,920 行**；`random.Random(20261223)` 逐层不放回；设计权重 N_h/n_h；结果盲（只用冻结表键） |
| 真值（语义） | `semantic_move_probe.bfs(semantic=True, state_budget=20000, deadline=None)`（独立 BFS + 独立矩阵 oracle `semantic_oracle`，exact **或** 相差全局相位） |
| 真值（冻结） | `data/effect_size/oos/measurements.csv` |
| 预测（冻结） | `predictions.json` 的 `pred_h2/pred_h3`（未动） |
| 分母 | 1,920 行语义状态均 `EXACT_*`（0 删失；expanded 均值 24.9，最大 291） |
| 推断 | cluster bootstrap 2,000，按 family 内 60 电路重抽，seed 20261223，percentile CI |
| 控制 | 24 控制窗 × 2 = 48 行，基线 BFS vs 冻结行 **0 不一致**；crosscheck 12 窗 × 2 = 24 行，独立 BFS vs 打补丁引擎 24/24（修正后） |

## 2. 主次终点（设计加权；未加权并列）

| 端点 | 加权值 | 95% CI | 未加权 | 备注 |
|---|---|---|---|---|
| `exact_frozen_law`（冻结预测 vs 冻结真值） | 0.979962 | [0.971210, 0.987836] | 0.981771 | 对照；已发表 0.979921 |
| **`exact_sem_law_exactonly`（预注册预测器 vs 语义真值）** | **0.940437** | W6: [0.927228, 0.952676] | 0.946875 | **≥0.90 ⇒ 预注册门过** |
| **`exact_sem_law`（D1 phase 预测 vs 语义真值）** | **0.979792** | [0.972033, 0.987102] | 0.981771 | 移动集一致；过门 |
| `exact_frozen_pred_sem_truth`（冻结预测 vs 语义真值） | 0.893720 | [0.873645, 0.911751] | 0.905208 | 点 <0.90、CI 跨 0.90 ⇒ **inconclusive** |
| `measured_change_rate` | 0.087900 | [0.070057, 0.107068] | 0.078125 | 150 增 / 0 减 |
| `mae_sem_law` | 0.021313 | [0.013565, 0.029553] | 0.019271 | — |
| `mae_frozen_law` | 0.020591 | — | — | 对照 |
| `over_prediction_sem_law` | 0.0 | — | 0 | 结构恒等 |

均值：冻结 measured saving **1.537** → 语义 **1.6484**（+7.25%）；语义预测均值 1.6292。

## 3. 分层

**按族**（加权）：

| family | rows | exact_sem_law | exact_sem_law_exactonly | exact_frozen_pred_sem_truth | measured_change_rate |
|---|---|---|---|---|---|
| cnot_dihedral | 960 | **0.964085** | 0.894139 | 0.811107 | **0.156226** |
| iqp | 640 | 1.000000 | 1.000000 | 1.000000 | 0.0 |
| theorem7 | 320 | 1.000000 | 1.000000 | 1.000000 | 0.0 |

**按宽度**（加权，exact_sem / change）：w4 0.997708 / 0.045843；w6 0.983798 / 0.122675；
w8 0.967264 / 0.102884；w16 0.968198 / 0.080727。
**按地平线**：h2 0.984900 / 0.068174；h3 0.974685 / 0.107627。

**最弱 (family,width) 切片**：`cnot_dihedral/w8`（240 行）exact_sem **0.941667**（≥0.90）、
exactonly 0.8625、frozen-pred vs sem-truth 0.7625、change 0.183333；
`cnot_dihedral/w6` change 0.220833 最高、exact_sem 0.970833。其余 8 个切片全 1.0 / 0 改变。

## 4. 偏差 D1–D4（摘要；全文见 `DEVIATIONS.md`；`protocol.json` 未改）

- **D1**：冻结的 `P_semantic` 是 exact-only（触发 crosscheck 2/24 分歧），真值接受 exact-or-phase。
  09:17:29 测量用的是预注册 exact-only 预测（已锁 `prediction_lock_exactonly_premeasure.json`）；
  09:19:36 在**测量之后**重算 phase 预测（`sem_predictions.json`）。`prediction_lock.json` 已重写为双记录。
  `measurements_sem.csv` 与预测器无关，两次测量逐字节相同（sha `7e1c37ee…`，09:17 与 09:34）。
- D2：protocol 文本写 crosscheck 8 窗，实际 12 层各 1 窗 = 12 窗 / 24 行（规定的选择规则无误）。
- D3：驱动冻结版未另存，`protocol.sha256.txt` 的驱动哈希 `94b87e…` 与当前 `750762…` 不同。
- D4：语义交换在打补丁引擎里用占位 rule_id `exchange.disjoint`；本轮只用 status/best/depth/saving，
  未用 witness 标签。

## 5. 红队（W6 独立只读，`attacks.md`）与回应

| 攻击 | 级别 / 状态 | 主控裁决 |
|---|---|---|
| H1：主终点预测器是测量后改写的；lock note 曾为假；驱动 hash 不自洽 | H，**已确认** | **接受**。已写 DEVIATIONS + 重写 lock + 本文件双报。缓解：预注册 exact-only 0.940437 也 ≥0.90，判定方向不翻。无法证实「修正前未读 exact 率」，如实记为审计限制 |
| M1：「语义下存活」只对 phase 扩大移动集+改写预测器成立；冻结预测×语义真值 0.8937 跨 0.90；68 行依赖 anti-commuting Pauli 的相位交换 | M，**已确认** | **接受并写进结论**。phase 判据在项目全局相位契约下 sound；不得写「已发表 0.97992 在语义真值下不变」。两个预测器都过门的事实同时保留 |
| M2：E133 零功效（9 窗根级 oracle 接受边 0、双臂根动作集相同、深度 1 为最小可能） | M/L，**已确认** | **接受**，见 `2026-12-23_w3_external/notes.md` 修订：该检验对此假设无效，不能外推「端到端无影响」 |
| E134 `saving_increase_total` 字段名误标（实为行数；实际总增益 155，n1=13/n2=71） | 已修正 | 驱动已改为 `saving_gain_total=155` 等正确字段并重跑 |
| 其他：0 over-prediction 结构恒等；占位 rule_id 下游统计隐患；样本复现/加权/控制全部对上 | 记录 | 已在 §0/§4 说明 |

## 6. 复现命令

```bash
cd C:/Users/Saturn/Desktop/Q-research
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_main/driver_e132_semantic_oos.py --phase report
# 完整重跑（注意：会按当前 D1 驱动覆写 sem_predictions.json / prediction_lock.json）
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_main/driver_e132_semantic_oos.py --phase predict
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_main/driver_e132_semantic_oos.py --phase measure
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_main/driver_e132_semantic_oos.py --phase control
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_main/driver_e132_semantic_oos.py --phase report
.venv/Scripts/python.exe .workbuddy/state/r32/controller_checks.py
```

## 7. 限制

- 样本（960/18,676 窗），非普查；分层按 12 层，cluster bootstrap 以 60 电路为簇。
- 差异集中在 `cnot_dihedral`（68 行由 phase 预测带来）；`iqp`/`theorem7` 无任何改变 ⇒ 外推到其他族无证据。
- 预测与语义真值共享 `semantic_oracle`（24 行 crosscheck 只验实现一致性，不独立验 oracle）。
- 语义真值用 state_budget 20,000 的无墙钟 BFS，0 截断；更大预算/更高地平线未测。
- 异机 / 独立团队复现未达成；本机同环境重跑（`measurements_sem.csv` 逐字节二次相同、`summary.json` 二次逐字节相同）。
