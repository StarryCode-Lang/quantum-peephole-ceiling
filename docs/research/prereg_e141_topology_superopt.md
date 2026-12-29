# E141 预注册：预路由 MURM 超优化 vs 相位折叠在硬件拓扑路由后的 2q 代价与分片机制（R34）

- 实验 ID：`E141_TOPO_PRE_ROUTE_MURM_VS_PHASEFOLD`
- 轮次：Round 34（内部轮次标签，与正式 readiness 和归档内部 tier 分开）
- 撰写与锁定时间：2026-12-30（UTC 时间戳与逐字节哈希见 `prereg_e141_lock.json`；本文件原字节锁定后不改写）
- 上一轮动议处置：E140 `stop` 了“扩展纯相邻交换谓词使窗口 peephole 优于强基线”的母题方向；E140 handoff 建议的候选 `H_topo`（“只在耦合边做预路由规则重写 vs `tzap_O3` 再同路由”）经本轮文献与强基线审计后**未采用**，理由见 §1.3（避免与 TopAS/quspect 已做工作正面撞车、避免自实现弱 pass 打稻草人基线）。

## 1. 文献与强基线先行（精读层级如实标注）

### 1.1 已读原文与读取层级

1. **MURM / `tzap`** — Albarghouthi, *Fast Quantum-Circuit Superoptimization*, arXiv:2612.08014v1，DOI `10.48550/arXiv.2612.08014`；本地实包 `tzap==0.8.0`；仓库 README。
   - **已读层级**：§1–§4.2、§5.2–5.3、§6、§7 全文（HTML 本地全文提取）；**附录 A 全文**（Def A.1 anchored connected subcircuit、Ex A.2、Algorithm 4 与 `Consider`：`M(canon(U_W))`、严格 `|W'|<|W|` 且不重叠才替换）；**附录 B 全文**（分圆环 `Z[1/√2, i]`，Alg 5–6，Thm B.1：仅以 8 个 `ω` 幂做全局相位 canonicalization）；**附录 F**（1,260 组配置扫描：加大 qubit/entry/窗口界对非 Clifford rotation 削减的改善最多 1/135 个 benchmark）；附录 I（在 Quasar 的 `{cx,rz,sx,x}` 基下，“Quasar is the better tool on two-qubit gates, which is the objective its search minimizes”）；附录 J（Qiskit L3 固定 `seed_transpiler=0` 等调用方式）。定理 4.1 只读陈述与算法论证，未逐行审计 Lean 源码证明。
   - **核对到的实现事实**：论文全文 `topology` / `connectivity` / `routing` / `coupling` 出现次数均为 **0**。最小化目标是**总门数 `|C|`**（不是 CX 数、不是路由后 2q 数）。本地 `SuperOpt` 发射门集仅可为 `{h,x,z,s,sdg,t,tdg,cx,cz,ccx,ccz}` 的子集，**拒绝 `rz`**（`ValueError: gate "rz" cannot be emitted by SuperOpt`）；`tzap` QASM2 解析器**拒绝 `u(...)`**。README 给出官方管线：`O1` = `PhaseFoldRand` + `PhaseFoldPauli` + `CancelGates`；`O2` = `O1` + `SuperOpt`；`O3` = `O2` 迭代至不动点；`Osuper` = 更强 MURM 配置。本地验证 `tzap` `O3` 与 `PhaseFold*` 输出在 5 次重复调用下逐字节相同（确定性）；`SuperOpt` 输出总门数对 3q 子电路的 6 种线排列不变（120/120 电路 0 差异）。
2. **相位折叠** — Albarghouthi, *Linear-Time T-Gate Optimization via Random Abstraction*, arXiv:2605.13929v2，DOI `10.48550/arXiv.2605.13929`。
   - **已读层级**：摘要、§1.1、§2.4（含“When folding should not happen”与线性哈希查找）、§3.1 门集 `{CX,H,X,Rz(θ)}` 语义、§7.1 phase-folding isolation 实验。目标是 **T-count / 旋转合并**（FTQC 视角）；隔离单次折叠后各工具 T-count 削减接近，优势来自线性随机位串分析表示；**不以 NISQ 路由后 2q 为优化目标**。§5 随机分析 soundness 只读定理陈述层，未逐行审计附录 A 证明。
3. **GUOQ** — Xu, Tannu, Molavi, Albarghouthi, *Optimizing Quantum Circuits, Fast and Slow*, ASPLOS 2025，DOI `10.1145/3669940.3707240`，arXiv:2411.04104。
   - **已读层级**：摘要、§5 随机搜索框架、Def 5.2（陈述）、Thm 4.2 误差可加性（陈述层摘要）、**§7 Evaluation 方法学与 Q1 结果全文**。§7 原文明确：**“Our goal is to compare the optimization phase of various tools so we do not invoke mapping and routing and tools are allowed to change the input circuit's connectivity if they support this feature.”** NISQ 指标是**未映射** 2q 门削减与由校准误差率相乘得到的 circuit fidelity（`ibm-eagle`/`ibmq20`/`Ion`/`Nam` 基）；基线为 Qiskit L3、BQSKit L4、tket、VOQC、QUESO、Quartz、QuaRL（每工具 1h / 32GB / 1 核）；自报 Q1 `ibm-eagle` 平均 2q 削减 28%（QuaRL 18%、tket 7%）。
4. **TopAS** — Weiden et al., arXiv:2206.13645v2，DOI `10.48550/arXiv.2206.13645`。
   - **已读层级**：摘要、§II-E/F/G、§III-A–D（width 4 `scan` 分区、物理拓扑可嵌入子拓扑候选、`similarity(v_P,v_L)=v_P^T v_L/Σv_L` 穷举 `k!` 排列、稀疏偏置 line/star 1.0 ring 0.8、30% 替换阈值）、§IV 结果与局限全文。`{U3,CNOT}` 基（SWAP=3 CNOT），t|ket> FPO 预清理 + SABRE 映射。相对路由后 QGo（BQSKit QSearch/LEAP 重实现，k=4，ε=1e-10）CNOT 平均削减：**2D mesh 11.5%，但 Falcon 仅 0.8%**；在 `hubbard_18` 上输给 QGo；作者明确观察到 **“mapping algorithm disrupts the execution of synthesized subcircuits”**（分区级子拓扑不保证全局映射后不被打散）。TopAS 未作为独立软件包安装，本轮**不实现、不冒充 TopAS**。
5. **quspect** — Xu et al., arXiv:2611.22315，DOI `10.48550/arXiv.2611.22315`。
   - **已读层级**：摘要、§I、§III-D–H（方法、预算、精确性边界、正确性讨论）、§IV.1。关键事实：预路由只用已相互作用量子比特对做重写时 **“Using only the rewritten circuit made 168 development cases worse”**，编译器因而两版都编译择优；路由后 CNOT-phase 区域在耦合边上做 parity-state A*（≤6 线，预算 20 万/2 万 expansions，仅当预算内弹出目标时对该固定 phase polynomial 与耦合图证明最小 CX；beam 64 为启发式）；GUOQ 在 Qiskit 路由后仍胜出旧版 quspect 的案例中，65% 节省来自已路由电路的 CNOT-phase 区域内部重写；§III.8 指出 trace-overlap 对角度误差仅二阶敏感、QCEC DD 检查器在一般角度实例化块上出现误报非等价（稠密酉/态矢复核为等价）。quspect 软件未本地安装运行。
6. **Canopus**（arXiv:2511.04608v2，DOI `10.48550/arXiv.2511.04608`）：**仅读摘要层**（canonical 2q + monodromy polytope 指导 SWAP 插入代价，自报路由开销降 15–35%，未核验代码/证明，未运行）。
7. **NASSC**（Liu, Li, Zhou, HPCA 2022，`https://hzhou.wordpress.ncsu.edu/files/2022/12/HPCA22_NASSC.pdf`）：**检索索引摘录层**（摘要/概览/结论：优化感知 SWAP 插入与特殊 SWAP 分解并入相邻 2q 块，自报 CNOT 最多降 69.30% / 平均 21.30% vs SABRE；未读证明全文，未运行）。
8. **Symphony**（arXiv:2608.11579）：仅摘要层，自报数字未经独立核验，不作定量基线。

### 1.2 文献给出的强基线与本轮实际运行的外部基线

- 本轮**实际运行**的强外部基线（均为官方包直接调用，非自实现替代）：
  1. **`Qiskit_L3`**：Qiskit `2.4.1` 原生 `transpile(qc, backend=be, optimization_level=3, seed_transpiler=s)`（在目标 `GenericBackendV2` 的耦合图与 `{cx,rz,sx,x}` 基上做 SABRE 布局/路由 + KAK/1q 优化）；输入 `qc` 先统一做 NAM `{h,x,rz,cx}` `optimization_level=0, seed_transpiler=0` 预处理得到 `qc0`。
  2. **`pytketFPO_then_R`**：pytket `2.18.0` `FullPeepholeOptimise(allow_swaps=True)` + `replace_implicit_wire_swaps()`（与 E140 外部基线实现一致）→ `tk_to_qiskit` → **完全相同**的 `R(qc)`（`transpile(..., backend=be, optimization_level=3, seed_transpiler=s)`）。
  3. 上下文描述臂 `Qiskit_L0_route`（`optimization_level=0` 同 backend 同 seed 路由，展示不优化直接路由的成本，仅作描述）。
- **预路由被比较对象**：真实 `tzap==0.8.0` 官方预设 `level="O1"`（相位折叠+取消，无 MURM）与 `level="O3"`（默认 MURM 参数，运行至不动点）。`tzap` 输出直接送入同一个 `R(qc)`，不预先做额外基变换（Qiskit `R` 自己把 `{t,s,h,cx,rz}` 翻译到 backend 目标基，所有臂走同一入口，口径完全对称）。所有输入 `qc0` 统一先归一化到 NAM `{h,x,rz,cx}`（`opt=0`），避免 `pytket` 的 `u` 门与 `tzap` 解析器不兼容污染输入。
- **未纳入确认性外部臂的工具（如实写明缺口）**：BQSKit `compile` 在试点 L1 首电路单次调用墙钟 >6.25s（2 拓扑 × 2 优化级试点预算超支，已在测量前终止，未读取可用于挑选结论的汇总），TopAS/quspect/GUOQ 原软件未本地安装；因此本轮**不宣称超越 BQSKit/TopAS/quspect/GUOQ**，只对声明的 `tzap` 内部级差与同路由 `Qiskit_L3`、`pytketFPO` 基线负责。

### 1.3 为何不采用 handoff 的朴素 `H_topo`

TopAS（Falcon CNOT 仅 0.8%、`hubbard_18` 落败、SABRE 打乱子拓扑）与 quspect（预路由受限重写单独保留使 168 个案例变差）已表明朴素“限制耦合边做预路由重写”高度依赖拓扑与分区质量；若自实现一个原生边小规则 pass 去打 `tzap_O3`（一个以总门数为目标的无约束逻辑超优化器），既撞成熟先验工作，又有“自实现替代/稻草人基线”之嫌。文献审计暴露了一个更基础、无人测过的断点：**MURM 与 GUOQ 都在无拓扑、无映射路由的抽象完全图指标上优化与评测，那么当 MURM（`tzap O3`）被放在真实拓扑路由之前时，它的旗舰 `SuperOpt` 相对其非 MURM 前级 `O1` 究竟在路由后 2q 上是增益还是负资产？**

### 1.4 试点证据（只来自与确认集完全不相交的 20 个试点电路；确认集 19 个电路从未被任何试点运行过）

- 探索性试点使用固定的 20 个电路（`pool45` 等距抽样，`pilot_idx = [0,2,4,6,9,11,13,15,18,20,22,24,27,29,31,33,36,38,40,42]`）：
  - 初版 `probe3` 未调用 `pytket` 的 `replace_implicit_wire_swaps()`，导致 `pytket` 输出含隐式线排列、独立酉等价检查 **20 行全部拒绝**（overlap 0.5 或 1/16）——这批 `pytket` 臂试点行标记为 **VOID**，不用于任何结论。加入 `replace_implicit_wire_swaps()` 后重跑 `probe4`：独立 `ProcessPoolExecutor`（4 workers，纯 `Operator`）对 **1,520/1,520 行**做酉等价检查，**0 失败**。
  - `probe4` 逻辑（未路由 NAM CX 均值）：input `33.60`，`pytketFPO` `32.00`，`tzapO1` `32.60`，`tzapO3` `26.75`，`tzapOsuper` `26.75`（MURM `O3` 逻辑 CX 明显更低）。
  - 但路由后随拓扑剧烈反转：`line8`（链）上 `tzapO3_then_R` 均值 `60.925` **劣于** `Qiskit_L3` `58.40` 且劣于 `tzapO1_then_R` `56.45`；`grid2x4`（2×4 网格）上 `tzapO1` `42.075` < `tzapO3` `43.275`；分支型 `hh8` 上 `tzapO1` `44.375` < `tzapO3` `46.675`。
  - **异常个例与机制线索**：`0053_qft_8` 上 `tzapO1` 与 `tzapO3` 输出预路由 **CX 数完全相同（56=56）、总门数完全相同（106=106）**，但 `O3` 后“相邻同对 CNOT 对数”从 `28` 掉到 `7`，经同一 `R` 路由后 2q 从 `86` 暴涨到 `130`（网格）与 `103` 暴涨到 `184`（链，`seed=0`）。相反在 `hardware_eff`/`vqe` 等 13 个低碎裂电路上，`O3` 与 `O1` 的路由后 2q 差绝对值几乎全在 `0` 附近（试点低碎裂片 13 电路 `|D_line|` 全 `≤2`，均值约 `0.04` CX）。
  - 这提示一个**结构分片假说**：`O3` 相对 `O1` 的路由后增益/反噬不由抽象逻辑 CX 数解释，而由 **MURM 引起的相邻 CNOT 运行碎裂** 决定。试点也提示均值极易被 Grover/QFT 个别电路主导（20 个试点里有 2 个 `grover_6` 几乎重复电路贡献了网格均值增益的绝大部分）——因此确认设计强制：**未触碰电路 + 按逻辑酉去重 + 预注册特征分片 + LOCO（留一电路）稳健门**。

## 2. 选题四问（预注册前 ≤1 页笔记）

1. **外部谁在乎？** 使用超优化器/相位折叠器做 NISQ 编译的编译器维护者与超优化器作者。MURM（`tzap`）与 GUOQ 以未映射门数报告 SOTA，MURM 论文全文 0 次提及 topology/routing/coupling；编译器工程师把 `tzap` 作为预路由 pass 插入时默认倾向开最强档 `O3`/`Osuper`。
2. **改变哪项具体判断或编译决策？** 检验并界定“**预路由开 `tzap O3`（MURM）是否优于只开 `tzap O1`（相位折叠）**”这一具体 pass 档位决策，并给出一个**不需要跑路由、只看预路由电路结构就能计算**的分片预测器（相邻 CNOT 子序列的同对相邻计数损失 `f_adj`）。同时检验备选假说 `Hb`：在 1D 链上外部基线 `pytketFPO` 预路由是否显著优于 `tzapO3` 预路由。
3. **最强基线同口径做到什么？** 同电路 `qc0`、同拓扑 `G`、同门基 `{cx,rz,sx,x}`、同路由函数 `R(qc)=transpile(qc, backend=be, optimization_level=3, seed_transpiler=s)`、同 5 个 routing seeds、同全局相位酉等价契约 `≃` 下：`Qiskit_L3` 与 `pytketFPO_then_R` 给出真实强基线水平（pilot 均值在 §1.4 列出；确认集数值锁定前完全未知）。
4. **最快致命测试与 kill 条件？** 在**从未进入任何试点、且按输入逻辑酉去重后的 19 个电路**上一次性运行锁定协议（驱动顺序单进程测量预计 <3 分钟）。若 `H_main` 的 4 个主终点未全部满足 PASS 判据（任一为 `FALSIFIED` 或 `INCONCLUSIVE`），立即按锁定规则报告 `FALSIFIED` 或 `INCONCLUSIVE`，**不扩样、不改阈值、不换分片、不把备选 `Hb` 通过包装成主假说通过**。

## 3. 样本、抽样单位与防泄漏声明

- 候选池静态构造规则（结果盲、只依赖输入结构）：`data/benchmarks/` 下所有 `.qasm` 中满足以下全部条件者：无经典寄存器、无 `measure/reset/barrier/delay`；门名属于 `{h,x,y,z,s,sdg,t,tdg,rx,ry,rz,cx,cz,p,u,u3,sx,id,swap,ccx,crz,cp,rzz,u2,u1}`；`num_qubits ∈ {5,6,7,8}`；先做 `qc0 = transpile(raw, basis_gates=['h','x','rz','cx'], optimization_level=0, seed_transpiler=0)` 后 `20 <= len(qc0.data) <= 800`。
- **排除所有曾被任何探索试点运行过的电路**：取并集 `ever_pilot_union`（40 个相对路径，精确路径列表保存在 lock `protocol["ever_pilot_union_rel"]`）：包含 `probe_topo_baselines` 16 个、`probe_strong_baselines2` 16 个、`probe3/probe4` 20 个试点的全部不重复路径。从候选池剔除 `ever_pilot_union` 后剩 **19 个电路**。
- **按输入逻辑酉去重**：对剩余 19 个电路逐一计算 `U(qc0)`（Qiskit `Operator`），若同 `num_qubits` 且 `|Tr(U_a† U_b)|/2^n >= 1 - 1e-10` 则归同组、保留排序后首个路径。实测 19 个电路的酉两两互不相同，去重后 `N_circuits = 19`（精确相对路径列表 `protocol["all_circuits"]` 与各自输入文件 SHA-256 `data_sha256` 锁定在 lock 中）。**这 19 个电路的优化输出和路由输出在锁定前从未计算或查看过。**
- **分片协变量的唯一事前接触声明（诚实披露）**：在锁定前，我们对这 19 个电路**只运行了预路由 `tzap O1` 与 `tzap O3` 并计算静态结构特征 `f_adj`**（未运行任何 `transpile` 路由、未查看任何路由后门数/深度/等价结果），目的是核对预注册分片的样本量非空。分片规则与阈值 `τ=5` 由试点电路的 `f_adj` 双峰分布（13 个试点 `f_adj ≤ 2`，3 个试点 `f_adj ≥ 21`）确定，并在接触确认集路由结果之前锁定。19 个电路被分为固定两片：
  - `H_frag`（`f_adj >= 5`）：**`n = 3`** 个电路，精确路径列表见 lock `protocol["slices"]["H_frag"]`（已核对为 `0009_e39_grover_6_f03e4e03815e.qasm`、`qpeexact_n8.qasm`、`randomcircuit_n8.qasm`）。
  - `L_frag`（`f_adj < 5`）：**`n = 16`** 个电路，精确路径列表见 lock `protocol["slices"]["L_frag"]`（全部 `f_adj ∈ {-1, 0, 2}`）。
- **采样/聚类单位**：**源电路**（每条电路对应一个酉去重后的输入单元）。`N_circuits = 19`、`N_Hfrag = 3`、`N_Lfrag = 16` 为固定确认分母；`H_frag` 分母仅 3 这一点明确作为已知统计功效局限披露（因此强制同时报告逐电路值与 LOCO 稳健门，不以小分母窄区间夸大精度）。

## 4. 动作域、门基、拓扑、目标与预算口径（全部锁定）

- **物理拓扑**：固定 `N = 8` 个物理量子比特，`GenericBackendV2(num_qubits=8, coupling_map=edges, basis_gates=['cx','rz','sx','x'], seed=42)`（显式双向耦合边列表见 lock `protocol["topology_edges"]`）：
  - `line8`：无向边 `{01,12,23,34,45,56,67}`（7 条边，最大度 2，1D 链）——主检验拓扑。
  - `hh8`：无向边 `{01,12,13,35,45,56,67}`（7 条边，最大度 3，节点 1 与 5 度均为 3 的 Falcon/heavy-hex 型分支树）——主检验拓扑。
  - `grid2x4`：无向边 `{01,12,23,45,56,67,04,15,26,37}`（10 条边，最大度 3，2×4 二维网格）——**次要的描述性拓扑**（pilot 显示该拓扑上 `O3` 在 Grover 类上有益，故不把它放进主 `H_main` PASS/FAIL，诚实避免拓扑挑选；其结果完整报告）。
- **路由函数 `R`**：对所有主比较臂完全一致：`transpile(qc_pre, backend=be, optimization_level=3, seed_transpiler=s)`，其中 `s ∈ {0,1,2,3,4}`（**5 个固定 routing seeds**，覆盖随机布局/路由种子变化；`tzap` 预路由阶段本身经实测确定性，每电路只运行一次，记录 `pre_sha256` 供验证）。基线 `Qiskit_L3` 即 `R(qc0)`，`Qiskit_L0_route`（描述性）为 `transpile(qc0, backend=be, optimization_level=0, seed_transpiler=s)`。
- **预路由臂定义**（全部真实官方包调用）：
  - `tzapO1`：`tzap.optimize_qasm(qasm2.dumps(qc0), level="O1", parallel=False)` → `qasm2.loads(..., custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)`。
  - `tzapO3`：同上但 `level="O3"`（不覆盖任何 `superopt_*` 参数，使用包内官方 `O3` 默认）。
  - `pytketFPO`：`qiskit_to_tk(qc0)` → `FullPeepholeOptimise(allow_swaps=True).apply(tk)` → `tk.replace_implicit_wire_swaps()` → `tk_to_qiskit(tk)`。
  - 次要描述臂（不进主假说判据）：`tzapOsuper`（`level="Osuper"` 默认参数）、`tzapSuperOptOnly`（`passes=["SuperOpt"]`）、`tzapPFOnly`（`passes=["PhaseFoldRand","PhaseFoldPauli","CancelGates"]`）。
- **预路由结构特征 `f_adj`**（纯预路由定义，不含任何路由信息）：从预路由电路门序列中抽出全部 `name == "cx"` 的无序量子比特对序列 `seq`（丢弃所有非 `cx` 指令，不按比特连通性筛选），`adj_cx_pairs(g) = |{i : seq[i] == seq[i+1]}|`；`f_adj(c) = adj_cx_pairs(O1(c)) - adj_cx_pairs(O3(c))`。独立 verifier 从保存的 `pre_circuits.jsonl` 及从原始 `data/` 重算的 `O1`/`O3` 独立复核该特征与分片归属一致。
- **主指标**：路由后原生二比特门数 `twoq`（backend 基 `{cx,rz,sx,x}` 下所有 2q 门均为 `cx`，同时记录 `cx`、`total`、`depth` 核对）。每个电路先在 5 个固定 routing seeds 上取平均：`Y_t(c, arm) = (1/5) Σ_{s∈{0..4}} twoq_t(c, s, arm)`，以电路均值作为该电路的配对观测，避免把同一电路的 5 个相关种子当作 5 个独立样本夸大分母。

## 5. 主假说 `H_main`、备选假说 `Hb` 与判据

记配对差值向量 `d_c`（单位：路由后 `cx` 门数；正值表示对 `O1` 有利或对 `pytket` 有利，逐端点定义如下）。所有区间均为对确认集内对应分片的**电路聚类 bootstrap**（对分片内电路下标有放回重抽样，每次重算分片均值）：`B = 10,000` 次重抽样（≥2,000），`numpy.random.default_rng(20261230)`，按 `P1, P2, P3, P4, Hb` 固定顺序消耗随机流。**多重比较校正**：`P1, P2, P3, P4, Hb` 合并为一个同时推断族 `m = 5`，总显著性 `α_total = 0.05`，双侧区间分位点统一为 `q_lo = α/(2m) = 0.005` 与 `q_hi = 1 - α/(2m) = 0.995`（即同时置信水平 `99%` 的 5 重 Bonferroni 区间）。

### 主假说 `H_main`（`P1`–`P4` 四个终点须全部 PASS 才算 `SUPPORTED`）

- **`P1`（高碎裂片链拓扑：`O1` 路由后 2q 优于 `O3`）**
  - 量：`val_P1 = mean_{c ∈ H_frag}[ Y_line8(c, tzapO3_then_R) - Y_line8(c, tzapO1_then_R) ]`（正值 = `O1` 比 `O3` 省路由后 2q）。
  - PASS：`ci_bonf_lo > 0` 且 `LOCO_min_mean > 0`（任一留一电路子集的均值都 >0，防止单点离群驱动）。
  - FALSIFIED：`ci_bonf_hi <= 0`。其余：`INCONCLUSIVE`。
- **`P2`（低碎裂片链拓扑：`O3` 相对 `O1` 无实质路由后效应，等价界检验）**
  - 量：`val_P2 = mean_{c ∈ L_frag}[ Y_line8(c, tzapO3_then_R) - Y_line8(c, tzapO1_then_R) ]`。
  - 预注册等价界：`δ = 2.5` CX（物理依据：2.5 CX 小于约 1 个 SWAP 的 3-CX 代价尺度，对 8-qubit 电路的平均路由开销而言是工程可忽略量级）。
  - PASS：`ci_bonf_lo >= -2.5` 且 `ci_bonf_hi <= 2.5`（整个区间落在等价界内）。
  - FALSIFIED：`ci_bonf_hi < -2.5` 或 `ci_bonf_lo > 2.5`（整个区间落在界外某一侧）。其余：`INCONCLUSIVE`。
- **`P3`（高碎裂片分支 heavy-hex 拓扑：`O1` 路由后 2q 优于 `O3`）**
  - 量：`val_P3 = mean_{c ∈ H_frag}[ Y_hh8(c, tzapO3_then_R) - Y_hh8(c, tzapO1_then_R) ]`。
  - PASS / FALSIFIED / INCONCLUSIVE 判据同 `P1`。
- **`P4`（低碎裂片分支 heavy-hex 拓扑：`O3` 相对 `O1` 等价界检验）**
  - 量：`val_P4 = mean_{c ∈ L_frag}[ Y_hh8(c, tzapO3_then_R) - Y_hh8(c, tzapO1_then_R) ]`。
  - PASS / FALSIFIED / INCONCLUSIVE 判据与等价界 `±2.5` 同 `P2`。
- **`H_main` 判定**：当且仅当 `P1–P4` 全为 `PASS` 且完整性门 `G_lock` 与 soundness 门 `G_sound` 均通过时为 **`SUPPORTED`**；若至少一项为 `FALSIFIED` 且门通过则为 **`FALSIFIED`**；其余为 **`INCONCLUSIVE`**（门未过则 `INVALID_*`）。同时报告逐电路 `d_c` 列表、最小/最大、`top1_abs_contribution_fraction`（最大单项绝对值占比，用于透明暴露离群依赖）。

### 预注册备选假说 `Hb`（独立判定，通过也不计入 `H_main`）

- **`Hb`（外部基线对 MURM `O3` 的压制检验）**：在**全部 19 个电路**上，外部基线 `pytketFPO` 预路由比 MURM `tzapO3` 预路由在 1D 链 `line8` 同路由后更省 2q：
  - 量：`val_Hb = mean_{c ∈ all 19}[ Y_line8(c, tzapO3_then_R) - Y_line8(c, pytketFPO_then_R) ]`（正值 = `pytketFPO` 更优）。
  - PASS：`ci_bonf_lo > 0` 且 `LOCO_min_mean > 0`（区间同样使用上述 `m = 5` 同时 Bonferroni 分位点 `0.005 / 0.995`）。
  - FALSIFIED：`ci_bonf_hi <= 0`。其余：`INCONCLUSIVE`。

### 强基线描述性次要报告（不进 PASS/FAIL 族，明确标注 `secondary_descriptive_unadjusted`）

对三个拓扑（含 `grid2x4`）与全部 8 个路由臂报告：各臂路由后 `twoq` 均值；相对 `Qiskit_L3` 的节省均值与未校正 95% 区间（分位点 `0.025, 0.975`，独立子 RNG 流以 `seed + 1000 + sha256(topo:arm)[:4] LE int` 初始化，避免字典序影响）；相对 `pytketFPO_then_R` 的节省均值与未校正 95% 区间；电路级胜/负场数。另报告未路由 NAM 逻辑 CX 与总门均值，供对照“逻辑指标改善是否外溢为路由后改善”。**严禁把未校正次要区间写成预注册确认结论。**

## 6. 硬门、状态计数与独立核查（含破坏输入测试）

- **`G_lock` 完整性硬门**：锁定文件 `prereg_e141_lock.json` 字节 SHA-256 等于 `runs/e141_topology_superopt/lock_anchor.json` 记录的 `lock_sha256`；lock `file_sha256` 中全部文件字节哈希匹配，且与 `locked_commit`（锁定提交 C1）无差异；全部 19 个输入 `data/*.qasm` 与 `release/release_manifest.json` 的 SHA-256 匹配；测量时 `HEAD` 是 `locked_commit` 的后代且锁定文件未改动。驱动在接触测量前强制检查，失败即退出（非零退出码）。
- **驱动内置完整性门**：所有预期行齐全（`n_routed = 19 × 3 × 5 × 8 = 2,280`，逻辑行 `19 × 8 = 152`，总计 `2,432` 行）；`status == "OK"` 行数占比必须为 100%（任何异常写为 `ERROR:...` 状态并置空指标，驱动将 `H_main_verdict` 标为 `INVALID_DRIVER_GATE`，绝不删行掩盖分母）；所有电路 `circuit_sha256` 经重建往返校验一致；所有 routed 行 `non_native_2q == 0`、`layout_consistent == 1`（`layout_consistent` 定义：`fin_phys == [routing_permutation()[p] for p in init_phys]`）。任一计数非零即判 `INVALID_DRIVER_GATE`。
- **`G_sound` 酉等价硬门（独立 verifier 执行）**：语义契约为全局相位契约 `≃`（`|Tr(U_out† U_in)| / 2^n ≥ 1 - 1e-8`，且非虚拟物理线泄漏幅度 `≤ 1e-8`，限制子矩阵幺正误差 `≤ 1e-8`）。
  - 独立 verifier **不导入驱动模块**，从 `raw_circuits.jsonl` 独立重建电路并重算 `twoq/cx/total/depth` 与规范哈希，与 `raw_rows.csv` **2,432/2,432 行**逐一比对；行数必须精确等于 `2,432`（删行/重复行判失败）。
  - 输入参考酉 `U_in` 由 verifier **直接从原始钉住的 `data/*.qasm` 重新加载并做 NAM `opt=0` 预处理**计算（不信任驱动保存的输入）。
  - 对 **100%（2,280 个）routed 行**用 Qiskit `Operator` 做完整酉等价与泄漏检查（4 worker 进程池，`Operator` 任务进程不导入 `tzap`/`pytket`）；对 **100% 逻辑行**做逻辑酉重叠检查。
  - **复现级别（Level 3，原始输入独立重算）**：在另一个独立 worker 池中，从原始 `data/*.qasm` 重新执行 `tzap O1/O3`、`pytket FPO` 与 `Qiskit R`（主路由臂 `Qiskit_L3`、`tzapO1_then_R`、`tzapO3_then_R`、`pytketFPO_then_R`），覆盖全部 `19 电路 × 3 拓扑 × 5 seeds = 285` 组合 × 4 臂 = **1,140 个路由单元**；验证器重算的布局 `init_phys/fin_phys` 必须与 CSV 完全一致，并用**验证器自己重算的新鲜布局**再做一次酉等价检查（防止伪造 CSV 布局抵消错误），指标 `twoq/total/depth` 必须与 CSV 完全相等，重算的 `O1/O3/pytket` `pre_sha256` 也必须与 CSV 一致。同时独立重算 `f_adj` 特征并核对 `H_frag`/`L_frag` 分片名单与 lock 完全一致（见下：写入协议要求的特征复核在 verifier 中执行）。无 Level 4（异机/独立人类团队）验证，如实标注。
  - 独立 verifier 还用自己的代码独立重聚合 bootstrap 区间与 `P1–P4`/`Hb`/`H_main` 判定，要求与 `summary.json` 一致（数值误差 `< 1e-9`，字符串判定完全一致）。
- **破坏输入测试（负对照）**：verifier 在临时目录副本上做 5 类静态包破坏并断言全部被捕获（改 CSV `twoq`、删一行、改门角度不改哈希、改 `summary.json` 点估计、改 `lock_anchor` 哈希），外加 1 个纯酉 oracle 负对照（真实行干净版必须通过，在其末端物理线上追加 `rz(0.05)` 后必须被拒绝）。任一破坏未被捕获则 verifier 整体返回非零退出码且 `verifier_overall_pass = False`，主假说不得判 PASS。
- 验证报告字段 `independent_clean_session_red_team_completed`：在干净上下文红队实际完成前为 `false`；若完成独立红队，其结果另存于 `redteam_report.json` 并在叙事中如实合并（不篡改 `verifier_report.json` 原生成字节或标明重生成来源）。

## 7. 停止规则、偏差纪律与预算

- 若 `H_main` 为 `FALSIFIED` 或 `INCONCLUSIVE`：立即接受并报告该结论，`stop` 继续调分片/调阈值；不得在同批 19 个电路上改口径后仍称预注册。任何不可避免的代码崩溃修复或口径偏差均记入 `runs/e141_topology_superopt/DEVIATIONS.md`（D1、D2… 编号，写明发生时间、是否在确认性测量暴露前、旧结果是否保留），不得改写 `prereg_e141_lock.json` 原字节或 `prereg_e141_semantic_scope` 等历史 lock。
- 预算：单轮总墙钟 ≤120 分钟（开始约 2026-12-30 02:00:44 +0800，硬上限 04:00:44 +0800，目标 03:45 前收尾）；总 CPU worker ≤4（测量驱动单进程 `workers=1`，BLAS/OpenMP=1；验证器进程池 `max_workers=4`；红队若与测试并行运行需保证合并 worker ≤4，本轮安排红队与 `pytest -n 2` 串行执行以避免超额）。预计所有运行 <15 分钟，无需长时分片 checkpoint，但每次运行实时追加 `logs/run.log` 并保存原子写出的 JSON/CSV 文件。
- 数据纪律：`data/` 被钉住文件一律只读；所有新实验产物只写 `runs/e141_topology_superopt/`；`summary.json` 与 `verifier_report.json` 不含墙钟字段（固定键序、`allow_nan=False`），墙钟仅写 `logs/`；最后生成不含自身的 `MANIFEST.json`（相对路径 → SHA-256）。只做本地 `git commit`，绝不 push、不改 remote、不改写历史、不删 tag。
