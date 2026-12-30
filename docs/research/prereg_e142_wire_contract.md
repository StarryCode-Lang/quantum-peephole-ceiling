# E142 预注册：跨工具 pytket↔Qiskit 线标签/隐式排列契约、官方插件非等价率与零门布局推入

- 实验 ID：`E142_CROSS_TOOL_WIRE_CONTRACT`；轮次：R35；日期：2026-12-30。
- 选题四问笔记：`docs/research/e142_topic_note.md`（锁前提交于 C1）。
- 理论登记：`docs/theory/wire_contract_pushdown.md` 与 `docs/theory/THEOREM_REGISTRY.md` 命名空间 ID `WC-1`、`WC-2`、`WC-3`（禁裸写 "Theorem N"）。
- 锁定与测量顺序：代码/文档/测试先提交 **C1** → 生成 `docs/research/prereg_e142_lock.json` 并单独提交 **C2**（锁定 JSON 原字节在 C2 及之后绝不修改）→ 驱动 `--lock` 检查 `HEAD` 已提交锁文件与磁盘逐字节相同、且全部 `file_sha256` 与磁盘相符后才启动测量。任何测量前脚本缺陷修复一律生成**新版本化 supersedes lock 文件**并在测量前提交，不采用带外哈希桥接。测量后不改冻结 CSV/协议/阈值。
- 先验边界（诚实声明）：pytket 字典序 qubit/寄存器列出顺序（pytket-qiskit issue #534）、`tk_to_qiskit` 默认不展开隐式交换（issues #411/#421 与官方 docstring）、输出排列可并入布局（SABRE、Peham et al. §III、Shaik & van de Pol 弱等价）均为**已知背景**。我们不把"转换器默认丢隐式交换"或"寄存器顺序会变"本身宣称为新发现；E142 的新对象与可证伪主张是：**(i)** 官方 Qiskit 插件 `PassManager([TketPass(...)])`（其 docstring 明确宣称可插入 Qiskit 编译序列）在普通基准电路上产生非等价输出的保守发生率及"零警告静默重排"发生率；**(ii)** Python 默认 warning 过滤对批量损坏的 `O(1)`（实测最多 1 条 `UserWarning`）抑制性质；**(iii)** `WC-1`–`WC-2` 的隐式排列精确分解、双向充要条件与零额外量子门布局推入及消费者契约边界；**(iv)** `allow_swaps=False` 会牺牲隐式交换带来的逻辑 2q 优化收益，而布局推入在不损失等价的前提下保留显式物化臂的优化质量（非劣界检验）。

## 1. 文献与强基线核查（锁前真实读取层级）

1. **Benchpress** — Nation et al., *Benchmarking the performance of quantum computing software for quantum circuit creation, manipulation and compilation*, *Nature Computational Science* (2025), DOI `10.1038/s43588-025-00792-y`, arXiv:2409.08844。读取 ar5iv 全文中的摘要、§I Results A/B、§III Methods（SDK specific considerations 与指标/验证段）。关键原文事实："we focus on testing the predefined transpilation pipelines in each SDK"，Tket 默认优化级别 2；验证是**结构验证**（如 Staq 的拓扑/门基结构检查），文中**未做酉等价核验**；各 SDK 独立原生评测，未测 `TketPass` 混排。
2. **QCEC / ZX 等价检查排列处理** — Peham, Burgholzer, Wille, *Equivalence Checking of Quantum Circuits with the ZX-Calculus*, IEEE JETCAS 12(4) (2022), DOI `10.1109/JETCAS.2022.3216025`, arXiv:2208.12820。读取 §II-B/C、§III（Equivalence Checking 全节含 permutations、ancillary qubits 与 `|Tr|≈d` 准则）及 §VII 案例说明（pyzx ZX 实现不支持布局排列，QCEC C++ 支持）。原文明确：编译后两电路可仅在量子比特重排下等价，检验必须"accurately track which gate is performed on which qubit"——但默认 naive 位置矩阵检验并不做这件事（E141 的 `ip/fp` 位置索引陷阱即实例）。
3. **弱等价 / 允许输出排列的 CNOT 合成** — Shaik & van de Pol, *Optimal Layout-Aware CNOT Circuit Synthesis with Qubit Permutation*, arXiv:2408.04349v1, DOI `10.48550/arXiv.2408.04349`。读取摘要与 §Preliminaries（parity matrix、Strong equivalence `S` 与 Weak equivalence `W` 定义原文）。弱等价（输出顺序自由但须跟踪最终物理位置）最多省 56% CNOT；**说明输出排列自由度本身已有先验**，我们的定理只针对跨工具隐式排列契约与零门推入边界条件。
4. **tket 编译器** — Sivarajah et al., *t|ket⟩: A Retargetable Compiler for NISQ Devices*, *Quantum Science and Technology* 6(1):014003, DOI `10.1088/2058-9565/ab8e92`, arXiv:2003.10611v3。读取 arXiv 摘要与 ar5iv Transform System（§5 Hoare 三元组前后条件契约原文："Each transform pass has a precondition and a postcondition, so that the resulting compiler pass is a Hoare triple"）；隐式排列细节在截断后未读到的部分如实标注未获取，改以本地 pytket 2.18 源码（`qiskit_convert.py`、`tket_pass.py`）与 pytket 官方手册（`manual_circuit.rst` 明示导出到其他框架时隐式排列通常被丢弃、后端在测量结果处理中处理隐式排列）及 GitHub issues #411/#421/#486/#534 原文核对。
5. **官方插件源码（本地实读全文）** — `pytket/extensions/qiskit/tket_pass.py`（`TketPass.run` 硬编码 `tk_to_qiskit(circ)` 默认 `replace_implicit_swaps=False`，再 `circuit_to_dag(qc)` 返回）与 `qiskit_convert.py`（`tk_to_qiskit` 按 `tkc.qubits` 字典序构建 `qreg_sizes` dict 从而按名称列出寄存器；`warnings.warn` 固定字符串）。基线软件：Qiskit 2.4.1、pytket 2.18.0（`pytket-qiskit` 对应本地版本）、Aer（`qiskit_aer` C++ unitary/statevector）、`tzap` 0.8.0（本实验不混用 `tzap` 作该端点臂，因 `tzap` 解析器拒绝 `u` 门且最小化总门数而非跨工具 pass 插件问题）。

## 2. 确认样本与防泄漏（锁定后固定）

- **输入池静态规则**：纯酉核（仅剥离严格位于所有酉门之后的末端 `measure`/`barrier`，若有任何中间 `measure`/`reset`/条件操作直接排除），经 `qiskit.transpile(basis_gates=['h','x','rz','cx'], optimization_level=0, seed_transpiler=0)` 归一化，`3 <= n <= 10` 且静态输入 NAM `cx` 数 `5 <= cx_nam <= 180`。
- **防污染**：排除一切在锁前探索中可能被 FPO 触碰过的**射影酉矩阵指纹**（全局相位归一化后实虚部量化到 `1e-8` 取 SHA-256；排除集合含全部 45 个试点电路、`qpeexact_n8`/`grover_n8`、pin_perm/probe4/probe2 前段候选的酉指纹，共 89 个指纹）。因此即使不同路径的 QASM 是同一酉变换也不会混入确认集。入选 48 个电路**两两酉指纹互不相同**，未对其中任何一个运行过任何确认臂优化或路由（锁生成器 `make_e142_lock.py` 只做纯静态 QASM 归一化与酉指纹计算，不做 FPO 或路由）。
- **确定性抽样与多寄存器投影**：对剩余候选按 `sha256("e142_confirm_order_v1:" + fp)` 排序取前 **48** 个；偶数索引（24 个）保持原单寄存器（`representation="single"`，`n_qregs=1`）；奇数索引（24 个）做**纯线标签重划分的双寄存器投影**（`representation="multi_split"`，`n_qregs=2`）：按固定循环名字对 `[(za,ab),(data,anc),(pa,qb),(tar,anc),(ra,sa)]`（其中 `(pa,qb)` 与 `(ra,sa)` 为字母序排列、其余 3 个为非字母序，避免稻草人；所有名字均经 `qasm2` 解析实测无 `qelib1` 冲突），切点 `cut = ceil(n/2)`，原位置 `i` 的门操作数原封不动映射到新电路位置 `i`（**不增删一个门，酉矩阵逐元素不变**，已在生成器断言 `|Tr(U_qc0† U_qrep)|/d >= 1-1e-10`）。每个 `q_rep` 序列化为 LF 编码 QASM 提交于 `docs/research/e142_locked_inputs/circ_00.qasm` … `circ_47.qasm`，SHA-256 写入 lock。
- 确认分母固定：**总电路簇数 `N_itt = 48`**（≥30 要求满足），单寄存器层 **`N_single = 24`**（不设任何 `n<8` 的子分片主检验；T2 的 24 个单寄存器电路是一个 `n=24` 簇预注册层）。抽样单位 = 独立源电路（按射影酉去重）；每个电路对 5 个 routing seeds 先在电路内取均值，再按电路聚类 bootstrap。

## 3. 实验臂、拓扑、预算与 oracle

- 输入基线 `qc_in`：锁定的 48 个 `docs/research/e142_locked_inputs/circ_XX.qasm` 逐字节文件（含 `qregs` 标签与顺序）。
- 被审计臂：官方 `pytket.extensions.qiskit.tket_pass.TketPass(FullPeepholeOptimise())` 经 Qiskit `PassManager` 执行。`FullPeepholeOptimise` 用官方默认 `allow_swaps=True`。
- 我们新增的工程修复（锁前完成实现与玩具测试）：`src.wire_contract.SafeTketPass`（`TransformationPass`：先 `replace_implicit_wire_swaps()` 物化隐式排列，再纯按 `(reg_name,index)` 标签映射回原输入 `QuantumRegister` 对象与 `dag.qubits` 顺序，返回 `circuit_to_dag`）；`run_pytket_adapter` 的 `materialize_swaps_aligned`（`matSWAP`）、`no_swaps_aligned` 配 `FullPeepholeOptimise(allow_swaps=False)`（`noSwaps`）、`pushdown_explicit`（`pushdown`，零额外量子门，仅返回 `PushdownContract` 排列元数据）。引擎/规则库/`_commutes` 完全未改，本实验不使用窗口搜索引擎，故无 `EXACT_*` 状态；有限超时一律记 `TIMEOUT`，不写无限或精确最短。
- 路由基线（同口径）：`Qiskit_L3 = transpile(qc_pre, backend=be, optimization_level=3, seed_transpiler=s)`，`s ∈ {0,1,2,3,4}`；`be = GenericBackendV2(num_qubits=n, coupling_map=..., basis_gates=['h','x','rz','cx'], seed=2026)`（物理比特数精确等于电路 `n`；`cx` 为唯一 2q 门，非 NAM 门数单独计数并纳入 `equiv_ok` 门控）。拓扑：`line`（边 `(i,i+1)`，主拓扑）与 `hh`（确定性度 ≤3 树：链 `0..m-1`（`m=ceil(n/2)`），第 `leaf` 片叶子连到不同链节点 `host=leaf-m`；次要描述拓扑，明确标注 `secondary_descriptive_unadjusted`）。
- 等价判据（全局相位契约 `≃`，阈值 `ov >= 1-1e-8`、`uerr <= 1e-8`、`leak <= 1e-8`、`non_native == 0`、`layout_bijective == 1`）：
  - `ov_pos`（位置契约）：直接比较 `U(q_out)` 与 `U(qc_in)` 在各自 `qubits` 位置序上的矩阵（不修正寄存器顺序，不用隐式排列，不加布局）。
  - `ov_label`（标签契约）：对 `q_out` 做纯标签重排（零门）使 `(reg_name,index)` 与 `qc_in.qregs` 顺序一致，再比较酉矩阵——此判据已消除寄存器列出顺序差异，专测隐式排列/门语义是否被改变。
  - 布局复合契约（路由臂）：普通臂用 Qiskit `initial_index_layout(filter_ancillas=True)` 与 `final_index_layout(...)`（取前 `n` 项并核验双射）；`pushdown` 臂用 `WC-2` 复合公式 `ip_comp[i] = ip_pre[pos_pre(l_0[i])]`、`fp_comp[i] = fp_pre[pos_pre(pd^{-1}(l_0[i]))]`。驱动使用外部 C++ `AerSimulator(method='unitary')` 计算稠密酉矩阵；验证器独立重算并用 Aer C++ + 验证器自写纯 numpy 酉模拟器 + Qiskit `Operator` 三路交叉核验。

## 4. 预注册主假说 `H1`（`m = 4` 多重比较 Bonferroni，单检验 `α_j = 0.05/4 = 0.0125`）与备选 `Hb`

**权威终判规则**：`H1` 全家族 `PASS` 当且仅当独立验证器判定 `integrity_pass=True`、`soundness_pass=True`（含 `G_sound`）、且 `T1`、`T2`、`T3`、`T4` 四个预注册检验全部 `PASS`。任一未过则 `H1` 未全家族通过（验证器 `summary.json` 如实写出各分量结果与 `final_H1_verdict`，绝不把一个分量的 PASS 写成全假说 PASS；驱动 `stage_metrics.json` 永不写最终 PASS/FAIL）。

- **T1（官方插件标签级非等价普遍率 > 5%）**：
  - 指标：标签级非等价（`tp_ov_label < 1-1e-8` 或电路 Level-3 运行 ERROR）的确认数 `k1`。
  - 分母：保守 ITT 分母 `N_itt = 48`（所有超时 `TIMEOUT`/错误电路计入分母但**绝不算作已观察到的失败**——选择偏差只会压低 `k1`、对 H1 不利）。
  - 通过判据：单侧精确二项检验 `P(Binomial(48, 0.05) >= k1) < 0.0125`，即 **`k1 >= 7`**（`p(k=7) = 0.00947`）。
  - 同时报告：同时水平 `1-0.0125` 的 Clopper–Pearson 区间、聚类 bootstrap（B=10,000，seed `20261230`）同时区间、完整电路子集比例（明确标注 `complete_case`）以及单/双寄存器层发生率（最弱切片 `strata`）。
- **T2（排除"只是多寄存器命名约定"竞争解释：单寄存器标签级非等价普遍率 > 2%）**：
  - 指标与分母：锁定静态 `n_qregs == 1` 的 24 个电路中 `tp_ov_label < 1-1e-8` 的确认数 `k2`，保守 ITT 分母 `N_single = 24`（超时计入分母、不算分子失败）。单寄存器电路不存在跨寄存器重排，所以 `ov_label` 失败必然是隐式排列丢失/门语义改变。
  - 通过判据：单侧精确二项检验 `P(Binomial(24, 0.02) >= k2) < 0.0125`，即 **`k2 >= 3`**（`p(k=3) = 0.01183`）。同时报告区间与 complete-case 比例。
- **T3（"完全无声"的位置级静默线序重排普遍率 > 2%）**：
  - 指标：即使在 `warnings.simplefilter('always')` 下调用点也**一条 warning 都没发出**（`tp_n_warn_always == 0`）且位置级非等价（`tp_ov_pos < 1-1e-8`）的确认电路数 `k3`。这些电路即使在开发者打开全部警告时也毫无提示地改变了电路位置语义。
  - 分母：保守 ITT 分母 `N_itt = 48`（规则同 T1）。
  - 通过判据：单侧精确二项检验 `P(Binomial(48, 0.02) >= k3) < 0.0125`，即 **`k3 >= 5`**（`p(k=5) = 0.00268`）。同时分解报告 Mode A（位置非等价但标签等价）与 Mode B（标签非等价）计数，以及独立全新子进程默认 warning 过滤器下对全部完成电路顺序跑 `TketPass` 时的 `UserWarning` 块数（验证 `WC-3(4)`）。
- **T4（零门布局推入的安全性硬门与非劣质量）**：
  - `G_sound`（硬门，全部由验证器 Level-3 独立重算判定）：在验证器完成运行的电路上，`SafeTketPass` 位置重叠 `>=1-1e-8` 且 `qubits` 顺序保持的通过率 = **100%**（且检查电路数 `>=40`）；`matSWAP`/`noSwaps`/`pushdown` 逻辑契约重叠 `>=1-1e-8`（及 `push` `uerr<=1e-8`）通过率 = **100%**（`>=40`）；所有完成的路由单元（`Qiskit_L3`/`matSWAP`/`noSwaps`/`pushdown` 两拓扑全部种子）`equiv_ok == 1` 比例 = **100%**、非 NAM 门数全为 0；`pushdown` 额外物化 SWAP 数为 0（由设计恒为 0 并由字段核验）。若 `G_sound` 失败，`H1` 判 `INVALID_SOUNDNESS_FAIL`（绝不加免责声明维持 PASS）。
  - 质量非劣端点：在 `line` 主拓扑上，取 4 个路由臂全部 5 种子均完成的完整配对电路集合 `S_cc`（报告 `n_cc`，要求 `n_cc >= 40`）。每电路先对 5 种子取均值，定义 `d_c = mean_s(twoq_push) - mean_s(twoq_mat)`（正值表示 pushdown 比显式物化多用 CX）。
  - 通过判据：`G_sound == True` 且 `n_cc >= 40` 且 `mean(d_c)` 的电路聚类 bootstrap（B=10,000，seed `20261230`）单侧分位数 `q_{0.9875}`（对应 Bonferroni `1-α_j`）**`< 1.0` CX** 且剔除任一单电路后的 LOCO 均值最大值 **`< 1.0` CX**（防单电路杠杆）。同时报告 `d` 的 W/Z/L、LOCO 范围及 `pushdown` vs `Qiskit_L3` 的**明确标注未校正描述性**结果（不作主强基线优胜声明）。
- **备选假说 `Hb`（独立预注册备选，独立家族 `m_b = 1, α = 0.05`，不计入 `H1` 成败也不因 `Hb` 过而救 `H1`）**：
  - 陈述：在 `line` 主拓扑上，`pushdown`（保留 FPO `allow_swaps=True` 的隐式排列重排自由度、零额外量子门）比从源头禁用隐式交换的 `noSwaps`（`FPO(allow_swaps=False)`）产生**更少的**路由后 2q 门。
  - 指标：同一 `S_cc` 配对集上 `d2_c = mean_s(twoq_noSwaps) - mean_s(twoq_push)`（正值 = pushdown 省门）。
  - 通过判据：`n_cc >= 30` 且聚类 bootstrap（B=10,000）单侧 95% 下分位数 `q_{0.05} > 0` 且 Monte Carlo 符号翻转单侧检验（200,000 次翻转，seed `20261231`）`p_mc < 0.05` 且 LOCO 均值最小值 `> 0`。同时报告精确符号检验 p 值与 `top1` 正贡献占比。若 `n_cc < 30` 判 `INCONCLUSIVE_POWER`；其余未达判据判 `FAIL`。

## 5. 预注册偏差、红队与边界规则

- 随机种子：路由种子 `{0,1,2,3,4}`（5 个固定种子满足 ≥5 要求）；`GenericBackendV2` seed 固定 `2026`；bootstrap 与符号翻转种子见上。FPO 为确定性 pytket pass（同输入同参数重复调用结果确定，E141 已实测 `tzap` 确定、pytket `FullPeepholeOptimise` 在固定线程下确定）。
- 已知反例与边界显式写入 lock：`pd == id`（无隐式排列）电路**保留在 T1/T3 分母中**，且验证器实测 `WC-1(2)` 双向充要（`pd == id` ⇔ 省略隐式排列后标签级酉等价）；`WC-2` 仅适用于纯酉接口或带经典比特重映射的末端测量，中间测量/经典前馈电路在适配器层抛 `NonUnitaryBoundaryError`（玩具单元测试覆盖）。
- 独立验证与红队：
  - 独立验证器（`scripts/verify_e142_wire_contract.py`）不导入 `src.wire_contract` 的契约/重排实现或驱动代码（仅导入被测类 `SafeTketPass` 本身以测试其修复效果），自写标签映射、`pd` 组合公式和 numpy 酉模拟器，在全新 `spawn` 进程池（3 个 worker，BLAS=1，每电路 180s 超时）从 git 提交的锁定 QASM 做 **Level-3 原始输入独立重算**。用 CSV 自身重聚合、Level-3 新算指标与 CSV 对比、6 项真实静态破坏测试（缺行、重复 `row_id`、CRLF 污染、CSV 与阶段统计不一致、lock anchor 哈希错、重复电路 ID）及酉 oracle 负对照（`fp_comp` 任意对调至少一个被拒绝、末端加物理 SWAP 不更新布局被拒/一致更新布局被接受）。
  - 验证器退出码语义（锁定）：`exit 0` 当且仅当 `integrity_pass and tamper_all_passed and soundness_pass`（注意：**`exit 0` 不等于 H1 假说 PASS**，假说被证伪时验证器正常以 0 退出并在 `summary.json` 给出 `final_H1_verdict`）；否则 `exit 2`。锁哈希由 `lock_anchor.json` 与 `git show <lock_commit_head>:docs/research/prereg_e142_lock.json` 双重核对。
  - 干净上下文 AI 红队：测量与验证完成后，在最小证据目录 `runs/redteam_e142_minimal/` 启动不接收期望结论的独立子会话（1 CPU worker），只给原始输入、预注册/锁、CSV、`summary.json` 与 verifier 报告及复现脚本，让它优先攻击设计、基线公平、分母、timeout 处理与恒等式陷阱。红队若坐实零区分力/恒等式/基线压制/lock 造假/分母错位，按规则撤回主张或止损，不只加免责声明。
- 状态与量纲：`OK_EQUIV`、`FAIL_EQUIV`、`TIMEOUT`、`ERROR` 分开计数；CSV 中同时给出全部 `48 × 40 = 1,920` 个计划路由行（超时电路的 40 行标 `status="TIMEOUT"` 且数值留空），电路级 `circuit_status.csv` 固定 48 行；报告电路数、路由单元数与有效/删失分母。墙钟只写入 `logs/`；`summary.json` 与 `stage_metrics.json` 固定键序（`sort_keys=True`）、不含墙钟。实验目录收尾由验证器/收尾脚本最后生成不含自身的 `MANIFEST.json`（相对路径 + SHA-256）。
- 预算：单轮总墙钟 ≤120 分钟；驱动 `workers=2`、验证器 `workers=3`、Aer `max_parallel_threads=1`、BLAS/OMP=1；任何时刻不同时跑 pytest `-n 2` 和重型实验进程池，总 CPU worker 峰值 ≤4（用户自有进程不计入我方 worker 但我方主动留余量）。
