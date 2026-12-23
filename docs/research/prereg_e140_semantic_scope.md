# E140 预注册：语义交换的作用域混杂、可判定边界与编译器强基线对标

锁定日期：2026-12-23（UTC+8）。本文件与 `prereg_e140_lock.json` 在**接触任何确认性输出之前**完成并本地 commit 锁定。
正式 readiness 仍为归档的 `NOT_READY_FOR_PAPER`（tag `pre-cleanup-2026-12-23`），本实验为内部新一轮研究，不改变该正式状态，亦不做任何 tier 宣称。

## A. 选题四问（≤1 页）

1. **外部谁在乎？** 量子电路优化与编译 pass 的研究者与实现者（Iten/Quartz/Qsymb 规则驱动重写、tzap/MURM 超优化、PCDC/GTO 块重排的使用者）。R32 主张 `_commutes` 应从句法子集改为矩阵语义交换（见 `CURRENT_SCIENCE.md` §1、§6.1），若该主张建立在被规则作用域截断的伪影上，同行会直接投入错误的引擎改造。
2. **改变哪项具体判断或编译决策？**
   - 判断：R32/E132 报告的“语义移动集使 `cnot_dihedral` 窗口测量节省上升（加权 8.79%）”有多少来自**矩阵语义交换本身**，有多少来自 `e44_core_v1`（限制源 `num_qubits <= 2`、源长 ≤4）**排除了已存在于 Quartz `full` 规则库中的 3 比特 CNOT 交换规则**（已静态确认存在 4 条 `cx` 纯重排规则 `num_qubits=3`）。
   - 决策：编译器/局部搜索引擎应当 (i) 换昂贵的矩阵语义交换谓词，(ii) 放开 `rule_scope` 到 `full`，还是 (iii) 仅在 `e44_core_v1` 加两条 O(1) 的 CNOT 同控/同靶交换规则（`syntactic_cx`）；以及在真实电路端到端是否值得串联窗口搜索 pass。
3. **最强基线同口径做到什么？**
   - 窗口级外部强基线（与搜索臂同窗口输入、同 NAM `{h,x,rz,cx}` 基、all-to-all 拓扑、全局相位等价契约）：**tzap 0.8.0（Albarghouthi MURM 实现）** `level="O3"` 与 `level="Osuper"`（MURM，固定 `superopt_qubits=3, superopt_window_gates=10, superopt_murm_entries=20000, parallel=False`）、**Qiskit 2.4.1** `transpile(basis_gates=NAM, optimization_level=3, seed_transpiler=0)`、**pytket 2.18.0** `FullPeepholeOptimise`（先 `replace_implicit_wire_swaps()`，再转 Qiskit `transpile(..., basis_gates=NAM, optimization_level=0, seed_transpiler=0)`；pytket 的 NAM 总门数受 `TK1/u→NAM` 分解影响，主比较其 **CX 数**，总门数仅附报）。所有外部基线输出均用 Qiskit `Operator` 独立核验酉重叠度 `|Tr(U_in† U_out)|/d`（≥`1-1e-9` 记等价；不等价逐行披露，不删除）。
   - 端到端电路级外部强基线：同一 `C0 = transpile(raw, NAM, optimization_level=0, seed_transpiler=0)` 输入上跑上述 `tzap O3`、`tzap Osuper`、Qiskit `L3`、`pytket FPO`，比较基翻译后的 **2q（CX）门数、总门数、深度**与墙钟（墙钟只写 `logs/`）。`pytket` 不作自实现替代；`tzap` 运行的是真实外部 Rust 库（`tzap==0.8.0`），版本差异在报告中声明。
4. **最快致命测试（≤30 分钟出信号）与 kill 条件**：在 E132 固定 960 窗口中结果盲抽取 480 窗口（960 行）上跑 6 个预注册臂。首先执行控制门：`A0`（`syntactic` + `e44_core_v1`）必须与钉住 `data/effect_size/oos/measurements.csv` 的 `measured_saving` **100% 行级一致**且与 `baseline_cost` 一致，否则本实验标 `VOID`，所有因果解释立即停止。H1 的 kill 条件见 B 节。预算上限：Part 1 多进程 ≤4 workers 在 25 分钟内完成（预计 3–10 分钟）；总研究轮 ≤120 分钟，总 CPU workers ≤4。

## B. 理论主张（先于测量证明）

- **`PC-1`**（`docs/theory/projective_commutation_global_phase.md`）：全局相位契约下相邻交换上下文 sound 的充要条件是射影交换 `U_AB = λ U_BA`（等价于 `|Tr(U_AB† U_BA)| = d`、对易子 `ABA^{-1}B^{-1}` 为标量）；`λ^d = 1` 且单比特 `d=2` 时 `λ ∈ {±1}`；严格交换 `[A,B]=0` 只是充分条件（`X` 与 `Z` 反对易反例）。
- **`PC-2`**：射影 Mazurkiewicz 迹等价 sound（带显式相位 cocycle）、可用 `O(m²)` 依赖 DAG/线性扩展判定；对 `≃` **严格不完备**，等重排（同多重集）紧反例为 `H X H X = iY` 与 `X H X H = -iY`（相差精确全局相位 `-1`，但因 `H` 与 `X` 不射影交换而迹不等价）。

## C. 主假说 H1、备选假说 Hb/H2 与精确阈值

记号：窗口 `w` 在视野 `h` 的节省 `saving(a,w,h) = baseline_cost(w) - best_cost(a,w,h)`（单位：**NAM 窗口内总门数节省**，不是 2q 门节省，也不是端到端电路收益）。所有臂同一 `baseline_cost`（已验证等于 `len(window.gates)`）。

### 6 个预注册搜索臂（`state_budget=20000`, `time_budget_seconds=30.0`, `horizons=(2,3)`）

| 臂 ID | `commutation_mode` | `rule_scope` | 角色 |
|---|---|---|---|
| `A0_e44_syntactic` | `syntactic` | `e44_core_v1` | legacy 对照（控制门：100% 复现钉住 `measured_saving`） |
| `A1_full_syntactic` | `syntactic` | `full` | **纯句法引擎 + 全量 Quartz 规则**（检验作用域混杂） |
| `A2_e44_semphase` | `semantic_phase` | `e44_core_v1` | R32 语义移动集（干净 `rule_id`，不伪装 `exchange.disjoint`）；对照钉住 `sem_best_cost` 报告一致率 |
| `A3_full_semphase` | `semantic_phase` | `full` | 全量规则 + 矩阵相位语义交换 |
| `A4_e44_cx` | `syntactic_cx` | `e44_core_v1` | 仅在 core scope 加两条 O(1) CNOT 同控/同靶交换（`exchange.cx_shared_control`, `exchange.cx_shared_target`） |
| `A5_full_semexact` | `semantic_exact` | `full` | 备选假说 Hb：全量规则 + 仅精确语义交换（分解 `A3` 中 phase-only 与 exact 份额） |

### 主假说 H1（阈值检验家族共 3 个阈值：H1-a、H1-b、H2，统一 Bonferroni `m=3` 单侧 `α=0.05/3` 区间：下界判据取分位 `0.05/3`，上界判据取分位 `1-0.05/3`；同时附报普通双侧 `[0.025, 0.975]` 区间）

抽样单位与聚类：以**电路 `cell`** 为聚类抽样单位（60 个电路有放回 bootstrap，每次保留被抽中电路的全部行，2,000 次，NumPy PCG64 种子 `20261223`）。分母同时报告全行（960 行）与两臂均 `EXACT_*` 的有效行（敏感性），**主判定用全 960 行配对差/比值**（非 EXACT 的 `best_cost` 是已达下界，配对比较仍保守偏向较保守者，同时给 EXACT-only 复核）。

- **H1-a（恢复率）**：令 `S2 = {rows : saving(A2) > saving(A0)}`，`F_recapture = P_rows[saving(A1) >= saving(A2) | row ∈ S2]`。若 `|S2| = 0` 则 `F_recapture` 在 JSON 中记 `null` 且 H1-a 判不通过（因为 A2 无改善可供恢复）。
  - **通过阈值**：`F_recapture` 的 Bonferroni 单侧下界（分位 `0.05/3`）**≥ 0.80**。
- **H1-b（给定 `full` 后矩阵相位语义交换的边际增量占比）**：`R_phase_full = Σ_rows (saving(A3) - saving(A1)) / Σ_rows (saving(A2) - saving(A0))`（若分母 `Σ (saving(A2) - saving(A0)) ≤ 0`，则 H1-b 判不通过并原样报告）。
  - **通过阈值**：`R_phase_full` 的 Bonferroni 单侧上界（分位 `1-0.05/3`）**< 0.20**。

**H1 总判定**：H1-a 与 H1-b **同时**通过 ⇒ H1 支持（R32 的语义移动集增益主要可用规则作用域与已有 Quartz 规则解释，矩阵相位语义交换边际贡献小）。
**明确 kill/证伪条件**：若 `F_recapture` 的区间上界（分位 `1-0.05/3`）< 0.50，或 `R_phase_full` 的区间下界（分位 `0.05/3`）≥ 0.50，则 **H1 被证伪**（矩阵语义交换在 `full` 下仍有实质增量），必须撤回“作用域主导”表述并转向报告真实增量来源；介于其间且未达“支持”阈值 ⇒ 判“部分支持/未跃迁”，措辞不得升格。

### 预注册备选与次要假设（H2 纳入统一 `m=3` Bonferroni 家族；Hb 为无阈值机制分解）

1. **H2（最小 O(1) CNOT 交换补丁）**：`R_cx = Σ_rows (saving(A4) - saving(A0)) / Σ_rows (saving(A2) - saving(A0))`（分母 ≤0 判不通过）；`R_cx` 的 Bonferroni 单侧下界（分位 `0.05/3`）**≥ 0.60** 判 H2 支持；同时报告 `A4` 相对 `A2` 的 `expanded` 与墙钟差异（墙钟在 `logs/`）。
2. **Hb（精确 vs 相位-only 分解）**：分解 `D_exact = Σ_rows (saving(A5) - saving(A1))` 与 `D_phase_only = Σ_rows (saving(A3) - saving(A5))`（注意：`semantic_exact` 是 `semantic_phase` 的子集，非截断搜索下 `saving(A3) ≥ saving(A5) ≥ saving(A1)` 单调性成立，截断时单独核查）；预注册判据：若 `Σ (saving(A3) - saving(A1))` 的 95% CI 下界 > 0（即 H1-b 被推翻），则报告 `D_phase_only / (D_exact + D_phase_only)` 与 family-stratified 均值，判断增量来自反对易相位交换还是精确交换，**该比率不作事后 PASS/FAIL 阈值，只作机制分解**（诚实声明：避免在证伪后移动球门）。

### 强基线对比的预注册判定（Part 1b 固定 48 窗口子集）

从上述按 `(family, cell, width, start)` 排序的 480 窗口每 10 个取第 0 个（即 `sorted_480[::10]`），共 **48 窗口**。测量在 **Part 1 与 Part 3 的 `ProcessPoolExecutor` 均已关闭退出之后**在**主进程单进程、BLAS 线程 = 1、无其他并行负载**下依次进行，墙钟互不重叠，只写入 `logs/`。依次测 6 个引擎臂与 `tzap_O3`、`tzap_Osuper`、`Qiskit_L3`、`pytket_FPO`（pytket 先跑 `FullPeepholeOptimise` 并 `replace_implicit_wire_swaps()` 消除隐式 SWAP，再报告 CX 数与 NAM 转换后指标；所有基线窗后酉重叠度在活跃量子比特子空间上用 Qiskit `Operator` 核验并记入 CSV，门重排成同一局部比特序）。
- 外部基线对**整个窗口电路**直接优化（外部编译器没有 horizon h 概念），引擎报告该窗口在 `h ∈ {2,3}` 的 `best_cost` 节省。对每个 `h`，将引擎 `h` 视野的窗口内总门数节省与外部基线在整个窗口上的总门数节省做配对比较（同时在 CSV 单列外部基线 NAM CX 数、`saving_cx` 与 pytket 原生 2q 门数 `native_2q`）。预注册判定：报告引擎各臂相对 `best_external_total_gate`（外部基线中 `equiv_ok=1` 者 NAM 总门数节省最大者）的胜/平/负计数与平均差，以及与 `tzap_O3` 的胜/负计数；**不设事后调阈值**，样本为确定性等距子集，不作超出该子集的统计外推宣称。
- 窗宽注意：E132 窗口宽度为 `{4, 6, 8, 16}`（固定 listing 位置窗口，`num_qubits` 为电路全宽度），外部基线在同一活跃量子比特子电路（映射到连续局部比特 `0..m-1`）上运行。

### Part 3 端到端外部验证（结果盲选 24 个未触碰真实电路）

- 电路池：`data/benchmarks/qasmbench_panel` 与 `mqt_panel` 中 `.qasm` 文件，排除 pilot 已看过的 11 个 stem（`basis_trotter_n4, error_correctiond3_n5, fredkin_n3, adder_n4, variational_n4, grover_n4, qaoa_n8, qft_n8, randomcircuit_n8, qwalk_n4, qnn_n8`），用 Qiskit `qasm2.load(..., LEGACY_CUSTOM_INSTRUCTIONS)` 读取，保留 `num_qubits ≤ 10` 且 `12 ≤ size() ≤ 500` 者（已结果盲算出恰为 **37** 个，按 `qasmbench_panel` 后 `mqt_panel` 各自文件名排序拼接列表 `L`）。选取 `L[round(k*(len(L)-1)/23)]`（`k = 0..23`）共 **24** 个电路，全部互不相同（相邻步长 `36/23 > 1.5`）。
- 公共输入：`C0 = transpile(raw, basis_gates=list(NAM_BASIS), optimization_level=0, seed_transpiler=0)`。
- 4 个外部基线（输入均为 `C0`）与 3 个窗口搜索 pass 臂：
  - `P_A0`（`syntactic`, `e44_core_v1`）、`P_A2`（`semantic_phase`, `e44_core_v1`）、`P_A4`（`syntactic_cx`, `e44_core_v1`）。
  - pass 规范（三臂完全一致）：`width=8, stride=4, max_sweeps=2, horizon=2, state_budget=3000, time_budget_seconds=10.0`；单 `(电路, pass 臂)` 设外层墙钟保险丝 `60.0s`（超出即停止后续窗口扫描并记录 `pass_fuse_tripped=1`，仍输出已产生的部分电路及其酉重叠度）。对 `[s:s+width]` 窗口运行 `search_landscape_horizons_compact`，取其证书 `witnesses["escape"]`，用 `replay_actions(..., commutation_mode=mode)` 重放验证 `accepted` 且末态 `cost < window.cost` 后，把窗口替换为该末态门列表；否则不替换。三个 pass 臂在 4 workers 的池中并行（每任务一个 `(电路, 臂)`，无嵌套并行）。
- 报告指标（每个输出都用 Qiskit `Operator` 独立核验 `|Tr(U_C0† U_out)|/d`）：NAM **CX（2q）门数**、NAM **总门数**、NAM **深度**，以及 `|Tr|/d` 最小值与通过数/24。墙钟只写 `logs/`。
- 统计：以电路为单位的配对差（如 `min_external_CX - P_CX`）均值与 2,000 次电路 bootstrap 95% 区间（主外部基线对每个指标单独取最优；同时报告相对 `tzap_O3` 和 `Qiskit_L3` 的配对差）。**诚实预期**：若窗口 pass 在 CX 上不胜出 `tzap O3`/`pytket FPO`，直写端到端未跃迁，绝不拿 1q 门减少冒充 2q 改善。

## D. 独立 oracle、红队与破坏输入测试

1. **独立穷举 oracle**（`scripts/verify_e140_semantic_scope.py`）：不导入 `iter_legal_actions`、`_iter_quartz*`、`_commutes`、`search_*` 或 `legal_actions`；直接解析 `data/rules/quartz_rule_library.json` 的 `parameter_binding` 与 `source/target.operations` 自写规则匹配器，按明文规范自写 `pair_v1` 与 9 条句法交换规则；`syntactic_cx`/`semantic_*` 的交换判定用 **Qiskit `Operator`** 独立构造矩阵。自写层同步 BFS（非截断时精确枚举 depth ≤ h 的全部状态）重算从 480 个排序选中窗口中每 40 个取第 0 个（共 **12 个窗口**，按 `(family, cell, width, start)` 排序 `[::40]`）× **全部 6 臂**在 `h ∈ {2,3}` 的 `best_cost`（4 workers 池运行，每任务 `max_states=20000`、保险丝 90s，状态超过预算记 `oracle_truncated=1` 单独计数，不与 EXACT 混同）。
   - **通过标准**：在**引擎对应臂该 horizon 为 `EXACT_*` 且 oracle 也未截断**的行上，oracle `best_cost` 与引擎 `best_cost` **100% 精确一致**（不一致数必须为 0）；oracle 截断行与非 EXACT 行的一致率单独报告，不作通过阈值。
2. **酉等价与见证核查**：对全部 **480 窗口 × 6 臂 × 2 视野**的所有非空 `witnesses["escape"]`（按 `(arm, cell, width, start, horizon)` 全部检查）：(a) 引擎 `replay_actions`（对应 `commutation_mode`）必须 `accepted=True`；(b) **完全独立的逐步核验**：自写重放器对每步在自写独立动作生成器产生的合法后继中匹配 `rule_id` 与记录字段重建后继门元组（不调用引擎 `post_state` 或 `legal_actions`；`post_state_sha256` 仅作为记录的相等性核对项在 `replay_actions` 侧验证，独立重放器用自写规范元组序列化哈希 `sha256` 或直接记录门元组比较），随后对每步受影响的局部量子比特切片用 Qiskit `Operator` 验证前后局部酉重叠度 ≥ `1-1e-9`；对活跃量子比特数 ≤ 10 的窗口额外直接检查**完整窗口电路**初末态 Qiskit `Operator` 重叠度 `|Tr(U_init† U_final)|/2^n ≥ 1-1e-9`。破坏输入负控测试（篡改 `location`、篡改记录动作对应的门目标、错用 `commutation_mode`）必须在独立重放器中全部被拒绝（预期拒绝率 100%，单独计入负控分母，不混入真实见证分母）。
3. **红队安排**：本轮不做干净会话多智能体红队（未单独派生子代理，避免并行超出 worker 预算），明确标注“**独立干净会话红队未完成**”；改用对抗性自检脚本审计以下陷阱：(i) 验证 `A1`/`A4` 运行路径不调用矩阵语义函数（运行时 monkey-patch `CL.semantic_pair_relation` 为抛错函数后，`syntactic` 与 `syntactic_cx` 的完整 compact search 正常跑通且不抛错）；(ii) `A0` 与钉住 CSV 的分母错位检查（按四元键 `(cell, width, start, horizon)` 一一 join，行数与键唯一性断言）；(iii) `pytket` 隐式 SWAP 泄漏检查（`replace_implicit_wire_swaps` + 输出重叠度核验）；(iv) 截断状态 `status` 与分母分层计数核对。红队若坐实恒等式/分母错位/基线压制则撤回对应主张。

补充精确定义：`e44_core_v1` 作用域过滤谓词为 `source.num_qubits <= 2` 且 `len(source.operations) <= 4` 且 `len(target.operations) <= 6`（与 `src/optimisation/certified_landscape.py` 的 `filter_rule_scope` 唯一权威定义一致）；oracle 子集固定为上述排序后 480 窗口的 `[::40]`（**12 个窗口**），引擎跑全部 6 臂。

补充精确定义：`e44_core_v1` 作用域过滤谓词为 `source.num_qubits <= 2` 且 `len(source.operations) <= 4` 且 `len(target.operations) <= 6`（与 `src/optimisation/certified_landscape.py` 的 `filter_rule_scope` 唯一权威定义一致）；oracle 子集固定为上述排序后 480 窗口的 `[::40]`（**12 个窗口**），引擎跑全部 6 臂。

补充精确定义：`e44_core_v1` 作用域过滤谓词为 `source.num_qubits <= 2` 且 `len(source.operations) <= 4` 且 `len(target.operations) <= 6`（与 `src/optimisation/certified_landscape.py` 的 `filter_rule_scope` 唯一权威定义一致）；oracle 子集固定为上述排序后 480 窗口的 `[::40]`（**12 个窗口**），引擎跑全部 6 臂。

## E. 冻结文件哈希与代码状态

锁定前本地 commit `locked_commit` 包含：`src/optimisation/certified_landscape.py`、`tests/test_commutation_modes.py`、`tests/test_projective_theory.py`、`docs/theory/projective_commutation_global_phase.md`、`docs/theory/THEOREM_REGISTRY.md`、本预注册文档、`scripts/run_e140_semantic_scope.py`、`scripts/verify_e140_semantic_scope.py`。`prereg_e140_lock.json` 逐一记录上述文件及钉住输入 CSV 与规则库的 SHA-256；`runs/e140_semantic_scope/lock_anchor.json` 在测量前记录 `lock_sha256`、`locked_commit` 与 `locked_at_utc`，driver 启动时强制校验，任一不符立即拒绝运行。
