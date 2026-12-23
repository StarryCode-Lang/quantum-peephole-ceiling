# W6 红队报告（第 32 轮，2026-12-23）：语义交换关系下的 E117 越样本效应量定律等四项实验

**角色**：独立红队（只读复核；未修改 `data/`、`release/`、`src/`、`scripts/`、既有文档），
**复核方式**：从原始 CSV/JSON 独立重算（脚本在 `.workbuddy/state/r32/w6_scratch/*.py`），
并核对协议、日志时间线与代码路径。结论按"攻击强度/方向"列出，区分已确认与未解决。

## 0. 独立重算（全部由原始工件，不信任 `sample_report_rows.csv`/`summary.json`）

| 项 | 我的重算值（设计加权 / 未加权） | 工件值 |
|---|---|---|
| 全 v19 冻结表 | 37,352 行 / 18,676 窗；精确 36,602/37,352 = **0.979921**；0 过预测 | 一致 |
| 样本复现 | `random.Random(20261223)` 逐层抽样与 `sample_windows.csv` **逐行完全一致**（960 窗、12 层计数正确、12 层总体合计 18,676、全部在冻结表内） | 一致 |
| (a) 冻结预测 vs 冻结真值 | 0.979962 / 0.981771 | 一致 |
| (b) 冻结预测 vs 语义真值 | **0.893720 / 0.905208**；CI [0.873645, 0.911751] | 一致 |
| (c) 语义（phase）预测 vs 语义真值 | **0.979792 / 0.981771**；CI [0.972033, 0.987102] | 一致 |
| (d) 仅 exact 预测 vs 语义真值 | **0.940437 / 0.946875**；我的 bootstrap CI [0.927228, 0.952676] | 报告 0.940437 |
| measured saving 改变 | **0.087900 / 0.078125（150/1,920 行）**；全部增大、0 减小；均值 1.537→1.6484 | 一致 |
| 控制 | 冻结基线复现 48/48 行 0 不符；crosscheck 24/24 最佳值/状态一致，且与 `measurements_sem.csv` 24/24 一致；两臂状态全部 `EXACT_*`（0 截断） | 一致 |

其他独立核验：E134 从 `census_semantic.csv`+冻结 v18 表重算与 `census_rows.csv` **0 不一致**（4,528 行、84 行 best 更低=1.855%、0 行更高、83 行 depth 更低、48 窗/4 电路）；E133 18 行与冻结表 0 不符、9 窗同属 `basis_trotter_n4`；E135 13 行 H'=3、H' 处 13/13 `EXACT_H_LOCAL_OPTIMUM`、H'+1 处 1 条 `EXACT_ESCAPE`(深度 4, I0546) + 12 条 `EXACT_H_LOCAL_OPTIMUM`、全部 COMPLETE、`depth_gt_H_prime=1`，与 round-31 的 13 个 ID 完全重叠。**未发现这四个摘要的算术错误**（仅见下文小瑕疵）。

## 1. 攻击一（H，已确认；对结论方向有缓解）：主终点用的是测量后改写的预测器，冻结协议/锁注释与事实不符

- **协议冻结的定义不是最终报告的主预测器**：`protocol.json:39` 把 `P_semantic` 定义为
  `controller_probe_depth._semantic_commutes_rule`（**仅 matrix exact 相等**），`protocol.json:40` 声称预测先于任何语义测量冻结。
  但最终 `sem_predictions.json` 用的是 `driver_e132_semantic_oos.py:130-146` 的 `_oracle_phase_commutes`（exact **或** 相差全局相位）。
- **时间线（文件 mtime + `.workbuddy/state/r32/e132_*.log`）**：
  09:15:25 `protocol.json`；09:16:02 `protocol.sha256.txt`；**09:17:12** `e132_predict.log`（sha `4a81d85e…`，exact-only 预测；09:17:29 `e132_measure.log`/`measurements_sem.csv` 完成测量）；
  09:17:44 `e132_control.log` crosscheck 仅 **22/24**；09:18:03 `dbg_crosscheck.py`；**09:19:36** `e132_predict_phase.log` 产出 sha `6e78c377…`=`sem_predictions.json`（晚于测量约 2 分钟），同秒写 `prediction_lock.json`；
  09:19:44 驱动被改写；09:19:53 `e132_control2.log` 24/24；09:19:58 报告。`sem_predictions_exact_only.json` 的 mtime 09:18:49 是保留副本；其 hash 与 09:17:12 日志一致，可认为内容确为测量前产生。
- **审计断裂**：`prediction_lock.json` 的 note 仍是 "predictions frozen before any semantic measurement"，但对 phase 预测为假（同秒 mtime 晚于测量）；`protocol.sha256.txt` 记录的驱动 sha `94b87e…` 与当前驱动 `750762…` 不符，且无冻结版驱动副本；`notes.md` 提到的 `MANIFEST.json` 实际不存在。
- **D1 的记录充分性**：D1 只在 `notes.md §4` 与驱动 docstring 出现；未写入 `protocol.json`（其 hash 未变）。没有证据表明作者在 phase 预测前读过 exact 率（触发点 22/24 crosscheck 是预注册控制），但"先于任何 exact-rate 读数"无法从工件证实。
- **缓解**：按冻结协议（exact-only）重算仍为 0.940437（我的 bootstrap CI [0.9272, 0.9527] 全在 0.90 上方），所以 **D1 改变了头条数字（+3.9pt）但没有翻转 ≥0.90 的判定**；攻击强度主要是"主终点非预注册"和审计链不可核。

## 2. 攻击二（M，已确认）："定律在语义真值下存活"只对改写后的预测器成立，且证据集中在 68 行/一个族

- 已发表口径（冻结预测 vs 语义真值）点估计 **0.8937 < 0.90**，CI [0.8736, 0.9118] 跨 0.90，按 `protocol.json` 属 inconclusive；即 **C26-OOS 的 0.97992 只在冻结预测×冻结（语法）真值下成立**，不能直接外推为"语义真值下仍 0.98"。
- 从冻结预测到 0.9798 的跃升来自**68 行**（仅 `cnot_dihedral`，phase 预测比 exact-only 预测多出 1–4 个 saving）：其中 67 行真值=phase 预测、0 行真值=exact-only 预测；在 150 行 measured saving 改变的行上，冻结预测命中 0 行、exact-only 78 行、phase 144 行。`iqp`/`theorem7` 640+320 行 measured saving **0 改变**、全部预测=真值。
- 这 68 行依赖把**反对易的 Pauli 门对**（`x` 与 `rz(±π)`，即 X 与 Z 相差相位）判为"相差全局相位可交换"；v19 样本根级引擎拒绝的 3,954 对中，semantic-only 边 380 条 exact + **268 条 phase-only（全部 rz–x）**，phase-only 窗 178 个全在 `cnot_dihedral`。数学上，相邻 AB=e^{iθ}BA 交换只差全电路全局相位，且 `src/equivalence.py:4,43` 与 `semantically_equivalent`（`certified_landscape.py:340-346`）本就是全局相位不敏感契约，**因此 phase 判据在项目契约下是 sound 的**（在上下文里也是全局标量，因为两门相邻且相位是整系统标量）；但它是一个**扩大后的等价/移动关系**，不是原引擎的"语法可交换"。
- 机理上预测器与语义真值共享同一 `semantic_oracle.semantic_commutes`（driver:141 与 `semantic_move_probe.py:59`），24 行 crosscheck 只证明两种实现一致，不能独立验证 oracle；且 0.9798 的高一致在"同 oracle+同移动集"下几乎只检验 closure 是否覆盖 BFS 最优路径。
- 外部/统计：权重按 12 层设计；`cnot_dihedral` 的 960 行贡献几乎全部差异；语义只让 measured saving **增大**（0 减小，+155 总量在 E134；E132 均值 +7.25% 未加权），故旧节省表在语义口径下被系统性改写。

## 3. 攻击三（M/L，已确认）：E133 的 9 窗检验零功效，不能支撑"端到端无影响"的一般结论

- 9 个 blocked L≥5 窗（18 行）全部是单电路 `qasmbench::basis_trotter_n4`、单规则、L=5，H'=8（12 行）/5（6 行）；两臂均 `EXACT_ESCAPE`、escape_depth=1、saving 2/3，`best_differs=0, depth_differs=0, frozen_matches_syn=18`（我已核对与冻结表 0 不符）。
- 我独立检查这 9 窗的根级相邻对：**引擎拒绝的 7–20 对中，oracle 接受 0 条（exact-only 0、phase-only 0）**。因此根节点两臂动作集完全相同；双臂又都已在最小可能深度 1 逃逸，**depth_differs=0 是结构上必然的**，唯一可能有信息的是 best_cost 相等。它最多说明这 9 窗的语法逃逸动作不受语义边影响，不能外推为"语义移动集对 blocked L≥5/端到端搜索无影响"；`notes.md` 已自认单电路限制，但"端到端未观测到任何决策差异"的表述仍强于检验功效。

## 4. 其他核验与小问题（不作为前三攻击）

- **E134**：数值全部可复现；但受影响总体是**根 listing 定义**（`e134_v18_semantic_census.py:6,269`），由根级 oracle 边筛出，动态产生的语义边/窗口不在分母内，故 84/4,528=1.855% 是条件于根级受影响的比率；控制只覆盖 64/4,528 行。`summary.json` 的 `saving_increase_total: 84` 实为"best 降低的行数"，实际总节省增量为 **155**（71 行 +2、13 行 +1），字段名与含义不符（仅措辞，notes 未用错）。根级 phase 与 exact-only 计数相同（2,264 窗/3,046 边）不等于动态 phase 边无效。
- **E135**：13/13 结果、计数、状态/深度列核对一致；结论仅能说 H'+1=4 处 1 条有限逃逸深度 4、12 条至多 4 步无逃逸，不能说 12 条 depth=∞（notes 已明确更正，正确）。
- **0 over-prediction**：在 BFS 完整（0 截断）且 closure 路径是同一移动集合法子集时是结构恒等式（pred ≤ measured），不是独立预测力证据；`notes.md` 也如此承认，合理。
- **占位 rule_id `"exchange.disjoint"`**：只影响 witness 标签/排序键，不增删/不重复交换动作（patch 后 `iter_legal_actions` 对每个相邻对仍一动作，closure `seen` 按 state_hash 去重）；但把语义边标成 `exchange.disjoint` 会让任何基于 `rule_id` 的下游统计/证明映射失真，属审计隐患（当前仅用于 best/saving）。
- **协议文本小不一致**：`protocol.json:50` 写 crosscheck 为 "8 crosscheck windows = first sampled window of each stratum"，实际 12 层各 1 窗共 12 窗/24 行（`crosscheck_engine_vs_bfs.csv` 也是 24 行），文本应更正。
- **E132 采样**：确认结果盲（只用冻结表键、seed/分层/分配完全复现），样本全部在冻结表内，12 层总体数加总 18,676；未发现选择偏差。

## 5. 我未能验证的内容

- 未重跑任何 BFS/引擎搜索本身（E132 960 窗、E134 2,264 窗、E133 9 窗、E135 13 条）；重算基于已落盘 CSV/JSON 的算术、连接、抽样复现、控制表核对与代码路径审读。E132/E134 的语义真值搜索耗时与结果一致性只信工件日志。
- 无法验证作者"在读取 exact 率之前"完成 D1 的先后（没有交互日志/人类操作记录）；只知 phase 预测文件生成于测量之后，触发线索是 09:17:44 的 22/24 crosscheck。
- 未验证 E134 的动态受影响窗口及 12 条 E135 实例在 H'+1 之外是否有限深度；未对 `semantic_oracle.semantic_commutes` 做除抽样 4 种门名（h,x,rz,cx）外的全域独立矩阵校验（但代码审查与项目全局相位契约一致）。

## 6. 总裁定

- 正面：E132 的抽样、加权/未加权算术、控制与重算全部复现；E134/E135 的已报数字与方向可复现；语义 phase 判据在项目的全局相位契约下数学 sound；0 over-prediction 是结构性的。
- 主要问题按严重度：**① 主终点预测器是测量后改写的（D1），冻结协议、锁注释、驱动 hash 三者不能自洽（H，已确认；但预注册 exact-only 预测器 0.9404≥0.90，判定方向未被翻转）**；**② "语义下存活"只对 phase 扩大移动集+改写预测器成立，冻结预测对语义真值的 0.8937 低于门槛、CI 跨门槛，证据集中在 68 行/cnot_dihedral 且依赖共享 oracle（M，已确认）**；**③ E133 检验零功效：9 窗根级语义边为 0、双臂深度均为 1、单电路单规则（M/L，已确认）**。
- 建议表述：C26-OOS 的原始 0.97992 仍只验证于"语法交换域"；E132 能支持的是"在项目全局相位语义 + 重定义预测器下 law 点估计 0.9798 且 ≥0.90 门（预注册 exact-only 版本 0.9404 也过门），但冻结预测对语义真值仅 0.8937（inconclusive）"，不应写成"已发表定律在语义真值下不变"或"端到端搜索无影响"。
