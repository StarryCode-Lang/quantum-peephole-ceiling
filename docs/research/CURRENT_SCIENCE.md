# Current Science — 唯一活叙事（Last updated 2026-12-30，E142 后更新，含 E141 物理归因纠偏）

本文件是仓库**唯一的活科学叙事**。更早的分阶段任务书、`STAGE_CONTRACT`、tier/gate 账本与轮次 dashboard 均已退役（完整归档在本地 tag `pre-cleanup-2026-12-23`，commit `85e52e3d1fe939c38ad88fbb3340b3a49816ac9f`）。操作规则见 `WEEKLY_PROMPT.md` 与根目录 `AGENTS.md`。

## 0. 状态定位：正式投稿就绪度 ≠ 内部 tier

- **正式 readiness**：历史正式结论仍为 **`NOT_READY_FOR_PAPER`**（归档于 `pre-cleanup-2026-12-23` 下的 `release/` 与 `docs/review/` 历史文件）。异机/Docker 实跑验证、真实 QPU 实验、独立人类团队复现、第四规则库与投稿级基线对比均未完成。E140、E141、E142 均为局部优化机制与评测/适配器契约研究，**不改变**该正式 verdict。E141、E142 均达到 Level-3 原始输入独立重算与同机干净上下文 AI 红队，未达 Level-4（异机/外部人类团队）。
- **E141 物理归因更正（E142 发现，详见 §3.4 末与 `e141_interpretation_correction_e142.md`）**：E141 对 `pytket` 在 `qpeexact_n8` 上“38% 假 CX 优胜被独立酉 oracle 拦下”的归因是**错的**（E141 验证器按位置索引错位了重排后电路的 `ip/fp`）。E141 历史锁定终判与冻结字节不改写，但该因果解释已撤回。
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
| **跨工具线契约与零门布局推入 `WC-1`、`WC-2`、`WC-3`（E142 新增，初等代数/接口契约）** | `WC-1`：pytket 全酉在端口标签下分解为 `U_tk ≃ S_p ∘ U_exp`（显式命令酉 `U_exp` 后再由隐式排列 `pd` 搬运输出位置）；默认 `tk_to_qiskit`（不物化隐式排列）与全 pytket 语义在标签下 `≃` **当且仅当** `pd = id`（`p ≠ id` 时排列矩阵非标量）。`WC-2`：若路由电路 `cr` 在 Qiskit `(ip_pre, fp_pre)` 下忠实实现 `q_pre`，则复合 `ip_comp`/`fp_comp`（把 `pd^{-1}` 复合进输出物理映射）使其在逻辑标签下精确等价于 `C_tk` 且**增加 0 个量子门**；**仅在消费者严格执行复合布局时成立**（纯酉下游接口，或末端测量同步经典读出比特映射），中间测量/经典前馈或未重映射消费者直接读取固定线时不成立（抛 `NonUnitaryBoundaryError`）。`WC-3`：位置重叠 oracle `O_pos` 与标签 oracle `O_lbl` 不可互推；不导出 `π` 到布局的盲排列存在检验不是可靠编译证书；单初态 `|0...0>` 态矢检验对 GHZ 等置换对称态的线重排不敏感；Python 默认 warning 过滤器在同一源码行最多打印 1 次固定文本警告。**理论深度自评（含红队校准）：初等排列矩阵与图路径追踪的直接推论，不是基础数学突破；价值在把契约写成可执行、可独立核验的边界规则与反例。** | `[wire_contract_pushdown.md](../theory/wire_contract_pushdown.md)`、`[THEOREM_REGISTRY.md](../theory/THEOREM_REGISTRY.md)` `WC-1`–`WC-3`；`src/wire_contract.py`、`tests/test_wire_contract.py`；E142 验证器 48/48 `pd` 双向核对与红队 30/30 `Operator` 独立核对 |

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

### 3.4 E141（预注册 `prereg_e141_topology_superopt.md`，原锁 SHA-256 `3edb73e9...a327`）——MURM `O3` vs 相位折叠 `O1` 预路由在硬件路由后的分片检验（2026-12-30，结局 `未跃迁`，锁定终判 `INVALID_VERIFIER_REJECTED`）

- **问题转换与文献理由**：E140 handoff 建议的朴素 `H_topo`（自实现耦合边受限预路由规则 vs `tzap_O3` 同路由）在文献审计阶段**放弃**（TopAS 在 Falcon 相对路由后 QGo 的 CNOT 优势仅 0.8%、在 `hubbard_18` 落败且 SABRE 会打乱子拓扑；quspect 报告只保留预路由重写使 168 个案例变差）。审计发现更基础的缺口：MURM/`tzap`（最小化总门数 `|C|`，全文 `topology/routing/coupling` 均 0 次）与 GUOQ（§7 明确“不调用 mapping and routing”，允许改变输入连接性）都在无拓扑完全图上优化和评测。E141 在固定 `N=8` 物理拓扑上比较真实 `tzap` 官方 `level="O1"`（`PhaseFoldRand`+`PhaseFoldPauli`+`CancelGates`，无 MURM）与 `level="O3"`（默认 MURM 参数迭代至不动点）经**完全相同**的 Qiskit 2.4.1 `transpile(..., backend=be, optimization_level=3, seed_transpiler=s)` 路由后的原生 2q 数（5 个固定 routing seeds `{0..4}` 每电路先取均值）。
- **确认样本与防泄漏**：固定候选规则（`num_qubits∈{5..8}`、NAM `opt=0` 门数 `20..800` 等静态输入条件）剔除**全部 40 个曾进入任何试点的电路**后再按输入逻辑酉去重，得到 **19 个未触碰且酉互不相同的电路**（预注册 md 与 lock 在测量前提交于 C1=`0612173c...`、锁提交 C2=`bfd4975f...`；`lock_sha256=3edb73e9575a63b526fe35411f8501cdc93e3d08a5dd73536cd11fa7fd87a327` 原字节未变）。锁前对全部 19 个电路**仅做预路由协变量 `f_adj`（`O1` 与 `O3` 相邻同对 CNOT 计数差）接触**以核对分片非空，已披露、未见路由结果：`H_frag`（`f_adj>=5`）`n=3`（`f_adj=21,23,30`），`L_frag`（`f_adj<5`）`n=16`（`f_adj∈{-1,0,2}`），阈值 `τ=5` 落在自然宽间隙中。主检验拓扑为链 `line8` 与分支树 `hh8`（7 边、度 ≤3，节点 1 和 5 度 3），`grid2x4` 网格明确为次要描述拓扑。
- **权威最终判定（以 `verifier_report.json` 覆盖字段为准，不以驱动阶段 `summary.json` 为准）**：
  - `summary.json` 中驱动未过 `G_sound` 前的机械阶段值为 `H_main_verdict="INCONCLUSIVE"`（`P1` 驱动阶段 `PASS`，`P2/P3/P4/Hb` `INCONCLUSIVE`）；但独立 verifier 发现锁定 `pytketFPO` 基线在 `qpeexact_n8` 上**不等价**（15 条唯一 routed 行 + 1 条逻辑行 = **16 个唯一失败行**，重叠 `0.002533`），触发锁定 `G_sound` 硬门失败。最终 verifier 字段为 **`verifier_overall_pass=false`、`soundness_pass=false`、`integrity_pass=true`、`final_H_main_verdict=final_Hb_backup_verdict="INVALID_VERIFIER_REJECTED"`**，verifier **实测退出码 = 2**。
  - **`pytket` 失败根因（跨工具适配器寄存器排序陷阱，非 FPO 算法近似误差）**：`qpeexact_n8` 原始寄存器为 `qregs=[('q',7),('psi',1)]`，`qiskit_to_tk`→`tk_to_qiskit` 后变为 `[('psi',1),('q',7)]`（按寄存器名重排导致 8 根线位置全部错位）；**不做 FPO 的纯转换 round-trip 也产生同样 `0.002533` 重叠**，`replace_implicit_wire_swaps()` 修不了跨寄存器重排，`allow_swaps=False` 同样触发。未对齐时 `pytket` 在 `qpeexact` `line8` 上看似把 CX 从 `159.0` 降到 `97.6`（约 38% 假优胜），实际路由的是错位的线排列电路。**独立酉 oracle 拦下了这一假优胜**。按 `(register.name, index)` 对齐后 19/19 电路 `overlap=1.0`（事后对齐脚本见 `exploratory_pytket_label_aligned.json`）。
  - **主非 `pytket` 臂的酉等价与 Level-3 独立重算**：`P1`–`P4` 所用 `tzapO1`、`tzapO3`、`Qiskit_L3` 共 **855/855 routed 行酉等价通过（0 失败）**；独立 verifier 从原始钉住 `data/*.qasm` 在独立进程池重跑主臂共 **1,140 个路由单元**，主非 `pytket` 臂用验证器自算新鲜布局做酉检查 **0 失败**，重算指标与 CSV 完全一致。CSV/指标/哈希在全部 `2,432` 行上 0 不一致。复现级别：**Level 3（原始输入独立重算）+ ① CSV 独立重聚合 + ② 同代码核对**；未达 Level 4。
  - **撤回 `P1` 确认性 PASS（红队坐实 n=3 退化 bootstrap 伪象）**：`P1`（`H_frag` `line8` `Y(O3)-Y(O1)`）点估计 `39.2`、机械区间 `[1.2,107.8]`，但逐电路 `d_c=[1.2, 107.8, 8.6]`，`qpeexact` 单电路占绝对值总和 **91.7%**。在 `n=3` 有放回 bootstrap 下，`P(三次全取最小值)=1/27=3.70%` 同时大于普通 95% 尾概率 `0.025` 和 Bonferroni 尾概率 `0.005`，故任何尾 `α≤0.037` 区间都机械等于 `[min(d),max(d)]`（解释 `ci_bonf==ci95_unadj`），使 `ci_lo>0` 退化为 `min(d)>0`、`LOCO` 门冗余；精确符号检验单侧 `p=0.125`（双侧 `0.25`）。**`P1` 不作为阳性确认结论**，`Hb` 与全部锁定 `pytket` 对比列**隔离作废**。
  - **`P2/P3/P4` 冻结数值（只作机械事实，全部 `INCONCLUSIVE`）**：`P2`（`L_frag` `line8` `Y(O3)-Y(O1)`）`-1.2625`，Bonferroni CI `[-4.0125, 0.375]`（未落入预注册等价界 `±2.5`，12/16 电路精确平局，`L_frag` **等价未证**）；`P3`（`H_frag` `hh8`）`21.133`，CI `[-17.4, 82.6]`（3 电路中 2 个为负 `-1.8`、`-17.4`）；`P4`（`L_frag` `hh8`）`0.1125`，CI `[-3.9, 4.5]`（越出 `±2.5` 两侧）。
  - **逻辑指标 vs 路由指标的背离（描述性观察，非确认定理）**：逻辑未路由 NAM CX 上 `tzapO3` 最低（均值 `31.05` vs `tzapO1` `35.53`、`Qiskit_logL3` `34.63`），但路由后 `line8` 上 `tzapO3` 均值 `75.25` **差于** `Qiskit_L3` `72.43`（未校正描述区间见 `summary.json` `secondary_descriptive_unadjusted`，不作强基线优胜主张）；`hh8` 上 `tzapO1` `57.59` 低于 `tzapO3` `61.02` 和 `Qiskit_L3` `62.47`（仅描述性）。**MURM 的未路由总门/CX 最小化不能保证转化为拓扑路由后的 2q 收益，本轮分片预测也未获确认。**
- **偏差与完整性（诚实披露）**：原锁字节、预注册 md、协议/阈值/种子从未改动。D1 发生在第 0 个电路加载前的路径崩溃（零暴露，02:58），驱动以 D1 修订脚本测量；D2/D3 仅修 verifier 解包与去重/重复计算，发生在 `summary.json` 生成后（03:06/03:15），冻结 `summary.json` 与 `raw_rows.csv` 哈希经红队复核与 D2/D3 记录完全一致。因此 `G_lock` 是按 **`docs/research/e141_lock_deviations.json` 提交哈希链**成立，**不是**字面 `lock file_sha256` 全脚本逐字节未变。verifier 破坏测试 6/6 捕获；红队指出负对照类型不全后，追加的“伪造 `fin_phys` 元数据”和“末端物理 SWAP”两类破坏也全部被 oracle 拒绝（`oracle_extra_negative_controls.json`）。
- **独立红队与母题决定**：干净上下文 AI 子代理红队（最小证据目录 `runs/redteam_e141_minimal/`，1 CPU worker，报告复制为 `runs/e141_topology_superopt/redteam_report.json`；同机 AI 红队，非外部人类团队）总体评级 `major_flaw`（针对若误报 PASS 的风险）。处置详见 `e141_closeout_and_redteam_response.md`：**撤回 `P1` 确认性 PASS、隔离作废锁定 `Hb`/`pytket` 对比、最终锁定判定记为 `INVALID_VERIFIER_REJECTED`、不写 `L_frag` 等价已证、不引用次要未校正区间做强基线优势**。母题决策：`outcome=未跃迁`；对“`f_adj` 分片判别 `tzap O1` vs `O3` 在 N≤8 小样本路由优劣”**停止（stop）**，母题整体 **`pivot`** 至跨工具适配器线序/标签契约与等价门的规模化审计（下轮唯一假说见 §6）。

**E141 物理归因更正（2026-12-30，E142 独立复核坐实，详见 `[e141_interpretation_correction_e142.md](e141_interpretation_correction_e142.md)`）**：本节上文把 `pytket` 在 `qpeexact` `line8` 的 CX 大降称为“线错位电路的假优胜，被独立酉 oracle 拦下”——**该因果归因已撤回**。事实是：E141 驱动 `run_pytket_fpo` 明确调用了 `replace_implicit_wire_swaps()`，pytket 完全保留 `(reg_name,index)` 线标签语义（`tk_to_qiskit` 只把寄存器按名字典序列出，属已知 issue #534 约定而非线语义破坏）；纯 round-trip 与 FPO 逻辑输出的**标签对齐重叠均为 `1.000000000000`**。E141 验证器 `equiv_check_one_row` 用**位置索引 `i`** 去索引属于重排后 `q_out` 的 `initial/final_index_layout`（`q_out` 位置 0 是 `psi[0]` 而 `qc0` 位置 0 是 `q[0]`），错位了全部 8 根线的物理映射才产出假重叠 `0.002533`（假阴性误杀）。在 `probe1.py` 同脚本配对复算中，按标签一致映射布局后，`pytketFPO` 路由 `line8` 平均 2q **`104.0`** 对 `orig_qc0` **`163.4`** 且 5/5 种子酉重叠全为 **`1.0`**（纯寄存器 round-trip 无优化为 `162.2`）——即路由 2q 降低主要来自 FPO 真实优化而非线错位。**E141 冻结 CSV/summary/lock 字节不改**，E141 历史 `INVALID_VERIFIER_REJECTED` 与 `Hb` 隔离作为锁定 oracle 下的历史机械事实保留（不事后改判 PASS），但 `Hb` 未成立的真实原因应记为“E141 验证器标签-位置映射缺陷导致未有效检验”，而非“pytket 基线非等价已证实”。基于未重排标签域的 `tzapO1/tzapO3/Qiskit_L3` 臂（855/855 通过）及 `P1` n=3 退化 bootstrap 撤回、E141 内部 `P2/P3/P4` `INCONCLUSIVE` 结论**不受影响**。

### 3.5 E142（预注册 `prereg_e142_wire_contract.md`，原锁 C2 SHA-256 `c39bc63f...c2034`）——跨工具线契约与零门布局推入（2026-12-30，结局 `关键纠偏`，主假说 H1 全家族未过）

- **选题与赛道**：E141 `pivot` 候选 `H_label_contract` 经预注册前文献与源码核查后**收窄重构**（原候选把已知 pytket 字典序寄存器列出约定当成“适配器破坏线标签”——issue #534 与源码证明线标签未变；同时 E141 自己的错误根因恰是 oracle 位置盲）。重构后主问题：官方 `pytket` Qiskit 插件 `PassManager([TketPass(FullPeepholeOptimise())])`（docstring 明示可插入 Qiskit 编译序列）的隐式排列丢失与线序行为、默认警告护栏有效性，以及 `WC-2` 零额外量子门布局推入能否在不物化隐式 SWAP 的前提下保住 `allow_swaps=True` 的优化收益。文献核查确认先验边界：pytket #411/#421（默认不展开隐式排列）、#534（字典序寄存器）、SABRE/Peham QCEC（布局排列跟踪）、Shaik & van de Pol（弱等价输出排列）、Benchpress（只测各 SDK 原生管线且只做结构验证，不覆盖混排插件）——均未直接量化官方 `TketPass` 在 Qiskit PassManager 边界的行为与复合契约。
- **样本与锁定（防泄漏）**：排除 89 个预锁试点/探针触碰过的射影酉指纹后，从纯静态规则（`3<=n<=10`、NAM `cx_nam∈[5,180]`）候选中按固定 salt SHA-256 取 **48 个两两射影酉指纹互不相同的未触碰电路**：24 个单寄存器原样（`single`），24 个为纯寄存器重划分投影（`multi_split`，门与酉矩阵逐元素不变，循环名字对 15 个非字母序 + 9 个字母序）——**生态效度限制：`multi_split` 是单寄存器酉电路套上双寄存器壳，不是天然多寄存器 QASM**。预注册与脚本提交 C1=`7598e2d0...`，锁文件与 48 个冻结输入 QASM（存于 `docs/research/e142_locked_inputs/`）单独提交 C2=`572a17ad...`，`lock_sha256 = c39bc63f1ef0292b72536bd3a427df9ee524c0eab25f9ba5796fa81e1ceb2034`（原字节至今未改）。确认性驱动在 `HEAD=C2` 运行（实测退出码 `0`，墙钟 228.7s，48/48 `OK`、0 超时）。Bonferroni `m=4`（`α_j=0.0125`），ITT 保守分母（超时计入分母绝不计入分子失败），verifier 终判权威（driver 只写 `stage_metrics.json` 标 `NOT_VERDICT`）。
- **权威终判（D1 后重跑独立验证器，`scripts/verify_e142_wire_contract.py`，实测退出码 = `0`；`integrity_pass=true`、`soundness_pass=true`、`tamper_all_passed=true`（7/7 破坏测试全捕获）、`oracle_agreement_ok=true`）**：
  - **完整 Level-3 覆盖**：验证器在全新 3-worker `spawn` 池从 git 锁定 QASM 独立重算，**48/48 电路 `OK`（0 超时）**，**`1,920/1,920` 路由单元与 CSV 对账 0 不一致**；独立三路酉矩阵实现（外部 C++ `AerSimulator(unitary)`、验证器自写纯 numpy 行混合模拟器、Qiskit `Operator` 子集交叉）最大重叠差 **`1.03e-13`**。复现级别：**Level 3（原始输入独立重算）+ ① CSV 独立重聚合 + ② 同代码核对 + 红队独立 `Operator` 再核对**；未达 Level 4。
  - **`final_H1_verdict = FAIL_OR_PARTIAL_NOT_FULL_FAMILY`（主假说 H1 未通过，不作 PASS）**：
    - **`T1` FAIL（标签级非等价普遍率未证 >5%）**：`k1 = 4/48` ITT（点估计 `8.33%`，同时 Clopper–Pearson 区间 **`[1.53%, 23.46%]`**，单侧精确二项 `p = 0.218` 对 `p0=0.05`；临界需 `k>=7`）。单/双寄存器层均为 `2/24`。4 个非等价电路（`basis_test_n4`、`qft_n4`、`0066_e39_clifford_8`、`qftentangled_n8`）均为 `pd≠id`（`has_imp=1`），`TketPass` 标签重叠仅 `0.0625`–`0.5`，且**4/4 在 `simplefilter('always')` 下都发出了 1 条警告**。
    - **`T2` FAIL（单寄存器标签级非等价率未证 >2%）**：`k2 = 2/24` ITT（`8.33%`，CP 区间 **`[0.49%, 32.43%]`**，`p = 0.0826` 对 `p0=0.02`；需 `k>=3`）。单寄存器确实存在 2 个真实隐式排列丢失实例，但样本不足以在 Bonferroni `α=0.0125` 下确认总体率超过 2%。
    - **`T3` 机械口径 PASS（`k3=14/48` ITT，`29.17%`，CP `[14.38%, 47.98%]`，`p=4.17e-13`），但经红队审查撤回其新颖现象/隐式排列危害解释**：红队与重聚合坐实这 14 个全部来自 `multi_split` 的**非字母序名字对**（非字母序对 `14/15` 触发，字母序对 `0/9` 触发，`single` 层 **`0/24`**），全部 `pd==id`（无隐式排列）、`tp_ov_label=1.0`（线标签语义完全等价）、只是寄存器列出顺序被字典序重排（已知 issue #534 的位置坐标表象），且全部 `n_warn_always=0`（因为没有隐式排列所以本来就不触发隐式排列警告）。因此 T3 机械 PASS 只说明“位置盲比较器在非字母序多寄存器壳上会看到位置酉不重叠且没收到隐式排列警告”，**不作为新发现或隐式排列危害的证据**；`single` 层 `0/24`（层内 `p=1.0`）是最弱切片。
    - **`T4` PASS（条件：零门布局推入的安全门与非劣质量成立）**：`G_sound` 在验证器 L3 上 **100% 通过**——`SafeTketPass`（新增 `src/wire_contract.py` 的修复版 `TransformationPass`：物化隐式排列 + 保持 `dag.qubits` 身份与顺序）位置重叠与线序保持 **48/48**；三修复臂逻辑契约等价 **48/48**；路由单元等价 **1,920/1,920**（0 失败、0 非 NAM 门）；`pushdown` 额外物化 SWAP = 0。`line` 主拓扑上 `d = twoq(pushdown) - twoq(matSWAP)` 均值 **`-0.083` CX**，bootstrap 单侧 `q_{0.9875} = 0.025` CX（远小于预注册非劣界 `δ_NI = 1.0` CX），LOCO 最大均值 **`-0.043`**，W/Z/L（相对显式物化 `matSWAP`）= **`4 / 42 / 2`**——即 **pushdown 与显式物化基本打平（42/48 平局），确认的是非劣而非优于物化**。
  - **`WC-1` 双向充要与默认警告流实测**：验证器 L3 对全部 48 电路核对“省略隐式排列是否标签等价”与 `pd == id` 的关系：**44 个 `pd==id` 全部等价 + 4 个 `pd≠id` 全部不等价 = 48/48 精确吻合**（红队独立用 `Operator` 在 30 个电路上复算亦 30/30 吻合）。全新子进程在 Python **默认 warning 过滤器**下顺序跑全部 48 电路：实测 `n_run=48`、`n_label_non_equiv=4`、`n_pos_non_equiv=18`，但 stderr 中 **`UserWarning` 块数 = 1**——即 4 个真正发生隐式排列丢失的非等价电路只在 stderr 留下 1 条合并警告（另外 3 个在默认过滤下无输出），批处理用户无法知道是哪 3 个电路坏了。注意这是 Python 标准库按 `(message, module, lineno)` 去重的通用已知行为（`WC-3(4)`），不是 pytket 特有的过滤 bug；其余 14 个位置重排本身不发警告是因为 `pd==id`。
  - **备选假说 `Hb` PASS（独立预注册家族 `m_b=1, α=0.05`，单独成立、不救 `H1`；经红队校准严格收窄 scope）**：在 `line` 拓扑全部 `n_cc=48` 配对电路上，比较 `d2 = twoq(noSwaps) - twoq(pushdown)`（`noSwaps` 为 `FPO(allow_swaps=False)`）：均值差 **`+1.683` CX**（`pushdown` 更省），bootstrap 95% 区间 **`[0.25, 3.64]` CX**（单侧 `q_{0.05} = 0.429 > 0`），MC 符号翻转单侧 `p = 0.00391`，不依赖对称性的精确符号检验 **`p = 0.0107`**，LOCO 均值最小值 **`+0.970` CX > 0**。相对强基线的位置：`noSwaps`/`pushdown`/`matSWAP`/`Qiskit_L3` 的 `line` 平均 2q 为 `28.63 / 26.95 / 27.03 / 28.70`（`hh` 上为 `26.29 / 25.28 / 25.21 / 26.50`；相对 `Qiskit_L3` 的差异均只作 `secondary_descriptive_unadjusted` 未校正描述，不作强基线优胜主张）。**红队校准后的边界**：(a) 胜/平/负为 **`9/38/1`**（79% 电路严格平局），收益稀疏且高度集中：`top1` 电路（`c21`）占正收益和 **`43.3%`**，前 3 电路占 **`84.5%`**，4 个 `pd≠id` 电路贡献正收益总和的 **`71.4%`**，单寄存器层仅 `2/24` 电路有非零正收益；(b) 收益来源是“保留 FPO `allow_swaps=True` 隐式交换自由度 + 布局复合免除显式排列代价”的组合，**不是 `pushdown` 相对显式物化 `matSWAP` 本身更省门**（对 `matSWAP` 41/48 或 42/48 平局）；(c) 幅值型符号翻转检验的对称零假设偏强，需并列报告精确符号检验 `p=0.0107`。
  - **外部独立 Oracle 复现（红队侧独立验证）**：干净上下文红队子代理（1 worker，墙钟约 292.6s）未调用 `PushdownContract` 或验证器 numpy 代码，仅用 Qiskit `Operator` 与自写置换矩阵核验 30 个电路（覆盖全部 4 个 `pd≠id` 电路）：pushdown 逻辑最小重叠 `0.9999999999999958`（30/30 通过，含任意随机 `ip_pre/fp_pre` 复合 30/30），`SafeTketPass` 30/30，`WC-1` 双向 30/30；20 个真实路由子矩阵用 `Operator(cr)` 验证 20/20 等价且 CX 与 CSV 完全一致；去掉输出 `inv_pd` 复合的负对照在 4 个非恒等 `pd` 电路上 **0/4 假通过**。红队同时独立确认 57 项 `file_sha256` 在测量后与 C2/C1 全部相符、无事后改阈值/种子。
- **偏差 D1（诚实披露：发生在确认测量、首轮验证器与红队完成之后，不动原锁与测量数据）**：收尾跑仓库全量 `pytest` 时，`tests/test_script_entrypoints.py` 对 `scripts/*.py` 执行 `--help`：`finalize_e142_manifest.py` 因未处理 `--help` 报错；`make_e142_lock.py` 未处理 `--help` 而执行了锁生成函数，**覆写了未提交的工作树 `prereg_e142_lock.json` 副本**（pytest 中该 `--help` 调用 60s 超时失败）。立即用 `git restore --source=C2` 恢复原 C2 lock 字节（核验 SHA-256 回到 `c39bc63f...`），并核验冻结 `raw_rows.csv`/`circuit_status.csv`/`stage_metrics.json` 与首轮验证器 `summary.json`/`verifier_report.json` 的 SHA-256 与首轮验证器 `MANIFEST.json` **5/5 完全一致（测量数据从未被触碰）**。首轮验证器结果原字节归档于 `runs/e142_wire_contract/first_verifier_snapshot/`（摘要哈希记入 `e142_lock_deviations_d1.json`）。D1 只修改 3 个非测量脚本（锁生成器加 `--help` 与强制 `--write-lock` 防覆写保护、MANIFEST 工具加 `argparse`、验证器将慢速 numpy 交叉核对限制在适中门数电路上以避免 `c13` harness 超时并加入 D1 哈希链与钉死的冻结数据哈希核对），写入 `docs/research/e142_lock_deviations_d1.json` 并在测量后提交于 **D1 commit = `e0705a6d...`**。随后全量 `pytest` 实测退出码 **`0`**，独立验证器重跑实测退出码 **`0`**（上列全部结果即 D1 后权威结果）。因此 `G_lock` 状态为：**原 C2 lock 文件字节与 48 输入 QASM 及驱动/适配器/测试/预注册全部逐字节等于原锁 `file_sha256`；3 个 D1 修订脚本经 `git show C2:<path>` 证明其 C2 原字节等于原锁哈希、且磁盘字节等于已提交 D1 清单哈希，冻结数据哈希钉死匹配**（非“全文件字面哈希未变”）。另披露两处锁/协议文字小瑕疵（不影响数值）：lock `known_counterexamples` 第 4 条文字残留旧名字对 `('q','psi')/('r','s')`，实际锁定电路与代码中的字母序对为 `('pa','qb')/('ra','sa')`（以 lock `circuits` 与生成 QASM 为准）；预注册 md 第 40 行 T1 分子文字多写了“或 ERROR”而同段分母规则明确排除 ERROR，验证器与 lock `T1.target/denominator_rule` 按后者执行（本轮 L3 ERROR=0，无数值影响）。
- **红队处置与母题决定**：干净上下文 AI 红队评级 `major_flaw`（针对若把 T3/Hb 不当收窄就汇报的风险），逐项处置如上：撤回 T3 新现象解释、不主张 T1/T2 普遍率过线、`Hb` 标明稀疏集中与平局比例、披露 `c13` harness 超时根因并在 D1 后以 48/48 Level-3 全量对账闭合。`outcome = 关键纠偏`（纠正 E141 核心物理归因，并在工程上给出经独立验证的 `SafeTketPass` 与 `WC-2` 零门推入契约 + 限定范围的 `Hb` 证据），`motif_decision = pivot`：停止在小池子上估 `TketPass` 标签损坏普遍率百分比；转向**上游适配器契约补丁落地 + 含末端测量经典读出映射的广义布局推入**（下轮唯一假说见 §6）。

## 4. 已死路线与死因（不再投入）

1. **深度驱动的“相变”假说**（数据平坦，已证伪）；**与优化器/规则无关的一般天花板**（被 3 门反例证伪）。
2. **非空 AG 生成器一般性声明**（采样 bug 已撤回）；**CODP 的 QMA-hardness**（证明致命缺陷已撤回）；**`T-7` 一般长度阶梯**（`T-9-C2` 证伪）；**`T-10`/`T-10′`**（证伪/撤回）。
3. **把句法引擎高准确率直接外推到语义编译真值**（C26-OOS 0.8937 跨 0.90，inconclusive）；**R32 D1 phase 0.979792 当作干净预注册结果**（lock 后计算，禁止升格）。
4. **“R32 语义交换收益主要来自 `e44_core_v1` 排除 CNOT 交换/3 比特规则”假说 H1 与“最小 CNOT 交换补丁”假说 H2**：E140 分别以 `F_recapture=0.0`、`R_phase_full=1.0` 与 `R_cx=0.0` 决定性证伪。
5. **以纯相邻语义/射影交换扩展作为 peephole pass 的新卖点去优于 MURM/Qiskit/pytket**：E140 证明窗口增量 100% 来自 `x`–`RZ(0)` / `x`–`RZ(±π)` 基本旋转恒等式，真实电路端到端增量为 0，且同口径大幅落后于 `tzap`（质量与速度双输）。
6. **`f_adj` 分片判别 `tzap O1` vs `O3` 在 N≤8 小样本路由后优劣（E141 `H_main`）与朴素自实现耦合边预路由规则打 `tzap` 的 handoff `H_topo` 路线**：前者最终 `INCONCLUSIVE`（撤回 `P1` 伪 PASS，`P2/P3/P4` 全 `INCONCLUSIVE`；锁定 `pytket` 臂在 E141 验证器下触发 `G_sound` 属验证器自身标签-位置错位伪阴性，非基线非等价证据，见 §3.4 更正）；后者在文献审计阶段因撞 TopAS/quspect 先验与自实现弱基线风险未做预注册即放弃。不再投入同口径小分片重跑。
7. **按位置索引跨工具电路 `Operator` / `ip`/`fp` 而不按 `(reg_name,index)` 标签对齐**：两条对称死法均被实证：(a) **假阴性误杀**（E141 验证器对纯寄存器列出重排 `q`/`psi` 的等价电路报 `overlap=0.002533`，误杀真实的等价优化）；(b) **真非等价**（官方 `TketPass` 对留下 `pd≠id` 隐式排列的电路默认不物化，4/4 标签级酉被破坏，`WC-1(2)`）。裸 `Operator` 或位置 `ip/fp` 都不是跨工具线契约等价的可靠判据；同时“寄存器字典序列出本身（#534）”是已知约定，不再当成新发现。
8. **小簇分片（n=3）+ 百分位 bootstrap CI 下限 + 冗余 LOCO 当作强确认门**：在 `n=3` 且尾概率 `<1/27` 时区间退化为 `[min,max]`，精确符号检验 `p=0.125` 也能拿“PASS”（E141 红队坐实）。后续预注册禁止小簇退化 bootstrap 门。
9. **纯账本/配额动作冒充科研**（`gate_flipped`、P0→P1、tier 升降、只写 memo、零功效对照跑完记 PASS、事后改口径称预注册）。
10. **把 `FullPeepholeOptimise(allow_swaps=False)` 当作“无代价的隐式排列安全补丁”**：E142 预注册备选 `Hb` PASS 表明，在 `line` 拓扑上禁用隐式交换会丢掉 FPO 借隐式排列获得的 2q 优化（`pushdown` 比 `noSwaps` 平均省 `1.68` CX，LOCO 下界 `+0.97` CX）——但收益稀疏集中，且 `pushdown` 对显式物化 `matSWAP` 只非劣并不更省。
11. **把 Python 默认 warning 当作批量跨工具管线等价护栏，或把已知 #534 寄存器重排的位置重叠下降当作新隐式排列危害**：前者对 4 个真损坏电路只打印 1 个 stderr 警告块（Python 标准去重语义），后者在 `single` 层为 `0/24`（E142 `T3` 新现象解释经红队审查撤回）。
12. **预注册 C1 提交前只跑局部测试文件而不跑全量 `pytest`（含 `test_script_entrypoints.py --help`）与最坏电路 verifier harness 预算自测**：E142 因此触发锁后脚本覆写工作树锁副本的 D1 事件（虽未伤及测量数据但造成哈希链复杂化），教训列入下轮强制前置门。

## 5. 强基线与文献对照（本轮已核对原文层级）

以下文献均已在本轮真实抓取核对（读取层级如实标注，未获取的证明层不编造）：
- **Iten et al.**（ACM TQC 2022，arXiv:1909.05270v2，DOI `10.1145/3498325`）：读到 §2 `≃` 定义、**Lemma 2.3 与 Lemma 2.4 的陈述与证明**。Lemma 2.3 的典范 DAG 交换判据只用对称二元关系与偏序论证，因此对射影交换关系 `I_phase` 逐字适用（`PC-2`）；Lemma 2.4 原证明针对严格交换 `[C_j, C_k]=0`，全局相位 soundness 由 `PC-1` 补上。
- **GTO / PCDC**（Wang & Cong，arXiv:2612.06602v1）：读到 Theorem 1 (swap rule) 及证明。**纠错**：PCDC 是 **Pauli commutation don't-cares**（不是旧 R32 笔记误写的 phase-dependent conditions）；原文明确 “block commutation `UV=VU` denotes exact equality”，在 Pauli 旋转块层面做严格相等交换，与 `PC-1` 的全局相位相邻单门交换不冲突、不等价。
- **MURM / `tzap`**（Albarghouthi，arXiv:2612.08014v1；本环境 `tzap==0.8.0` 元数据对应 MURM）：读到 Lemma 3.2（射影酉归一化 `canon(U)=(|u|/u)U`）、Def 3.3、Thm 3.4、Thm 4.1 证明论证、Algorithm 4 及附录 A/B（分圆环精确算术、8 个全局相位）。MURM 在射影酉商空间规范化并用最小代表元替换整个子电路，非纯相邻置换；E140 同口径基线直接使用真实 `tzap` 包（`O3` 与 `Osuper`），不是自实现替代。
- **Qsymb**（Qiang & Gu，OOPSLA 2026，arXiv:2609.01762，DOI `10.1145/3839450`）：读到摘要与规则格式层 `L; S = S; R`（共轭/符号子电路规则，严格推广纯相邻置换 `R=S`）；**未获取/未读到独立完备性定理的证明层**，不宣称其完备性或与其直接定理对比；QSymb 尚未作为第四规则库导入。
- **Quartz / Qiskit / pytket（t|ket>）**：`quartz_v1`（1,474 规则，`e44_core_v1` 为 149 条子集）；Qiskit 2.4.1 `CommutationChecker`（实测可识别 CNOT 同控/共享靶交换，对反对易 `x`/`z` 返回 False）、NAM `optimization_level=3`；pytket `FullPeepholeOptimise` + `replace_implicit_wire_swaps`（CX 优于我方 peephole，但经 `tk_to_qiskit` + NAM `opt=0` 后总门/深度膨胀）。Cirq 原生 pass 本轮未纳入基线（写明缺口）。
- **Symphony**（arXiv:2608.11579）：**只读到摘要层**；摘要自报 2q 减 59%、深度减 91% **未经独立核验**，不作为定量对标数值使用。
- **E141 新增核对（2026-12-30）**：
  - **MURM**（arXiv:2612.08014v1）补读附录 A/B/F/I/J 全文与官方 README 档位定义（`O1`=`PhaseFoldRand`+`PhaseFoldPauli`+`CancelGates`，`O3`=加 `SuperOpt` 到不动点）：最小化目标是总门数 `|C|`，canonicalization 只到全局相位（Thm B.1 8 个 `ω` 幂）；全文 `topology/connectivity/routing/coupling` 均 0 次；本地 `SuperOpt` 拒绝发射 `rz`（仅 `{h,x,z,s,sdg,t,tdg,cx,cz,ccx,ccz}` 子集），`tzap` 解析器拒绝 `u` 门。
  - **相位折叠论文**（Albarghouthi，arXiv:2605.13929v2，DOI `10.48550/arXiv.2605.13929`）：读摘要、§1.1、§2.4（含不可合并条件与线性哈希算法）、§3.1 门集 `{CX,H,X,Rz(θ)}`、§7.1 隔离实验；目标是 T-count，不做 NISQ 路由 2q 优化。§5 soundness 只读陈述层。
  - **GUOQ**（ASPLOS 2025，DOI `10.1145/3669940.3707240`，arXiv:2411.04104）：读 §5、Def 5.2（陈述）、**§7 Evaluation 全文**；原文明确“do not invoke mapping and routing”且允许改变输入连接性，NISQ 指标是未映射 2q 削减与校准误差相乘 fidelity（基线 Qiskit L3、BQSKit L4、tket 等）。Thm 4.2 只读陈述，未审附录证明。
  - **TopAS**（arXiv:2206.13645v2，DOI `10.48550/arXiv.2206.13645`）：读 §II-E/F/G、§III-A–D、§IV 全文；`{U3,CNOT}` 基，k=4 QSearch/LEAP 子拓扑评分；相对路由后 QGo CNOT 削减 mesh 11.5%、**Falcon 仅 0.8%**，`hubbard_18` 落败，SABRE 打乱子拓扑。本地未装 TopAS，未运行、未自实现冒充。
  - **quspect**（arXiv:2611.22315，DOI `10.48550/arXiv.2611.22315`）：读 §I、§III-D–H、§IV.1；预路由受限重写单独保留使 168 例变差（两版择优保留）；路由后 CNOT-phase parity A* 只对固定 phase polynomial 与耦合图在预算内弹目标时证最小 CX；GUOQ 路由后收益案例的 65% 来自路由后 CNOT-phase 区域内部；§III.8 指出 trace-overlap 二阶不敏感与 QCEC 假非等价报告。本地未运行 quspect。
  - **Canopus**（arXiv:2511.04608v2）：仅摘要层（自报 15–35% 路由开销降低，未核验）；**NASSC**（HPCA 2022）：检索索引摘录层（自报 CNOT 最多降 69.30% / 平均 21.30%，未读证明全文、未运行）。
- **E142 新增核对（2026-12-30，读取层级如实标注）**：
  - **Benchpress**（Nation et al., *Nature Computational Science* 2025，DOI `10.1038/s43588-025-00792-y`，arXiv:2409.08844）：读 ar5iv 全文摘要、§I-A/B、§III Methods 的 SDK 考虑与指标/验证段。确认其测各 SDK **预定义原生管线**（Tket 默认 level 2），文中验证为拓扑/门基**结构验证**而非酉等价检验；不含 `TketPass` 混排插件评测。
  - **QCEC / ZX 排列处理**（Peham, Burgholzer, Wille, IEEE JETCAS 2022，DOI `10.1109/JETCAS.2022.3216025`，arXiv:2208.12820）：读 §II-B/C、§III 全节（精确等价 `U=e^{iθ}U'`、`≈` 迹内积、输出/输入布局排列、辅助比特定义）与 §VII 案例层。确认输出排列必须显式跟踪端口对应，不能盲比原始系统矩阵。
  - **弱等价与输出排列 CNOT 合成**（Shaik & van de Pol，arXiv:2408.04349v1，DOI `10.48550/arXiv.2408.04349`）：读摘要与 Preliminaries（parity matrix、Strong `S` 与 Weak `W` 定义原文；弱等价 CNOT 最多减 56% 为原文摘要自报值，未在本机独立运行验证）。
  - **tket 编译器与官方插件源码**（Sivarajah et al., QST 6:014003，DOI `10.1088/2058-9565/ab8e92`，arXiv:2003.10611v3）：读摘要与 ar5iv §5 Transform System（Hoare 三元组前后条件原文）；隐式排列专节在网页截断后未获取（如实标注），改读 pytket 官方手册 `manual_circuit.rst` 段落（明示导出到其他框架时隐式排列通常被丢弃、pytket 后端在测量结果处理中处理排列）及 GitHub issues/PR #411/#421/#486/#534 与 `TketPass`/`qiskit_convert.py` 本地源码全文。
- **经典数学**：Mazurkiewicz trace theory、Cauchy–Schwarz 迹等号条件、行列式单位根论证、排列矩阵共轭均为已知工具；`WC-1`–`WC-3` 属于这些初等工具在线契约接口上的精确边界表述，理论深度有限（红队亦如此评定），不包装成高深新数学。`min(k,L-k)`、线性扩展计数/偏序判定本身不是本项目新定理。`AGENTS.md` 钉住：`numpy==1.26.4`、`pennylane==0.44.0`，本机无 Docker（Dockerfile 只能静态检查）。

## 6. 最大未决风险与下轮唯一真问题

**最大未决风险**：
1. **外部独立验证与上游闭环仍缺位**：E142 达 Level-3 与干净上下文 AI 红队，但无外部人类团队/异机/Docker/真实 QPU；`SafeTketPass` 与 `PushdownContract` 尚未作为补丁在上游 `pytket-qiskit` 官方测试与维护者评审中闭环（本轮只交付本地模块与测试，绝不擅自外部 push 或提 PR）。
2. **外部效度与普遍率未证**：E142 `T1`（4/48，`p=0.218`）与 `T2`（2/24，`p=0.0826`）普遍率阈值未过；`T3` 新现象解释被红队撤回（14 个全是非字母序 `multi_split` 壳上的已知 #534 位置表象，`single` 层 0/24）。标签级损坏在 4 个具体电路 Level-3 复现，但总体率未证 >5%/2%。
3. **推入适用域与收益集中**：`WC-2` 仅覆盖纯酉接口或经典比特同步映射的末端测量（且当前只返回外部 Python 映射列表，未内嵌改写 Qiskit `TranspileLayout`）。`Hb` 收益稀疏集中（`top3` 占正收益 84.5%、`W/Z/L=9/38/1`），对显式物化 `matSWAP` 仅非劣。`WC-1`–`WC-3` 数学深度属初等排列代数。
4. **流程工程纪律风险（本轮已实证）**：C1 前漏跑全量 `pytest`（触发 `--help` 覆写工作树锁副本 D1）与验证器慢速 numpy oracle 导致自身 harness 超时（D1 后已闭合至 48/48 Level-3 全对账）。

**母题决策（E142）**：对“在小池子上估 `TketPass` 标签损坏普遍率百分比/已知 #534 位置重排率”**停止（stop）**；整体 **`pivot`** 至**“跨工具线契约的上游可执行修复 + 经典读出感知的零门排列布局推入”**。本轮 `outcome=关键纠偏`（非“跃迁”）。

**下轮唯一假说（`pivot` 赛道：`H_classical_pushdown`，候选未锁定）**：
- **候选主假说**：在带标准末端测量（`measure q[i] -> c[i]`）的真实单/多寄存器基准上，将 pytket pass 的隐式线排列 `pd` 经 `WC-2` 推入 Qiskit 物理终态布局并**同步重映射经典读出比特**（使经典位 `c[i]` 精确对应逻辑 `q[i]` 的最终物理线，0 额外量子门/SWAP），可在保持**严格经典比特等价**（在独立模拟器上对全部 `2^n` 计算基输入态或完整酉+读出映射做精确分布/矩阵核验，经典映射后输出分布 TV 距离 `< 1e-10`，且纯酉核部分布局酉重叠 `>= 1-1e-8`）的前提下，相对“显式物化隐式 SWAP + 同参数路由”在 `line` 主拓扑路由后 CX 满足预注册非劣界（草案 `δ_NI = 0.5` CX）。同时交付 `TketPass` 最小复现与候选修复补丁（以仓库内文件交付并在本地测试，不擅自外部提交）。
- **外部为何在乎**：E142 红队指出当前 pushdown 只是外部 Python 列表，未变成用户可直接执行的经典读出管线；把经典比特重映射闭包进契约并用精确读出等价验收，才能把零门推入变成真实可用的编译产物，同时修复官方 `TketPass` 已坐实的两处缺陷。
- **进入预注册前强制的流程修正（吸收 E141/E142 两轮红队教训）**：
  1. C1 提交**之前**必须跑全量 `pytest tests/ -q -n 2 --dist loadfile`（含 `test_script_entrypoints.py` 的 `--help` 契约）与全量单文件 `audit_doc_links.py`；锁生成脚本必须默认拒绝覆写已存在锁文件。所有 D 编号修订一律新增版本化 supersedes lock 文件并在测量前提交，不做带外哈希桥接。
  2. 验证器 harness 预算测试必须在锁定前用池中最重电路试跑通过，保证 Level-3 覆盖目标 100%（若仍超时，事前锁定按 ITT 分母保守处理并显式报告）。
  3. 等价 oracle 一律同时验证**线标签/物理布局双端映射**（禁止位置盲索引 `ip/fp`），并做“忽略 `pd` 复合”负对照；验证器主检验禁止把已知先验现象（如 #534 寄存器壳重排）包装成新发现，主端点采用严格等价/非劣机制判据而非已知行为发生率。
  4. 随机/优化对比报告 W/Z/L、`top1/top3` 贡献占比、LOCO 与精确符号检验 p；非劣检验同时报告双侧区间；未校正次要基线对比一律标 `secondary_descriptive_unadjusted`。
- **最快致命测试（≤25 分钟预锁探索，只用探索电路）**：选 24 个未触碰带末端 `measure` 的真实基准电路（含天然多寄存器与非字母序寄存器，或明确说明来源），在 `line_n` 与固定重六边形片段上比较 ① `pushdown + 经典读出重映射` ② 显式物化 `matSWAP` ③ `Qiskit_L3` ④ `allow_swaps=False`：用独立状态矢量/分布模拟（对 `n<=10` 用全部基态精确分布或完整酉读出矩阵，非抽样近似）核验经典等价并记录路由后 CX。**Kill 条件**：若经典读出重映射在独立 oracle 下出现任一电路非等价（硬 kill，先修机制再说），或 `pd≠id` 电路比例 `<10%`，或 `pushdown` 相对 `matSWAP` 的 CX 非劣上界 `>1.0` CX（即不如直接显式物化划算），则 `stop` 广义推入路线，仅交付上游 `TketPass` 契约修复。
- **确认判据草案（锁定前定稿）**：独立未触碰样本（≥36 个两两酉指纹不同电路，电路聚类 `N>=36`）上，`G_sound`（经典读出与酉等价 100% 通过，验证器独立 Level-3 全量覆盖）为硬门；主端点 `line` 路由后 CX 非劣上界（Bonferroni 区间分位）`< δ_NI` 且 LOCO 上界 `< δ_NI`；预注册同时报告相对 `Qiskit_L3` 的描述性对比（不作未校正优胜主张）。预算：整轮 ≤120 分钟，CPU worker ≤4。

外部资源型缺口（非单轮代码能独自闭合）：Docker/异机冷启动实跑、真实 QPU 任务、外部人类独立团队复现、上游 `pytket-qiskit` 维护者评审、BQSKit/TopAS/quspect/GUOQ 原软件在预算内的同口径实跑、QSymb 第四规则库导入与证明层核验。

---
E141 详细协议与收尾证据：`prereg_e141_topology_superopt.md`、`prereg_e141_lock.json`、`e141_lock_deviations.json`、`e141_closeout_and_redteam_response.md`（均在 `docs/research/`）；原始行、summary、verifier 报告、红队报告、破坏负对照与快照在本地 `runs/e141_topology_superopt/`（`runs/` 为 gitignored 目录）。

---
E142 协议与收尾证据：`prereg_e142_wire_contract.md`、`prereg_e142_lock.json`（原 C2 字节未改）、`e142_topic_note.md`、`e142_lock_deviations_d1.json`、`e141_interpretation_correction_e142.md`、`e142_closeout_and_redteam_response.md`、`e142_redteam_report.json`（均在 `docs/research/`）；`src/wire_contract.py`、`scripts/run_e142_wire_contract.py`、`scripts/verify_e142_wire_contract.py`；原始行、`summary.json`、验证器报告、首轮验证器快照、`MANIFEST.json` 在本地 `runs/e142_wire_contract/`（`runs/` gitignored）。

---
相关文件：`WEEKLY_PROMPT.md`、`CLEANUP_2026-12-23.md`、`reviews/` 下 R32 原始记录、`prereg_e140_semantic_scope.md`、`prereg_e140_lock.json`、`handoff.json`（均在 `docs/research/`）。
