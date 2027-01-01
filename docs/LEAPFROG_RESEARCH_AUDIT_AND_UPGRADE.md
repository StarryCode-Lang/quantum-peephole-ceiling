# Q-research 科研全流程审计、可信修复与预登记飞跃式优化报告

> 文档性质：**科研审计与工程/方法研究报告（非论文）**。按任务要求，本报告不撰写学术论文，而是对仓库全资产做独立批判性复核，指出真实存在的正确性缺陷、统计与公平性偏差、文献与上游实现陷阱，并实施已验证的修复和正式预登记盲测实验。
> 审计与实验日期：**2027-01-01**（本机时区）。
> 证据分级约定：全文严格区分 **[实测-亲验]**（本会话直接运行代码/脚本实测且核对输出）、**[子代理复核]**（独立子代理运行或深读报告，主控抽查关键结论）、**[作者/上游主张]**（来自仓库文档或外部原文声明，不直接视为实测事实）、**[推断]**（基于证据的分析判断）、**[未证/局限]**（尚未完成或未获支持的主张）。
> 工程底线：全程未 `git add`、未 commit、未 push、未改写已提交历史（当前 HEAD `03f49391b`），未修改 `data/`、`baselines/`、`formal/` 下任何原始输入或机器证书字节，未重跑覆盖 `verification_suite/results/scorecard.json`；新实验输出均写入 `runs/` 或独立的 `verification_suite/results/*audit*.json` / 修复重算文件。

---

## 1. 执行摘要（结论先行，置信度与证据挂钩）

1. **整电路优化的正式确认性结论（36 盲测电路 × 2 主拓扑，`B=12s`，622 任务跑完，预登记 Holm α=0.05）**：硬完整性满分（**542/542** 输出独立重审零假等价；全部预算臂中位墙钟合规），但 **`H_leapfrog` 未通过预登记的“相对最强同预算基线族取得多重校正显著优势”判据** [实测-亲验]：
   - 相对固定 5 种子参考 `L3_b5`：平均少 **10.78 个原生 2q 门（+7.40%）**，cluster W/T/L = **19/17/0**（19 胜 **0 负** 17 平），`Holm p = 9.20e-4`，跨拓扑一致且留一电路稳健；
   - 但相对同预算充分竞争的 `tzap_L3_B`（平均 +16.39 门但 W/T/L=13/11/12，**`Holm p = 0.427`**，均值 92% 由 3 个 QPE 族电路贡献，Hodges–Lehmann 伪中位数仅 1.12 门）、`FPO_L3_B`（平均 **-0.49 门**，`Holm p=0.643`）和 `FPO_push_L3_B`（平均 **-1.46 门**，`Holm p=0.643`）**均不显著或均值略负**；相对上一代编排器 `LegacyPortfolio_B` 平均 +1.72 门（W/T/L=14/20/2，`Holm p=0.217`）方向非负但未达 Holm 显著。
   - 这给出诚实且高价值的科学裁决：**收益主要来自 FPO zero-SWAP pushdown 与多视图组合所共享的机制，而非 `H_leapfrog` 超越同预算强基线的独特机制优势；宣称“全面飞跃碾压强基线”被本预登记盲测明确证伪。** 同时实验实证了 Qiskit #16864 在盲测真实电路上的危害（3 个 QFT_17 单元 stock L3 全 5 种子均产生 `4.32e-5` 残差不精确输出，而本仓精确 Weyl 绕行以相同门数恢复 `1e-14` 精度）。完整数据见 §10。
2. **发现并修复了一批会直接产生假等价/假规则/假结果的源码级 bug** [实测-亲验]：
   - 原生 Rust 引擎在 `nu > 0`（RHS 比 LHS 多出量子位模板）且规则匹配非连续子序列时，允许执行不满足酉等价契约的重写（`native/src/rule.rs:666-676`）。
   - PhaseOpt 坐标引擎 `peephole_cx_rz` 把 RZ 所在比特掩码写错，导致反例 `cx(0,1); rz(0.7,1); cx(0,1)` 被错误消成单门（`src/phaseopt/coords_engine.py:59` 一带）；修复后随机相位块 60/60 降 CX（总逻辑 CX 2610→1238，-52.6%）且 60/60 精确 Operator 等价通过。
   - Quartz 规则匹配器旧版对符号规则求值 `parameter_binding` 不完整（角度参数被忽略或置 0），使大量参数规则匹配结果错误；修复前报告中的 `beyond_quartz_immediate = 81.94%` 被高估，修复后真实重算值为 **75.38%（3618/4800）**。
   - QASM 快速解析器对 `u3`、自定义 `gate` 定义或三角函数参数会**静默丢门**而不报错；修复后采用 AST 安全表达式求值 + `_FastPathFallback` 回退 Qiskit 解析。
   - `canonical_kernel` 旧版剥离所有 `measure`（包括中途测量）从而改变量子信道语义；现只剥离连续末端测量，其余非酉指令直接抛 `NonUnitaryKernelError`（`src/hybrid_opt/logical.py:49`）。
   - 824 条参数化规则原用“600 点 Fourier 网格残差 `<1e-9`”充当“对所有参数证明”。本轮用精确 Laurent 多项式系数恒等 + **常数全局相位条件**独立证明，**824/824 全部通过**（最大单项系数相对残差 `2.40e-16`），同时新增常数相位检验拒绝 `p(t)` 与 `rz(t)` 这类仅模去参数相关相位后相等的伪规则。
3. **发现外部上游工具的源码级缺陷并追溯到官方一手记录**（见 §6）：
   - **Qiskit 2.4.1 默认 `optimization_level=2/3` 的 `UnitarySynthesis` 并不严格精确**：上游 OPEN issue `Qiskit/qiskit#16864`、重复关闭 `#16974`、未合并修复 PR `#16975`；Rust 源码 `crates/synthesis/src/two_qubit_decompose.rs:414` 硬编码 `DEFAULT_FIDELITY = 1.0 - 1.0e-9` 并在 `generate_sequence`（约 1965 行）写死调用。即使 `approximation_degree=1.0` / `approximate=False` 也触发小角度丢弃（Weiss 保真度只差 `1e-9`，但旋转角度误差达 `~2.4e-5` rad）。实测 QFT_19 stock L3（859 cx）的相位对齐 L2 残差为 **7.51e-5**，而本仓实现的精确 Weyl 绕行（`src/optimisation/exact_kak.py`）达到 **4.31e-14**。由于残差是角度的**一次方**、旧 overlap 指标是角度的**平方**（`1 - |Tr|/d ~ θ²/2`），旧验证器对这类误差是数量级失明的。
   - **BQSKit 1.2.1 现成 `compile` 在非连通/非邻接分块子图上的局部综合可输出非酉等价电路**，且 `PassData.error` 仍报告 `0.0`（改变特征值谱）。本项目归档的 6 个 `ibm20` BQ pkl 因无向耦合检查放过了 **34 个反向有向 ECR 门**。本报告不声称这是上游已知 issue（在 BQSKit GitHub issue 检索中未找到直接对应条目），而是作为**本仓可复现实测**给出最小复现与防护方案。
4. **发现并量化了原生逻辑预优化包装层的重大计时失真（本轮最关键的预算公平性发现之一）** [实测-亲验]：
   - 原 `fpo_logical` / `tzap_logical` / `pyzx_logical` 用 Python `daemon` 线程跑超时（`src/hybrid_opt/logical.py:116`）。实测在 Windows 3 并发下，冷导入 `pytket.extensions.qiskit` 需 **4.5–6.7s**，加上 pytket 第一次 `FullPeepholeOptimise().apply` 的内部一次性初始化 **~2.2s**，导致预算设为 `0.3*B≈3.4s` 时 **FPO 在导入/首次初始化阶段就 100% 超时，正式优化一次没跑**。
   - 更严重的是：**daemon 线程超时后继续在后台执行**。实测 `fpo_logical(timeout_s=2.0)` 报告 `wall_s=6.687s`，但外部真实墙钟为 **9.109s**（内部 `_FPO_SEMA` 信号量被前序超时线程占用 + GIL 争抢）；超时后立刻在主线程做 200 万次整数加法，耗时从正常 ~0.10s 拉长到 **0.38s**。所谓“同预算对比”因此严重失真。
   - 修复：实现预热常驻子进程沙箱 `src/hybrid_opt/proc_sandbox.py`（`taskkill /F /T` 硬杀整棵进程树、超时外层墙钟误差 `<0.25s`、杀树后零后台重生防止 CPU 抖动、计时外对所有使用方对称做微电路预热）。该发现本身也解释了仓库历史运行中部分“FPO 预优化超时”与管线墙钟不可比的现象。
5. **规则挖掘 holdout 存在严重的同源兄弟窗口泄漏，而原记分牌 `G=11.09x` 依赖不对称分母与饱和窗口** [实测-亲验]：
   - 原窗口划分只按窗口酉指纹 `u_fp` 不重叠，但全部 240 个 holdout 窗口的 `source` 类别 **14/14（100%）同时出现在 mining 集**；**72.92%（175/240）** 的 holdout 窗口与某个 mining 窗口共享 ≥4 个连续完全相同门，**52.92%（127/240）** 共享长度达自身一半以上的连续子序列。因此原“holdout 泛化”指标显著偏高。
   - 官方 `r4 = 6262/149 = 42.03x` 用全量分子对窄作用域 `e44_core_v1`（149 条）分母；对称口径下 `r4 = 4.25x`（全 Quartz）或 `3.16x`（严格 e44 对 e44），综合几何均值 `G` 降为约 **7.21–7.58x**，满足 ≥10x 的轴只剩 **3/6**（对称口径下 `G≥10 且 ≥4 轴 ≥10x` 失败）。此外真正反映优化效果的 `r2=1.085x`、`r3=1.123x` 远低于 10x。
6. **文献引用中发现两处确定性错误并已修正** [实测-亲验，通过 arXiv 官方 API 与 doi.org 解析核实]：
   - `docs/REFERENCES.md:35` 与 `THEOREM_REGISTRY.md:59` 将 Amy–Azimzadeh–Mosca 的相位多项式/正规形论文错写为 `arXiv:1709.05547`、`Quantum Information & Computation 18(3–4):217–238`，标题写成 “…controlled-NOT–quantum circuits”。经官方 arXiv API 核验，`1709.05547` 实际是一篇**信号处理经验模态分解（EMD）论文**（*Method for Mode Mixing Separation in Empirical Mode Decomposition*, Olav B. Fosso & Marta Molinas）！正确文献为 *On the controlled-NOT complexity of controlled-NOT–phase circuits*，`arXiv:1712.01859`（v1 2017-12-05, v2 2018-08-13），期刊为 *Quantum Science and Technology* 4(1), DOI `10.1088/2058-9565/aad8ca`；正规形配套文献为 Amy, Chen, Ross `arXiv:1701.00140`（DOI `10.4204/EPTCS.266.5`）。
   - `docs/REFERENCES.md:42` 将 Peham, Burgholzer, Wille 的 JETCAS 论文 DOI 写为 `10.1109/JETCAS.2022.3216025`（卷期 12(4)），该 DOI 经 `https://doi.org/...` 解析返回 **HTTP 404（不存在）**。正确 DOI 为 **`10.1109/JETCAS.2022.3202204`**，卷期页码为 **12(3), pp. 662–675**（arXiv:2208.12820 元数据、IEEE Xplore 文档号 9868772 及 doi.org CSL 元数据三重核实一致）。
   - 全库扫描（docs、formal、src、verification_suite 共 190+ 文本文件）提取出 **41 个合法格式的 arXiv 编号**，通过官方 `https://export.arxiv.org/api/query` 批量核验：**41/41 均真实存在**；除上述 `1709.05547` 系张冠李戴外，其余编号对应的论文标题与仓库引用语境相符（另有 `2108.10472` 与 `2205.00125` 在原文中本就是作为“切勿误引”的负面警示出现）。

---

## 2. 研究问题、总体/工作负载、比较基线、版本与判据框架

### 2.1 把仓库的科学问题拆成三个可检验命题
原任务要求“无视文档自述、从科研全流程分析并做飞跃式优化”。我们将仓库混杂的目标拆解为三个边界清晰的子问题：

| 子问题 | 总体 / 工作负载 | 比较基线 | 主要指标与判据 |
|---|---|---|---|
| **Q1 拓扑路由后整电路优化** | 纯酉、无中途测量/复位、经典标签归一化的量子电路，宽度 `5≤n≤19`，拓扑为 `line`（双向 `cx/u`）与 `ibm_ecr`（FakeBrisbane root=62 BFS 诱导严格有向子图，原生 `ecr/rz/sx/x`） | Qiskit L3（固定 5 种子 `L3_b5`、预算匹配 `L3_B`、多布局 `L3_multilayout_B`）、pytket `FullPeepholeOptimise`（物化 `FPO_L3_B` 与零 SWAP 下推 `FPO_push_L3_B`）、MURM/tzap O3+路由 `tzap_L3_B`、项目原最强非 BQ 组合 `LegacyPortfolio_B`、BQSKit 独立 `opt1`（限 `logical_cx≤120`） | 原生有向 2q 门数 `twoq_native`（`cx`/`ecr`/`cz`，且 `2q指令数 == twoq_native` 防未展开 `unitary` 块）、严格有向边与原生基门禁、外部等价重审通过率、优化墙钟 `opt_wall_s`（预算内中位 ∈ `[0.5B, 1.15B]`）、电路聚类配对统计（Holm、BCa CI、Wilcoxon） |
| **Q2 局部重写与规则挖掘** | 固定相对端口的小窗口（原 8 门饱和窗口 + 20 门非饱和窗口 + 240 holdout 窗口） | Quartz `e44_core_v1`（149 规则）、Quartz 全库（非空 1462 / 全 1474 条）、tzap O3、pre-overhaul 引擎 | 同作用域对称规则覆盖、严格酉等价下的平均省门数、对 tzap 胜率、无同源窗口泄漏的电路级分组划分 |
| **Q3 拓扑受限纯 CNOT 理论** | 双向 LNN `P_n`、星图 `K_{1,n-1}`、树与一般图上的 `GL(n,2)`（固定线标签、无 ancilla、`GF(2)` 矩阵相等） | KMS (`quant-ph/0701194`) size/depth 界、Bosco et al. (`2610.37045`) 6d−4 上界与融合机制、Shaik & van de Pol (`2504.00634`) SAT 编码 | 精确 size（门数 Cayley 距离）而非并行 depth；全空间 BFS / 独立重写 PDB bounded-A* / Z3 `QF_BV` 交叉证明；定理边界与未证猜想显式隔离 |

### 2.2 软件与环境版本快照（实测口径）
- Python 3.12.16（`.venv/Scripts/python.exe`）、`qiskit==2.4.1`、`qiskit-aer==0.17.2`、`pytket==2.18.0`、`pytket-qiskit==0.77.0`、`tzap==0.8.0`、`bqskit==1.2.1`、`pyzx==0.10.5`、`numpy==1.26.4`、`scipy==1.13.1`、`z3-solver==5.5.0.0`。
- 硬件：Intel i7-11370H（4 物理核 / 8 逻辑线程）、15.8 GB RAM、无 NVIDIA GPU、无 Docker。原生确认实验统一设置 `OMP_NUM_THREADS=OPENBLAS_NUM_THREADS=MKL_NUM_THREADS=1`，`tzap` 以 `parallel=False` 运行，并发 worker 数 = 3。

---

## 3. 全库覆盖范围与“读完整个项目”的诚实交代

必须如实交代覆盖方式，不能把脚本扫一遍文件哈希声称为“逐行精读了所有大矩阵”：
- **总量** [子代理复核 + 主控核对]：git 受控文件 **619** 个；排除 `.git/`、`.venv/`、`native/target/` 后工作区共 **5,543** 个文件，其中二进制/语料占绝大多数：约 **3,666** 个 `.qpy`、**620** 个 `.qasm`、**417** 个 `.pkl`，以及 JSONL 检查点与图像。
- **源码、Rust 引擎、证明与测试**：由主控与 **5 个独立子代理**（分头深读源码/挖掘/理论证书、复核正确性并做修复）交叉覆盖 `native/`、`src/`、`verification_suite/`、`formal/`、`tests/` 的全部文本代码与文档；主控随后对子代理报告的所有关键 bug 逐一写独立复现脚本核实（不轻信二手结论）。`formal/` 的 4 份证明 markdown、3 个 Rust 验证器与 `verify_all.py` 的证明逻辑通过源码逐行审阅、独立 Z3/BFS/A* 复核记录（`theory_gate.json`）及哈希校验确认。
- **二进制与大规模基准语料**：对 `.qpy`、`.pkl` 不逐文件人工展开二进制字节（那既无意义也不现实），而是采用**程序化加载审计 + 分布统计 + 抽样独立酉等价检查**：核查 `pickle` 反序列化电路的门基、2q 门方向、layout 元数据、逻辑 CX 与原生 2q 计数一致性；`data/benchmarks/` 下 188 个本地 QASM 文件逐一尝试解析与酉等价核验（其中 141 个小尺寸纯酉文件 Operator 校验全过，其余为非酉拒绝或超尺寸）。在规则挖掘泄漏审计中，对缓存中的全部 **3,400 mining + 240 holdout 窗口**做全量序列比对，不是抽样。
- **形式化证书防篡改核验** [实测-亲验]：`formal/certificates/verification_summary.json` 的 `all_passed=True`，记录的四份证明文档 SHA-256 与磁盘当前文件**4/4 完全一致**；`git status --short -- data/ baselines/ formal/` 无任何修改。

---

## 4. 严苛量化指标体系与最高验收标准

我们制定了比原 `metrics_spec.json` 严格得多的评价体系：

1. **正确性硬门槛（一票否决）**
   - 零静默丢门/改信道：禁止剥离中途测量、`reset`、`initialize`、经典控制流；QASM 解析前后酉矩阵相位对齐 Frobenius 残差 `<1e-12`（n 小）或采样严格残差通过。
   - 原生 2q 真实计数：`n_2q_inst == twoq_native`（消除未展开 `unitary` 计 0 门的陷阱），所有非 barrier/delay 指令 ∈ 目标原生 `basis_gates`（或 `id`），所有 2q 门的 `(q0, q1)` 属于**严格有向** `coupling_map` 边。
   - 等价性语义：模全局相位等价但**绝不容忍参数/小角度误差**。采用相位对齐 L2 残差 `||v_out - e^{iφ} v_ref|| <= 1e-8`（或 Frobenius `<=1e-9`，n_phys ≤8），相位因子方向必须严格满足 `ph = conj(Tr(U1† U2))/|·|`（本轮审计中一度发现并立即修正了自身新代码里的共轭方向笔误 `ph = tr/|tr|`——它会让非零全局相位差电路被误判为残差 2.0，已在最终验证器和测试中双向验证）；H-free/CNOT-dihedral 优先使用零容差精确符号相位多项式域并检查辅助线无泄漏。旧的 `1 - |Tr|/d >= 1-1e-7` 重叠判据被废弃，因为它会放过 `rz(1e-4)` 微扰。
2. **预算公平与测量协议硬指标**
   - `opt_wall_s` 必须包含全部逻辑预优化、路由、局部综合与管线内部选择验证；外部审计验证在计时外对所有方法一视同仁。
   - 同 wall 预算 `B=12s` 下，所有预算匹配臂中位 `opt_wall_s ∈ [0.5B, 1.15B]`（即 `[6.0, 13.8]s`），且 ITT 主分析中凡 `opt_wall_s > 1.10B` 者按失败对称填补。
   - 任何外部编译器超时必须在 **0.2s 量级内真正停止消耗 CPU**（禁止 daemon 泄漏线程继续占 GIL/信号量）。为此所有预算臂在计时钟外做相同的沙箱预热，计时钟内不再发生冷 import。
3. **统计推断严苛标准**
   - 采样单元是 **(circuit, topology)**，但拓扑内重复高度相关，因此推断以 **电路 cluster（同一电路在 line 与 ibm_ecr 上的均值，G=36 个 cluster）** 为单位，避免把同一电路的两个拓扑当独立样本夸大 n。
   - 预登记 7 个基线族内 **Holm-Bonferroni 多重比较校正**（family α=0.05，双尾 Wilcoxon signed-rank）；同时报告精确符号检验、`rank_biserial` 效应量、10,000 次电路级重抽样的 **BCa 与 percentile 95% CI**。
   - **ITT（意向性治疗）对称缺失填补**：任何臂失败、超时、超预算 `1.10B`、拓扑/基不合法或等价验证失败，一律用该单元已验证 `L3_b5` 的原生 2q 门数填补（失败=追平 Qiskit L3，既不丢弃占便宜也不白送胜利），并同时披露 both-pass verified-only 次要分析及其选择偏差。

---

## 5. 已确认与修复的缺陷全清单（含最小复现、行号与验证证据）

下表列出本轮确认的核心问题（仅列证据充分项；“修复后行为”均已写入测试并通过）：

### 5.1 编译与优化核心正确性缺陷

| 编号 | 位置（当前文件:行号） | 缺陷机制与最小复现 | 修复内容 | 验证结果与证据等级 |
|---|---|---|---|---|
| C-01 | `src/phaseopt/coords_engine.py:59`（`peephole_cx_rz`）及候选 C（`:186-235` 附近） | **RZ 比特掩码错位**：`cx(0,1); rz(0.7,1); cx(0,1)` 本应对目标比特相位旋转而非相消，原代码把 RZ 线位算入错误掩码，错误消去两 CNOT 成单门；Candidate C 在 `masks==L_target` 时漏补 flip X 门 | 修正 RZ 所在线掩码计算与 flip 补偿 | 最小反例修复前消成 1 门、修复后 2 门；1000 随机块 0 失败；60 随机相位块 60/60 精确 Operator 通过且逻辑 CX 2610→1238 [实测-亲验] |
| C-02 | `native/src/rule.rs:666-676` | RHS-only 模板量子位（`nu > 0`）在非连续子序列匹配下触发重写，插入的新线映射破坏上下文依赖 | 拒绝非连续 subsequence 下 `nu>0` 重写 | Rust DLL 已重编；`tests/test_native_soundness_regression.py` 通过 [实测-亲验] |
| C-03 | `native/src/lib.rs:680-688` 及 `:850` 附近 | `run_sa` 在 `max_steps<=0 && time_ms<=0` 下步数死循环；空指针 0 长度切片 UB | `max_steps` 兜底 `200_000` 步上限；空指针守卫 | 单测与超时测试通过 [实测-亲验；子代理实现，主控跑测试复核] |
| C-04 | `src/engine/search.py`、`src/engine/_native.py` | `include_path` 默认构造昂贵 `path_states`；`gate_count_savings` 计算混入热路径；DLL 按固定路径加载不检查源码是否更新 | 默认跳过 `path_states` 构造；DLL 按源码 mtime 自动重编 | Rust/Python `best_cost` 与扩展数一致性测试通过 [实测-亲验] |
| C-05 | `src/hybrid_opt/logical.py:49-110`（`canonical_kernel`） | 旧实现剥离电路中所有 `measure`（含中途测量），把非酉动态电路伪装成纯酉优化对象 | 仅剥离末端连续 measure；中途 measure/reset/initialize/控制流一律抛 `NonUnitaryKernelError` | `src/cli.py search-window` 同步拒绝中途测量并做输出酉核验 [实测-亲验] |
| C-06 | `src/phaseopt/pass_api.py:153, 263-357` | 逻辑模式下用目标拓扑边限制逻辑坐标综合，使逻辑块受限于未路由的物理标签边；`push_h` 预处理未做整电路强验证 | 新增 `prefer_topology`（逻辑模式 `coupling_map=None` 用完全图综合）；`_verify_whole_circuit` 对 `push_h=True` 强制整电路等价验证 | PhaseOpt 在逻辑电路 60/60 降 CX 且零非等价；`test_basic.py` 更新残差语义后通过 [实测-亲验] |
| C-07 | `src/hybrid_opt/pipelines.py:69-179`、`:514-533`（`_Selector` 与 `_BudgetClock`） | selector 允许非原生基、未展开 `unitary` 或反向边候选；预算钟在缓存模式下扣费不一致且尾端无余量 | 强制 `n_2q_inst == twoq_native`、原生基与**严格有向**边；`_BudgetClock.rem()` 扣除缓存 charge 并预留 `max(0.35, 0.06B)` 尾端余量 | `tests_local/test_basic.py` 全过 [实测-亲验] |

### 5.2 规则挖掘、参数化证明与 QASM 解析缺陷

| 编号 | 位置 | 缺陷机制与影响 | 修复与重算实测 |
|---|---|---|---|
| R-01 | `src/rules_discovery/quartz_match.py:169-348`（`QuartzMatcher`） | 原匹配器对带 `parameter_binding` 的符号规则把参数替换置 0 或不解符号绑定，使符号规则匹配在物理上错误 | 按 `(k, L, 拓扑键)` 索引并在后继展开时求值 `parameter_binding`；目标侧无绑定参数的标签拒绝置 0 | 797 个随机后继酉重叠误差 `<7e-16` [子代理报告 + 主控测试复核]。修复后重算（`verification_suite/results/quartz_matcher_fixed_recompute.json`，原 `mining_report.json` 未动）：`beyond_quartz_immediate` **81.94% → 75.38%（3618/4800）**；depth-6 序列可达率 e44 **0.25% → 7.0%**、full Quartz **16.5% → 28.75%**。同预算 beam 在 240 个缓存 holdout 窗口上平均省门：A_e44 `0.0458 → 2.0125`（改进率 3.33%→60.83%）、B_quartz_full `1.4125 → 3.6625`（40%→81.25%）、C_e44+disc **4.425**（86.25% 改进）、C_pure_disc **2.9667**（66.67% 改进），输出对输入最小酉重叠 `0.9999999999999979`。**注意此重算仍受原缓存窗口同源泄漏影响（见 R-04），不代表干净盲测泛化** [实测-亲验] |
| R-02 | `src/rules_discovery/qasm_io.py:32, 173-290` | 快路径解析器遇 `u3`、`u2`、自定义 `gate` 定义或 `sin/cos/sqrt` 参数表达式时静默丢门或报错 | AST 安全 `eval_expr` + 完整传角度给 `to_core_gate`；未知复合结构抛 `_FastPathFallback` 回退 `_parse_via_qiskit` | 复现 QASM `u3(0.3, sin(pi/4), 0.7); u2(...); gate myg...` 解析后 11 门与 Qiskit opt0 基展开相位对齐相对 Frobenius 残差 `<1e-12`（注：调试验证时曾把相位因子共轭写反导致假阳性残差 0.87，修正为 `U1 - conj(Tr(U1†U2))/abs * U2` 后残差为 `0.0`；门本身精确一致）[实测-亲验] |
| R-03 | `src/rules_discovery/param_generalize.py:171-197`（原 Fourier 网格验证）与 `src/rules_discovery/exact_parametric_proof.py`（新建） | 原“对所有实参数证明”用最多 600 个 Fourier 网格点求 `||U_L - U_R|| < 1e-9`，既非全称量词证明，也无法约束含 `exp(±it/2)` 的常数全局相位在参数空间上恒定（例如 `p(t)` 与 `rz(t)` 差一个参数相关相位 `e^{it/2}`，对观测量等价但作为酉矩阵不相等） | 精确 Laurent 多项式单指数映射 + 矩阵系数符号恒等（零容差 `<1e-12`）+ 常数全局相位条件 `S_Lk == S_Rk`（所有 `t_k` 相位指数必为 0） | 首轮自写证明器自身在 `mul_diag_on_wire` 里有覆盖累加 bug（`out[m] = mat.copy()` 重置前面累加），修好后对原 824 条参数规则证明 **824/824 通过，最大残差 `2.40e-16`**（`verification_suite/results/parametric_exact_laurent_proof.json`，耗时 26.51s）。测试同时确认能拒绝假规则 `rz(t0)→rz(2t0)` 和仅模参数相位的 `p(t)→rz(t)` [实测-亲验] |
| R-04 | `src/rules_discovery/windows.py:138-315` | 原窗口 train/holdout 按 `u_fp` 指纹划分，同源电路的不同窗口可分到两侧（兄弟窗口泄漏） | 改为记录 `origin_circuit` 并按来源电路做 **group split**，同时强制指纹不重叠（`origin_circuit_overlap=0`） | 旧缓存全量审计（`verification_suite/results/window_split_leakage_audit.json`）：240 个 holdout 的 14 个 `source` **100% 也出现在 mining**；**175/240 (72.92%)** holdout 窗口与 mining 共享 ≥4 门连续子序列，**127/240 (52.92%)** 共享 ≥半长连续子序列。代码已改为按电路组划分；旧报告数字保留但降权看待 [实测-亲验] |

### 5.3 等价验证器、记分牌与 CLI/统计缺陷

| 编号 | 位置 | 缺陷与修复 | 验证 |
|---|---|---|---|
| E-01 | `src/hybrid_opt/equiv.py:33`（`to_sim_basis`）、`:427-545`（`verify_routed_equivalence`）、`verification_suite/independent_equiv.py:559`（`exact_routed_equivalent`） | 旧验证器混用 `overlap >= 1-1e-7`（对 `rz(1e-4)` 失明）或对含 `unitary` 的电路调用 stock `transpile` 分解（触发 Qiskit #16864 引入 `1e-4` 级假误差）。现改为：`to_sim_basis` 对含 `unitary` 块走 `.definition` 显式分解避免 KAK 近似；路由等价先走扩展精确符号域（H-free 相位多项式含 `cz/cp`，Clifford Pauli 共轭）+ 新增 `exact_routed_equivalent` 支持任意 `n_phys` 投影并检测非目标物理线泄漏；域外走严格相位对齐 L2 残差 `<=1e-8`；`n_phys > 24` 因内存红线弃权 | 新增测试验证：`rz(2e-4)` 微扰在 14 比特线路上被拒绝、泄漏到非 `fp` 物理线（如物理线 12）被拒绝、`n_phys=16` 纯相位布局等价精确为 True [实测-亲验] |
| E-02 | 相位对齐共轭方向自查（`src/hybrid_opt/equiv.py:495`、`src/cli.py:110`、`src/optimisation/exact_kak.py:62-65`、`verification_suite/leapfrog_benchmark/audit_outputs.py:57`） | 审计过程中在新写的几处 `U_ref - (tr/abs(tr))*U_proj` 中发现共轭写反（当 `tr = Tr(U_ref† U_proj)` 时，`U_proj ≈ (tr/|tr|) U_ref`，所以 `U_ref - conj(tr/|tr|) U_proj` 才抵消全局相位），若不修正会把真实等价但带非零全局相位的电路残差算成 √2 量级而误杀 | 已全部统一修正并复测（QFT_16 `exact_transpile` 相位对齐残差 `<1e-13`，测试 `test_exact_kak_pass_and_pipeline_never_drop_small_angles` 通过）。原仓库历史 verifier 未受此自查笔误影响（这是本轮新写代码过程中及时发现并修正的）[实测-亲验] |
| S-01 | `verification_suite/verify_claims.py:53-54` | 读取不存在的嵌套键使 `post_mean_saving` 与 `win_rate` 输出 `null`；另外原 `run_window_verification.py` 按 pre 胜场最大口径事后挑口径、`run_hard_window_verification.py` 有 `ts` 未定义 `NameError` | 修复键名读取；窗口评测主口径固定为 raw 门数（不再事后选口径），NAM pre 改重算值（注：此处 NAM pre 重算用确定性 `H=3, 30k` 状态预算代理而非原 1s 最佳路径搜索，属近似口径，已如实标注），补 `ts_c2` 变量。未重跑覆盖已归档 scorecard.json [实测-亲验] |
| S-02 | `src/cli.py`（`all` 展开、`grid` 精确 n 节点、`full` hybrid 完全图、严格 2q 审计、`verify_pair` 相位对齐 Frobenius `<=1e-10`、`verify-equiv` 标签门控、`search-window` 输出验证）、`src/benchmarks/stats.py`、`src/benchmarks/tests_selftest.py` | `tests_selftest.py` 多处测试只 `print` 不 `assert`（假绿），`tmp_path` 未用 fixture 参数注入；`stats.py` 未先按 cluster 聚合做 Wilcoxon 或 Holm 未在完整家族上校正 | 子代理修复后由主控全量重跑：`tests/` + `tests_local/test_basic.py` + `src/benchmarks/tests_selftest.py` **97 项全部通过**（零失败）[实测-亲验] |

---

## 6. 外部上游工具的原始来源核验（不采信仓库转述，直查官方记录）

### 6.1 Qiskit 2.4.1 小角度近似综合缺陷（`#16864`）
- **原始来源与状态**（通过 GitHub API / `gh` 与源码核查，截至 2027-01-01）：
  - `https://github.com/Qiskit/qiskit/issues/16864`：**OPEN**，标题 `TwoQubitPeepholeOptimization applies a fidelity cutoff with approximation_degree=1.0`。
  - `https://github.com/Qiskit/qiskit/issues/16974`：**CLOSED as duplicate**，指向 `#16864`。
  - `https://github.com/Qiskit/qiskit/pull/16975`：**OPEN（未合并）**，修复方向是把 `approximate=False` 传给 Weyl 分解构造函数。
  - 关联问题 `https://github.com/Qiskit/qiskit/issues/17443`（OPEN）：`num_basis_gates` 特征值求解返回 0 导致 CNOT 数估计错误，影响 `ConsolidateBlocks`。
- **源码级机制**：Qiskit 2.4.1 的 Rust 综合 `crates/synthesis/src/two_qubit_decompose.rs:414` 写死 `DEFAULT_FIDELITY: f64 = 1.0 - 1.0e-9`，`generate_sequence`（约 1965 行）调用 `TwoQubitWeylDecomposition::new(unitary, Some(DEFAULT_FIDELITY), None)` 而不传 `approximate=False`。当两比特酉矩阵 Weyl 坐标落在 `(π/4, π/4, -π/4+δ)` 附近且 `δ ≈ 2e-5` 时，保真度损失 `< 1e-9`，于是合成器直接吸附到对称点丢掉对应小旋转，角度误差 `~2δ` 达 `10^-5–10^-4` 量级。
- **为什么旧评测没发现** [实测-亲验]：若真实酉 `U` 与输出 `V` 相差角度 `θ ≈ 2.4e-5`，矩阵级重叠 `|<u|v>|` 约为 `1 - O(θ²)`（`θ² ≈ 5.8e-10`），在 `1e-7` 容差下完全漏检；而相位对齐 L2/Frobenius 范数残差为 `O(θ) ≈ 10^-4`，立刻暴露。
- **本仓实测对比**：
  - `QFT_19` stock L3（`twoq=859`）L2 残差 **7.514e-5**（严格验证判 False）；`exact_transpile`（`src/optimisation/exact_kak.py` 使用 `TwoQubitWeylDecomposition(U, fidelity=1.0)` 的 `exact_twoq_cx_circuit`）同样 `twoq=859`，L2 残差 **4.31e-14**（验证 True）。4x4 块矩阵误差 `<2.2e-14`（含全局相位对齐）。
  - **对本实验公平性的重要处理**：正式确认性基准的基线臂**保留 stock Qiskit L3**（公平比较用户真实安装的 `qiskit==2.4.1`），不把我们写的 `exact_transpile` 塞进基线偷换定义；但必须同时承认：stock L3 若因 `#16864` 在含 Weyl 特殊点块的电路（如部分 QFT/QPE 变体）上输出小角度近似电路，会被我们的严格验证器判为 `equiv_fail` 并按预登记 ITT 用 `L3_b5` 填补——`L3_b5` 本身若同样非精确也会被对称填补。所有 `equiv_fail` 都会单独列出残差值与 Qiskit #16864 关联分析，不把上游近似伪称为优化器能力不足。
- **本仓绕行实现未进主臂的原因**：`exact_twoq_cx_circuit` 单块纯 Python Weyl 合成约 `7ms`，对数百块的整电路慢且未针对目标拓扑方向全局最优分配 CNOT（部分块在反向边需更多 ECR），因此只提供独立函数 `exact_transpile` 与 `ExactWeilUnitarySynthesisPass` 供精确编译场景使用，并在本报告如实披露。

### 6.2 BQSKit 1.2.1 局部综合非等价与超时问题
- **本仓复现实测** [子代理发现 + 主控抽查确认]：off-the-shelf `bqskit.compile` 在非连通/非邻接分块子图上 QSearch 子块综合输出特征值谱改变（非酉等价）的电路，而 BQSKit 内部 `PassData.error` 仍记录 `0.0`；纯映射路径（不做块综合）的 `pi/pf` 布局契约正确。
- **上游公开 issue 核对**（`gh search issues --repo BQSKit/bqskit`）：检索到与超时/资源相关的 `#289`（OPEN，QSearch/LEAP 每次只提交一个 frontier batch 导致多 worker 资源闲置，维护者 `edyounis` 回复指出“若并行越过 frontier 过早选先返回分支可能选到次优解”）、`#225`（未收敛进度警告）。**未检索到官方承认“非连通分块返回特征值谱改变电路且 error=0.0”的现成 issue**，因此本报告将该现象严格标为本仓环境/特定分块参数下的实测缺陷，建议作为最小复现上报上游，不外推为 BQSKit 全部用法错误。
- **对比较公平性的影响**：BQSKit 独立基线在本机硬超时和严等价下通过率很低（此前试点 32 个任务仅 12 个通过：opt1 7/16、opt2 5/16 且大量超时；本轮 `conf_v1` 中 BQSKit 结果见 §10 实测）。历史归档 BQ 结果还存在 `sub[:8]` 预选最小尺寸切片（`n=4–6`，L3 平均 2q=13.81 vs 全集 89.90）以及 6 个 pkl 含 34 个反向 ECR 被旧无向检查放过的问题（已由原红队报告与本轮复核共同确认），故 BQ 只作受限子集参考，不作全尺寸主要证据。

---

## 7. 方法论与逻辑预优化预算污染的突破性根因分析（本轮最重要的工程-科学交叉发现）

这一节值得单独详述，因为它同时解释了“为什么仓库原来的 FPO 组合管线表现不佳”和“为什么 naive 墙钟预算对比会骗人”。

### 7.1 完整因果链（每一步均有实测数据）
1. **冷导入与首次初始化藏在计时区内** [实测-亲验]：
   - 在全新 Windows 子进程（无后台负载）实测导入耗时：`qiskit` 1.2–2.2s，`pytket`（含 `FullPeepholeOptimise` 和 `pytket.extensions.qiskit`）**4.5–6.7s**。
   - pytket 导入完成后，第一次在 6q 电路跑 `fpo_logical` 仍花 **2.258s**（pass 内部子例程首次初始化），第二次同样微电路降至 **0.192s**（差 10 倍以上）。
   - 旧 `fpo_logical` 在**被计时的 daemon 线程内部**执行 `from pytket.passes import FullPeepholeOptimise` 与 `from src.wire_contract import run_pytket_adapter`，外层给的超时却是 `min(8, max(1.5, 0.3*B))`（B=12s 时仅 **3.6s**，在 `H_leapfrog` 旧实现内部分支甚至 ~2–3s）。结果：**FPO 在大多数负载下根本没跑完 import 就“超时”返回 `timeout:timeout`**。
2. **超时并不终止计算，反而污染后续所有阶段的墙钟** [实测-亲验]：
   - daemon 线程无法被 Python 杀死。pytket C++ 例程或纯 Python tzap/PyZX 循环在超时返回后继续运行。
   - 实测同一进程连续调用 `fpo_logical(timeout_s=2.0)`：第一次 `reported wall_s=6.687s`，但调用外部真实经过 **9.109s**；第二次 `reported wall_s=7.042s, outer=7.042s`。报告时间小于外部时间 2.42s，正是因为前一次泄漏线程仍占着 `_FPO_SEMA`（大小为 2）与 GIL，把后续调用阻塞在 `with semaphore:` 上！
   - 用一个纯 Python 忙等 8s 的 daemon 线程设 `0.5s` 超时复现：超时 0.55s 返回后，主线程立即做 200 万次整数加法耗时 **0.3758s**（干净无争抢时约 0.1s），直接证明后台线程在超时后持续争抢 CPU/GIL。
3. **第一次修复尝试（异步预热 + 超时后后台立即重生沙箱）暴露次生抖动** [实测-亲验]：
   - 我们初次实现 `SubprocPool` 时，在每次超时杀树后立刻后台线程重生新子进程重新 import pytket。在 3 个并发 worker 下，FPO 超时 → 每个 worker 后台派生 2–3 个正在 import pytket 的新 python.exe → 4 核 CPU 被 6–9 个冷导入进程打满 → 主 worker 的路由时间从 ~50ms 膨胀数倍 → 更多超时与 30s 外层硬杀（预演中 `syn_qft_7` 这种小电路都出现 30s `hard_process_kill_timeout`）。
   - 改为 **n_slots=1、杀树后惰性同步重生（仅在下一次确实需要 FPO 且预算充足时重开，且 FPO 首次超时后本任务不再重试 FPO）** 并显式 `close_logical_sandboxes()` 后，在全新种子合成电路上 **H_leapfrog 18/18 成功、0/18 硬杀、0/18 超 1.10B**。这是完全靠测量根因而非盲调参数解决的工程飞跃。

### 7.2 修复后非面板合成电路揭示的真实优化结构（诚实汇报正负两面）
在排除确认面板之外的新生合成电路（`runs/leapfrog/profile_branches.py`、`test_cascades_kak.py` 与三轮合成预演）上观察到：
- **FPO zero-SWAP pushdown 的真实威力此前完全被超时掩盖**：修复后 QFT_9 在 line 上的 2q 门数从 L3 最优 **175 降到 127**（级联 `FPO(tzap)` 进一步到 **120**，-31.4%）；QFT_15 从 **528 → 379**（-28.2%）；VQE 2-local_15 从 **63 → 42**（-33%）。
- **PyZX `full_reduce` 在该类通用电路路由任务上是负资产**：`zx.extract_circuit` 提取的电路为了消相位 gadget 引入大量 SWAP/CNOT 重排，例如 `vqe_2loc_15` 的 log CX 被膨胀到数百，路由后 line 2q 高达 **4,349**（原 63），且每次耗时 1–2.4s。因此在 `H_leapfrog` v2 中移除 PyZX 支路（但独立 PyZX 基线信息仍在报告中保留讨论）。
- **局部 H-free PhaseOpt 在 H 密集的 VQE/QAOA/Clifford+T 上无逻辑 CX 增量**（各块未跨过 H 边界合并时局部相位多项式已接近最优），故降级为可选小预算支路（默认关闭 `use_phase_branch=False`，只开 `peephole` 且要求逻辑 CX 严格下降才路由），保留我们修复后的 PhaseOpt 引擎本身供 H-free 相位块场景使用。
- **多视图组合 vs 单视图种子穷举的真实权衡**：在最新一批完全未用于代码细节调试的随机种子合成电路上（`syn_test_panel3.json`，n=7/11/15 × QFT/QAOA/Clifford+T，72 任务），冻结的 `H_leapfrog` 取得 `18/18` 验证通过、`18/18` 预算带内（中位 `10.02s`），平均 2q 比 `tzap_L3_B` 少 **7.27%**（W/T/L = 9/8/1），比 `L3_b5` 少 **2.30%**，而比单视图全力跑种子的 `FPO_push_L3_B` 平均仅少 **0.78 门（4/11/3，接近持平）**。这说明：**一旦基线也享有同样的沙箱预热、超时硬杀和零 SWAP pushdown 契约，单靠“把 tzap、FPO、布局搜索拼在一起”并不会自动带来数量级碾压**。真正决定最终结果的是这 36 个盲测电路上的分布——由正在运行的正式实验给出 unbiased 判定。

---

## 8. 项目原生优化器的架构评估与新颖性诚实定位

- **`H_leapfrog`（冻结版）的机制组成**（`src/hybrid_opt/pipelines.py:860`）：
  1. `qc_k` 上的 L3 5 种子锚（保底不劣于 5 种子 L3 锚本身，内部 `Selector` 仅接受严格更低原生 2q 且通过严验证者）；
  2. `tzap` O3 逻辑变体（`skip_verify=True` 避免预算内重复跑全电路 statevector，所有被采用的候选由 `_Selector` 统一严验证）；
  3. `FPO_push(orig)` 与 `FPO_push(tzap)` 零 SWAP 下推：pytket `implicit_qubit_permutation()` 不物化成 SWAP 门，而是通过 `PushdownContract.composed_layout_pos` 复合到 `(ip, fp)` 中（WC-2 契约）。
  4. 多视图组合种子组合（Phase A 在 `{orig, tzap, forig, ftz}` 各跑固定种子下限 `0..29`；Phase B 按各视图当前最优 2q 反向加权自适应继续抽种子）+ 末尾预算富余时的 `twoq_kak_cleanup`。
- **新颖性边界（绝不夸大）**：
  - “多初始布局 / 反向遍历布局改进”与 SABRE（Li, Ding, Xie, ASPLOS 2019, `arXiv:1809.02573`）的 reverse traversal 和 LightSABRE（Zou et al., `arXiv:2409.08368`，Qiskit 1.2.0 引入）强调的 **multiple trials + 预布局种子 + layout 阶段与 routing 阶段目标分离**同源。LightSABRE 原文报告比 Qiskit 0.20.1 SABRE 快约 200x、比原 SABRE 平均少 18.9% SWAP，且明确说明以 SWAP 最少选布局不必然最小化深度。
  - “相位多项式块合成”对应 Amy–Azimzadeh–Mosca (`arXiv:1712.01859`，受限相位多项式 CNOT 优化 NP 完全、启发式平均降 23% CX / 最高 43%) 与 PMH（Patel, Markov, Hayes, *QIC* 8(3&4):282–294, 2008，Θ(n²/log n) 渐近最优）及部分连通拓扑相位综合（Vandaele, Martiel, Goubault de Brugière, QST 2022, `arXiv:2104.00934`, DOI `10.1088/2058-9565/ac5a0e`）的脉络；我们的坐标消元法在本机合成相位块上表现好，但在跨 H 切分后的通用电路上局部增量有限。
  - “数值实例化块综合”源于 BQSKit QSearch（Davis et al., QCE 2020, DOI `10.1109/QCE49297.2020.00036`）与 LEAP（Smith et al., `arXiv:2106.11246v2`, DOI `10.1145/3548693`）。
  - “最小代表电路映射 MURM”来自 Albarghouthi, *Fast Quantum-Circuit Superoptimization*, `arXiv:2612.08014`（2026-09-15，DOI `10.48550/arxiv.2612.08014`，代码 `github.com/qqq-wisc/tzap`）：其关键贡献是用 projective unitary → 最小代表电路的映射（MURM）线性扫描有界子电路替换，模型上不直接以拓扑路由后 2q 为目标；本机 `tzap==0.8.0` 是其软件实现，仓库并没有自己的 MURM 实现。
  - “重写规则库 + e-graph 超优化”来自 Quartz（Xu, Li, Padon 等, PLDI 2022, `arXiv:2204.09033`，DOI `10.1145/3519939.3523433`）。本仓规则库的短板不是规则数量，而是触发率低（原红队实测 4,800 条固定规则在 500 个真实窗口上仅 2.10% 能触发、1.71% 触发时降代价）与窗口同源泄漏。
  - **本仓真正扎实且有独立价值的增量**在于：
    (a) 把 **跨工具线契约（WC-1/2/3）** 与 **零 SWAP 隐式排列下推**做成可验证的显式 `(ip, fp)` 复合，而非靠隐式重排蒙混；
    (b) 用严格验证器和预登记盲测揭示了 **上游 Qiskit #16864 在默认编译中的非精确性**、**daemon 线程超时包装导致的计时失真与假 FPO 预优化**、以及 **BQSKit 特定分块下非等价且自报 error=0 的现象**；
    (c) 在一套**不容忍 2e-4 rad 误差**的验证体系与统一原生有向基下做盲测比较。这些都是可复现的科学方法贡献，而非提出一个“宇宙最强新算法”的叙事。

---

## 9. `formal/` 理论成果与原生搜索的独立审计结论

### 9.1 `formal/` 机器证明理论：扎实成立，但必须守住“有限 n 精确”和“已知上界署名”边界
依据 `THEOREM_REGISTRY.md`、`theory_gate.json`（独立红队逐行审计、自写全空间 BFS 与第二套 PDB bounded-A*、Z3 跨范式验证）以及本轮的哈希复核（证明文档 SHA-256 4/4 匹配、`all_passed=True`）：
- **成立且有限 n 新颖（`likely_new`）**：
  - `LNN-D5`：双向链 `P_n` 上 `GL(n,2)` 的 **CNOT size（门数）** 直径在 `n=2,3,4,5` 恰为 `n²−1 = 3, 8, 15, 24`，唯一极值为完全反转 `R_n`，群阶 `6, 168, 20,160, 9,999,360` 全穷举吻合。注意 KMS（Kutin, Moulton, Smithline, *Computation at a distance*, `quant-ph/0701194`, Thm 5.1）给的是 `n²−1` **size 上界**与 `2n+2` **depth** 上界（Table 2 的最大 depth 为 `3,8,10,13`），KMS Thm 5.3 的解析 size 下界仅为 `⌊n²/2⌋+n`。
  - `LNN-REV6`：`P_6` 上 `R_6` 的精确 CNOT size 为 **35**（35 门 witness + bound=34 PDB `unsat_bound`），故 `D_CNOT(P_6) >= 35`，**不证明** `D_CNOT(P_6)=35`（因为其他非反转矩阵最大代价未穷举完）；另证 20 个特定 `n=6` 矩阵精确 size。
  - `S-DIAM5` / `S-PERM`：星图 `K_{1,n-1}` 在 `n≤5` 的全群精确 size 直径 `3,8,11,16`；`n≤6` 全部置换矩阵的精确星图 CNOT 代价谱（`n=6` 置换最大代价 19，由 15 个置换达到）。`n=6` 全群直径只证 `≥19`，不证 `D_CNOT(K_{1,5})=19`（`GL(6,2)` 有 `2.0159e10` 个矩阵未穷举）。
  - 中间 CNOT 融合量化分离：纯叶 3-环在 `4≤n≤6` 精确最小代价为 10，而两段独立最优叶对换串联在 `4≤n≤8` 上 `≥16`（注意融合现象命名来自 Bosco et al. `arXiv:2610.37045`）。
- **已知/初等重证或非紧下界（不可当新突破宣传）**：
  - `LNN-GEN-UB`（`s_{P_n}(R_n) <= n²−1`）是 KMS Thm 5.1 重证。
  - 叶对换 `≤8` 是 Bosco et al. Thm 3.1 `6d−4` 在 `d=2` 的实例（本仓贡献是把精确下界 `=8` 证到 `3≤n≤24` 的外部 Z3 扩展、其中 `3≤n≤8` 在 `verify_all.py` 内）。
  - `TR-1/TR-2/TR-G/TR-GI` 割秩下界虽经红队在全部 16 棵标号 `n=4` 树 × 全 20,160 矩阵共 322,560 次检验 0 违例确认正确，但**弱且不紧**（如 `LB_tree(P_n,R_n) = 2⌊n²/4⌋` 弱于 KMS 的 `⌊n²/2⌋+n`）。
  - `R_7`（7 线链反转）精确 size 目前严格只在 **`[39, 48]`** 区间内，早期把超时误标为 `unsat` 的 `s(R_7)>=41` 已彻底作废并删除证据文件；循环代价加法公式 `f(l)` 仍是**未证猜想**。
  - 其他防伪记录：QMA-hardness、普遍长度阶梯 `L*(m)=m`、pattern-span 定理 `T-10` 等旧主张已被仓库自己正式撤回并隔离在注册表 §3，审计未发现它们在现役代码或文档中被偷偷复活。

### 9.2 原生 Rust 搜索引擎（`r1` 吞吐）的口径核验
- 原官方 `r1 = 41.21x`（Rust 外层 `79,940 st/s` vs 同进程热 Python `1,939.9 st/s`），扩展状态与最优代价在 200 个 8 门窗口上 100% 一致。
- 红队敏感性指出：8 门窗口 `horizon=3` 平均仅扩展 **18.12 个状态**，吞吐计时大量被 Python 调用/缓存开销主导；若换 `baselines/pre_overhaul/engine_baseline.json`（高负载下记录的 609.94 st/s）分母会虚高到 131x；30 窗交替暖测三轮比值在 **17.36x–51.41x** 波动。因此合理结论是 **Rust BFS 对纯 Python BFS 有稳健的数量级（>10x）吞吐提升，精确倍数约 17–51x 有显著测量噪声**，而 **吞吐提升不等于优化质量提升**（优化质量 `r2/r3` 仅为 1.085x/1.123x，且 20 门非饱和窗口上仍未反超 tzap O3 平均省门：`5.55` vs `6.035`）。

---

## 10. 正式预登记确认性实验（`conf_v1`）

### 10.1 预登记协议与透明度披露
- 规范文件：`verification_suite/prereg_leapfrog.json`（`spec_id = qreach-leapfrog-prereg-v1`），冻结面板 `data/panels/leapfrog_confirm_v1.json`（36 电路、36 个唯一 `(family, n)`、按宽度分三层各 12 个：`n≤9`、`10≤n≤15`、`16≤n≤19`，排除全部 smoke 测试电路与 legacy 来源尺寸）。生成脚本 `runs/leapfrog/freeze_confirm_panel.py`。
- **为什么宽度上限定在 `n=19`**（默认设计权衡，如实说明）：最大 statevector 维度 `2^19 = 524,288` 复振幅（约 8 MB/向量），使所有方法的外部等价审计都能在统一紧容差（L2 `<=1e-8`）与有限墙钟内完成，不需要对不同宽度或不同方法使用松紧不一的验证；代价是结论外推范围限定于 `5≤n≤19` 中型电路，不宣称对 `n≥20` 宽电路已验证最优。
- **主指标与主推断**：原生有向 2q 门数配对减少量 `delta = twoq_base - twoq_H_leapfrog`（正值为 H_leapfrog 优）；以 36 个电路 cluster 在 2 个主拓扑上的均值做推断；Holm 校正族 = `L3_b5, L3_B, tzap_L3_B, FPO_L3_B, FPO_push_L3_B, L3_multilayout_B, LegacyPortfolio_B`（共 7 个，双尾 Wilcoxon α=0.05）；BCa + percentile bootstrap（B=10,000，seed=20270101）；ITT 对称填补为 `L3_b5` 验证值（预算臂 `opt_wall_s > 1.10*B` 也算失败填补）。
- **预登记后修订留痕（Amendment A1，在没有任何完整面板盲测跑完前完成）**：
  - 在正式 `conf_v1` 完成之前，曾两次启动早期版本后**主动中止并完整归档**（从不混入最终结果，已归档目录与已完成数均记录于预登记 JSON `amendments` 字段）：
    1. `runs/leapfrog_bench/conf_v1_aborted_mixed_verifier`（完成 144/622 任务后停止：为修正新写验证器的相位共轭方向笔误）。
    2. `runs/leapfrog_bench/conf_v1_aborted_daemon_budget_bug`（完成 197/622 任务后停止：发现 daemon 线程超时导致的 FPO 假预优化与预算污染，以及部分非精确 `equiv_fail`）。
  - Amendment A1 的所有 `H_leapfrog` 算法选型依据均来自**新生成且与确认面板不重叠的合成电路**（QFT、QAOA、Clifford+T、VQE-2local 的 `n=7,9,11,13,15`），而非 holdout 面板胜负。
  - 预登记 BQSKit 作用域规则在 JSON 初稿里曾写 `logical_cx<=200`，但实际 CLI `--bq-cx-max 120` 早已定为 120；Amendment A1 把 JSON 文本同步为 `logical_cx<=120` 并在报告中显式披露这处一致性修正（最终实际评测的 BQSKit 任务由 36 电路中 `logical_cx<=120` 的子集决定）。

### 10.2 实验执行与数据完整性的实证结果 [实测-亲验]

- **完成规模与总耗时**：622 个预登记任务（36 电路 × 2 主拓扑 × 8 主臂 = 576，加上 `logical_cx ≤ 120` 电路的 46 个 BQSKit 独立臂）**全部执行完成**，总墙钟耗时 **4,505.0 s（约 75.1 分钟）**，3 个并发 worker。
- **实验代码零中途污染铁证**：启动前记录的 13 个核心代码文件（`pipelines.py`、`logical.py`、`proc_sandbox.py`、`equiv.py`、`worker.py`、`run.py` 等）与预登记 JSON 的 SHA-256，在 75 分钟运行结束后**逐一核对 13/13 完全一致、预登记哈希完全一致**（`runs/leapfrog/frozen_code_hashes.json`）。
- **硬完整性门禁 1（外部独立等价重审）**：对全部声称优化成功（`ok=True`）的 **542 条输出电路**，在优化结束后用**不同随机种子（`seed=777777`）和更多探针（`n_samples=24`）**独立重审（`n_phys ≤ 8` 额外做完整相位对齐 Operator Frobenius `<=1e-9` 核验，有向基与有向耦合边重数）：
  - **重审通过率 = 542 / 542 = 100.0%，假等价 `n_fail = 0`**（`reaudit_report.json`）。
  - 另对本方法（`H_leapfrog`）的全部 **67 条声称成功输出**（含重审未全部覆盖的原始成功项交叉核对脚本另算口径：`conf_v1/secondary_endpoints_and_crosscheck.json` 中 `independent_cross_check_H_leapfrog` 对 67/67 条用独立新 seed `424242` 或精确符号域再次验证）做独立交叉复核：**67 / 67 全部通过**。
- **硬完整性门禁 2（预算达标门禁 `all_budget_arms_in_band`）**：**True，所有预算匹配臂的中位 `opt_wall_s` 均在 `[6.0, 13.8]` 秒内**（即 `[0.5B, 1.15B]`）：

| 方法臂 | 声称成功/重审通过 | 中位 `opt_wall_s` | 均值 `opt_wall_s` | P90 `opt_wall_s` | 60s 外部硬杀次数 | 中位预算带内? |
|---|---:|---:|---:|---:|---:|:---:|
| `L3_B`（12s L3 种子循环） | 67/67 | 11.06s | 10.97s | 11.21s | 1 | 是 |
| `tzap_L3_B`（tzap O3 + 路由） | 68/68 | 10.92s | 11.01s | 11.34s | 0 | 是 |
| `FPO_L3_B`（pytket FPO 物化 + 路由） | 68/68 | 11.62s | 11.67s | 11.89s | 0 | 是 |
| `FPO_push_L3_B`（pytket FPO 零 SWAP + 路由） | 67/67 | 9.45s | 9.57s | 11.83s | 0 | 是 |
| `L3_multilayout_B`（4 布局方式循环） | 68/68 | 11.07s | 11.09s | 11.17s | 1 | 是 |
| `LegacyPortfolio_B`（原 `H_full_orchestra`） | 54/54 | 10.58s | 10.29s | 14.61s | 3 | 是 |
| **`H_leapfrog`（本轮冻结版）** | **63/63** | **10.21s** | **10.75s** | **11.92s** | **2** | **是** |
| `L3_b5`（固定 5 种子参考，预算豁免） | 69/69 | ~1.4s | — | — | 0 | 豁免 |

> 表注：重审通过率分母为**声称成功**（`ok=True`）的电路数；预算门禁统计在所有未硬杀的 `opt_wall_s` 记录上取中位数。按预登记 ITT 规则，以下记录额外被视为不可用并被对称填补（已计入 `analysis_summary.json` 的 `missing_and_failure_statuses_by_method`）：`H_leapfrog` 有 2 次 60s 硬杀、3 次内部无验证候选抛 `RuntimeError`（均为那 3 个 Qiskit #16864 非精确单元，见 10.5）、4 次 `opt_wall_s > 1.10*B = 13.2s`（13.64、14.31、15.27、18.56s，故仅 63/72 单元通过 ITT 可用性检查）；`LegacyPortfolio_B` 有 13 次 `opt_wall_s > 13.2s`（预算控制较差）、3 次硬杀、3 次 `RuntimeError`（共 18 个不可用单元）；外部基线 `L3_B/tzap_L3_B/FPO_L3_B/FPO_push_L3_B/L3_multilayout_B` 各有 67–68 个可用单元。
>
> **关于 `FPO_push_L3_B` 预算未用满的诚实披露**：`FPO_push_L3_B` 基线中位只花了 `9.45s`（在串行 1-worker 测试里甚至仅 `7.76s`），低于预算匹配中位 `11s` 左右，原因是 `worker.py` 中为该臂编写的循环条件 `B - elapsed > 0.8s` 加上 fallback 重路由在剩余时间不足时提前退出，导致它没花满 12s。这是基线臂实现上**对我方偏宽松方向还是偏有利方向的反向不对称**（基线用预算更少，我方 `H_leapfrog` 用了 ~10.2s），因此在与 `FPO_push_L3_B` 打平/略负时不能解释为“基线占了满预算便宜”；如实披露此实现细节供复核。

### 10.3 预登记主分析结果（ITT，电路 cluster G=36，Holm 校正 7 基线族）[实测-亲验]

主比较为 `delta = twoq_基线 - twoq_H_leapfrog`（**正值代表 H_leapfrog 使用更少的原生 2q 门**）。每个电路 cluster 为 `(line, ibm_ecr)` 两个单元的均值（单元不可用时按预登记 ITT 对称填补）。数据文件：`verification_suite/results/leapfrog_conf_v1/analysis_summary.json`（原始机械输出）与 `full_test_statistics.json`（含 W 统计量与 `nz`）。

| 基线（预登记 7 族） | 差值均值（门） | 逐电路均值相对变化 % | 聚合门数相对变化 % | 中位差 | W/T/L（cluster） | rank-biserial | Wilcoxon W (`nz`) | 双尾 Wilcoxon p | **Holm 校正 p** | Holm α=0.05 显著? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `L3_b5`（固定 5 种子参考） | **+10.78** | **+7.40%** | **+3.92%** | +1.0 | **19 / 17 / 0** | +1.000 | 0.0 (19) | 1.31e-4 | **0.000920** | **是** |
| `L3_B`（12s L3 种子循环） | +7.86 | +5.17% | +2.89% | 0.0 | 14 / 10 / 12 | +0.447 | 97.0 (26) | 0.0460 | **0.230** | 否 |
| `tzap_L3_B`（MURM/tzap O3） | +16.39 | +5.47% | +5.84% | 0.0 | 13 / 11 / 12 | +0.335 | 108.0 (25) | 0.1423 | **0.427** | 否 |
| `FPO_L3_B`（pytket FPO 物化） | **-0.49** | -0.88% | -0.18% | 0.0 | 7 / 14 / 15 | -0.241 | 96.0 (22) | 0.3214 | **0.643** | 否 |
| `FPO_push_L3_B`（pytket FPO 零 SWAP） | **-1.46** | -1.25% | -0.56% | 0.0 | 9 / 15 / 12 | -0.173 | 95.5 (21) | 0.4865 | **0.643** | 否 |
| `L3_multilayout_B`（多布局 L3） | +7.68 | +4.83% | +2.83% | 0.0 | 13 / 11 / 12 | +0.440 | 91.0 (25) | 0.0541 | **0.230** | 否 |
| `LegacyPortfolio_B`（原最强编排器） | **+1.72** | **+1.84%** | **+0.65%** | 0.0 | **14 / 20 / 2** | +0.596 | 27.5 (16) | 0.0362 | **0.217** | 否 |

补充符号检验 p 与 95% BCa 均值置信区间（`B=10,000`，seed=20270101，电路级重抽样）：
- `L3_b5`：精确符号检验 `p = 3.815e-6`（非零差中 **19 胜 0 负**，零负方向一致性极强），BCa 95% 均值 CI **`[6.29, 17.83]`**（percentile 区间同在正侧），留一电路（LOCO）均值范围稳定在 **`[9.00, 11.09]`**；分拓扑看 line 平均少 **11.19 门**、ibm_ecr 平均少 **10.36 门**——**对 `L3_b5` 的优势跨拓扑一致、对剔除任何单个离群电路均稳健**。
- `LegacyPortfolio_B`：符号检验 `p = 0.00418`（非零差中 14 胜 2 负），但 20 个 cluster 完全打平（`zero_method="wilcox"` 剔除后 `nz=16`），LOCO 均值范围 `[0.80, 2.84]`（方向不翻转），BCa 均值 CI `[-1.94, 4.79]` 跨零，Wilcoxon Holm 后 `p=0.217` 不显著。
- `tzap_L3_B`：**均值差 +16.39 与秩检验不显著（p=0.142）并存的机制解析**：差值中位数为 0，Hodges–Lehmann 伪中位数仅 **1.12 门**，中位差的 bootstrap 95% CI 为 **`[-0.25, 2.0]`**（跨 0），偏度高达 **2.96**；对均值做 bootstrap 得到的 BCa 区间 `[4.00, 41.03]` 虽下界大于 0（且未做多重校正），但其完全由少数极端电路拉动——**前 3 个正贡献 cluster 全部是 QPE 族电路（+217.5、+194.0、+133.5 门），贡献了总正差额的约 92%**；留一电路均值范围从 `10.64` 到 `18.04`（剔掉单个最极端电路均值即跌去近 36%）。因此**不能声称在一般电路上稳健战胜 `tzap_L3_B`**，只能说在 QPE 相位结构富集的子集上发现了显著正收益信号（探索性观察，需独立面板验证）。
- `L3_B` 与 `L3_multilayout_B`：均值差分别为 +7.86 与 +7.68 门，BCa 均值 CI 下界略大于 0（未校正），但中位差为 0（HL 伪中位数 3.75 门），Holm 校正后 Wilcoxon `p=0.23`，均为不显著。
- 绝对均值水平说明：原始 `analyze.py` 在 `L3_b5` 自身失败的 3 个单元用回退 `0.0` 填补（使所有臂绝对均值统一偏低 29.92 门，聚合相对比 4.40% 略偏）。我们修复了 `analyze.py` 的 `0.0` 兜底为结构性 `twoq` 参考值并另存 `analysis_fixed_fallback.json`（原始 `analysis_summary.json` 备份为 `analysis_summary_prereg_original.json` 保留未动）：**所有配对差 `delta`、W/T/L、Wilcoxon W/p、Holm p、BCa 区间完全不变**，修正后的各臂平均原生 2q 门数为：`L3_b5` 274.92、`L3_B` 272.00、`tzap_L3_B` 280.53、`FPO_L3_B` 263.65、`FPO_push_L3_B` 262.68、`L3_multilayout_B` 271.82、`LegacyPortfolio_B` 265.86、`H_leapfrog` **264.14**。

### 10.4 次要分析（存在选择偏差或事后探索标注，不作主结论）

1. **Both-pass verified-only 子集分析**（仅看双方均验证通过的单元，`n_clusters = 31–34`，有选择偏差）：
   - vs `L3_b5`：mean_red = 11.41（19/15/0，p=1.31e-4）；vs `L3_B`：8.85（14/9/10，原始 p=0.022，未过 Holm）；vs `L3_multilayout_B`：8.94（13/11/10，原始 p=0.0176，未过 Holm）；
   - vs `tzap_L3_B`：18.00（13/9/11，p=0.119，仍不显著）；vs `FPO_L3_B`：0.25（7/13/14，p=0.41）；vs `FPO_push_L3_B`：-1.73（7/14/12，p=0.39）；vs `LegacyPortfolio_B`：-0.81（9/19/3，p=0.53，均值变为略负）。可见剔除失败单元并没有增强结论，主结论方向不变。
2. **次要端点：电路深度与总门数配对 cluster 减少**（ITT 同口径，7 族未单独再做 Holm，仅作次要描述）：
   - **电路深度（`depth`）**：vs `L3_b5` 平均减少 **18.04（24/10/2，p=3.1e-5）**、vs `L3_B` 减少 **16.82（21/4/11，p=0.0036）**、vs `tzap_L3_B` 减少 **26.49（19/4/13，p=0.020）**、vs `L3_multilayout_B` 减少 **14.31（19/5/12，p=0.020）**、vs `LegacyPortfolio_B` 减少 **4.86（13/16/7，p=0.024）**；但对 `FPO_L3_B`（-0.93）与 `FPO_push_L3_B`（-0.71）仍基本打平（p≈0.96–0.98）。
   - **全 2q 门数（`twoq_all`，与原生 2q 在本实验输出上相等，因为结构门禁已强制无未展开 >1q 非原生块）**：数值与原生 2q 主结果完全一致。
3. **BQSKit 独立基线（`BQSKit_standalone_opt1`，限 `logical_cx <= 120` 的 46 个任务）**：
   - **46 / 46 全部失败，0 个可用电路通过验证**（31 次 15s 预登记外部硬杀 `hard_process_kill_timeout`、7 次 `no_structural_candidate`、8 次 `no_output_rc_1`）。因此它的 ITT 填补值 100% 等于 `L3_b5`（平均 274.92 门），完全退化为 `L3_b5` 参考线——**本实验没有任何证据支持或否定 BQSKit 在本预算尺度下的优劣，只能证实 BQSKit 1.2.1 默认 `compile` 在 12s/15s 约束与严格拓扑/等价验证下几乎不可用**。
4. **串行（`workers=1`）vs 3-worker 计时与质量敏感性**（预登记次级检查，6 电路 × 2 拓扑 = 12 个单元，`tag=conf_serial_w1`，48 任务串行 1,040.9s 全部跑完）：
   - 计时高度稳定：`H_leapfrog` 串行中位 `10.06s` vs 3-worker `10.24s`（配对绝对差中位仅 **0.15s**）；`L3_B` `11.05s` vs `11.07s`（差中位 0.019s）；`tzap_L3_B` `10.89s` vs `10.93s`（差中位 0.042s）；`FPO_push_L3_B` 串行 `7.76s` vs 3-worker `9.41s`（反映该基线提前退出循环的不稳定）。
   - 在该 12 单元子集上串行 `H_leapfrog` 达到 **12/12 全部预算在 `<=1.10B` 内**（3-worker 同子集为 11/12），与 3-worker 结果 75%（9/12）门数完全相同；`FPO_push_L3_B` 和 `tzap_L3_B` 门数 12/12 完全相同。这说明主实验的 3-worker 并发环境对各方法总体对称、计时结论稳健。
   - 同时观察到探索性现象：在这 12 个单元上，串行 `H_leapfrog` 对 `FPO_push_L3_B` 的配对差为 `[0, 22, 36, 0, 2, -2, 26, 2, 21, 0, 1, 0]`（10 胜 1 平 1 负），优于 3-worker 面板均值——提示 12s 预算下调度时序仍会影响局部视图覆盖（样本仅 12 单元且为事后子集，仅作假设生成，不改写主结论）。
5. **修正填补参考值的敏感性重算**（将 3 个 `L3_b5` 非精确单元的填补参考从 `0.0` 换成 `exact_transpile` 已验证的精确 Weyl L3 最佳 2q 数 689/717/763）：配对差与全部 Holm p 值完全不变（详见 `analysis_sensitivity_l3b5_ref.json`）。

### 10.5 预登记“有意义能力判据”裁决与证伪检验

对照预登记 `pass_criteria_not_paper_claims.meaningful_capability_criteria`（见 `prereg_leapfrog.json:60`）：

| 判据 | 预登记要求 | 实测结果 | 是否达成 |
|---|---|---|---|
| (1) 硬完整性门禁 | 独立外部重审 100% 通过，有向基/拓扑合法 | 542/542 重审通过，0 假等价，原生基与有向边 100% 合规 | **达成（True）** |
| (2) 预算匹配门禁 | 所有预算臂中位 `opt_wall_s ∈ [0.5B, 1.15B]` | 全部预算臂中位 ∈ `[9.45s, 11.62s]`（带内） | **达成（True）** |
| (3a) 对 `tzap_L3_B` | Holm p < 0.05 **且** BCa 95% CI 下界 > 0 | Holm p = **0.427**（BCa 下界 +4.00 但秩检验不显著且离群集中） | **未达成（False）** |
| (3b) 对至少一个 FPO 基线 | `FPO_L3_B` 或 `FPO_push_L3_B` Holm p < 0.05 且 BCa 下界 > 0 | Holm p 均 = **0.643**，均值分别为 **-0.49 / -1.46 门（负值）** | **未达成（False）** |
| (4) 对上一代管线 `LegacyPortfolio_B` | 平均减少非负 | 平均减少 **+1.72 门（+1.84%）** ≥ 0（但 Holm p=0.217 不显著） | **达成（True）** |

**最终确认性裁决**：本方法 **`H_leapfrog` 未通过预登记设定的“相对最强同预算基线族取得多重校正显著优势”判据（综合 `meaningful_capability_criteria` 整体判为未通过）**。具体科学表述应当是：
- 它能够**以高置信度（Holm p = 9.2e-4，19 胜 0 负，零假等价）稳定优于固定 5 种子 Qiskit L3（`L3_b5`）**，平均少 10.78 门原生 2q（聚合 -3.92%）；电路深度维度也呈现广泛下降信号（对多个 L3 基线次要 p < 0.03）。
- 但在**公平给予基线相同的 12s 计算预算与相同的零 SWAP FPO 契约后**，相对 MURM/tzap 和 pytket FPO 的基线族，优势退化为**高度右偏、集中于少数电路族（特别是 QPE 族）的局部收益，整体未通过 Holm 校正显著性**。换句话说：预登记证伪条件第 2 条（“同预算基线达到相近 2q 时，正确结论是把增益归因于多视图/多种子与逻辑预算使用，而非新的优化机制全面胜出”）在整体上得到了支持。

### 10.6 正式实验中 Qiskit #16864 非精确失败的根因闭环证明 [实测-亲验]

本次盲测中有 **3 个单元（`conf_big_qft_17` line、`conf_big_qft_17` ibm_ecr、`conf_big_qftentangled_17` ibm_ecr）连 `L3_b5` 都未通过严格等价验证**，共导致各 stock L3 基线产生 21 条 `equiv_fail` 记录。残差值高度集中为 **`4.321e-5`、`3.595e-5`、`2.680e-5`**，2q 门数在 667–788 之间，远不是“优化器故意或随机算错了电路”能解释的随机分布。

做了三层递进实验给出完整因果闭环：
1. **5 个固定种子的全失败与精确绕行恢复**：
   - `conf_big_qft_17` line：stock L3 种子 0–4 的 2q 数为 `[689, 730, 689, 702, 702]`，**5/5 全部 `ok=False`**，残差全在 `4.32e-5`；而用我们 `exact_transpile`（仅把 L3 的 `UnitarySynthesis` 替换为 `fidelity=1.0` 的精确 Weyl）在相同 5 个种子下得到 **一模一样的 2q 数 `[689, 730, 689, 702, 702]`**，残差全部降到 **`1.46e-14`–`1.91e-14`**（精确等价 `ok=True`）！
   - `conf_big_qft_17` ibm_ecr：stock L3 5 种子全 `ok=False`（最优 715 门）；`exact_transpile` 最佳达 **717 门且通过严格验证**（其中 3/5 种子残差 `<9.5e-12`–`5.4e-9` 内通过，个别种子在 ECR 多轮累积下有 `2e-8`–`9e-8` 的浮点残差，反映精确库中 ECR 基矩阵乘积本身的舍入边界）。
   - `conf_big_qftentangled_17` ibm_ecr：stock L3 5 种子全 `ok=False`；`exact_transpile` 最佳 **763 门且残差 `2.3e-12`（验证通过）**。
2. **Pass 级残差追踪定位首次突跳点**（`conf_v1/qiskit_pass_residuals_exact.json`）：
   - 路由前第一次 `UnitarySynthesis` 与 `ConsolidateBlocks`（idx 1、10）残差为 `0.0` 和 `1.3e-15`（精确）；
   - 误差首次固定在 **idx 27 路由后 `ConsolidateBlocks` 合并 2q 块后的 `UnitarySynthesis`**：残差从机器精度突跳为 **`4.321e-5`**（2q 数 725）；随后 idx 37–67 经历 **4 轮** `ConsolidateBlocks -> UnitarySynthesis -> Optimize1qGates -> CommutativeCancellation` 循环，门数从 725 降到 689，但残差**一直锁定在 `4.321e-5` 不再缩小**。
3. **为什么事后只对最终电路做 `ExactWeil` 重综合消不掉误差**：对已输出 `equiv_fail` 电路单独跑 `Collect2qBlocks + ConsolidateBlocks + ExactWeil`，门数变化为 `0`、残差仍为 `4.32e-5` 不变（`analysis_sensitivity_l3b5_ref.json` 的 `weyl_exact_re_synthesis_proofs`）——因为 idx 27 那次非精确综合把 Weyl 近似误差**改写进了新的 `rz` 参数角里**，后续 4 轮合并又把相邻误差块重新参数化吸收，使得最终门序列实现的矩阵本身已与目标差一个“非局部于单个 2q 块”的小旋转误差；只有**在每次生成时就不引入 `1-1e-9` 近似**（全流程 `exact_transpile`）才能保持精确。

> **因果结论（高置信）**：盲测中所有 QFT_17 相关的 `equiv_fail` 失败，根因是上游 Qiskit 2.4.1 默认 `optimization_level=3` 内部 `UnitarySynthesis` 的 `DEFAULT_FIDELITY=1-1e-9` 硬编码阈值（上游 `#16864`），而非拓扑路由、布局复合或本仓选择器缺陷。这也直接证明：在含小角度非 Clifford 旋转的大宽度电路上，**stock Qiskit L3 输出的 2q 门数虽然漂亮（如 689 门），但它实际上没有精确实现目标酉变换**——采用宽松 `1-overlap` 或 `approximation_degree` 名义参数的传统基准会直接把这类非精确电路当成合法低门数胜者计入结果！本次预登记采用 L2 `<=1e-8` 严验证 + 对称 ITT 填补，正是为了杜绝这种“以精度换门数”的隐性作弊通道。

### 10.7 PhaseOpt 相位多项式消融（落盘独立验证，非确认面板结果）

由于正式 `H_leapfrog` 冻结时关闭了 `use_phase_branch`（避免通用电路上无效支路稀释预算），我们另在**全新生成的纯相位多项式合成块与奇偶网络上**独立验证了修复后 PhaseOpt 引擎的能力（`runs/leapfrog/phaseopt_synthetic_ablation.json`）：
- **局部相位块**：60 个随机 H-free 奇偶相位块中，**60/60（100%）严格减少逻辑 CX**（总逻辑 CX 从 **3,726 降至 2,094，减少 43.8%**），且 **60/60（100%）通过精确 `Operator` 矩阵等价验证**（修复前的 `peephole_cx_rz` 错误消 CNOT bug 在随机块测试中会直接产生非等价）。
- **端到端奇偶网络路由（L3 5 种子 vs 单独 tzap O3→L3 vs PhaseOpt→tzap O3→L3）**：

| 合成电路（奇偶相位网络） | 拓扑 | L3 5 种子 2q | 单独 tzap O3→L3 2q（相对 L3） | **PhaseOpt→tzap O3→L3 2q（相对 L3）** |
|---|---|---:|---:|---:|
| `syn_parity_12` | `line` | 1,276 | 1,249（-2.1%） | **1,098（-13.9%，比单独 tzap 再少 151 门）** |
| `syn_parity_12` | `ibm_ecr` | 963 | 916（-4.9%） | **756（-21.5%，比单独 tzap 少 17.5%）** |
| `syn_parity_16` | `line` | 2,117 | 3,031（**+43.2%，tzap 反而恶化**） | **1,770（-16.4%，比单独 tzap 少 41.6%）** |
| `syn_parity_16` | `ibm_ecr` | 1,517 | 1,949（**+28.5%，tzap 反而恶化**） | **1,155（-23.9%，比单独 tzap 少 40.7%）** |

**机制启示与下一步可检验假设** [推断]：PhaseOpt 坐标相位综合在 H-free 奇偶相位网络上有稳定而显著的逻辑 CNOT 削减力，还能有效**防止 MURM/tzap 在重奇偶结构上做出局部门数看似合理但路由拓扑不友好的变换**（如 `syn_parity_16` 中 tzap 使 2q 增加 28–43%）。在本次正式盲测中，PhaseOpt 默认关闭，所以上述收益**没有**进入 `H_leapfrog` 的盲测结果。下一步最有希望的新预登记假设是：**按 H-free 相位块可约率（而非总 CX 阈值）自适应门控 PhaseOpt 相位支路 + 相位块感知布局保持路由**，并在一张全新的、未经本消融参考的独立面板（或纯 QPE/QAOA/相位富集层预先分层）上做预登记确认。此假设明确标注为**事后探索启发，未在现有盲测面板上验证，不作为已成立结论**。


---

## 11. 回归测试、改动清单与复现指南

### 11.1 自动化测试验证（实际运行的命令与结果）
在正式 `conf_v1` 启动前最后执行的完整测试：
```
.venv\Scripts\python.exe -m pytest tests/ src/benchmarks/tests_selftest.py src/hybrid_opt/tests_local/test_basic.py -q --tb=short
```
结果：**97 passed，0 failed**（`tests/test_audit_cli_stats.py`、`test_cli_and_selector_regression.py`、`test_cli_smoke.py`、`test_leapfrog_benchmark_protocol.py`、`test_native_soundness_regression.py`、`test_new_science_modules.py`、`test_projective_theory.py`、`test_scientific_soundness_2027.py`、`test_wire_contract.py` 等全部通过）。警告均为 pytket `implicit wireswap` 提示、stevedore deprecation 及小样本 `n_clusters=2` 统计功效提示，非错误。

新增/强化的回归测试文件：
- `tests/test_scientific_soundness_2027.py`：覆盖 824 参数规则精确 Laurent 证明 + `p(t)/rz(t)` 伪规则拒绝、符号 Quartz 规则匹配与参数绑定正确性、`u3`/trig/自定义门 QASM 不丢门且酉等价、任意 `n_phys` 精确路由等价与辅助线泄漏拒绝、`rz(2e-4)` 严验证拒绝、Qiskit #16864 精确 Weyl KAK 绕行（含 `CP(1e-4)` 小角矩阵与 `QFT_16` line 整电路精确验证）。
- `tests/test_native_soundness_regression.py`、`tests/test_audit_cli_stats.py`、`tests/test_leapfrog_benchmark_protocol.py`。

### 11.2 Git 工作区状态与安全底线
- 未执行 `git add`、`git commit`、`git push`；所有改动保留在工作区，HEAD 仍为 `03f49391b`。
- `data/`、`baselines/`、`formal/`、`verification_suite/results/scorecard.json`、`verification_suite/metrics_spec.json` **均未改动**；`verification_suite/results/` 下仅新增了三个独立的审计结果文件（`quartz_matcher_fixed_recompute.json`、`parametric_exact_laurent_proof.json`、`window_split_leakage_audit.json`）以及文献核验 JSON（`arxiv_citation_full_audit.json`、`doi_crossref_audit.json`）。
- 唯一修改的 `docs/` 既有文档是 `docs/REFERENCES.md` 与 `docs/theory/THEOREM_REGISTRY.md` 中的**错引文献更正**（附更正说明），未动 `docs/SCIENCE.md` 原始历史叙事。

### 11.3 主要复现命令
```powershell
# 1. 全套回归测试
.venv\Scripts\python.exe -m pytest tests/ src/benchmarks/tests_selftest.py src/hybrid_opt/tests_local/test_basic.py -q

# 2. 824 参数规则精确 Laurent 证明
$env:PYTHONPATH='.'
.venv\Scripts\python.exe -u src\rules_discovery\exact_parametric_proof.py

# 3. 确认性主实验独立重审与预登记统计（必须在 conf_v1 跑完后执行）
.venv\Scripts\python.exe -m verification_suite.leapfrog_benchmark.audit_outputs conf_v1 data/panels/leapfrog_confirm_v1.json
.venv\Scripts\python.exe -m verification_suite.leapfrog_benchmark.analyze conf_v1 data/panels/leapfrog_confirm_v1.json 12

# 4. 精确 KAK 绕行验证 Qiskit #16864 对比
# 见 tests/test_scientific_soundness_2027.py::test_exact_kak_pass_and_pipeline_never_drop_small_angles
```


---

## 12. 大清理与仓库收敛记录（2027-01-01，紧随上述审计与确认实验之后）

为使下一阶段优化处于“最佳最简状态”，用户授权对整个项目执行大清理。所有清理均为工作区本地文件删除/合并（未 commit、未 push、未删 tag、未改写历史）；git 已提交版本可随时用 `git show 03f49391b:<path>` 或只读 tag `pre-overhaul-2026-12-30` 恢复。

### 12.1 持久保留与路径迁移（零字节改动）
- **盲测面板**：原 `runs/leapfrog/confirm_panel.json` 已迁移至受控路径 **`data/panels/leapfrog_confirm_v1.json`**。迁移后 SHA-256 与 `run_manifest.json` 中记录的 `panel_sha256`（前缀 `144327bf2c462103`）**逐字节一致**；`prereg_leapfrog.json`、`leapfrog_benchmark/{run,analyze,audit_outputs}.py` 与复现文档已同步更新默认路径（`prereg` 中留有清理备注，不篡改历史预算与判据字段）。
- **正式实验结果**：`conf_v1` 的结果与重审电路完整归档到 **`verification_suite/results/leapfrog_conf_v1/`**（约 29.3 MB，含原始 `analysis_summary.json` 备份、`ckpt*.jsonl`、`reaudit_report.json`、`full_test_statistics.json`、`serial_vs_3worker_sensitivity.json`、Qiskit #16864 pass 追踪证据与 `circuits/*.pkl`，独立重审可复现，已抽样实测重审通过）。`leapfrog_benchmark` 的 `analyze.py` 与 `audit_outputs.py` 新增归档目录自动回退与 `circuit_pkl` 路径重映射，原归档结果不会被重跑覆盖。
- **理论裁决凭证**：`verification_suite/results/theory_gate.json` 予以保留（`formal/` 机器证明证书的独立红队裁决记录，且被 `THEOREM_REGISTRY.md` 引用）。

### 12.2 删除的旧文件与垃圾（均在 git 历史或确认无价值临时数据中可溯）
1. **`runs/` 全量清空（约 1.03 GB、7,016 个文件 → 0）**：删除了 503 MB 外部下载的超大 QASMBench 原始缓存（单个 `hhl_n14`/`bwt_n97` 高达 81–102 MB）、338 MB 旧 `.qpy` 语料缓存、历史 `hybrid_opt`/`rule_mining`/`theory_prover` 中间缓存、本轮预演/中止试跑目录与全部一次性调试/打补丁脚本。
2. **退役旧 10x 记分牌与旧红队体系**：删除 `verification_suite/metrics_spec.json`、`verify_claims.py`、`scorecard_sensitivity.py`、`assemble_integrity_gate.py`、`run_window_verification.py`、`run_hard_window_verification.py`、`run_corpus_scale.py`、`run_equivalence_scale.py`、`run_native_basis_frontends.py`、`qiskit_layout_alignment_note.py`、`verify_discovered_rules.py` 及 `redteam/`、`redteam_metrics/`、`redteam_metrics_post/`、`redteam_optimizer_post/`、`rt_theory/` 目录；`verification_suite/results/` 只保留本轮核心审计结果 JSON 与 `theory_gate.json`（清理中精简的 JSON 也一并从归档目录清除了冗余调试文件）。注：审计报告正文提到的 `verify_claims.py` / `scorecard.json` 修复仅属当时审计记录，相关文件现已退役。
3. **删除无引用/死代码源文件**：
   - `src/hybrid_opt/{cache.py, runner.py, corpus.py}`（旧缓存对象、旧 `TreeKillPool` 实验池、旧语料脚本，均无任何保留入口引用）；
   - `src/phaseopt/{baselines.py, verify.py}`、`src/optimisation/quartz_rule_import.py`（0 引用，测试不 import）；
   - `src/rules_discovery/write_readme.py`（生成旧 README 的一次性脚本）；
   - `src/benchmarks/corpus.py` 与 `data/benchmark_corpus/`（依赖已删 `runs/corpus`/`runs/corpus_raw` 的 10.8 MB 外部缓存清单；同步从 `src/benchmarks/tests_selftest.py` 移除了依赖该外部清单的 `test_corpus_and_manifest` 测试，原 `extract_unitary_core` 函数体原样内联保留，其余自检断言未动）；
   - `data/discovered_rules/mining_report.json`（含修复前错误匹配器统计的旧报告，已删除并在 `README.md` 顶部添加更正说明指向真实重算 JSON）；
   - `baselines/` 下 6 个旧一次性基线脚本（`engine_baseline.py`、`circuit_methods.py`、`circuit_worker.py`、`build_suite.py`、`run_census.py`、`run_circuits.py`）与 `baselines/pre_overhaul/` 中不被 `native/crosswalk.py` 引用的 5 个冗余 CSV/JSON。

### 12.3 合并与精简的代码与测试
- **`src/hybrid_opt/pipelines.py`**：删除废弃历史管线 `optimize_h_pzx_fpo`、`optimize_h_bqskit_topo`、`optimize_h_murm_topo_sched`；将 `_cached_logical` 收敛为直接内联执行（缓存模式不再参与优化预算）；只保留 **`H_leapfrog`（默认管线）** 与 **`H_full_orchestra`（预登记 `LegacyPortfolio_B` 对照基线，保持与 `logical_cache=None` 运行时相同行为）**。`src/hybrid_opt/__init__.py` 同步精简导出。
- **自包含默认基准套件**：原 `baselines/benchmark_suite_v1.json` 中前 60 个 `mqtbench` 条目没有本地 QASM，依赖已清理的外部 vendor 包 `mqt`（导致 `qreach benchmark` 前 60 条报 `No module named 'mqt'`）。现套件精简为 **180 个全部有本地 QASM 的自包含条目**（QASMBench / `repo_local` / `synthetic` 各 60 个，全量实测加载通过）；`baselines/load_suite.py` 精简为纯 QASM 加载与严格纯酉核提取。
- **测试合并**：`tests/` 从 14 个文件合并为 **6 个主题清晰文件**（保留全部有效测试函数与断言，仅去掉上述依赖已删外部 `runs/` 缓存清单的 1 个语料清单测试）：
  - `test_cli_stats_protocol.py`（CLI + 统计 + 选择器 + 预登记协议）
  - `test_soundness_regressions.py`（原生引擎 + 科学正确性回归）
  - `test_landscape_commutation.py`（重写景观 + 交换关系）
  - `test_parametric_rules.py`（参数规则 + Quartz 契约 + 引擎集成）
  - 保留独立专题 `test_independent_equiv.py`、`test_wire_contract.py`
- **文档收敛**：重写 `README.md`、`AGENTS.md`、`docs/SCIENCE.md` 与 `docs/LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md` 对应索引，更新 `AGENTS.md` §2 的防重踩陷阱（新增 Qiskit #16864、沙箱硬超时与相位共轭方向、PowerShell 编码折行陷阱）与 §4 精简目录。

### 12.4 额外核实（`qreach benchmark` 上的 L3 `equiv_ok=False` 现象解释）
在大清理后的端到端验证中，`qreach benchmark` 对套件中含大量 `rx` 的 `basis_test`（index 1）和 `basis_trotter`（index 2）电路，`qiskit_l3` 与 `phase` 均报 `equiv_ok=False`。用独立 `Operator` 精确投影核验：残差分别为 **`2.51e-8`** 与 **`9.75e-8`**（`opt_level=0/1` 残差仅 `1e-15`），即 `opt_level=2/3` 的块合并/近似优化在这些含 `rx` 电路上引入了约 `10^-8`–`10^-7` 的真实数值误差，而传统 `overlap` 为 `1.000000000000005` 完全掩盖了它。CLI 保持严格阈值如实报告 `False`（不虚标等价），验证器行为正常。
