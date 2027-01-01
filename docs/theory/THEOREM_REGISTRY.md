# Theorem Registry（成立结果注册表与已证伪防伪记录）

本文件汇总**经核对数学上成立**（或明确标注为文献事实/有限机器穷举）的结果。当前理论主体是 §1 的 `formal/` 拓扑受限纯 CNOT 机器认证定理组；§2 收录与现役引擎/跨工具契约直接对应的辅助定理及少量仍具参考价值的初等数学注记；已撤回、已证伪主张统一隔离在末尾防伪节，**严禁作为正面结论引用**。

陈述任何定理时必须写清前提与适用边界（尤其是交换关系、生成元集、拓扑连通性、有限 `n` 范围与 size/depth 口径）。局部闭包不动点或规则库内最优均不等于语义酉等价上的全局电路最优（语义等价还可通过共轭规则或 MURM 整段子电路替换实现）。

---

## 1. 主体：`formal/` 拓扑受限纯 CNOT 精确直径、最优代价与下界定理（2026-12-30 独立红队审计通过）

> **模型契约**：耦合图 `G` 每条无向边上允许双向 `CX(c,t)` 与 `CX(t,c)`（无 ancilla、固定线标签、精确 `GF(2)` 线性矩阵相等）；`LNN` 为链 `P_n`，`star` 为中心 `0` 的 `K_{1,n−1}`；距离均指 **CNOT size（门数）Cayley 距离**，**不是并行深度（depth）**。
> **机器证书与复现**：一键脚本 `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/Scripts/python.exe formal/verifiers/verify_all.py`（全部 `require()` 检查，抗 `python -O`），证书 [formal/certificates/verification_summary.json](../../formal/certificates/verification_summary.json)（`all_passed: true`，实测耗时约 236 s）。
> **独立红队裁决**：干净上下文独立理论红队裁决 **`passed: true`、`overall_rating: "sound_with_caveats"`、`fatal_findings: []`**（机器门 [theory_gate.json](../../verification_suite/results/theory_gate.json)，详报 红队审计记录（原 `docs/LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md` §9.1 已在大清理退役，完整引述见 [LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md](../LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md) §9.1） 与 审计结论摘要见 `docs/LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md` §9.1）。红队用自写全空间 BFS（含局部最短路径证书，`local_cert_bad=0`）独立复现 `LNN-D5` 与 `S-DIAM5`；用独立重写的第二套 PDB bounded-A* 证明全部 **39/39** 个 n=6 `unsat_bound` 下界，其中 **15/39** 另有 Z3 `QF_BV` 跨范式 `unsat@cost−1`/`sat@cost` 证明；182 个 `bound=d` 负向对照 0 假 `unsat`；全 16 棵标号 n=4 树 × 全 20,160 矩阵共 322,560 次割秩检验 0 违例。
> **文献核查**：全部引用 arXiv 编号经独立文献审计与红队双重 WebFetch/PDF 核对真实存在（[supplementary/LITERATURE_AUDIT_CNOT.md](supplementary/LITERATURE_AUDIT_CNOT.md) 与 [../REFERENCES.md](../REFERENCES.md)）。完整模型说明与非主张清单见 [formal/README.md](../../formal/README.md)。

| 标签 | 精确陈述（含全部前提与有限范围） | 文献新颖性与诚实边界（经独立审计校准） | 证明/证书位置 |
|---|---|---|---|
| `LNN-D5` | 对 `n=2,3,4,5`，双向链 `P_n` 上 `GL(n,2)` 的 CNOT **size** 直径恰为 **`n²−1`**（`3, 8, 15, 24`），唯一达到直径的矩阵为完全反转矩阵 `R_n`（在 `S_n` 置换中也唯一最大），完整距离直方图精确已知 | **有限 n 精确计算定理，`likely_new`**：KMS（`quant-ph/0701194`）Table 2 给的是最大 **depth** `3,8,10,13`（`n=4,5` 处 `10≠15`、`13≠24` 铁证区分）；KMS size 下界仅 `⌊n²/2⌋+n`。红队自写全群 BFS（群阶 `6, 168, 20160, 9999360`）独立复现 | [lnn_diameter_reversal.md](../../formal/proofs/lnn_diameter_reversal.md) §2；两套独立 Rust 全群 BFS（[full_bfs_hash.rs](../../formal/verifiers/full_bfs_hash.rs) / [full_bfs_rank.rs](../../formal/verifiers/full_bfs_rank.rs)）+ `verify_all.py` + 红队独立 BFS |
| `LNN-REV6`（含另 20 个 n=6 特定矩阵精确 size） | 链 `P_6` 上完全反转矩阵精确 CNOT size **`s_{P_6}(R_6) = 35`**（35 门 witness + 34 步 bounded-A* `unsat_bound`），故全群 `D_CNOT(P_6) ≥ 35`（**不声称 `D_CNOT(P_6)=35`**）；另 20 个 n=6 目标（15 置换 + 5 一般矩阵）及反转的精确 size 覆盖以 [formal/README.md](../../formal/README.md) 为准 | **有限精确 size 机器证明，`likely_new`**；KMS 解析 size 下界在 n=6 仅 24；KMS §5.2 紧接深度猜想有一句 computer searches 歧义句（红队如实保留该 `likely_new` 限定）。39 个 n=6 下界红队第二套 PDB A* 全部复核一致，其中 15 个另有 Z3 跨范式证明（余 24 个跨范式复核列为 caveat） | [lnn_diameter_reversal.md](../../formal/proofs/lnn_diameter_reversal.md) §3；[pdb_exact_prover.rs](../../formal/verifiers/pdb_exact_prover.rs)（`bound=34` 扩展 `970,273` 态、确定性校验和可复现）+ `verify_all.py` Stage 4 |
| `LNN-GEN-UB` | 对所有 `n≥2`，LNN `P_n` 上 `s_{P_n}(R_n) ≤ n²−1`（显式 `n+1` 交替块电路，机器模拟核对至 `n=300`） | **已知结果独立重证（`independent_rediscovery_of_known_result`）**：KMS `quant-ph/0701194` Theorem 5.1（size `n²−1`、depth `2n+2`）。严禁当原创上界宣传，严禁外推一般 n 精确最优 | [lnn_diameter_reversal.md](../../formal/proofs/lnn_diameter_reversal.md) §1（明确署名 KMS Thm 5.1）+ `verify_all.py` |
| `U-1` | 单向链仅允许 `CX(i,i+1)` 的可达群恰为幺下三角群 `UT(n,2)`（阶 `2^{n(n−1)/2}`），BFS 核对 `n≤5` 群阶 `2,8,64,1024` | **标准群论事实独立重证**（单根子群生成幂幺群，Steinberg 1967 / Carter 1972），非新群论定理；证明双向性前提不可去 | [lnn_diameter_reversal.md](../../formal/proofs/lnn_diameter_reversal.md) §4.2 + `verify_all.py` |
| `S-DIAM5` | 星图 `K_{1,n−1}` 全 `GL(n,2)` CNOT size 直径在 `n=2,3,4,5` 精确为 **`3, 8, 11, 16`**，极值个数为 `1, 1, 7, 3`（`n=6` 只证全群 `≥ 19`，`GL(6,2)` 共 `20,158,709,760` 个矩阵未全穷举） | **未见文献发表的有限精确计算定理，`likely_new`**；与全连接 transvection Cayley 图直径（Bataille `2009.13247` / Christensen et al. `2503.01467`）模型不同 | [star_permutation_cnot.md](../../formal/proofs/star_permutation_cnot.md) §§2–3；`verify_all.py` + 红队自写 BFS 100% 复现 |
| `S-PERM` 与 `S-1`/`S-2` | 星图上 `n≤6` 全部 `n!` 个置换矩阵的最优 CNOT size 精确已知（按共轭轨道 `(c0, λ)` 划分，`n≤6` 轨道数 `2,4,7,12,19`，`n=6` 最大置换代价 **19** 由 **15** 个置换达到；置换最大代价序列 `3,8,11,16,19`）。`S-1`/`S-2`（任意 n 共轭代价不变与轨道计数 `Σ p(k)`）全 n 解析成立 | **精确谱表有限 n 新结果，`likely_new`**；`S-1`/`S-2` 本身为初等轨道计数独立重证。红队对全部 720 个置换与 120 叶共轭做了显式独立划分核对 | [star_permutation_cnot.md](../../formal/proofs/star_permutation_cnot.md) §§1–3；全 BFS（`n≤5`）+ PDB `unsat_bound`（`n=6` 全部 19 类）+ witness 模拟 |
| `S-LT8` 与 `S-CENTER` | 中心-叶 `SWAP(0,i)` 精确代价 `3`（全 n）；含中心 r-环代价 `≤3(r−1)`（全 n 拼接上界）；叶对换 `SWAP(i,j)` 代价 `≤8`（全 n 显式 8 门块），精确下界 `=8` 在 **`3≤n≤8`** 由 `verify_all.py` Z3/BFS 证明（另在外部 Z3 补充证书中证到 **`3≤n≤24`**，`n>24` 下界未证） | 上界为已知构造：叶对换 `8` 即 Bosco et al. `2610.37045` Thm 3.1 在距离 `d=2` 处的 `6d−4=8`（明确只说上界未必最优）；增量为有限范围的**精确最优性下界证书** | [star_permutation_cnot.md](../../formal/proofs/star_permutation_cnot.md) §4；`verify_all.py`；补充 Z3 日志 [star_z3_extend.jsonl](supplementary/r7_and_star_z3/star_z3_extend.jsonl) |
| 中间 CNOT 融合精确分离（`S-ISO` 等） | 纯叶 3-环精确最小代价在 **`4≤n≤6`** 等于 `10`；而 `4≤n≤8` 上两段独立最优叶对换串联总代价 `≥16`；`S-ISO`（置换矩阵集合在 CNOT Cayley 图中无相邻边）全 n 平凡成立 | **融合现象与命名来自 Bosco et al. `2610.37045`（已知，非本仓库发现）**；只声称 `10` vs `≥16` 的精确量化证书。循环代价加法分解 `f(l)` 仍为**未证猜想**，严禁当定理引用 | [star_permutation_cnot.md](../../formal/proofs/star_permutation_cnot.md) §§4–5；`verify_all.py` |
| `TR-1`,`TR-2`,`TR-G`,`TR-GI` | 任意树 `T` 任意 `M∈GL(n,2)`，`s_T(M) ≥ LB_tree(T,M)`（沿有向树边割的方向性子块秩亏绝对值之和）；满足每边至多跨一个割的非重叠条件 `(D)` 的一般图上同公式可求和（含独立集隔离推论）；`C_4` 上相邻 `S={1,2}` 给出 `4 > d=3` 反例证明“非重叠/树”前提不可去 | **经典秩变化机制的推广与整理（`refines_known_bounds`），非紧下界**：单割机制见 KMS Lemma 5.2；`LB_tree(P_n,R_n)=2⌊n²/4⌋` **弱于** KMS 的 `⌊n²/2⌋+n`；n≤4 路径与星全群矩阵中**只有单位阵取等**。红队全 16 棵标号 n=4 树全群 322,560 次独立比较 0 违例 | [tree_cut_rank_bound.md](../../formal/proofs/tree_cut_rank_bound.md)；`verify_all.py` + 红队 `docs/LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md` §9.1 独立穷举 |
| `P-1..P-4` | 列子集投影 PDB 抽象状态空间连通（秩 `s` 子空间数 `∏_{i=0}^{s−1}(2^n−2^i)`）、启发式 `h_max`（**只取 max 不求和**）可采纳且一致、有界 A* 返回 `unsat_bound` 即严格证明 `≤bound` 无解、预算/内存/负载耗尽显式返回 `budget_exceeded` | **经典 PDB/A* 方法的自包含实例化证明**（Culberson–Schaeffer 1998；SAT 最优编码已有 Shaik–van de Pol `2504.00634` 先行工作）；红队逐行审计确认无哈希碰撞误配、无 sum 重复计数、无预算耗尽误报 unsat 漏洞 | [column_pdb_exactness.md](../../formal/proofs/column_pdb_exactness.md)；`pdb_exact_prover.rs` + 红队第二实现与 Z3 交叉 |

### 补充探索边界与防伪提醒（务必遵守）

- **`R_7` 区间**：`s_{P_7}(R_7)` 目前仅严格位于 **`[39, 48]`**。下界 `≥39` 的穷举证书为 [r7_fast2_b38.json](supplementary/r7_and_star_z3/r7_fast2_b38.json)（`bound=38` 对应 `unsat_bound_exhausted`、`heap_remaining=0`、`expanded_pops=unique_states=8,658,289`），可用纯 Python 独立脚本 [verify_lit_theory_results.py](supplementary/r7_and_star_z3/verify_lit_theory_results.py) 核对证书字段并模拟 KMS `n²−1` 上界电路（`n=7` 时 48 门）；未找到 `<48` 电路，也未证明 `=48`。
- **作废状态标签警示**：早期未入库探索脚本曾有“超时 break 后未重置默认 status”bug，把堆非空的超时运行写成 `unsat_bound`，产生虚假的 `s(R_7) ≥ 41` 记录（相关文件已删除销毁）。**严禁引用 `s(R_7) ≥ 41`**；`formal/` 正式 PDB prover（`formal/verifiers/pdb_exact_prover.rs`）已经红队逐行审计确认无此 bug。
- **外部 Z3 有限扩展（未纳入 `verify_all.py`）**：星图叶对换 `=8` 的 `k=7` UNSAT 另扩展证到 `n=9..24`（合起来 `3≤n≤24`）；含中心 3-环精确代价 `=6` 证于 `4≤n≤21`（`k=5` UNSAT 加 6 门拼接上界）。由 [star_z3_extend.py](supplementary/r7_and_star_z3/star_z3_extend.py) 生成；`n>24` 叶对换下界与一般 n 解析下界仍未证。
- **小样本外推警示案例**：单向链幺下三角群 `UT(n,2)` 在相邻单向门生成下的 Cayley size 直径实测 `n=2..7` 为 **`1, 4, 8, 12, 19, 26`**——在 `n=3,4,5` 完美拟合 `4n−4`，到 `n=6` 立即偏离为 `19≠20`。群 Cayley 直径公式必须给出解析证明或全空间穷举，不得用 3–5 个点拟合充当定理。
- **`theory_gate` 保留的非致命 caveat**：39 个 n=6 下界中 24 个的第二重独立验证来自独立重写的 PDB A*（同启发式族，39/39 一致），其余 15 个有 Z3 跨范式证明；`LNN-D5`/`LNN-REV6`/`S-PERM`/`S-DIAM5` 的 `likely_new` 受 KMS §5.2 computer searches 措辞歧义的小幅不确定性约束。

---

## 2. 现役代码/测试对应的辅助定理与初等注记

### 2.1 与现役引擎和线契约直接对应的专题（保留独立证明文档）

| 标签 | 精确陈述（含全部前提） | 证明与代码/测试位置 | 适用边界 |
|---|---|---|---|
| `PC-1` | 局部 `d` 维相邻两门算子积 `U_AB` 与 `U_BA` 满足以下等价：(1) 模全局相位成比例；(2) `|Tr(U_AB† U_BA)| = d`；(3) 对易子 `ABA^{-1}B^{-1}` 为标量矩阵；(4) 对一切纯酉上下文 `M,N` 有 `M U_AB N ≃ M U_BA N`。比例相位满足 `λ^d = 1`（`d=2` 时 `λ∈{±1}`，单比特反对易 Pauli 对即 `λ=-1`） | [projective_commutation.md](projective_commutation.md) §1；代码 [certified_landscape.py](../../src/optimisation/certified_landscape.py) `semantic_pair_relation`；测试 [test_projective_theory.py](../../tests/test_landscape_commutation.py) | 纯酉上下文模全局相位；不覆盖测量/前馈分支；局部矩阵检验随联合比特数指数增长 |
| `PC-2` | 对射影交换关系 `I_phase`（`i≠j` 且 `A_iA_j ∝ A_jA_i`）：(1) 相邻交换序列保 `≃`（相位余环 telescoping）；(2) 迹等价 iff 保持依赖对相对次序（依赖 DAG 线性扩展，`O(m²)` 可判）；(3) 对 `≃` 严格不完备：`HXHX = iY` 与 `XHXH = -iY` 模全局相位等价但无 `I_phase` 交换路径 | [projective_commutation.md](projective_commutation.md) §2；`tests/test_projective_theory.py`；引擎 `commutation_mode="semantic_phase"` 与 `tests/test_commutation_modes.py` | 固定门多重集纯排列的充分非必要证书；实证上纯射影交换扩展本身未带来超越 MURM 的端到端增量 |
| `WC-1` | pytket 完整端口酉与显式命令酉只差由 `pd = implicit_qubit_permutation()` 决定的输出线排列（行标签按 `inv_pd[L]` 对齐）；默认 `tk_to_qiskit(replace_implicit_swaps=False)` 在标签端口上 `≃` 完整语义 **iff `pd = id`** | [wire_contract_pushdown.md](wire_contract_pushdown.md) §1；代码 [wire_contract.py](../../src/wire_contract.py)；测试 [test_wire_contract.py](../../tests/test_wire_contract.py) | 纯酉电路、单一标签集；非恒等隐式排列被丢时完整酉矩阵永不 `≃` |
| `WC-2` | 忠实路由电路 `cr` 采用复合布局 `ip_comp[i]=ip_pre[pos_pre(l_0[i])]`、`fp_comp[i]=fp_pre[pos_pre(inv_pd[l_0[i]])]` 与完整 pytket 电路 `≃`，新增 0 量子门；**sound iff 消费者使用复合映射**（纯酉接口，或末端测量配合经典比特重映射） | [wire_contract_pushdown.md](wire_contract_pushdown.md) §2；`src/wire_contract.py`（被 `src/hybrid_opt/logical.py` 调用） | 不覆盖中途测量/前馈而未显式物化或未做经典比特重映射的消费者；返回外部映射元数据而非改写 `TranspileLayout` |
| `WC-3` | 位置序 `O_pos` 与标签序 `O_lbl` 检查互不支配；盲 `∃π` 输出排列接受而不导出 `π` 不 sound；GHZ 等对称态上单一初态模拟对任意输出线排列失明；Python 默认 warning 过滤器按 `(message,category,module,lineno)` 去重使 `K` 个同消息损坏电路最多打印 1 个警告块 | [wire_contract_pushdown.md](wire_contract_pushdown.md) §3；`tests/test_wire_contract.py` | 初等代数与文档化 Python/pytket 语义的边界刻画，非高阶新数学 |

### 2.2 旧“可曝光闭包 / 完备性价格”框架遗留的初等结论（压缩存档，独立专题稿已移除）

以下结论数学上成立但深度初等，服务于已退役的扁平 listing 交换闭包/完备性价格实验路线；无现役引擎模块直接调用其闭包框架。原 7 篇独立专题 `.md` 已在大清理中删除，完整推导可在本地只读 tag `pre-overhaul-2026-12-30` 中查看，此处仅保留结论备查。

| 标签 | 压缩陈述 | 适用边界 |
|---|---|---|
| `EX-1` 与 `CL-3`/`CL-4` | 对只依赖门实例属性的对称反身交换关系 `⊥`，配对 `(g_i,g_j)` 可仅靠相邻交换变相邻 iff 所有中间门均与两端 `⊥` 独立（`D=j-i-1` 次冒泡即够，必要性由依赖对相对次序不变给出）。每次非空交换闭包动作减 2 门，故至多 `⌊m_0/2⌋` 趟终止；停于 `E(L*)=∅` 后任何 `⊥` 交换序列都不能暴露新的 `P` 可约对 | 绑定所选 `⊥` 与单对谓词 `P`；单趟最优选取按右端点升序贪心（跨度两两不交），但不保证多趟合流或全局最优；不覆盖多门模板或内容规则 |
| `T-9` 与 `T-9-C2`（及 `PD-1` 参数更正） | 对有限群 Cayley 片段（直径 `D`）与“源长 `≤L` 连续子词换成测地词”的极大单调规则库，完备性阈值满足 `L*(m) ≤ min(m, D+1)`，故 `m ≥ D+2` 时必有 `L* < m`（证伪普遍长度阶梯 `L*(m)=m`）。2q Clifford 群（11,520 元）在原生基 `{h,x,rz,cx}`（`z,s` 各计 1 门）下精确直径 `D=9`（`D+1=10`） | 仅适用有限群、连续窗口、单调降长规则库；下界取等需局部刚性见证；旧 `D=7` 对应 1,152 元子群而非完整 2q Clifford 群 |
| `RG-L1` 与 `Σ` 非不变量 | 在 `{x,rz,cx}` 相位多项式片段内，规范相位多项式支撑大小 `s(c)` 是酉不变量且旋转数 `R(c) ≥ s(c)`（文献标准结论）。按 `h` 切段定义的支撑和 `Σ(c)` 对固定列表满足 `R(c) ≥ Σ(c)`，但 `hh` 消去合并片段可改变 `Σ`，故 `Σ` **不是酉不变量**、不能当含 H 电路的绝对下界 | 相位多项式规范形与 CNOT-phase 复杂性见 Amy–Azimzadeh–Mosca arXiv:`1712.01859`（原误引 `1709.05547`，2027-01-01 核验更正）；CNOT-dihedral 唯一正规形见 Amy–Chen–Ross arXiv:`1701.00140`；现役相位等价证明使用 `verification_suite/independent_equiv.py`，不依赖闭包间隙分解 |
| BV `k+2` 构造与受限下界 | 秘密大小为 `k` 的 BV oracle 酉恒等于 `H_a (∏_{i∈S} CX_{a→i}) X_a`，可用 `k+2` 门实现；`BV-A` 给出至少 1 个单比特门，`BV-B` 由 Schmidt 秩给出 `cx ≥ ⌈(k+1)/2⌉`；`n≤3` 全部 14 个秘密的受限分区穷举排除“`k` 个 CNOT + 1 个单比特门” | `k+2` 是构造上界而非一般 `n` 的全局最优性证明；`n≥4` 与更多单比特门/更少 CNOT 的分区未排除；现役语料生成不依赖该最优性缺口 |

---

## 3. 已撤回/已证伪结果（严禁引用，仅作防伪记录）

以下旧主张已被证明撤回或证伪；对应旧文件已删除（本次清理移除的 7 篇旧专题注记虽数学陈述成立，也仅属历史框架存档，不应复活其旧实验叙事）。历史快照可在本地只读 git tag `pre-overhaul-2026-12-30` 中追溯。**任何生成文本、注释或文档均不得把下列撤回主张当作成立结果引用。**

- **`QMA-hardness`（CODP / 本问题 QMA-hard 草稿）**：证明含三处致命缺陷已撤回；目前无本问题的 QMA-hardness 定理，属开放问题（外部已知事实仅是 Janzing et al. `quant-ph/0305050` 的非恒等检验 QMA 完全性，与本命题不同）。
- **`T-7` 普遍长度阶梯 `L*(m) = m` 对所有 `m` 成立**：被 `T-9-C2` 证伪；对 `m ≥ D+2` 必有 `L*(m) ≤ D+1 < m`，阶梯在固定群上止于 `D+1`（不排除 `m ≤ D+1` 区间）。
- **`T-10` / `T-10′`（pattern-span 移动数定理及其加权上界）**：`T-10`（`1 + Σ g_k` 对 `L ≥ 3`）被反例证伪；`T-10′` 错误假设填充门能越过未受前提约束的外侧模式门 `s_1..s_{k-1}`，在 717 个真实冻结库实例上确认 **173 处界违例**后撤回（`L=2` 部分存活的等价内容就是 `EX-1`）。同样不再保留 `T-10″` 那套冻结引擎专用复杂侧条件契约。
- **非空 Aaronson–Gottesman（AG）生成器 Phase-1 动作集一般性声明**：由采样代码 bug 产生，撤回；修正后的规范 AG 生成器实验中空动作集成立，但仅限明确写出的生成器契约而非 DAG IR 普遍性质。
- **一般深度相变假说（通用编译景观存在深度相变）**：由实测数据平坦证伪；不得把“相变”当作本项目已成立机制（`arXiv:2608.00189` 用同名词汇研究 SA 自旋模型，与本假说无关）。
- **扁平原型 listing 是生产编译器默认表示的假设**：编译器审计表明 Qiskit/Cirq/tket 在检查的 126 项中 0 项使用扁平原型列表作为核心优化表示（使用 DAG 窗口/pass），因此把扁平原型相邻顺序当成编译器内禀结构天花板的旧“天花板”叙事已随之废弃。
- **纯相邻语义/射影交换扩展优于 MURM**：端到端实证增量为 0（相对 MURM 基线无提升）；机制归因于相位旋转归一化缺失（如 `RZ(0)`/`RZ(±π)` 未先归一化合并）而非单纯相邻交换谓词不够宽。`PC-1`/`PC-2` 只作为 soundness 与可判定性边界定理保留。
- **一般随机优化器共享 Phase-1 天花板（旧 `FR-2(b)` / `Conjecture C1`）**：被 3 门反例 `[H(q0), X(q1), H(q0)]` 证伪（先做无支持重叠的 `SWAP` 使两个 `H(q0)` 相邻再消去可得 `[X(q1)]`）。仅存“初始无相邻可约对 ⇒ Greedy 无一步动作”的谓词重述与受限插入/删除债务计数。
- **旧 `Theorem 5` 原高概率集中证明、旧一般 `Theorem 6`、`Theorem 8`（Haar 不可压缩/有界窗口极限）及 `Theorem 2d`**：原证明撤回/无效（`Thm 8` 不相容前提、Haar 随机酉与浅层随机门序列混淆；`Thm 2d` 多门酉按单线错误因子分解）。
- **`s_{P_7}(R_7) ≥ 41` 与“循环代价加法公式已证”**：前者源自超时误标 `unsat` 的标签 bug（有效下界仅为 39），后者仍是未证猜想，均严禁作为定理引用。

