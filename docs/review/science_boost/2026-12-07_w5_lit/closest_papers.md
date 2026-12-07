# 最接近的 5 篇（2026-12-07 W5，第 30 轮）

每篇三句：它解决什么 / 我们的可检验差异 / 它若成立会改变我们的哪项实验或主张。
所有定理陈述均读自原文（PDF 全文抽取），非摘要。

## 0. 本轮最重要的判据（本轮新发现，务必写进 related work）

Iten 等人的 **Lemma 2.3** 给出的是**全局**交换可达性谓词：
`[i,j]_C = 0  <=>  G_j ∉ Succ(G_i, G)`，其中 `[i,j]_C = 0` 的定义是
「可以通过成对交换把门 i、j 的次序互换」。
本轮主控证伪的 `T-10'` 上界，其假设写成「gap k 内的门与 `s_k`、`s_{k+1}` 交换」——
这是**局部**条件，比 Iten 的全局条件严格更弱。
最小反例 `H₀ X₁ Z₀ X₂ H₀`（模式 `H₀ X₁ X₂ H₀`）在 Iten 的判据下**同样无匹配**：
DAG 中存在 `H₀ → Z₀ → H₀` 两条不可交换边，两个 `H₀` 被 `Z₀` 在依赖序上永久隔开。
**结论**：Iten/Hong 没有踩同一个坑；踩坑的是「只用相邻模式门交换性」这一步数上界构造。
`T-10'` 的正确修法是把假设换成 Iten Lemma 2.3 的全局闭包（或等价的 DAG 可达性），
而不是继续在局部假设上加条件。

---

## 1. Exact and practical pattern matching for quantum circuit optimization

`2019-09-11 · arXiv:1909.05270 · ACM TQC 3(1) 2022 · DOI:10.1145/3498325`

- **它解决什么**：把电路规范化成 DAG（只为不可交换的门对加边），在此上做模板匹配，
  Theorem 3.8 证明找到**全部** maximal match，Theorem 3.9 给出
  `O(|C|^(|T|+3) |T|^(|T|+4) n_C!/(n_C-(n_T-1))!)` 的最坏复杂度；
  Lemma 2.2 证明规范形与成对交换的具体路径无关，Lemma 2.3 给出交换可达性的**充要**判据。
- **我们的可检验差异**：它把「能不能换过去」判到**精确**（布尔），我们把「要换几次」算成
  **闭式整数**（`Φ = Σ_k g_k·min(k, L-k)`，加 1）。它全文没有任何一处对
  相邻交换的**次数**给出界、计数或代价模型——`[i,j]_C` 只是谓词。
- **它若成立会改变什么**：不会推翻我们；反而**收紧**我们的假设。
  必须在 related work 里显式引用 Lemma 2.3，并说明 `T-10'` 的正确假设是全局闭包。
  实验上：应把 DF-7 的「可达」判定与 Iten 的 DAG 判据做一次交叉验证
  （我们 L0/L1/L2 假阳性恒 0，Iten 判据在反例 `H₀ X₁ Z₀ X₂ H₀` 上必须也报不可达）。

## 2. Fast Template Matching for Quantum Circuits Using Hypergraph

`2026-10-21 · arXiv:2610.29095 · DAC '26 · DOI:10.1145/3770743.3804087`

- **它解决什么**：把可交换门**塌缩成一个超节点**，超节点「存储整个代数等价类」，
  保留局部连通性；证明该表示同时保持交换性与**规范性（canonicity）**，
  相对 Qiskit 的 DAG 实现取得 11–606× 加速且优化质量相同。
- **我们的可检验差异**：它的被解释量是**匹配时间**（11–606×），不是**交换次数**。
  「代数等价类」= 迹等价类（Mazurkiewicz trace），与 Iten 的 `≡_comm` 同义，
  因此它的匹配语义与我们的可达性语义一致；但它同样只判可达，不计步数。
- **它若成立会改变什么**：它是**最强比较基线**候选。PRX Quantum 轨的「单步律」实验
  必须在同一批电路上给出 HG 匹配器的可达判定，与 DF-7 三级阶梯逐条对齐；
  若 HG 报「可达」而我们报 L0/L1/L2 全否，则我们的假阳性恒 0 声明被证伪。
  这是本轮唯一需要新增的交叉验证实验。

## 3. Synthesis of Compact and Expressive Quantum-Circuit Optimizations (Qsymb)

`2026-09-01 · arXiv:2609.01762 · Proc. ACM Program. Lang. 10(OOPSLA2) Art.318`

- **它解决什么**：把重写规则规范成 `L; S = S; R` 的**规范符号规则**（S 为符号子电路变量），
  Theorem 5.1 / Lemma 5.6 证明其在 (n,q) 界内构成紧凑生成核，
  Theorem 5.11 证明不可导出性，Lemma 5.13/5.14 + Fig.10 的四条 anchoring 推理规则
  派生「锚定规则」，在 IBM-Eagle / Nam 门集上两比特门削减优于 Qiskit/Guoq/Quartz/TKET/Queso。
- **我们的可检验差异**：`L; S = S; R` 是**代数恒等式**（S 是共轭门，Lemma 5.3/5.4 由谱定理构造），
  不是交换可达性条件；它的匹配把 S 绑到任意子电路，**从不通过交换重排门序**。
  我们的规则库是给定输入，问题是「模式能否被拼到一起、要几次交换」；量纲不同。
- **它若成立会改变什么**：会**加强我们的规则库基线压力**。它声称在同样门集上
  击败 Quartz/Qiskit，因此我们若用旧规则库做「规则库固定」前提，
  应说明 DF-7 的结论对规则库选择不敏感（规则库是参数，不是结论），
  并在 `E110`/`E115` 的面板上补一个 Qsymb 规则库的可选重测。

## 4. Termination of Rewriting on Reversible Boolean Circuits as a Free 3-Category Problem

`2024-01-04 · arXiv:2401.02091 · arXiv (cs.LO)`

- **它解决什么**：把可逆布尔电路表示为自由 3-范畴 Toff，
  Lemma 2（Termination Lemma）+ Proposition 2 + Theorem 1 证明其上重写**终止**，
  方法是把 Toff 映到一个 3-范畴 Move 的 3-函子（对 3-胞严格），
  并用字上的良基序（先按长度再按字典序）作递减度量。
- **我们的可检验差异**：它的重写规则是**代数**的（结合律、局部单位元、Toffoli 恒等式、
  加/去恒等门以伸缩导线），**不含门交换重排**；且终止性证明只给良基序，
  递减序列长度至多为「小于 f(ε⃗) 的字的个数」——一个不可用的巨大界，
  不是多项式/常数步数界。
- **它若成立会改变什么**：不改变我们的任何实验。它是「量子电路重写终止性」这一
  理论邻域最接近的成果，必须引用以划清「终止性 ≠ 步数界」；
  反过来说，我们若要主张「多项式步内闭合」，本篇说明这条路上只有终止性、没有界，
  这本身是新颖性的正面证据。

## 5. SSR: A Swapping-Sweeping-and-Rewriting Optimizer for Quantum Circuit Transformation

`2025-03-05 · arXiv:2503.03227v4 (2026-06-22) · arXiv (quant-ph)`

- **它解决什么**：QCT 后处理优化器，用**固定局部**的 SWAP/CNOT「广义交换规则」（Fig.7 四条）
  经遗传算法随机重排电路，再用 sweeping 抽 CNOT 子电路、SAT 求解深度最优重写；
  相对 CBIR/Q-Synth 深度平均改进 16.59%。
- **我们的可检验差异**：它的「交换规则」是**四条固定模式**的局部重写，不是可交换性关系；
  由遗传算法随机应用，**全文无定理、无步数界、无可达性判定**。
  它的目标是路由后深度，我们的目标是单条 peephole 规则在窗口内的可达性与最少交换数。
- **它若成立会改变什么**：只影响 related work 的完备性（必须引用以说明
  「交换重排」在工程上被当作随机搜索启发式，而非被解释量）。
  它**不能**作为我们步数律的基线：无确定性、无精确实例。

---

## 附：其余必引（不逐篇展开）

| id | 标题 | 划界一句 |
|---|---|---|
| arXiv:2204.09033 | Quartz: Superoptimization of Quantum Circuits | (n,q)-完备 ECC 集 + 代价回溯搜索；子电路匹配纯拓扑，不做交换移动，无步数界 |
| arXiv:2501.14447 | Quantum Circuit Optimization by Graph Coloring | 交换电路深度最小化归约为点着色；目标量是深度不是交换次数 |
| AD1132217 | Commuting Compositions for Quantum Circuit Reduction (Cole, AFIT 2021) | 枚举 3–5 比特上 Toffoli/CNOT/NOT 的三层交换组合；是普查，不是步数律 |
| arXiv:2607.20170 | Quantum Term Rewrite Systems | QTRS 终止性证书 + 归约长度上界；序列长度 ≠ 单次匹配的交换数 |
| arXiv:2607.19059 | On the completeness of transformation rules in reversible logic synthesis | 无辅助位下规则集表达完备性；是我们结论的前置条件而非竞争结论 |

## ancilla 方向

本轮轴 E 的 ancilla 检索（`e_ancilla_commute` / `e_ancilla_synthesis_swap` /
`e_reorder_ancilla`）**未发现**任何「用辅助位做门重排以促成规则匹配」的工作。
命中的 ancilla 论文全部属于三类的合成/资源估计（`Exact Unitary Synthesis`、
`Ancilla-Free Exact Dicke-State Synthesis`、`MBUndo` 等），
与「filler 构造」无重叠。**这是新颖性正面证据，不是检索失败**（arXiv 侧覆盖正常，
仅 OpenAlex 因 429 全灭，见 `source_failures.json`）。
