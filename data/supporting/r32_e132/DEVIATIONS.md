# DEVIATIONS — E132（第 32 轮，2026-12-23）

预注册 `protocol.json`（sha256 `4b694756…`）**未改动**；以下为开工后登记的全部偏差与审计更正。

## D1（关键）：预测器实现修正发生在语义测量之后

- **冻结定义**（`protocol.json` → `predictors.P_semantic`）：`scripts/e107_effect_size_law.py::closure`
  配合 `.workbuddy/state/r31/controller_probe_depth.py::_semantic_commutes_rule` —— 判据是
  **酉矩阵精确相等**（`np.allclose`）。
- **冻结真值**（`protocol.json` → `ground_truth.M_semantic`）：`semantic_move_probe.bfs(semantic=True)`
  的交换集来自 `semantic_oracle.semantic_commutes` —— 判据是「精确 **或** 相差全局相位」
  （`exact or phase`；与项目 `semantically_equivalent` 的全局相位不敏感契约一致）。
- **触发**：预注册 crosscheck 控制（12 层各首窗 = 12 窗 / 24 行）在 09:17:44 给出 **22/24** 一致；
  2 处分歧（`cnot_dihedral::n10_s0` w6 s3 h3：BFS 3 vs 打补丁引擎 4；w16 s9 h3：5 vs 6）定位为
  **仅相差全局相位**的相邻对（如 `x ↔ rz(±π)`）在搜索中途出现——`_semantic_commutes_rule` 漏掉它们，
  而真值 BFS 接受。⇒ 冻结协议的预测器与真值**移动集不一致**（实现缺陷，不是科学发现）。
- **处置**：新增 `_oracle_phase_commutes`（exact-or-phase），与真值移动集一致；crosscheck 改后 **24/24**。
  **保留两个预测文件与两套数**：
  | 预测器 | 文件 / sha256 | 何时算 | 加权 exact vs 语义真值 |
  |---|---|---|---|
  | 预注册版（exact-only） | `sem_predictions_exact_only.json` / `4a81d85e…` | **测量前**（09:17:12） | **0.940437**（W6 独立 CI [0.927228, 0.952676]） |
  | D1 修正版（exact-or-phase） | `sem_predictions.json` / `6e78c377…` | 测量后（09:19:36） | **0.979792**（CI [0.972033, 0.987102]） |
- **关键事实**：**两个版本都 ≥0.90 门**（预注册版的 `survive_if` 已经触发）；判定方向不依赖 D1。
  但审计链必须如实记录：`prediction_lock.json` 原先的 note "before any semantic measurement"
  对 phase 版为假，已重写为双记录；测量文件 `measurements_sem.csv` 与预测器无关，未变
  （且 09:34 第二次测量逐字节相同，sha `7e1c37ee…`）。
- **时间线（文件 mtime + 日志）**：09:15:25 protocol → 09:16:02 protocol.sha256.txt →
  09:17:12 exact-only 预测 → 09:17:29 语义测量 → 09:17:44 crosscheck 22/24 → 09:18:03 诊断 →
  09:19:24 保存 `prediction_lock_exactonly_premeasure.json` → 09:19:36 phase 预测 + 重写驱动/lock →
  09:19:52 crosscheck 24/24 → 09:19:53 control → 报告 09:19:58（09:31 复跑 report，逐字节相同）。
  **无法从工件证明**修正前未读取 exact 率：如实登记为审计限制（触发来自预注册 crosscheck）。

## D2（文本）：crosscheck 窗数

`protocol.json` 的 `control_checks.cross_implementation_semantic` 写 "8 crosscheck windows = first
sampled window of each stratum"；实际是每层首窗 × 12 层 = **12 窗 / 24 行**
（`crosscheck_engine_vs_bfs.csv` 24 行）。轮数写错了 8；实现按「每层首个」无误。冻结协议不改，此处更正。

## D3（审计）：驱动哈希与 `protocol.sha256.txt`

`protocol.sha256.txt` 记的是冻结时驱动 sha `94b87e…`；D1 后驱动改为 `750762…`。
冻结版驱动未另存（只存于对话/时间线证据）；数值可复现依赖当前驱动已经过 W6 独立算术重算与
`controller_checks.py` 22/22。登记为审计缺口。

## D4：占位 `rule_id`

语义交换动作在打补丁的 `iter_legal_actions` 中统一以 `("exchange.disjoint", "semantic_matrix_oracle_phase")`
占位（`proof_by_rule` 白名单需要）。W6 核查：不增删动作、不重复（状态哈希去重），
但按 `rule_id` 统计 witness 会失真——本轮只读 status/best_cost/depth/saving，未用 witness 标签。

## 非偏差的口径说明

- **0 over-prediction** 是「闭包路径 ⊆ 合法路径」的结构恒等式（W6 M2），不作证据。
- **最弱切片**：`cnot_dihedral/w8` 加权 exact_sem_law 0.941667（≥0.90）。
- 改变集中：150 行 measured saving 增大全部在 `cnot_dihedral`（其中 68 行是 phase 预测 vs exact-only
  预测的差）；`iqp`/`theorem7` 全 0。
