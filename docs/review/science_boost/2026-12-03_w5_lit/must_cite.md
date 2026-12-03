# 必引清单（2026-12-03 W5 文献扫描）

上限 15 条，实收 15 条；每条三句：它做什么 / 与本项目区别 / 是否构成优先权。
本项目主张（E110 修正后，round 28 定稿）：给定规则库，模式出现的最少交换数为
`1 + Σ_k g_k·min(k, L-k)`，其中 `g_k = p_{k+1}-p_k-1`；`L=2` 退化为 `h*=D+1`。
原式 `1+Σg_k` 已被 E110 在 `L≥4` 上以 194/204 反例推翻：210 条合成实例中 6 条因模式不隔离而剔除（SKIPPED_NON_ISOLATING），
余 204 条全部为精确状态（无 TRUNCATED），其中 194 条与旧式矛盾、10 条通过且全为 `L=3`。
修正式在 round 2 的 121/121 条双向证书实例上精确（另 77 条因 20k 状态预算无见证、6 条由非目标规则提前收尾）。

引用口径：可写“`L=2` 已在三个面板验证、`L≥3` 的定量部分由 E110 修正”；
不可写“`T-10` 在 `L≥3` 上成立”。

本轮扫描新增候选未见直接给出“最少交换数 = 模式跨度函数”的条目；direct 计数为 0，所有 direct 候选必须附三句人工划界。

## 1. Fast Template Matching for Quantum Circuits Using Hypergraph

`2026-07-26 · arXiv · arXiv:2610.29095 · DOI:10.1145/3770743.3804087`

- 该文用超图表示做量子电路模板匹配，显式处理交换性以降低匹配复杂度。
- 它的交换是搜索加速手段，没有把“交换次数”当作被解释量；本项目把交换次数作为可测量，`G`/`min(k, L-k)` 与 `escape_depth` 逐条对齐。
- 不构成优先权：它没有把交换次数写成模式跨度的函数。

## 2. On the completeness of transformation rules in reversible logic synthesis

`2026-07-21 · arXiv · arXiv:2607.19059 · DOI:10.48550/arxiv.2607.19059`

- 该文证明可逆电路变换规则集（含 template-based rewriting）在无辅助位情形下的表达完备性。
- 它谈的是“哪些变换能被规则集表达”，本定理谈“单次重写要走几步交换”；量纲不同。
- 若其完备性成立，恰好是本定理的前置条件而非竞争结论：下界只依赖交换生成与依赖阻挡。

## 3. Evaluating the Effect of the Order of Optimization Passes in Quantum Circuit Optimization

`2026-09-24 · arXiv · arXiv:2609.29406 · DOI:10.48550/arxiv.2609.29406`

- 该文用 Qiskit 系统评估 16 个优化 pass 的成对顺序对深度与门数的影响。
- 本项目不研究 pass 排序，而是把单条规则的重写可达性写成交换次数的闭式函数。
- 不构成优先权：它给出顺序敏感的实证，没有给出“跨度内门数 = 最少交换数”的命题。

## 4. Quantum Term Rewrite Systems: Applications to Complexity Analysis

`2026-07-22 · arXiv · arXiv:2607.20170`

- 该文提出量子项重写系统 QTRS，并给出终止性证书与归约长度上界。
- 本项目的 `1 + Σ_k g_k·min(k, L-k)` 是单次模式出现的最少动作数（`L=2` 退化为 `D+1`），不是整条归约序列的长度上界。
- 不构成优先权：量纲不同（序列长度 vs 单次交换数），不可互相推出。

## 5. On the Reachability Problem on Monoid-Labelled Undirected Graphs

`2026-06-19 · arXiv · arXiv:2606.21103`

- 该文研究幺半群标号无向图上的标号可达性问题及其空间复杂度刻画。
- 本项目把电路重写实例化为模式跨度上的交换计数，可达性判据是构造性的而非复杂度类的。
- 不构成优先权：抽象图论结果不含电路、模板或交换语义。

## 6. Completeness for flow-preserving rewrite rules

`2026-08-13 · arXiv · arXiv:2608.13035 · DOI:10.48550/arxiv.2608.13035`

- 该文给出 ZX 演算中流保持重写规则的完备集。
- 本项目处理的是规则应用层面的交换可达性，不涉及图形语言的完备性。
- 不构成优先权：完备性不等于代价刻画，二者正交。

## 7. Efficient Circuit Transpilation of Commuting Gates on 2D Grids

`2026-07-11 · arXiv · arXiv:2607.10274`

- 该文面向 2D 网格上的交换门转译，降低 QAOA 类电路的路由开销。
- 本项目的最小化对象是“规则两端之间必须跨过的门数”，不是路由引入的 SWAP 数。
- 不构成优先权：路由 SWAP 最小化与重写可达性是不同搜索空间。

## 8. AlchemQ: Proof-Carrying Quantum Circuit Optimization with Per-Result Equivalence Certificates

`2026-08-24 · preprint · arXiv:2609.19160`

- 该文实现 AlchemQ，用 ZX 全归约与数值张量回退为每个优化结果出具等价证书。
- 本项目不产出逐结果证书，而是证明重写可达性的步数下界与上界重合。
- 不构成优先权：它保证“结果对”，不保证“路径短”。

## 9. Structure-Aware Quantum Circuit Equivalence Checking via Sparse Pauli Propagation

`2026-11-11 · arXiv · arXiv:2611.15080 · DOI:10.48550/arxiv.2611.15080`

- 该文提出结构感知的稀疏 Pauli 传播等价检查器，用于验证编译优化。
- 本项目不验证两条电路是否等价，而是判定一条重写规则在给定窗口内是否可达。
- 不构成优先权：验证与可达性判定是两个不同问题。

## 10. An Exactness Barrier for ZX-Calculus Optimization of Synthesized Clifford+T Circuits

`2026-08-24 · arXiv · arXiv:2608.22801`

- 该文给出 ZX 精确性屏障下的 T-count 下界，属于资源单调量（T-count / stabilizer rank 类）路线。
- 本项目的下界是位置势函数 `Φ = Σ_k g_k·min(k, L-k)`：每个允许交换使 `Φ` 至多减 1，连续性要求 `Φ=0`，故交换数 ≥ `Φ`；这是组合计数势，不含代数不变量结构。
- 二者只在“找单调量”这一层面同构，不共享证明技术，不构成优先权。

## 11. When Equivalent Quantum Circuits Lose Synthesis Choices

`2026-10-05 · arXiv · arXiv:2610.06142`

- 该文指出等价电路在表示转换后会丢失 synthesis availability，使后续综合方法无法施用。
- 本项目关心的是局部窗口内规则匹配是否可达，而不是高层操作在序列化中是否幸存。
- 不构成优先权：问题层次不同（表示层 vs 重写层）。

## 12. Compiling by Proving: Language-Agnostic Automatic Optimization from Formal Semantics

`2025-09-26 · arXiv · arXiv:2509.21793`

- 该文把 all-path reachability 证明编译成语义重写规则，在 K 框架上实现。
- 本项目把可达性限制到量子电路的交换度量上，给出精确动作数；该文面向通用程序语义。
- 不构成优先权：无量子电路语义，也无交换数结论，仅方法邻近。

## 13. QASMBench: A Low-Level Quantum Benchmark Suite for NISQ Evaluation and Simulation

`2020-05-26 · ACM Transactions on Quantum Computing · arXiv:2005.13018 · DOI:10.1145/3550488`

- QASMBench 提供面向 NISQ 评估与模拟的低层 QASM 基准集。
- 本项目只把它当作第三块迁移面板（n≤5 的 small 子集，24 个精确等价认证电路），理论主张不依赖它。
- 不构成优先权：基准集是评测底座，不含任何重写可达性命题。

## 14. MQT Bench: Benchmarking Software and Design Automation Tools for Quantum Computing

`2023-07-20 · Quantum · arXiv:2204.13719 · DOI:10.22331/q-2023-07-20-1062`

- MQT Bench 提供覆盖应用与算法层的量子软件与设计自动化基准。
- 本项目用它作为第二块外部面板的历史对照，本轮不重复采集。
- 不构成优先权：与 QASMBench 同理，属于评测基础设施。

## 15. A Term-Rewriting Semantics for Pure Quantum States

`2026-07-05 · arXiv · arXiv:2607.06584 · DOI:10.48550/arxiv.2607.06584`

- 该文为纯量子态给出 misty-state 的项重写操作语义，面向教学。
- 本项目不定义语义，而是在既有规则库上做交换可达性的定量判定。
- 不构成优先权：操作语义与代价定理不在同一层。
