# Current Science — 唯一活叙事（Last updated 2026-12-23，E140 后更新）

本文件是仓库**唯一的活科学叙事**。更早的分阶段任务书、`STAGE_CONTRACT`、tier/gate 账本与轮次 dashboard 均已退役（完整归档在本地 tag `pre-cleanup-2026-12-23`，commit `85e52e3d1fe939c38ad88fbb3340b3a49816ac9f`）。操作规则见 `WEEKLY_PROMPT.md` 与根目录 `AGENTS.md`。

## 0. 状态定位：正式投稿就绪度 ≠ 内部 tier

- **正式 readiness**：历史正式结论仍为 **`NOT_READY_FOR_PAPER`**（归档于 `pre-cleanup-2026-12-23` 下的 `release/` 与 `docs/review/` 历史文件）。异机/Docker 实跑验证、真实 QPU 实验、独立团队复现、第四规则库与投稿级基线对比均未完成。E140 是局部 peephole 机制研究，**不改变**该正式 verdict。
- **内部 tier**：R32 自评到 T4 仅为内部流程标签，其核心跨语义稳健性读法已被 R32 W6 红队削弱，`prediction_lock.json` 的“测量前锁定”声明不成立（见 §3.2）。E140 不申报任何“等效升档”或新正式 verdict；内部 tier 与外部结论强度分开。

## 1. 母题与外部意义

量子电路局部优化的输出由 **(电路, 表示/listing, 规则库, 动作域, 搜索引擎)** 共同决定。外部同行与编译器维护者关心的是：哪些“优化不动”是物理/信息结构上限，哪些只是表示、窗口定义、规则作用域或**交换/等价判据**造成的假象；以及某种更“语义”的局部规则能否在同输入、同门基、同拓扑、同预算下真正优于 `tzap`（MURM）、Qiskit、t|ket> 等强基线，从而改变编译 pass 设计。

## 2. 当前成立的主张与精确 scope

| 主张 | 精确 scope / 边界 | 证据位置 |
|---|---|---|
| **表示顺序敏感性（listing-model sensitivity）** | 对**扁平原型 listing peephole** 成立：在所述无冲突 LBL 生成契约下 `n >= 2` 时 Phase-1 动作空间为空；改 WCL 后同族随机电路平均归约 **7.83%**（E19，10,000 行，fidelity=1.0） | `data/canonical/` E1–E5、E19；`[manuscript.md](../manuscript/manuscript.md)` §3；`[THEOREM_REGISTRY.md](../theory/THEOREM_REGISTRY.md)` `MS-1` |
| **生产编译器不是 LBL 默认** | Qiskit / Cirq / t\|ket> 用 DAG/moment 按线或连通块定义窗口：15 族重排审计中 **0/126** 组合对 listing 重排敏感 | `[compiler_listing_audit.md](../../docs/analysis/compiler_listing_audit.md)`；`manuscript.md` §1.2、§7.6 |
| **多族分类与 Phase-2b 模板优势** | Phase-2b 在 BV oracle 上达到 `k+2` 门构造（`n<=10` 实测 80/80，**全局 `k+2` 最优性未证**） | E10/E14/E15/E26 canonical CSV；`MS-7`、`MS-9`/`FR-9` |
| **交换可达判据与闭包性质** | `EX-1`；`CL-L1/L2, CL-2, CL-C1(负结果), CL-3, CL-4`（`CL-4` 是单对闭包不动点证书，不是多门模板饱和证书） | `[THEOREM_REGISTRY.md](../theory/THEOREM_REGISTRY.md)`、`[exposability_criterion](../theory/exposability_criterion_2026-10-23.md)`、`[closure_termination_and_optimality](../theory/closure_termination_and_optimality_2026-10-24.md)` |
| **判定边界与直径上界** | `DF-5`；`T-9` `L*(m) <= min(m, D+1)`；`PD-1` `{h,x,rz,cx}` 的 2-qubit Clifford 直径 **D=9**（旧 `D=7` 只是 1,152 元子群） | `[decidability_frontier](../theory/decidability_frontier_2026-10-28.md)`、`[diameter_bound](../theory/diameter_bound_2026-10-30.md)`、`[panel_diameter](../theory/panel_diameter_and_length_floor_2026-10-31.md)` |
| **条件模式跨度上界 `T-10″`（`C28`）** | 仅在**侧向交换条件**成立时 `depth <= 1 + Σ g_k·c_k`；不恢复等式；只在冻结规则库 + 冻结句法引擎下声明 | `[pattern_span_premise_correction](../theory/pattern_span_premise_correction_2026-12-07.md)` §4 |
| **射影/全局相位相邻交换判据 `PC-1`、`PC-2`（新增，已证）** | `PC-1`：相邻门对 `A;B` 换成 `B;A` 在全局相位契约 `≃` 下对所有上下文 sound 的充要条件四等价（`UV=λVU` ⇔ `\|Tr(U_AB†U_BA)\|=d` ⇔ 群对易子标量 ⇔ 上下文保持），`λ=Tr(U_AB U_BA†)/d` 满足 `λ^d=1`，单比特时 `λ∈{±1}`。`PC-2`：`I_phase`（射影交换关系）对称自反性平凡、trace 等价 sound 且带可 telescoping 的显式相位 cocycle，`O(m²)` 线性扩展/偏序可判定，Iten Lemma 2.3 因只用对称二元关系而**逐字适用**（物理 soundness 由 `PC-1` 提供，Iten Lemma 2.4 原本只对严格交换证明）；**严格不完备紧反例**：同多重集 `HXHX` 与 `XHXH` 满足 `U=-U'`（`≃`）但无任何射影相邻交换路径 | `[projective_commutation_global_phase.md](../theory/projective_commutation_global_phase.md)`、`[THEOREM_REGISTRY.md](../theory/THEOREM_REGISTRY.md)` `PC-1`/`PC-2`；新颖性边界：Cauchy–Schwarz 迹等号、det 单位根与 Mazurkiewicz trace theory 均为经典数学，**不宣称重新发明 trace monoid**；`PC-2` 只覆盖纯置换 `R=S`，不覆盖 Qsymb `L;S=S;R` 共轭规则或 MURM 任意子电路替换 |

**引擎语义边界（E140 后已更新）**：`src/optimisation/certified_landscape.py` 现支持显式参数 `commutation_mode ∈ {"syntactic", "syntactic_cx", "semantic_exact", "semantic_phase"}`（默认 `"syntactic"` 与旧行为、证书哈希逐字节一致）。**默认 `syntactic` 仍是句法 `_commutes`**（按门名/比特/角度匹配的偏序表，`x`–`rz(0)`、`x`–`rz(±π)`、`cx`–`cx` 同控/同靶在句法 `_commutes` 中返回 `None`）；`semantic_exact` 判矩阵严格相等交换，`semantic_phase` 判全局相位契约 `UV=λVU` 交换。任何 `EXACT_*` 只表示**在所选 `commutation_mode` 与 `rule_scope` 的动作域内、给定 `state_budget`/`time_budget` 下的精确搜索状态**（本轮未截断），不等于编译全局最优或语义动作全集上的不可逃逸。

## 3. 最新前沿：R32（E132）语义收益的真实来源——E140 因果分解（2026-12-23）

### 3.1 E107/E117 与 R32 既有审计事实（保持有效）

- E107/E117 闭包预测器与搜索共享 `iter_legal_actions`，“从不过预测”主要是恒等式；模板层在 35,745 行中仅触发 55 行；闭包预测不显著省算力。C26-OOS `0.97992` 只在句法真值下成立。
- R32（`data/supporting/r32_e132/`）：预注册 exact-only 预测器对语义真值一致率 **0.940437**（独立 CI [0.9272, 0.9527]，干净预注册终点）；D1 phase **0.979792** 为**事后探索性结果**（晚于测量完成计算，原 lock 声明为假）；冻结句法预测器 **0.893720**（跨 0.90，inconclusive）。语义移动使样本加权 **8.79%** 行收益增大（未加权 150/1,920，0 行减小），集中出现在 `cnot_dihedral` 层。上述数字仍可在本地离线精确复算（`tests/test_release_manifest.py`）。
- 定理 `T-10`/`T-10′` 已证伪，`T-10″`/`C28` 仅在侧向交换前提下成立；有限视野未逃逸绝不等于 `depth=∞`；`T-10′` 的 717 实例 173 违例是理论前提缺陷，在外部编译器中 W3 普查为 0 例观察（不得夸大外部危害）。

### 3.2 E140（预注册 `prereg_e140_semantic_scope.md`，原锁 SHA-256 `b346f197...253e7`）——主假说 H1 与备选 H2 均被证伪

**为什么做 E140**：R32 的语义移动集把 `_commutes` 扩展为全局相位语义交换，E132 的 8.79% 收益集中在 `cnot_dihedral`（15.62% 行）。E140 检验竞争解释 **H1（作用域混杂）**：历史规则作用域 `e44_core_v1` 只保留 `source.num_qubits<=2`、`|S|<=4`、`|T|<=6` 的 **149/1,474** 条 Quartz 规则（排除 1,325 条，包括 `num_qubits=3` 的 CNOT 纯交换模板），假设 R32 语义收益主要来自“放开 `full` 规则库 / 补上 CNOT 交换”，而非语义交换本身。

**预注册与锁定时间线**：
- 预注册、引擎 `commutation_mode` 参数化、`PC-1`/`PC-2` 与测试于 commit **C1 = `275cf11e4ab4dbb03b80b3dce264e53460e37d44`** 锁定，`lock_sha256 = b346f19701461f02c60f81932b757438d153fa2d7ba96775901398ae4cb253e7`（原锁文件字节至收尾未改）。
- 原锁 7 个 `file_sha256` 文件中，引擎、预注册 md、理论文档、注册表与 2 个测试文件共 **5 项（除 2 个脚本外的全部）** 保持逐字节未变；`run_e140_semantic_scope.py` 的 D1/D2 修复（均发生在任何确认性测量前、崩溃退出、零结果暴露）与 `verify_e140_semantic_scope.py` 的 D4 修正（在 verifier 首次运行前）均记入 `runs/e140_semantic_scope/DEVIATIONS.md`。Part 3 的作用域偏差 **D3**（原 24 电路过滤混入含 `if_else`/`measure` 的非纯酉电路导致 C3 driver 在 Part 3 池创建前 `TypeError` 退出，Part 3/Part 1b **零测量暴露**）在 Part 3/1b 开跑前预先固定为**纯酉池全量 20 个电路**（`n=20` 取代 24，分母如实报告 20）。
- 冻结的 Part 1 原始 CSV/见证哈希登记于 `frozen_part1_sha256.json`，Part 3/1b 复用阶段逐文件校验未变。锁文件原字节（未改一字节）随收尾提交入库。

**确认性测量结果（Part 1：480 唯一窗口 × 视野 `{2,3}` = 960 配对行，6 臂全 `EXACT_*`、0 截断，`state_budget=20000`，`time_budget=30s`；60 个 `cell` 对应 44 条独立电路：`cnot_dihedral` 20、`iqp` 20、`theorem7` 因与 seed 无关仅 4 条电路对应 20 个 cell；按 `cell` 聚类 bootstrap 2,000 次，统一 Bonferroni `m=3` 单侧 `α=0.05/3`）**：

| 臂 | `commutation_mode` | `rule_scope` | 平均窗口总门节省（960 行） | 状态计数（EXACT_ESCAPE / EXACT_H_LOCAL_OPTIMUM） |
|---|---|---|---|---|
| `A0_e44_syntactic`（控制臂） | `syntactic` | `e44_core_v1` | 1.58125（总 1,518） | 656 / 304 |
| `A1_full_syntactic` | `syntactic` | `full`（1,474 规则） | 1.59167（总 1,528） | 659 / 301 |
| `A2_e44_semphase` | `semantic_phase` | `e44_core_v1` | 1.684375（总 1,617） | 701 / 259 |
| `A3_full_semphase` | `semantic_phase` | `full` | 1.69479（总 1,627） | 704 / 256 |
| `A4_e44_cx` | `syntactic_cx`（只加 CNOT 同控/同靶纯交换） | `e44_core_v1` | 1.58125（总 1,518，**与 A0 逐行完全相同**） | 656 / 304 |
| `A5_full_semexact` | `semantic_exact` | `full` | 1.65104（总 1,585） | 685 / 275 |

- **控制门 100% 通过**：`A0` 与钉住 E117 `measured_saving` 行级一致率 **1.0（960/960）**，`baseline_cost` 重算与钉住面板 0 不一致；`A2` 与 R32 历史语义 `best_cost` 匹配率 **1.0**（独立交叉验证了引擎 `semantic_phase` 复现了 R32 的动作域）。
- **H1（规则作用域混杂主导）⇒ FALSIFIED（决定性证伪）**：`S2`（`saving(A2)>saving(A0)`）共 **73/960** 行（全部在 `cnot_dihedral`，占该族 73/480 = 15.21%；`iqp` 0/320，`theorem7` 0/160）。`F_recapture`（放开 `full` 后句法臂追平 `A2` 的比例）点估计 **0.0**，Bonferroni 区间 **[0.0, 0.0]**（通过线 ≥0.80 失败；证伪线区间上界 <0.50 **触发**）；`R_phase_full = 99/99 = 1.0`，区间 **[1.0, 1.0]**（通过线上界 <0.20 失败；证伪线下界 ≥0.50 **触发**）。EXACT-only 敏感性完全相同。
- **H2（最小 CNOT 交换补丁）⇒ 不成立**：`R_cx = 0.0`（区间 [0.0, 0.0]，阈值下界 ≥0.60 失败），只加 CNOT 纯交换**零增量**。
- **Hb 机制分解（按预注册不设事后 PASS/FAIL）**：`A3` 相对 `A1` 多省的 **99 个总门**中，`D_exact = 57`（矩阵严格相等交换）与 `D_phase_only = 42`（反对易/全局相位-only 交换），相位-only 占比 `42/99 = 42.42%`。
- **补充探索性区间（事后 CSV 重聚合，非预注册终点）**：`A2-A0` 平均窗口总门节省增量全集 `+0.1031`（cell 聚类 bootstrap 95% CI [0.0609, 0.1497]，n=960 单元/480 窗）；`cnot_dihedral` 内 `+0.20625`（CI [0.1449, 0.2718]，n=480 行/240 窗，73 行改进）；`iqp` 与 `theorem7` 增量均为 `0.0`（最弱切片：两族及 `cnot_dihedral` 未改进的 407 行全部 0 增量）。注意区间零宽（H1-a/H1-b）源于 2,000 次聚类重抽样中含 S2 样本的条件比例恒定，且 60 个聚类实际仅对应 44 条独立电路（`theorem7` 20 cell 折叠为 4 电路）。

**机制真相（探索性归因，`exploratory_mechanism.json` / `exploratory_summary_extras.json`）**：
- `A2` 逃逸见证路径中全部 **53 步**额外交换动作只有两类**单量子比特旋转恒等式**：`x` 邻接 `RZ(0)`（27 步 `semantic_exact`，因 `RZ(0)=I` 恒等）与 `x` 邻接 `RZ(±π)`（26 步 `semantic_phase`，因 `RZ(±π) ∝ Z` 且 `XZ=-ZX`，`λ=-1`）。**没有任何多量子比特语义交换动作出现在这些额外交换步骤里**。
- 为何集中在 `cnot_dihedral`：480 窗口中 `cnot_dihedral` 含 **`RZ(0)` 178 个、`RZ(±π)` 194 个**；`iqp` 含 `RZ(±π)` 但**无 `RZ(0)`** 且邻接结构未在 h≤3 内触发新逃逸；`theorem7` 只含 `RZ(±π/2)`（无 `0` 无 `±π`）。句法 `_commutes` 只按门名族匹配，未把 `RZ(0)` 折叠为恒等、未把 `RZ(±π)` 折叠为 Pauli `Z`。**结论：E132 的语义交换窗口收益不是 CNOT 规则缺失，也不是高深的多比特交换结构，而是角度未归一化（`RZ(0)`/`RZ(π)` 基本恒等式）+ `XZ=-ZX` 反对易，且普通编译器的旋转折叠阶段早已清理这两类对象。**

### 3.3 同口径强基线与真实端到端结果——为什么不构成“跃迁”

- **Part 3 端到端 pass（D3 固定的 20 个纯酉 QASMBench 电路，`width=8, stride=4, max_sweeps=2, horizon=2, state_budget=3000`；非输入方法 `equiv_ok` 失败 0 例，保险丝触发 0 次）**：
  - `P_A2`（`semantic_phase`）与 `P_A0`（`syntactic`）在 **20/20 个电路上输出指标完全相同**（CX 均值 **18.25**、深度均值 **30.5**、总门均值 **59.2**、替换总数均为 **88**）。`semantic_phase` 端到端增量为 **0**，但单电路平均 pass 墙钟反而略增（`0.134s` vs `P_A0` `0.111s`）。
  - 与强基线对比（同电路、CX 数口径；95% CI 为按电路 bootstrap 2,000 次）：
    - `P_A2` 平均 CX **18.25**，胜全部外部基线的电路数 **0/20**；对比 `Qiskit_L3`（CX 17.75）负 5 / 平 15 / 胜 0；对比 `pytket_FPO`（`FullPeepholeOptimise`，CX **17.05**）负 5 / 平 15 / 胜 0；对比 `tzap_O3`（`tzap` 0.8.0，MURM 实现，CX **16.90**）负 4 / 平 16 / 胜 0，`P_A2 - tzap_O3` 的 CX 差（正表示我方多）对应平均 CX advantage `-1.35`（CI [-3.65, -0.05]，全部为负区间）；对比 `tzap_Osuper`（CX 16.95）同样 0 胜。
    - 深度与总门同样不胜最强基线：`tzap_O3` 深度 **26.4**、总门 **49.1**，均优于我方（30.5 / 59.2）。`pytket_FPO` 虽然 CX（17.05）优于我方，但 NAM `opt=0` 转换后总门（188.95）与深度（91.05）膨胀（如实报告，不隐去）。
- **Part 1b 单进程干净墙钟与窗口基线（48 窗口 `sorted_480[::10]` × 2 视野 = 96 配对单元/臂，CSV 共 576 engine + 384 external = 960 行；在全部进程池关闭后单进程测量，BLAS 线程=1）**：
  - 平均窗口总门节省：`tzap_O3` **2.6875**（`tzap_Osuper` 2.6458，`Qiskit_L3` 1.3125，`pytket_FPO` 因 NAM opt=0 单门膨胀为 -23.4167）vs 6 个引擎臂 **1.3958（A0/A1/A4）或 1.4375（A2/A3/A5）**。6 臂对最强外部基线（`best_external`）均为 **胜 0 / 平 51 / 负 45**（96 单元）；对 `tzap_O3` 也仅 **胜 2 / 负 45**（其余平）。`A2` 相对 `A0` 对 `tzap_O3` 的胜场数增量为 **0**。
  - 同口径开销（窗口调用墙钟，`logs/wallclock_summary.json`）：`tzap_O3` 单次平均 **0.51 ms**（中位 0.47 ms），引擎 `A0` **13.6 ms**（约慢 27 倍），`A2` **19.4 ms**（比 `A0` 再慢约 43%，约慢 `tzap_O3` 38 倍）。
  - 红队公平性核验：`ws.cost == len(gates)`（总门数，576/576 行 `baseline_cost` 0 不一致）；`tzap` 输出再折算到窗口 NAM 基 `{h,x,rz,cx}` 后平均节省不变（2.6875 → 2.6875），无基膨胀；外部窗后酉重叠度全部通过（`external_equiv_failures=0`）。

**母题决策（E140 结论）**：**`stop`**“靠扩展纯相邻交换谓词（句法→矩阵相等→射影相位）让窗口 peephole 搜索优于强编译器”的母题方向——它在机制上退化为编译器早已消除的 `RZ(0)`/`RZ(±π)` 角度未归一化现象，在端到端真实电路上增量为 0，且无论窗口还是整电路均被 MURM（`tzap`）在射影酉商空间上的子电路代表元替换大幅超越（更快且省更多门/CX）。MURM 的射影正规形 canonicalization（Lemma 3.2 `canon(U)=(|u|/u)U`）本就内建全局相位商空间处理，且允许非置换的原子电路替换；PCDC（Theorem 1）在 Pauli 旋转块层面做精确块交换 `UV=VU`；Qsymb 用 `L;S=S;R` 共轭规则而非纯相邻置换——三者都不以“单比特/多比特相邻门纯交换”为表达力边界，这解释了为何相邻交换层面无竞争空间。

## 4. 已死路线与死因（不再投入）

1. **深度驱动的“相变”假说**（数据平坦，已证伪）；**与优化器/规则无关的一般天花板**（被 3 门反例证伪）。
2. **非空 AG 生成器一般性声明**（采样 bug 已撤回）；**CODP 的 QMA-hardness**（证明致命缺陷已撤回）；**`T-7` 一般长度阶梯**（`T-9-C2` 证伪）；**`T-10`/`T-10′`**（证伪/撤回）。
3. **把句法引擎高准确率直接外推到语义编译真值**（C26-OOS 0.8937 跨 0.90，inconclusive）；**R32 D1 phase 0.979792 当作干净预注册结果**（lock 后计算，禁止升格）。
4. **“R32 语义交换收益主要来自 `e44_core_v1` 排除 CNOT 交换/3 比特规则”假说 H1 与“最小 CNOT 交换补丁”假说 H2**：E140 分别以 `F_recapture=0.0`、`R_phase_full=1.0` 与 `R_cx=0.0` 决定性证伪。
5. **以纯相邻语义/射影交换扩展作为 peephole pass 的新卖点去优于 MURM/Qiskit/pytket**：E140 证明窗口增量 100% 来自 `x`–`RZ(0)` / `x`–`RZ(±π)` 基本旋转恒等式，真实电路端到端增量为 0，且同口径大幅落后于 `tzap`（质量与速度双输）。
6. **纯账本/配额动作冒充科研**（`gate_flipped`、P0→P1、tier 升降、只写 memo、零功效对照跑完记 PASS、事后改口径称预注册）。

## 5. 强基线与文献对照（本轮已核对原文层级）

以下文献均已在本轮真实抓取核对（读取层级如实标注，未获取的证明层不编造）：
- **Iten et al.**（ACM TQC 2022，arXiv:1909.05270v2，DOI `10.1145/3498325`）：读到 §2 `≃` 定义、**Lemma 2.3 与 Lemma 2.4 的陈述与证明**。Lemma 2.3 的典范 DAG 交换判据只用对称二元关系与偏序论证，因此对射影交换关系 `I_phase` 逐字适用（`PC-2`）；Lemma 2.4 原证明针对严格交换 `[C_j, C_k]=0`，全局相位 soundness 由 `PC-1` 补上。
- **GTO / PCDC**（Wang & Cong，arXiv:2612.06602v1）：读到 Theorem 1 (swap rule) 及证明。**纠错**：PCDC 是 **Pauli commutation don't-cares**（不是旧 R32 笔记误写的 phase-dependent conditions）；原文明确 “block commutation `UV=VU` denotes exact equality”，在 Pauli 旋转块层面做严格相等交换，与 `PC-1` 的全局相位相邻单门交换不冲突、不等价。
- **MURM / `tzap`**（Albarghouthi，arXiv:2612.08014v1；本环境 `tzap==0.8.0` 元数据对应 MURM）：读到 Lemma 3.2（射影酉归一化 `canon(U)=(|u|/u)U`）、Def 3.3、Thm 3.4、Thm 4.1 证明论证、Algorithm 4 及附录 A/B（分圆环精确算术、8 个全局相位）。MURM 在射影酉商空间规范化并用最小代表元替换整个子电路，非纯相邻置换；E140 同口径基线直接使用真实 `tzap` 包（`O3` 与 `Osuper`），不是自实现替代。
- **Qsymb**（Qiang & Gu，OOPSLA 2026，arXiv:2609.01762，DOI `10.1145/3839450`）：读到摘要与规则格式层 `L; S = S; R`（共轭/符号子电路规则，严格推广纯相邻置换 `R=S`）；**未获取/未读到独立完备性定理的证明层**，不宣称其完备性或与其直接定理对比；QSymb 尚未作为第四规则库导入。
- **Quartz / Qiskit / pytket（t|ket>）**：`quartz_v1`（1,474 规则，`e44_core_v1` 为 149 条子集）；Qiskit 2.4.1 `CommutationChecker`（实测可识别 CNOT 同控/共享靶交换，对反对易 `x`/`z` 返回 False）、NAM `optimization_level=3`；pytket `FullPeepholeOptimise` + `replace_implicit_wire_swaps`（CX 优于我方 peephole，但经 `tk_to_qiskit` + NAM `opt=0` 后总门/深度膨胀）。Cirq 原生 pass 本轮未纳入基线（写明缺口）。
- **Symphony**（arXiv:2608.11579）：**只读到摘要层**；摘要自报 2q 减 59%、深度减 91% **未经独立核验**，不作为定量对标数值使用。
- **经典数学**：Mazurkiewicz trace theory、Cauchy–Schwarz 迹等号条件、行列式单位根论证均为已知工具；`min(k,L-k)`、线性扩展计数/偏序判定本身不是本项目新定理。`AGENTS.md` 钉住：`numpy==1.26.4`、`pennylane==0.44.0`，本机无 Docker（Dockerfile 只能静态检查）。

## 6. 最大未决风险与下轮唯一真问题

**最大未决风险**：
1. 外部独立验证仍缺位：本轮无干净会话独立红队/独立团队复现（verifier 内已如实标注 `independent clean-session red team not completed`），无 Docker/异机冷启动与真实 QPU 验证。
2. `PC-1`/`PC-2` 属于初等线性代数与 trace theory 的精确组合与边界刻画，其数学新颖性有限；它的价值在于把“全局相位交换何时 sound、能否经局部偏序线性时间判定、何时纯相邻交换本质不完备”写成干净可引用的定理与紧反例，而非宣称新数学分支。
3. 本项目自研窗口 BFS peephole 在 unconstrained logical 窗口层面对 MURM (`tzap`) 既慢且弱（E140 证实 0 胜、慢 27–38 倍）。继续在无拓扑约束的小窗口里调规则或搜索参数，预期收益极低。

**下轮唯一假说（建议赛道 `pivot`：从“无拓扑相邻交换”转向“硬件连通性约束重写 vs 无约束射影代表元替换”）**：
- **候选主假说 `H_topo`**：在真实硬件耦合图（如 heavy-hex / 一维链耦合约束）下，MURM/`tzap` 等无拓扑约束的子电路代表元替换在局部引入了非原生二比特门相互作用，经统一 Qiskit 路由后需付出 SWAP 代价；**只在设备原生耦合边匹配二比特规则的受约束子电路重写，经同一 Qiskit 路由编译后，其路由后 2q 门数优于无约束 `tzap_O3` + 同一 Qiskit 路由**。
- **外部为何在乎**：NISQ 编译真正计费的是**映射/路由后的 2q 门数与深度**，而非逻辑电路未映射的 `u`/总门数；无约束超优化/代表元替换在拓扑受限设备上的路由代价转嫁是一个真实编译决策问题。
- **最快致命测试（≤30 分钟预注册试点）**：在结果盲选的 QASMBench 电路（`num_qubits` 取耦合图可容纳的固定集合，试点 ≥12 个纯酉电路，≥5 个路由 seed）上对比三条臂：① 无约束 `tzap_O3` → 固定 `GenericBackendV2` 耦合图（显式边列表，例如链或网格）的 `transpile(..., optimization_level=3, seed_transpiler=s)`；② 只在耦合图原生边上允许非局部二比特模板实例化的约束重写 pass → **完全相同的** `transpile` 参数路由；③ Qiskit NAM `optimization_level=3` → 同一路由（附 `pytket` 同口径 arm 作为次级对照）。统一用酉重叠核验（活跃量子比特子空间局部核验）保证等价。若试点中受约束臂的路由后 CX 均值不优于 `tzap_O3` 臂（配对均值差 ≥ 0 或 ≥50% 电路无改进），直接 `stop` 该候选假说，不进入确认性扩样。
- **进入预注册后的确认判据（草案，锁定前定稿）**：在独立新样本（电路级聚类 bootstrap ≥2,000 次）上，路由后 2q 门数配对减少均值相对 `tzap_O3` 同路由臂的 95% 区间下界 > 0，且最弱宽度/拓扑切片不报反向劣化超过预注册非劣界；同时报告路由后深度与端到端墙钟。预算上限：整轮 ≤120 分钟，试点 ≤30 分钟，CPU workers ≤4。

外部资源型缺口（非单轮代码能独自闭合）：Docker/异机冷启动实跑、真实 QPU 任务、独立外部团队复现、QSymb 第四规则库导入与证明层核验。

---
相关文件：`WEEKLY_PROMPT.md`、`CLEANUP_2026-12-23.md`、`reviews/` 下 R32 原始记录、`prereg_e140_semantic_scope.md`、`prereg_e140_lock.json`、`handoff.json`（均在 `docs/research/`）。
