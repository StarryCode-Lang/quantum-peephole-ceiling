# 最接近的 6 篇（2026-12-15 W5，第 31 轮）

每篇三句：① 它解决什么 ② 我们的**可检验**差异 ③ 它若成立会改变我们的**哪项实验或主张**。
每篇标注**实际读到哪一层**（原文 / 只读到摘要 / 二手引用）。未读到的部分一律写明，不作断言。

---

## 0. 本轮两条判据（务必写进 related work）

**(a) 检索重点 1 有先前工作，但方向与我们相反。**
Iten et al. 的 Outlook 把「只用成对交换规则」明确列为**未解决问题**：
> "Firstly, we only consider pairwise commutation relations in this work. In general, it could
> happen that in a circuit C=(C1,C2,C3), no gates commute pairwise, but the unitary corresponding
> to (C1,C2) could commute with the unitary corresponding to C3. ... However, multiplying gates to
> check commutation relations is computationally expensive and we leave it for future work to find
> an efficient and practical implementation of this."

Wang & Cong（arXiv:2612.06602，2026-12-03）把这条 open problem 做了一半：给出**块**交换的充要判据 PCDC。
Yang et al.（arXiv:2608.11579）量化了「保守的结构化交换判定」的代价。
**这三篇讲的都是「谓词太弱」（块级酉可交换但成对不可交换）。**
**本轮 W2 主攻实验问的是相反方向：语法规则表把成对语义可交换的门判成不可交换（过保守）。**
二者不是同一个缺陷，必须在 related work 里分开陈述，否则会被误读成已被覆盖。

**(b) 检索重点 2 的新颖性声明必须收窄。**
第 30 轮结论「没有任何先前工作覆盖 commutation closure 步数界」**不成立**。
Felsner & Reuter（1999）在线性扩展图上已给出闭式：**两个线性扩展之间的相邻换位路径长度 =
二者次序相反的元素对数**。这正是 trace 理论 / Cartier–Foata 一系的核心事实。
我们仍可主张新颖的部分必须改写为：**在门交换依赖关系下、把模式的门「聚拢」所需的最少相邻交换数**
（gathering 目标函数，而非两个给定线性扩展之间的距离），以及它对优化效果的预测力（E107/E117）。

---

## 1. Exact and practical pattern matching for quantum circuit optimization

`2019-09-11 · arXiv:1909.05270v2 · ACM TQC 3(1) 2022 · DOI:10.1145/3498325`
**已读**：arXiv HTML 全文。Lemma 2.2、Lemma 2.3、Outlook 段落均逐字引用。

- **它解决什么**：把电路规范成 DAG（只为不可交换的门对加边），Lemma 2.2 证明规范形与成对交换的具体路径无关，
  Lemma 2.3 给出交换可达性的**充要**判据（原文）：
  > "**Lemma 2.3 (Necessary and sufficient condition for interchanging gates).** Given a circuit C with a
  > canonical form G and two indices i<j, then the following two statements are equivalent: 1. [i,j]_C = 0,
  > 2. G_j ∉ Succ(G_i, G)."
  其中 `[i,j]_C = 0` 的定义是「可以通过成对交换把 C_i、C_j 的次序互换」。
- **我们的可检验差异**：它判「能不能换过去」（布尔），我们算「要换几次」（闭式整数）。
  它全文对相邻交换的**次数**没有任何界、计数或代价模型。
  它的 Outlook 把「成对交换 vs 精确酉可交换」写成**公开的未解决问题**，并说明理由是乘法代价高。
- **它若成立会改变什么**：**不推翻我们，反而是我们 W2 实验的最强外部背书**——
  它承认精确酉判定是 open problem。我们的 W2 实验正是在测「把语法表换成精确语义 oracle 是否改变首逃逸深度精确性」。
  实验上：DF-7 的「可达」判定应与 Lemma 2.3 的 DAG 判据做一次交叉验证（我们 L0/L1/L2 假阳性恒 0，
  Iten 判据在反例 `H₀ X₁ Z₀ X₂ H₀` 上必须也报不可达）。

## 2. Exploiting Pauli Commutation Don't-Cares for Global Clifford+T Optimization

`2026-12-03 · arXiv:2612.06602v1 · arXiv (quant-ph) · 无 DOI、无会议（Comments: 7 pages, 10 figures, 1 table）`
**已读**：arXiv HTML v1 全文（Theorem 1 与 PCDC 构造）。

- **它解决什么**：对 Clifford-framed phase polynomial（CFPP）**块**给出交换的**必要且充分**判据。
  原文：
  > "**Theorem 1 (Swap rule).** Two CFPPs U and V commute if and only if, for every assignment λ of the
  > preserved eigenvalues, û_λ(a) ≠ 0, v̂_λ(b) ≠ 0 ⟹ a·b = 0 for all a,b ∈ F_2^ρ. Equivalently, the
  > binary spans of the nonzero indices of û_λ and v̂_λ are orthogonal over F_2 for every λ."
  它明确指出普通成对交换是 `ρ=0` 的特例、四旋转 MCR 是 `ρ=1` 的特例，二者都只覆盖 `ρ ≤ 1`。
  并量化了弱谓词留下的最优性间隙：MCR-only 在 `𝕀^(1)` 类上留 9.1×、在 `𝕀^(+)` 类上留 16.7× 几何平均间隙，
  完整 PCDC 引导的 GTO 把两类都降到最优。
- **我们的可检验差异**：它证明「弱交换谓词会漏掉真实可交换性」，这**支持**我们 W2 的动机，
  但它测的是**块级**（多个门乘起来的酉），我们测的是**成对**门被语法表误拒。
  它对相邻块交换的**次数**既无计数也无界：搜索是势函数 `Φ` 驱动的贪心
  （`Φ = Σ_B(|B|−t(B)) + α Σ_x max_{e∋x} g(e)/(|e|(1+b(e)))`，`b(e)` 是超边跨度内的阻塞者数），
  「若没有单个交换能提高势函数，则尝试一个合法交换序列」——无长度界。
  它只有**搜索规模**限制（>640 旋转切成 320 旋转窗口；PCDC 测试仅对 `ρ ≤ 12` 且特征值赋值 ≤ 4096 执行）。
- **它若成立会改变什么**：**要求我们把 W2 的结论写成双向的**。
  若我们的语义 oracle 只在成对层面放宽，PCDC 提示块级放宽是另一个正交维度——
  我们的「首逃逸深度逐条精确」结论只在**成对语义**下成立，不得外推到块级。
  它同时是 2026-H2 最强的**交换重排基线**，必须进 related work。

## 3. The Linear-Extension-Diameter of a Poset

`1999 · SIAM J. Discrete Math. 12(3), pp. 360–373 · Felsner & Reuter`
**已读**：作者 PDF 全文（pdftotext），Theorem 1、Theorem 2、不等式 (1)–(5)。
**DOI 未核实**（未访问出版商页面），卷期页码取自引用它的文献列表。
**NP 完全性为二手引用**：arXiv:1108.1439 与 arXiv:0907.1793 都把「LINEAR EXTENSION DIAMETER 是 NP 完全」
归于 Brightwell & Massow；**Brightwell–Massow 原文未读**。

- **它解决什么**：定义线性扩展图 `G(P)`——顶点是 P 的线性扩展，两顶点相邻当且仅当二者只差**一次相邻换位**
  （即交换一对**不可比**元素）。原文：
  > "An easy fact about G(P) is that any pair L1, L2 of linear extensions is connected in G(P) by a path
  > whose length equals the distance between L1 and L2. Hence, led(P) is exactly the graph diameter of
  > the linear extension graph G(P)."
  > "**Theorem 1** The linear extension diameter of P equals the number of incomparable pairs of a minimum
  > two-dimensional extension of P."
  > "**Theorem 2** For a poset P the following two statements are equivalent: dim(P) ≤ 2 and led(P) = inc(P)."
  并给出一般界 `led(P) ≤ inc(P)` (1) 与 `led(P) ≤ inc(P) − (dim(P) − 2)` (2)，
  以及下界 `max_C inc(C) ≤ led(P)` (3)、`⌈2·inc(P)/dim(P)⌉ ≤ led(P)` (5)。
- **我们的可检验差异（关键）**：这是**把我们的「commutation closure 步数」新颖性打掉一半**的文献。
  「两个线性扩展之间的最少相邻交换数 = 次序相反的元素对数」已是 1999 年的定理。
  我们的 `min(k, L−k)` 型闭式不是这个距离，而是**聚拢（gathering）**目标：
  把模式的门凑到一起所需的**最少**相邻交换数，在门交换依赖关系下取最小。
  这个目标函数在 trace 理论里没有被 Felsner–Reuter 覆盖。
- **它若成立会改变什么**：
  1. 第 30 轮的「无人覆盖 commutation closure 步数界」**必须改写**（见 §0(b)）。
  2. **最便宜的等价/差异测试**（建议 W1 执行）：对一批窗口，用 `G(P)` 上的 BFS/直接计数
     （discordant pair count）算出「把模式门聚拢」的最小相邻交换数，与 `Φ = 1 + Σ_k g_k·min(k, L−k)` 逐条比对。
     若全部相等，说明我们的闭式**就是** discordant-pair 距离在聚拢目标下的特例，新颖性只能落在
     「聚拢目标的最小化」与「对优化效果的预测力（E107/E117）」上；
     若出现不等，那正是我们闭式与 trace 理论的距离，需要在定理里显式区分。
  3. 反过来，`led(P)` 的 NP 完全性（二手引用，待核）是**正面证据**：
     一般情形下连直径都难算，我们给出的是结构化闭式。

## 4. Efficient Compilation for Hamiltonian Simulation via Global Binary Symplectic Form Simplification（Symphony）

`2026-08-13（标识符）· arXiv:2608.11579v3（HTML 头标 2026-10-29）· arXiv (quant-ph)`
**已读**：摘要 + §5.5.2 消融（Table 5）。正文其余部分**未读**。

- **它解决什么**：在 Pauli 串的 binary symplectic form 上做全局简化 + 保因果的块重调度。
  它明确对比「纯结构化依赖」与「精确代数交换关系」，并给出数字（原文）：
  > "Simply honoring frame-induced precedences (ASAP w/o Commute) removes 60.3% of the depth on average on
  > HamLib... Layering our exact algebraic commutation relations on top (ASAP w/ Commute) further relaxes
  > conservative dependencies, widening the average depth reduction to 63.5%... they feature mutually
  > commuting low-weight terms that purely structural models needlessly serialize."
- **口径定义（应 W2 回请补入，逐字）**：Symphony 这 3.2 个百分点是**深度**口径，不是门数节省。
  > "**Table 5. Ablation study on ASAP and commutativity-optimized scheduling across the HamLib benchmark
  > suite. Trivially ordered circuit results are used as the reference. Only improvements in two-qubit
  > circuit depth are shown.**"
  > "[Table 5] isolates the rescheduling pass, reporting two-qubit depth relative to a trivially ordered
  > emission stream."
  即：指标 = **two-qubit circuit depth**，基线 = **trivially ordered emission stream**（未经重调度的平凡顺序电路），
  且图注明确「Only improvements in two-qubit circuit depth are shown」——
  **该调度消融完全不报告 gate-count savings**。
  门数指标只出现在 §5.5.1 的自适应两比特发射阈值消融里，且那里报告的是**退化**（`ρ=0` 深度退化 112.5%、
  门数退化 6.8%；`ρ=1` 门数牺牲 8.8%；化学类 `ρ=0.5` 门数 +9.7%），不是交换谓词带来的节省。
  摘要的 59%/91% 是**全流程**口径：
  > "Across the generic Hamiltonian simulation benchmarks in HamLib, Symphony achieves average reductions
  > of 59% in two-qubit gate count and 91% in circuit depth."
  **因此与 W2 的门数节省（best_cost 4→3、6→5）不可直接换算**；只能按「方向一致、口径不同」表述，
  且 Symphony 侧**没有**任何「保守交换判定损失了多少门数」的可比数字。
- **我们的可检验差异**：这是**「保守交换判定会损失优化效果」的第一份量化证据**（60.3% → 63.5%）。
  它用局部酉矩阵检查判定交换，没有可达性谓词、没有步数界、没有首逃逸深度这类量。
  它损失的是**深度**，我们预测的是 **saving**（E107 exact 0.99267 / E117 离样本 0.97992）。
- **它若成立会改变什么**：给 W2 实验提供**外部效度锚点**——
  若我们的语义 oracle 放宽后 saving 曲线不动，与这篇的 3.2 个百分点增益形成对比，
  必须解释「为什么在 peephole 窗口里过保守性不改变结果、在 Hamiltonian 块调度里改变结果」。
  这是本轮 W2 报告里必须回答的一句。

## 5. Retromorphic Testing of Quantum Compiler Passes（RetroQ）

`2026-10-08 · arXiv:2610.11195v1 · arXiv (quant-ph; cs.SE)`
**已读**：摘要 + Introduction。**逐 bug 的 Results 章节未读**（WebFetch 超时，只拿到前 15000 字符）。

- **它解决什么**：用 retromorphic testing（正向程序 + 其逆）做编译器 pass 的黑盒验证，
  在 PennyLane 与 Qiskit 上复现已有 bug 并发现新缺陷。原文（摘要）：
  > "...uncovered previously undetected defects, such as flawed symbolic parameter handling,
  > **incorrect commutation logic**, failure to recognize self-adjointness of gates, and runtime crashes."
  Introduction 进一步写：
  > "...and **incorrect commutation logic that led to invalid gate removals**."
- **我们的可检验差异**：它证明**交换逻辑写错会静默产出错误电路**，
  但它不做「语法谓词 vs 语义谓词」的对照实验，也不测可达性阶梯。
  我们关心的是：过保守的语法表**不会**产生错误电路（假阳性恒 0），只会**少**发现机会。
  这两种失效模式方向相反，必须区分。
- **它若成立会改变什么**：**给 W2 提供现成的廉价语义 oracle**。
  建议：W2 的语义 oracle 实现后，用 RetroQ 式的 retromorphic 检查
  （施加 pass 后再施加逆，检查是否回到原电路）验证 oracle 自身无假阳性。
  这是本轮**最便宜的新增实验**，只需复用我们已有的精确等价判定。

## 6. Fast Quantum-Circuit Superoptimization（MURM）

`2026-09-15（arXiv abs 页 v1 日期）· arXiv:2612.08014v1 · arXiv (cs.PL; quant-ph)`
**日期冲突**：abs 页写 `[v1] Tue, 15 Sep 2026`，但标识符 `2612.08014` 编码 2026 年 12 月。两者都已登记。
**已读**：摘要 + §2.1/2.2。

- **它解决什么**：把「射影酉 ↦ 实现它的最小代表电路」做成映射（MURM），用酉的指纹做索引，
  对每个有界子电路做**一趟线性扫描**替换；用符号（cyclotomic）算术保证 soundness；
  声称优化质量匹配或超过最好的优化器/超优化器，并可扩展到百万级操作。
- **我们的可检验差异**：它的被解释量是**最终电路规模**，不是交换次数；
  它**不做交换重排**（只在有界子电路上按酉等价替换），因此与我们的可达性/步数问题正交。
- **它若成立会改变什么**：它是**比 Quartz/Qsymb 更强的 2026-H2 优化基线**。
  若它在我们同一批面板上以更少的门数达到相同或更好的 saving，
  我们的效应量定律（E107/E117）的**基线压力**上升：必须说明 DF-7 的结论对规则库/优化器选择不敏感，
  或把 MURM 列为面板上的可选重测项。

---

## 附：本轮其余必引（不逐篇展开）

| id | 标题 | 划界一句 |
|---|---|---|
| arXiv:2610.29095 | Fast Template Matching for Quantum Circuits Using Hypergraph (DAC'26, DOI:10.1145/3770743.3804087) | 超节点 = 完整交换等价类，被解释量是匹配时间（11–606×），不判步数。第 30 轮已读，本轮未重读。 |
| arXiv:2609.01762 | Synthesis of Compact and Expressive Quantum-Circuit Optimizations (Qsymb) | `L;S=S;R` 是代数恒等式，从不通过交换重排门序。规则库轴。 |
| arXiv:2204.09033 | Quartz: Superoptimization of Quantum Circuits | (n,q)-完备 ECC 集 + 代价回溯；子电路匹配纯拓扑，不做交换移动。 |
| arXiv:2501.14447 | Quantum Circuit Optimization by Graph Coloring | 交换电路深度最小化归约为点着色；目标量是深度。 |
| arXiv:2503.03227 | SSR: A Swapping-Sweeping-and-Rewriting Optimizer | 四条固定局部 SWAP/CNOT 规则 + 遗传算法；无定理、无步数界。 |
| arXiv:2401.02091 | Termination of Rewriting on Reversible Boolean Circuits as a Free 3-Category Problem | 只给终止性（良基序），递减序列长度界不可用；不含门交换重排。 |
| arXiv:2607.20170 | Quantum Term Rewrite Systems: Applications to Complexity Analysis | 归约长度上界 ≠ 单次匹配的交换数。 |
| arXiv:2611.02192 | Concatenation Locality under Successive Adjacent Transpositions (cs.IT, 2026-11-01) | **误命中**：信息论里纠正相邻换位的码，与量子电路无关。记录以免下轮重复检索。 |

## 附：只读到摘要 / 二手引用的条目（不得当作已核实）

- arXiv:2609.35239 *Computational Complexity of Clifford Template Compilation*：只读到二手中文摘要。
- Brightwell & Massow *Diametral pairs of linear extensions*（SIAM J. Discrete Math. 27(2), 2013, 634–649）：
  **未读**，仅由 arXiv:1108.1439 / arXiv:0907.1793 引用。
- Qiskit GitHub issue #16782（CommutativeCancellation 跨非交换 RY 取消 CX 对）：
  **非同行评议**，仅作工程背景，不进 novelty 论证。
