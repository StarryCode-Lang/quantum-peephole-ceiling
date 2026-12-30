# 严格文献新颖性核查报告（LNN / Star / Tree cut-rank / PDB-A* 定理组）

- 核查人：`theory-lit-general`（独立文献核查 scout）
- 核查日期：2026-12-30
- 核查方式与证据分层（每条均如实标注读到的层级，绝不把摘要阅读说成全文阅读）：
  1. **Layer A（arXiv abs 页面亲自 WebFetch 核对）**：用 `WebFetch` 打开 `https://arxiv.org/abs/<id>`，核对页面真实存在、标题、作者列表、提交/修订日期、期刊引用与 DOI、摘要全文。下文所有标为 `Layer A` 的条目都经过这一步。
  2. **Layer B（PDF / HTML 正文定理层核对）**：读取仓库既有本地 PDF 提取文本 `runs/theory_prover/{kms,wu,kvdg,bu,ai_perm,vandaele,kang}.txt`（由前序 agent 下载的真实 PDF 转出），并辅以 WebSearch/WebFetch 返回的 arXiv HTML/PDF 正文片段，核对定理编号、精确公式与证明表述。
  3. **Layer C（标准教材/论文书目记录与引用链核对）**：教科书、非 arXiv 期刊论文或专利书目，通过出版社页面、DBLP、zbMATH、DOI 页面、ACM/Wiley 摘要或其他已核实论文参考文献交叉核对（标明具体来源）。

> **重要更正提示（先读）**：本目录早期脚本 `r7_prover.rs` / 第一版 `r7_astar_fast.rs` 存在循环默认 `status` 标签 bug，在超时/超状态时误写 `"unsat_bound"`。相关 JSON 原隔离于 `_invalid_status_artifacts/`，现已在大清理中彻底删除销毁，**不可作为下界证书**。`R_7` 唯一干净落盘的穷举 UNSAT 证书（已归档至本仓库 `docs/theory/supplementary/r7_and_star_z3/r7_fast2_b38.json`，原路径 `runs/lit_theory/r7_fast2_b38.json`）（`heap_remaining: 0`、`expanded_pops == unique_states == 8,658,289`），严格证明 `s_{P_7}(R_7) ≥ 39`；与 KMS 上界 `48` 合并得 `39 ≤ s_{P_7}(R_7) ≤ 48`。切勿引用任何 `s(R_7) ≥ 41` 的说法。该 bound=38 穷举运行已用同一确定性二进制**完整重跑复现**：两次 `unique_states` 均为 `8,658,289`、`checksum_xor = 174cd834e7af5380`、`checksum_sum = bf998630a2ccaace`（仅墙钟时间分别为 76.87s 与 80.21s）。

---

## 0. 新颖性结论总览（速查表）

`novelty_status` 取值约定（按任务书四档）：
- `likely_new`：在已核查的真实文献中未找到该命题（特别是精确有限 Cayley 直径/唯一极值/精确谱与公开可复核证明）；同时写明“仍不能排除未检索到的灰色文献”。
- `independent_rediscovery_of_known_result`：数学命题/构造/经典代数事实已在文献中存在，仓库结果为独立重证、具体显式实例或机器复核。
- `refines_known_bounds`：已知一般方法或现象的新增有限精确实例、数值收紧或更广适用判据，不颠覆已知渐近阶或核心机制。
- `uncertain_needs_more_check`：未查到精确公式但文献覆盖不足以断言首创，或命题本身尚未在一般 n 闭合。

| 定理/子结果（对应 `formal/README.md` 标签） | `novelty_status` | 一句话定位 |
|---|---|---|
| `LNN-GEN-UB`：`R_n` 在 LNN 上 size `≤ n²−1` 的显式电路 | `independent_rediscovery_of_known_result` | 这就是 KMS Theorem 5.1 的电路（Theorem 5.1 明确写 size `n²−1`）；`formal/` 已正确署名 KMS，必须保持 |
| `LNN-D5`：`n=2..5` 双向 LNN 上 `GL(n,2)` 的 **CNOT size** Cayley 直径 = `n²−1`（3,8,15,24），唯一达到者为 `R_n`，完整距离直方图 | `likely_new`（有限 n 精确计算定理） | 未查到 LNN 简单根相邻 transvection 生成 `GL(n,2)` 的精确 Cayley 直径公式；KMS Table 2 穷举的是 **depth**（3,8,10,13,14，与 size 在 n=4,5 处明显不同） |
| `LNN-REV6`：`s_{P_6}(R_6) = 35`（精确 CNOT size，含显式 witness 与穷举 A* 下界） | `likely_new`（有限 n 精确 size 证书；附 KMS 一句话歧义说明，见 §1.2） | 已发表文本只给解析 size 下界 `⌊n²/2⌋+n = 24` 与上界 35；KMS §5.2 一句“computer searches confirm ... optimal”紧接 depth 猜想，语境指 depth，但未100%逐字排除其内部搜索看过 size |
| 单向链只许 `CX(i,i+1)` 可达群 = 幺下三角群 `UT(n,2)`、阶 `2^{n(n−1)/2}` | `independent_rediscovery_of_known_result` | 初等矩阵/单根子群生成幂幺群是 Chevalley/线性群标准事实；本仓库 §4.2 的初等证明与机器 BFS 只是独立重证与验证 |
| 单向链在 `CX(i,i+1)` 生成下的 Cayley **size 直径**（本次实测 n=2..7 为 `1, 4, 8, 12, 19, 26`） | `uncertain_needs_more_check`（闭式公式文献未查到，仓库也未声称直径公式） | 顺带发现 n=3..5 拟合的 `4(n−1)` 在 n=6（19≠20）即失效，是又一例“小样本不可外推”证据 |
| 简单根相邻双向 transvections 生成 `GL(n,2)` 的一般 Cayley 直径是否有已知闭式公式 | `uncertain_needs_more_check` | 检索到的 `GL(n,2)` Cayley 直径文献（Bataille、Christensen et al. 2025、Eberhard 2024）针对**全部** transvections 或含某 transvection 的共轭闭生成集，不是简单根相邻子集；未发现直接闭式定理，但不能断言数学界从未研究 |
| 星图 `S-1`/`S-2`：固定中心的叶子置换共轭对称、轨道参数 `(c0, λ)` 与轨道数 `O(n)=Σ_{k=0}^{n−1} p(k)` | `independent_rediscovery_of_known_result`（群作用轨道计数部分） | 固定 0 的叶子重标号共轭保持星图 CNOT 数是直接的图自同构对称；`(c0,λ)` 与划分函数求和是标准初等轨道分类，非新组合公式 |
| 星图 `S-PERM`（`n≤6` 全部置换的精确 CNOT 代价表）、`S-DIAM5`（`n≤5` 全 `GL` 直径 `3,8,11,16` 及直方图） | `likely_new`（有限 n 精确计算表） | Kissinger–Meijer-van de Griend 为 Steiner 树启发式抽取；Bosco et al. 给 `6d−4` 上界与 Global Transpositions 算法，无星图精确全置换谱/直径表 |
| `S-CENTER`：中心-叶 SWAP 代价 3（全 n）、含中心 r-环代价 `≤3(r−1)`（全 n 上界） | `independent_rediscovery_of_known_result` | 相邻 SWAP 的 3-CNOT 电路与共轭/拼接是教科书标准构造；`3(r−1)` 的有限 n 精确性只限机器证书范围 |
| 星图叶对换 `SWAP(i,j)` 上界 `≤8`（全 n 的 8-gate 块） | `independent_rediscovery_of_known_result` | 叶间图距离 `d=2`，Bosco et al. Theorem 3.1 的 `6d−4` 在 `d=2` 即给 `8`；Bosco Table 1 在 `4Y`（4 星图 `K_{1,3}`）的 AlphaCNOT 实测均值也是 `8.00`。注意 KMS 旧端点交换构造为 `6n−9`（P3 上为 9），8 比 KMS 端点构造少 1，但不是 2026 之后的新上界 |
| 叶对换精确代价 `=8` 的下界：原仓库证 `3≤n≤8`；**本次已用 Z3 `QF_BV` 将 UNSAT(k=7) 扩展到全部 `3≤n≤24`** | `likely_new`（有限 n 精确最优性证书，非一般 n 定理） | Bosco et al. 明确说 `6d−4` 是**上界**、“not necessarily optimal”，其 `f(d)` 讨论只是可达上界猜想而非 `≥f(d)` 下界；对距离 2 叶子对换证明 `≥8` 是最优性增量。`n>24` 的一般 n 下界仍未证明 |
| 星图 `S-ISO`（置换矩阵在原始 CNOT Cayley 图中是边自由独立集） | `independent_rediscovery_of_known_result` | 两行单位向量 XOR 后行重为 2 是初等观察（独立重证/初等事实）；用它解释“独立转置串联不能捕获中间线性混合”很贴切，但中间 CNOT 融合现象本身 Bosco 已提出 |
| 星图叶 3-环精确代价 `10` 及 `10` vs `≥16` 分离（`4≤n≤8`） | `refines_known_bounds`（精确量化实例） | **现象（intermediate CNOT fusion）是 Bosco et al. 2026 已知命名与定性结果**；本仓库增量是把特定小实例的精确全局最优 `10` 与任意两次独立叶转置串联下界 `≥16` 用机器证明量化出来，不能说“首次发现该机制”。另本次将含中心 3-环下界 `k≤5` 的 Z3 UNSAT 扩展到 `n≤21`（即 `4≤n≤21` 精确代价为 6） |
| 星图 `f(l)` 加性分解（`f(2)=8, f(3)=10, f(4)=15, f(5)=18`） | `uncertain_needs_more_check`（保持原仓库 open conjecture 标注） | 一般 n 未证明；任何文案都必须继续写成猜想 |
| `TR-1`/`TR-2`（树边方向性子块秩下界与 `LB_tree` 求和）、`TR-G`（非重叠割族求和）、`TR-GI`（独立集割） | `refines_known_bounds`（标准秩变化机制的系统性整理与树/非重叠推广，非更强渐近界） | “跨割门才改变子块秩、单个行加使秩变化 ≤1”与 KMS Lemma 5.2 的 `rk(W), rk(Z)` 论证同源；`LB_tree` 的干净一般树闭式与 `TR-G` 边跨割至多一次的可加性判据、`C_4` 边界反例未查到逐字对应定理，但应表述为对已知 rank/cut 下界技术的推广而非全新原理。实测紧性很弱（见 §5.3）：`n≤4` 全 `GL` 中**只有单位阵**满足 `LB_tree = s` |
| `P-1..P-4`（列投影 PDB 可采纳/一致性 + 有界 A* 穷举证书） | 原理部分 `independent_rediscovery_of_known_result`；具体商映射构造与 n=6 机器证书 `refines_known_bounds` | PDB 的 max 组合与一致性启发式 A* 是 1998–2002 经典结果；`π_S` 列投影等变商在 `GL(n,2)` LNN CNOT 上用于穷举最优证明的具体形式化未在已查文献见到，但属于经典 PDB 框架的新实例化 |
| Z3 `QF_BV` 门选择器编码与精确 size `sat/unsat` 证书 | 编码原理 `independent_rediscovery_of_known_result`；具体 UNSAT 数值结论见各目标 | SAT/BV 编码做最优 CNOT/Clifford 综合已有文献（如 Shaik & van de Pol `2504.00634` 的 Q-Synth 支持连通约束与重标号、Schneider–Burgholzer–Wille 2023 SAT Clifford 综合）；本仓库增量是具体目标的无预算超限穷举证明 |

---

## 1. 第一组：LNN 上可逆矩阵/置换的 CNOT 精确最小门数、直径与相关 Cayley 图

### 1.1 KMS 到底是哪篇论文？Theorem 5.1 确切内容是什么？

**KMS = Samuel A. Kutin, David Petrie Moulton, Lawren M. Smithline**（取三人姓氏首字母），不是任何其他作者组合。

- **论文**：*Computation at a Distance*（标题首字母在 arXiv abs 显示为 *Computation at a distance*，PDF/HTML 大写 *Computation at a Distance*）
- **arXiv**：`quant-ph/0701194`，v1 提交于 **2007-01-26**（仅此一版，`https://arxiv.org/abs/quant-ph/0701194`；arXiv DOI `10.48550/arXiv.quant-ph/0701194`）
- **期刊版**：*Chicago Journal of Theoretical Computer Science*, 2007, Article No. 1（zbMATH 记录 `Zbl 1286.68202` 记为 17 p.；arXiv 页面记 19 pages；DBLP `https://dblp.org/db/journals/cjtcs/cjtcs2007.html` 确认三位作者与刊名年份）。**无单独 Crossref DOI 在 arXiv 页列出**，引用时用 arXiv ID + 期刊 2007 Article 1 即可。
- **证据层级**：
  - `Layer A`（亲自 WebFetch `https://arxiv.org/abs/quant-ph/0701194`）：确认标题、作者 `Samuel A. Kutin, David Petrie Moulton, Lawren M. Smithline`、日期 `26 Jan 2007`。摘要原文关键句：
    > "We have a linear array of n wires, and we may perform operations only on pairs of adjacent wires. ... In particular, using only gates adding a wire (mod 2) into an adjacent wire, we can realize any linear operation in GL_n(2) as a circuit of depth 5n. We show that some linear operations require depth at least 2n+1."
  - `Layer B`（本地真实 PDF 文本 `runs/theory_prover/kms.txt` + WebFetch arXiv HTML/PDF 片段核对）：
    - **Theorem 5.1（`kms.txt:334` 与 arXiv PDF 正文一致）逐字**："Theorem 5.1. We can reverse n wires in depth 2n + 2. The circuit has size n² − 1."
    - **Figure 8 电路**：`R0` 与 `R1` 各含 `n−1` 个相邻 CNOT（1-based 写法 `⟨2i−1⟩ ⊕= ⟨2i⟩` 等），`T = 0..n` 共 `n+1` 个交替块，故总门数恰为 `(n+1)(n−1) = n² − 1`。`formal/proofs/lnn_diameter_reversal.md` §1 的 0-indexed 公式与之一致（仓库已在 `n=2..300` 纯 Python 验证）。
    - **Theorem 5.3（`kms.txt` 与 arXiv HTML 公式一致）**：反转深度 `≥ 2n+1`，size 下界闭式为 **`⌊n²/2⌋ + n`**（奇 n 时展开为 `(n²+2n−1)/2`，偶 n 时为 `(n²+2n)/2`；注意 `formal/` 个别处写“`≈ n²/2 + n`”是近似表述，写精确值时应写 **`⌊n²/2⌋ + n`**）。
      - 实查数值：n=3 下界 **7**（精确 size 为 8）；n=4 下界 **12**（精确 15）；n=5 下界 **17**（精确 24）；n=6 下界 **24**（本次仓库证精确 35）；n=7 下界 **31**（本次 scout 将机器证明下界推进到 **39**，上界仍为 **48**）。
    - **Lemma 5.2（`kms.txt:413` 起）**：证明对 `k ≤ n/2`，链上第 k 与 k+1 根线之间至少有 `2k+1` 个门；其核心机制正是跟踪分块 `W, X, Y, Z` 中 `rk(W), rk(Z)` 的变化（每次上行门改变 W 秩至多 1，每次下行门改变 Z 秩至多 1，加上“首门”论证多得 +1）。这与 `TR-1` 的 `|rk(W)−a|` 机制直接同源。
    - **KMS 的 computer search 到底是 depth 还是 size？（关键细微处）**：
      - §5.2 首句（`kms.txt` 与 arXiv HTML 均同）："For 2 ≤ n ≤ 6, computer searches confirm that the above construction is optimal. We conjecture that the depth of any circuit performing reversal for n ≥ 3 is at least 2n + 2."
      - §8（`kms.txt:735` 起）与 Table 2 标题逐字："Table 2: Maximum depth of a matrix in GLn(2) for n ≤ 6 obtained by exhaustive search." 数值 `depth = 3, 8, 10, 13, 14`（n=2..6）。
      - **对比证明**：我们独立 BFS 得 `GL(n,2)` 的 CNOT **size** 直径为 `3, 8, 15, 24`（n=2..5），与 KMS Table 2 的 **depth** `3, 8, 10, 13` 在 n=4,5 完全不同（15≠10、24≠13）。KMS 全篇公开给出的反转 size 界只有上界 `n²−1` 和下界 `⌊n²/2⌋+n`，从未列出 size 直径表或反转 size 精确值表。因此 KMS §5.2 那句“construction is optimal”应理解为深度（或最多是内部未发表的计算机检查）；撰写增量时应如实写“KMS 文中公开给出的 size 下界为 `⌊n²/2⌋+n`，其穷举计算机表（Table 2）针对的是 depth；§5.2 有一句未区分 depth/size 的计算机检查说明”，既不过度声称也不隐瞒这句原文。

### 1.2 LNN size 直径与反转精确 size 的 `novelty_status` 细分

1. **`LNN-GEN-UB`（`n²−1` 上界）**：`independent_rediscovery_of_known_result`。直接来自 KMS Thm 5.1。`formal/README.md` 已写“Upper bound credited to KMS, not claimed original”，完全正确，保留。
2. **`LNN-D5`（n≤5 全群 size 直径、唯一极值 `R_n`、距离分布）**：`likely_new`（限定为有限 n 的精确计算机辅助定理）。
   - 未查到任何文献给出双向 LNN `P_n` 上 `GL(n,2)` 在 `2(n−1)` 个相邻 CNOT 生成下的 size Cayley 直径精确值或分布。
   - 群论字长度文献中的相邻生成通常指对称群 `S_n` 的相邻对换（Coxeter 生成，最大字长 `binom(n,2)` 由逆序数给出）或全部初等矩阵/全部 transvections，均不同于 `GL(n,2)` 上仅 `n−1` 条相邻根 `A_{n−1}` 的双向 transvections 生成集。
3. **`LNN-REV6`（`s(R_6)=35`）**：`likely_new`（发表级精确 size 证书），但在正文/附注保留上述 KMS §5.2 一句话的诚实注脚；断言的是“公开文献未给出该精确 size 值与证明，本文给出公开可复核穷举证书”，而不是“绝无前人内部算过”。当前表述已经做到了“不声称 `D_CNOT(P_6)=35`、不声称一般 n `R_n` 最优性”，非常好。
4. **本次 scout 新增 `R_7` 区间**：`39 ≤ s_{P_7}(R_7) ≤ 48`（`refines_known_bounds`，把 n=7 的严格下界从 KMS 解析值 31 提高到机器穷举证明的 39；未闭合精确值，未发现 `<48` 电路）。详细构造搜索与证书路径见 `runs/lit_theory/general_n_attempts.md`。

### 1.3 关于提示中给出的 Shende/Bullock/Markov arXiv 编号的纠错（实测核对）

任务提示提到 `Shende, Bullock, Markov (IEEE TCAD 2004 / arXiv:quant-ph/0308033 等，需核实)` —— **实测 `quant-ph/0308033` 并不是这篇**：

- `arXiv:quant-ph/0308033`（`Layer A` 已打开 `https://arxiv.org/abs/quant-ph/0308033`）：
  - 标题：*Minimal Universal Two-qubit Quantum Circuits*
  - 作者顺序：**Vivek V. Shende, Igor L. Markov, Stephen S. Bullock**（Markov 第二，不是 Bullock 第二）
  - 期刊：*Physical Review A* **69**, 062321 (2004)，DOI `10.1103/PhysRevA.69.062321`（不是 IEEE TCAD！）
  - 摘要摘录：`"We give quantum circuits that simulate an arbitrary two-qubit unitary operator up to global phase. For several quantum gate libraries we prove that gate counts are optimal in worst and average cases."` —— 研究两比特任意酉矩阵（含旋转门）电路，与 LNN 纯 CNOT 直径无关。
- 真正的 Shende–Bullock–Markov TCAD 论文是 **`arXiv:quant-ph/0406176`**（`Layer A` 已打开 `https://arxiv.org/abs/quant-ph/0406176`）：
  - 标题：*Synthesis of Quantum Logic Circuits*
  - 作者：Vivek V. Shende, Stephen S. Bullock, Igor L. Markov
  - 提交：2004-06-23（v1），最后修订 v5 2006-04-18
  - 期刊：*IEEE Trans. on Computer-Aided Design*, **vol. 25, no. 6, June 2006, pp. 1000–1010**（DOI `10.1109/TCAD.2005.855930`，在线发表年份常被写作 2005，故提示中的“TCAD 2004/2005”指的是它，但预印本提交于 2004）
  - 摘要摘录：`"We discuss efficient quantum logic circuits which perform two tasks: (i) implementing generic quantum computations and (ii) initializing quantum registers. ... We additionally show how to accommodate the severe architectural limitation of using only nearest-neighbor gates ... This increases the number of gates by almost an order of magnitude, but preserves the asymptotic optimality of gate counts."`
  - 与我们的差异：该文基于量子 Shannon 分解 / CSD 综合任意酉算子并映射到 NN 架构，不是固定线标签纯 CNOT 在 `GL(n,2)` 上的 size Cayley 直径。**不要把这两篇列入 LNN 纯 CNOT 精确 size 定理的直接前置证明，只可作背景文献。**

### 1.4 其他已核实的 LNN / 线性可逆综合文献（`Layer A` 核对）

1. **Patel, Markov, Hayes — *Efficient Synthesis of Linear Reversible Circuits***
   - URL：`https://arxiv.org/abs/quant-ph/0302002`（`Layer A` 已核对）
   - 作者：K. N. Patel, I. L. Markov, J. P. Hayes；提交 2003-02-03；期刊 *Quantum Information and Computation*, 8(3–4):282–294, 2008。
   - 摘要摘录：`"circuit synthesis for n-wire linear reversible circuits using the C-NOT gate library. ... Previous algorithms, based on Gaussian elimination and LU-decomposition, yield circuits with O(n^2) gates ... we present an algorithm that is optimal up to a multiplicative constant"`（摘要中 O(n²/log n) 渐近界针对无拓扑约束综合）。
   - 与本仓库关系：经典 PMH 线性综合背景；无 LNN 精确直径或星图精确谱。
2. **Bujiao Wu 等 7 人 — *Optimization of CNOT circuits on limited connectivity architecture***
   - URL：`https://arxiv.org/abs/1910.14478`（`Layer A` 已核对；v1 2019-10-31，v4 2023-02-02）
   - 作者：Bujiao Wu, Xiaoyu He, Shuai Yang, Lifu Shou, Guojing Tian, Jialin Zhang, Xiaoming Sun
   - 期刊：*Physical Review Research* **5** (2023) **013065**，DOI `10.1103/PhysRevResearch.5.013065`
   - 摘要摘录：`"We present a method that can optimize the size of any n-qubit CNOT circuit O(n²/log δ) on any connected graph with minimum degree δ, and prove this bound is optimal for the regular graph. ... we additionally present a method that can optimize the size of any n-qubit CNOT circuit to below 2n²."`
   - `Layer B` 正文（本地 `wu.txt`）：Thm 3 给出最大度 Δ 图上 size 下界 `Ω(n²/log Δ)`（对 path Δ=2 得 `Ω(n²)`，对 star Δ=n−1 得 `Ω(n²/log n)` 计数下界）。
   - 差异：渐近阶/常数界 vs 我们的精确小 n 有限值与线性代数初等下界。本仓库未声称渐近改进，诚实边界写得对。
3. **Nash, Gheorghiu, Mosca — *Quantum circuit optimizations for NISQ architectures***（`https://arxiv.org/pdf/1904.01972`，`Layer B` WebFetch PDF 摘要/正文片段）
   - 提出在连通图结构上做线性可逆综合的算法，最坏 size `O(n²)`（正文 II-A）；不是精确最优直径定理。
4. **Schaeffer & Perkowski（2012）** — *Linear Reversible Circuit Synthesis in the Linear Nearest-Neighbor Model*
   - IEEE ISMVL 2012, pp. 157–160，DOI `10.1109/ISMVL.2012.53`；IEEE 页面 `https://ieeexplore.ieee.org/document/6214801`（`Layer C`：IEEE 摘要片段 + 已发表论文参考文献 `\ Schaeffer B, Perkowski M ... 2012: 157-160` 交叉确认作者姓名；注意中文专利曾把作者 OCR 成 "BEN SCHAEFFER"，实为 B. Schaeffer）。
   - 摘要片段：`"introduces new linear reversible circuit synthesis methods for N wires and compares them to existing methods in the Linear Nearest-Neighbor (LNN) model"` —— 启发式直接 LNN 综合，无精确直径。
5. **Saeedi, Wille, Drechsler（2011）** — *Synthesis of quantum circuits for linear nearest neighbor architectures*
   - *Quantum Information Processing* 10(3):355–377, June 2011，DOI `10.1007/s11128-010-0201-2`（`Layer C`：由 Zindorf & Bose `arXiv:2506.00695` PDF 参考文献逐字条目核实；`Layer C` 未打开全文）。
   - 相关 LNN NCT（NOT/CNOT/Toffoli，非纯 CNOT `GL(n,2)`）综合文献；另有 Arabzadeh, Saheb Zamani, Sedighi, Saeedi *Depth-Optimized Reversible Circuit Synthesis*（`arXiv:1208.5425`，搜索到摘要与正文，NCT/量子代价口径不同，用负控制与 ancilla）。**与纯 CNOT 固定标签精确 size 不是同一模型。**

### 1.5 `GL(n,2)` Cayley 图直径文献（为什么它们不覆盖 LNN 生成集）

1. **Marc Bataille — *Quantum circuits of CNOT gates***，`arXiv:2009.13247`（`Layer A` 已核对 `https://arxiv.org/abs/2009.13247`，提交 2020-09-24，v3 2020-12-16）及期刊后续 *Quantum Circuits of CNOT gates: Optimization and Entanglement*, *Quantum Information Processing* 21(7):269 (July 2022)。
   - 摘要摘录：`"We study in detail the algebraic structures underlying quantum circuits generated by CNOT gates. Our results allow us to propose polynomial-time heuristics to reduce the number of gates ..."`
   - 研究**全连接**（所有 `n(n−1)` 个 transvections）下 CNOT Cayley 图直径 `3(n−1)` 猜想（长循环置换距离等）。
2. **Christensen, Fuglede Jørgensen, Pavlogiannis, van de Pol — *On Exact Sizes of Minimal CNOT Circuits***，`arXiv:2503.01467`（`Layer A` 已核对 `https://arxiv.org/abs/2503.01467`，2025-03-03 提交，v2 2025-04-28，Reversible Computing 2025）
   - 摘要关键句：`"circuit minimization reduces to computing distances in the Cayley graph G_n of GL(n,2) generated by transvections. ... we can synthesize optimally all circuits over n=7 qubits ... complete characterization of all isometries in G_n in terms of (i) permuting qubits and (ii) swapping the arguments of all CNOT gates ... polynomials in n of degree 2d that characterize the size of spheres ... narrows [n_0] gap ... to 8 ≤ n_0 ≤ 20 ... confirm a conjecture that long cycle permutations lie at distance 3(n−1), for all n≤8."`
   - **强烈建议在 `formal/README.md` §5 增列这篇与 Bataille**：它们是“用 Cayley 图距离研究 CNOT size 直径”的最直接同行工作；但它们明确**只研究全连接 `G_n`**（其 HTML 明确将 layout/拓扑限制列为未来方向），长循环置换距离是 `3(n−1)`，而 LNN 的 size 直径是 `n²−1` 量级、极值元是反转 `R_n` —— 恰好说明拓扑约束改变了极值元与直径标度，反衬本仓库 LNN 结果的独立性。
   - 注意等距对称差异：全连接 `G_n` 有 `n! × 2` 等距群；而 LNN `P_n` 的拓扑自同构只有左-右反射 `Z_2`（外加全门同时交换控制/目标的 `M -> (J M J)^T` 类对称），所以全连接的大等距约简不能搬到 LNN。
3. **Sean Eberhard — *Diameter of classical groups generated by transvections***（`Layer B/C`：Queen's University Belfast 机构库出版社 PDF 文本 `https://pureadmin.qub.ac.uk/ws/portalfiles/portal/591049454/Diameter_of_classical_groups_generated_by_transvections.pdf` 核对）
   - *Journal of Algebra* **653** (2024), 220–256，DOI `10.1016/j.jalgebra.2024.05.009`。
   - 摘要：`"one of SL_n(q), SU_n(q), Sp_{2n}(q), or O_{2n}^{±}(q) (q even), and let X be a generating set for G containing at least one transvection ... diameter of Cay(G,X) is bounded by (n log q)^C"`（确认 Babai 猜想在这类生成集下成立）。
   - **为何不适用 LNN**：`SL_n(q)` 在 q=2 时所有非平凡 transvections 属于同一共轭类；`X` 若含“至少一个 transvection”在正规/共轭生成或该定理设定下覆盖全 transvection 生成情形，而 LNN 只取 `n−1` 个相邻根 `I+E_{i,i+1}, I+E_{i+1,i}`（不共轭闭），字长度随 n² 增长（n≤5 达 `n²−1`），与全 transvection 集的 `O(n log q)`/`poly(n)` 小直径现象完全不同。
4. **随机字长/字度量一般背景**：`GL(n,2)` 全初等矩阵生成下直径 `Θ(n²/log n)`（Patel–Markov–Hayes 计数下界与分解上界；亦见 MathOverflow/StackExchange 讨论与 `quant-ph/0302002`）。一般初等矩阵分解最小长度研究（如 Hinson 上界 `n²+n−2` 等，Math.SE `https://math.stackexchange.com/questions/2549373/` 提及）不是简单根相邻 transvections 的精确直径公式。故 LNN 相邻生成直径闭式公式标为 `uncertain_needs_more_check`（未找到，不绝对保证无文献）。

### 1.6 单向链与 `UT(n,2)` 生成（经典代数事实）

- **标准文献**：R. Steinberg, *Lectures on Chevalley Groups*, Yale University, 1967（讲义，书目见 Vavilov–Smolensky–Sury, *J. Math. Sci.* 183 (2012) 584–599，DOI `10.1007/s10958-012-0826-z` 参考文献 [08] 与 B. Sury 2024 ICTS 讲义参考文献，均已检索核对）；以及 R. W. Carter, *Simple Groups of Lie Type*, Wiley, 1972（经典教材书目，`Layer C`）。
- **事实**：Chevalley 群 `A_{n−1}` 在域 `F_2` 上的幂幺子群 `U(Φ, 2)`（这里对应幺下三角群 `UT(n,2)`，或取转置对应幺上三角 `x_{α}(1)`）由简单负根子群 `X_{−α_i}(1) = {I + t E_{i+1,i}}` 生成（`Steinberg` 生成定理；`U` 是 Sylow 2-子群，阶 `2^{n(n−1)/2}`）。
- **结论**：单向链可达集恰为 `UT(n,2)`、阶 `2^{n(n−1)/2}` 是 `independent_rediscovery_of_known_result`（本仓库 1 页初等证明是干净独立重证，且额外用 BFS 在 `n≤5` 验证了群阶，**不要**把“单向链生成幺下三角群”宣传成新群论定理；它的价值在于澄清 LNN 双向假设不可去）。
- **本次新测的附带数值（只作观察数据，不称定理创新）**：单向链生成元 Cayley 直径实测 `n=2..7` 为 `1, 4, 8, 12, 19, 26`（对应 `#max = 1, 1, 2, 33, 2, 7`；脚本 `runs/lit_theory/exact_checks.rs` 输出 `exact_checks_out.txt`）。可见 `n=3..5` 符合 `4n−4` 但 `n=6` 给 19≠20 —— 具体字度量闭式未在文献核查中定位，标 `uncertain_needs_more_check`。

---

## 2. 第二组：星图 `K_{1,n−1}` 上置换的 CNOT 代价（含叶对换 8）

### 2.1 已核实的核心前置文献

1. **Bosco, Cossio, Faro, Marino, Messina, Piazza, Serra — *AI-Assisted Discovery of CNOT Decompositions for Quantum Permutations on Constrained Topologies***
   - URL：`https://arxiv.org/abs/2610.37045`（`Layer A` 亲自 WebFetch 核对：**真实存在**）
   - 提交日期：**2026-10-27**（v1，作者元数据 first submitter Jacopo Cossio）；Comments: 15 pages, 5 figures, *To appear in AIQxQIA 2026*。
   - 作者全名（abs 页）：Daniele Lizzio Bosco, Jacopo Cossio, Simone Faro, Francesco Pio Marino, Gabriele Messina, Carla Piazza, Giuseppe Serra。
   - 摘要摘录（逐字）：`"For two qubits at graph distance d>1, the discovered pattern yields a topology-legal implementation using at most 6d−4 CNOT gates, compared to the 6d−3 gates required by the corresponding SWAP-based construction. We formalize this observation through a constructive proof to define Global Transpositions, a deterministic synthesis method that searches for a minimum-cost decomposition of an entire permutation into topology-aware logical transpositions. ... Instead, these circuits exploit intermediate linear transformations that temporarily leave the permutation subgroup and combine partial effects of multiple logical operations, a mechanism we call intermediate CNOT fusion."`
   - `Layer B` 正文（本地 `ai_perm.txt` + WebFetch PDF 片段）：
     - §3 明确引用 KMS 端点交换 `6n−9` CNOT（即 `6d−3` 于 `d=n−1`），指出 `τ(0,2)` 在 `3L`（0–1–2 链）上 SWAPS 法需 9 CNOT，但 AlphaCNOT 找到 **8** CNOT 实现（图 2）。
     - **Theorem 3.1**：距离 `d>1` 的任意转置在任意拓扑 `G` 上至多 `6d−4` CNOT（构造性证明）。
     - Table 1 实测：拓扑 `4L`（4 链）、**`4Y`（4 星图 `K_{1,3}`）**、`5L`、`5T`、`6L` 等在 `d=2` 的 AlphaCNOT 平均 CNOT 数均为 `8.00`（公式 `f(2)=6·2−4=8`）。明确文字：`"This bound, however, is not necessarily optimal with respect to CNOT count."` 与 `"suggesting that ... it is always possible to decompose τ(i,j) in 6d−4 CNOTs"` —— 是**可达性/上界**层面的观察，没有证明 `≥6d−4` 的最优下界。
     - §4 Global Transpositions 在“独立合成逻辑转置的串联”模型内做加权 Cayley 最短路径，模型内精确、非全局 CNOT 最优；中间 CNOT 融合已作为实验现象与机制命名发表。
   - **与叶对换 8 的精确差异**：
     - 上界 `8`（全 n）：距离 `d=2` 代入 `6d−4` 立即得到，且 `4Y` 的 AlphaCNOT 数据已出现 `8.00`。因此本仓库的 8-gate 块是 **已知上界的一个干净显式实例/独立重证**，`novelty_status = independent_rediscovery_of_known_result`（不能写成首次给出 ≤8 上界）。
     - 下界 `≥8`（精确最优性）：Bosco 没有证明 8 是最小值（甚至提醒 `6d−4` 未必最优）。本仓库用 Z3 `QF_BV` 证 `≤7` 无解（UNSAT）：原仓库覆盖 `3≤n≤8`；**本次 `runs/lit_theory/star_z3_extend.py` 已把 k=7 UNSAT 全部扩展到 `n=9..24`**（输出 `star_z3_extend.jsonl`，全部 `unsat`、单次耗时 `0.15s–1.44s`，witness 全模拟通过，8-gate 电路已在 `formal/` 验过）。所以“在星图上距离 2 的叶子对换精确代价恰为 8（机器认证范围 `3≤n≤24`）”是 **超出 Bosco 上界的最优性证书增量**，标 `likely_new`（严格限定有限机器认证范围；一般 n 的 `≥8` 解析证明仍开放，不要外推成全 n 定理）。
     - 顺带补充本次机器结果：含中心 3-环（`rows[0],rows[1],rows[2]` 循环置换）在星图上 `k=5` 的 Z3 `QF_BV` 全部为 `unsat`（`n=4..21` 全部通过，耗时 `0.02s–0.63s`），配合 `3(r−1)=6` 的 6-gate 拼接上界，说明 **含中心 3-环精确代价 `6` 在 `4≤n≤21` 成立**（原仓库只精确证到 `n≤6`）。这进一步支持但仍不证明一般 n 的 `3(r−1)` 下界猜想。

2. **Kissinger & Meijer-van de Griend — *CNOT circuit extraction for topologically-constrained quantum memories***
   - URL：`https://arxiv.org/abs/1904.00633`（`Layer A` 已核对；v1 2019-04-01，v2 2019-05-26）
   - 摘要摘录：`"In this paper, we give a new technique for quantum circuit mapping (a.k.a. routing), based on Gaussian elimination constrained to certain optimal spanning trees called Steiner trees."`
   - 差异：Steiner 树约束启发式 `steiner-gauss` 抽取算法，针对一般 CNOT 电路/拓扑的经验门数优化，无星图置换精确代价分类。

3. **KMS Theorem 6.1**：任意 `σ ∈ S_n` 在 LNN 上 size `≤ 3*C(n,2)`（奇偶冒泡排序网络展开相邻 SWAP）。与星图拓扑不同；另外若允许任意相邻 SWAP 网络，反转需要 `binom(n,2)` 个相邻 SWAP，直接 3-CNOT 展开为 `3n(n−1)/2`（n=7 为 63），比 KMS 反转电路的 `n²−1 = 48` 差 —— 说明反转的 `n²−1` 电路确实利用了非置换的中间行线性组合。

4. **星图共轭对称与 `(c0, λ)` 轨道计数**：星图自同构群为固定中心 0 的 `S_{n−1}`，共轭轨道对应“含中心循环长度 `c0` + 其余叶循环长划分 `λ`”，轨道数 `Σ_{k=0}^{n−1} p(k)`（`n=2..6` 为 `2,4,7,12,19`）是标准有限群作用轨道分类（初等组合/置换表示轨道分解，`independent_rediscovery_of_known_result`）。它在 `S-PERM` 中的价值是把 `n!` 个置换按星图 CNOT 对称性归并为 19 类并逐类机器证明精确最优值 —— 归并后的**精确谱表本身**未见文献，标 `likely_new`（`n≤6` 有限表）。

5. **`S-ISO` 与“中间 CNOT 融合”表述红线**：`S-ISO`（任何非恒等 CNOT 左乘置换矩阵所得行重为 2，故两个置换矩阵在 Cayley 图中不相邻）是一行初等证明的观察（独立重证/初等事实，未见专门命名为定理但极初等）。**严禁**说仓库“发现/首次揭示中间 CNOT 融合机制”——该名称与机制是 Bosco et al. `2610.37045` 的核心贡献之一。正确说法是“对 Bosco et al. 定性提出的中间 CNOT 融合现象，给出星图小 n 上精确全局最优（如叶 3-环 10 CNOT）与任何两次独立叶对换电路串联下界（≥16）之间的**精确量化分离证书**”。

---

## 3. 第三组：树割秩下界 `TR-1`/`TR-2`/`TR-G`/`TR-GI`

### 3.1 已核实的相关下界文献与技术谱系

1. **KMS Lemma 5.2 / Theorem 5.3（`quant-ph/0701194`，Layer B）**：LNN 切分 `{1..k}` 与 `{k+1..n}` 的四个分块 `W, X, Y, Z` 中，`rk(W)` 只在上行跨割门处变化（每次 ≤1），`rk(Z)` 只在下行跨割门处变化，从而推出每边至少 `k` 上行 + `k` 下行，再加首门位置论证得 `2k+1`。求和即反转 size 下界 `⌊n²/2⌋+n`。
   - 因此 `TR-1` 的核心引理（`rk(W)` 每次只变 ≤1、内部行加保持子块秩不变）与 KMS 用的秩论证**同源同机制**；仓库 `TR-2` 已诚实写明 `LB_tree(P_n, R_n) = 2⌊n²/4⌋` 弱于 KMS（少每边 +1 与奇偶细节），`formal/README.md` 的非声称条目准确，应保留。
2. **Bu, Fan, Joo — *Minimum Synthesis Cost of CNOT Circuits***，`arXiv:2408.07898`（`Layer A` 已核对 `https://arxiv.org/abs/2408.07898`，提交 2024-08-15；期刊 *Quantum Information Processing* 24, 208 (2025)，DOI `10.1007/s11128-025-04831-5`）
   - 摘要摘录：`"We use a novel method of categorizing CNOT gates in a synthesis to obtain a strict lower bound computable in O(n^ω) time on the minimum number of gates needed to synthesize a given CNOT circuit ... we prove that 3(n−1) gate syntheses of the n-cycle circuit are optimal ... For linear reversible circuits with n = 3, 4, 5 qubits, our lower bound is optimal for 100%, 67.7%, and 23.1% of circuits ..."`
   - 差异：针对**无拓扑约束（all-to-all）** CNOT 电路的 LMC（link/middle/cut）下界，给出 `n`-cycle 代价 `3(n−1)` 等全连接最优结果；不是树拓扑逐边割公式，但同属线性代数下界家族，引用对比很合适。
3. **割秩/分划通信下界在精确搜索中的使用（`Layer C` 核对）**：
   - 中国发明专利申请 `CN122965379A`（申请号 `202610878313.X`，申请日 2026-06-17，公开日 2026-10-23；`https://patents.google.com/patent/CN122965379A/zh`）：说明书明确写出基于“切割秩（cut-rank）”的下界剪枝——按量子比特二划分的跨区子矩阵秩约束所需跨分区 CNOT 数。说明“按跨分区子矩阵秩给跨边 CNOT 数下界”在工程界也属已知剪枝思想。
   - 其它背景：XOR/线性电路下界的经典线性代数方法（如 Boyar, Matthews, Peralta, *Logic Minimization Techniques with Applications to Cryptology*, *J. Cryptology* 26 (2013)）以及 quantum circuit mapping / cut-based lower bounds。
4. **通用图上的非重叠求和判据 `TR-G` 与 `TR-GI`、树全边求和闭式 `LB_tree` 与 `C_4` 反例**：在已核查文献中未找到逐字相同的“所有树基本割求和 + 任意图中每条拓扑边至多跨族内一个割才可相加 + 独立集隔离割推论”的统一简洁定理表述与 `C_4` 精确反例（该 `C_4` 算例 `S={1,2}` 给出公式值 4 而实际 3-CNOT SWAP 可达的验算很干净）。

### 3.2 新颖性判定与紧性实测（本次新增数据）

- **`novelty_status` = `refines_known_bounds`**（也可理解为基础机制独立重证 + 组织推广；总之**不要标成全新原理级下界定理**）。增量定位：把单割秩变化下界推广为任意树 `T` 上对所有 `M ∈ GL(n,2)` 统一闭式 `LB_tree(T,M)`、给出任意图求和所需的最小图论条件（边跨割不重叠 `(D)`）及 `C_4` 尖锐边界反例，并做全 `GL(n,2)`（`n≤5` 路径/星，共 `20,039,388` 矩阵）零违例穷举验证。简洁的一页初等证明 + 条件 (D) 的清晰性是其优点。
- **紧性实测（重要防过誉证据，`runs/lit_theory/exact_checks.rs` 独立 BFS 计算）**：
  - 在 `P_2`（全 6 矩阵）、`P_3`（全 168）、`P_4`（全 20,160）以及星 `K_{1,2}`（全 168）、`K_{1,3}`（全 20,160）上逐一精确计算 `LB_tree` 并与精确 BFS 距离 `d` 比较：**0 违例，且满足 `LB_tree == d` 的矩阵数量全部恰好等于 `1`（唯一矩阵就是单位阵 `I`）**！
  - `P_5`、星 `K_{1,4}` 与一个 5 节点分支树（边 `(0,1),(1,2),(1,3),(3,4)`）的 300,000 随机样本中，`LB==d` 的非平凡命中数为 **0**（或仅抽样到单位阵 1 例），`max_gap` 在 `P_5` 样本上达 **21**。
  - 结论：`LB_tree` 的价值在于**全域安全、解析闭式、快速可算与边方向信息**，而不在于“紧下界”。任何文档里都不应暗示 `LB_tree` 通常紧或接近精确 size（仓库原文 §3/§5 已基本如此表述，建议保留并补一句“小 n 全群枚举显示非单位阵几乎从不取等”）。

---

## 4. 第四组：单向初等矩阵生成、`PDB + A*` 方法与 SAT/Z3 编码、2026 新文献 ID 逐条核验

### 4.1 `formal/README.md` 标记 pending audit 的 5 个 arXiv ID —— 现已逐条亲自 WebFetch abs 页核实

以下 5 个标识符全部**真实存在**，下表给出亲自打开 `https://arxiv.org/abs/<id>` 获得的标题、作者、日期与摘要关键原文（`Layer A`）：

| arXiv ID（点击直达 abs 页） | 核实标题 / 作者 / 提交日期 | 摘要关键原文摘录（逐字） | 与本仓库的诚实关系（定位结论） |
|---|---|---|---|
| [`2610.37045`](https://arxiv.org/abs/2610.37045) | *AI-Assisted Discovery of CNOT Decompositions for Quantum Permutations on Constrained Topologies* — Daniele Lizzio Bosco, Jacopo Cossio, Simone Faro, Francesco Pio Marino, Gabriele Messina, Carla Piazza, Giuseppe Serra — 2026-10-27 | `"For two qubits at graph distance d>1 ... at most 6d−4 CNOT gates ... intermediate CNOT fusion"` | 真实。`6d−4` 上界与“中间 CNOT 融合”命名均属该文。仓库 `8` 上界与融合分离的精确小实例量化是增量，上界 8 本身与机制发现均不可据为己有 |
| [`2604.13812`](https://arxiv.org/abs/2604.13812) | *AlphaCNOT: Learning CNOT Minimization with Model-Based Planning* — Jacopo Cossio, Daniele Lizzio Bosco, Riccardo Romanello, Giuseppe Serra, Carla Piazza — v1 2026-04-15，v2 2026-10-26 | `"We introduce AlphaCNOT, an RL framework based on Monte Carlo Tree Search that effectively addresses the CNOT minimization problem by modeling it as a planning problem. ... achieves a reduction of up to 24.62% in CNOT count compared with the PMH baseline ..."` | 真实。基于模型的 MCTS/RL 启发式最小化，不是精确最优性证明方法；与本仓库穷举 A*/BFS 互补，不存在冲突 |
| [`2604.19717`](https://arxiv.org/abs/2604.19717) | *Qubit Routing for (Almost) Free* — Arianne Meijer-van de Griend — 2026-04-21（Comments: 14 pages, rough draft） | `"bounds the number of CNOT gates required to synthesize an n qubit phase polynomial with g terms to be at least O(gn/max(log g,1)) and at most O(gn). ... in that case the routing overhead factor is 1 ≤ α ≤ 4"` | 真实。对象是相位多项式（phase polynomials）综合与路由开销因子 α，允许 Hadamard 等语境，模型不同于固定标签 `GL(n,2)` 纯 CNOT 直径；仓库“context only, 不声称矛盾”的定位完全正确 |
| [`2611.40889`](https://arxiv.org/abs/2611.40889) | *On the Complexity of Minimal CNOT Circuit Synthesis* — Chaoyang Qin, Jialiang Tang, Xiaohan Shan, Xiaoming Sun — 2026-11-30 | `"We establish a sharp complexity threshold for exact CNOT synthesis under all-to-all connectivity and fixed wire labels. Given an explicit n×n binary matrix, we present a deterministic O(n²)-time algorithm that decides whether it admits a circuit of depth at most two ... deciding whether a target admits a circuit of depth at most three is NP-complete."` | 真实存在，但**注意标题易误导**：它的定理是关于 CNOT **并行深度 depth（≤2 vs ≤3）** 的 NP 完全性（全连接、可讨论 clean ancillas），**不是 size（门数）或 LNN 拓扑直径**。仓库 `column_pdb_exactness.md` 只在 related work 中用它指向 Shaik–van de Pol 的 SAT 编码（可以），但绝不可把它引成“CNOT size 最小化 NP 完全”的来源 |
| [`2504.00634`](https://arxiv.org/abs/2504.00634) | *CNOT-Optimal Clifford Synthesis as SAT* — Irfansha Shaik, Jaco van de Pol — 2025-04-01 | `"In this paper, we incorporate search restricted to Clifford normal forms in a SAT encoding to guarantee CNOT count optimality. By allowing parallel plans, we propose a second SAT encoding that optimizes CNOT depth. ... we also handle connectivity restrictions in hardware platforms, and allow for qubit relabeling. We have implemented ... in our open source tool Q-Synth."` | 真实。它已经是“保证 CNOT **count** 最优 + 支持连通拓扑限制”的 SAT 编码工作（在 Clifford 正规形/含单比特 Clifford 门上下文中，并含 qubit relabeling）。因此本仓库的 Z3 `QF_BV` 纯 CNOT size 编码属于**经典 SAT/BV 综合编码思想的实例化**（方法非首创），增量在特定目标的穷举 UNSAT 数值证书本身。建议在 README 明确区分“全 Clifford SAT 最优”与“纯 CNOT（禁 H/S 等单比特门）size” |

补充一条 `Layer A` 已核实的相关 SAT 文献（Christensen et al. 2025 参考文献 [20]）：
- Sarah Schneider, Lukas Burgholzer, Robert Wille, *A SAT Encoding for Optimal Clifford Circuit Synthesis*, ASP-DAC 2023, pp. 190–195（书目信息来自 `2503.01467` 参考文献列表逐字核对，未单独读 PDF 全文）。同样属于最优电路 SAT 编码先行工作。

### 4.2 CNOT size 最优性 NP 难度文献（可作背景，且与固定标签拓扑口径区分）

- **`arXiv:2608.03825`**（`Layer A` 已核对 `https://arxiv.org/abs/2608.03825`，提交 2026-08-04）：Antonio Acuaviva, Arturo Acuaviva, Pablo Acuaviva，*CNOT-Distance is NP-complete under all-to-all connectivity*。摘要明确：“`A ∈ GL(N,2)` and integer `K` ... fixed labelled wires with all-to-all connectivity ... prove that this problem is NP-complete”，并给出 APX-hardness 与非负常数近似困难性，且对需复原的 clean/borrowed ancillas 不变。
- **`arXiv:2609.04160`**（`Layer A` 已核对 `https://arxiv.org/abs/2609.04160`，v1 2026-09-03，v3 2026-10-16）：Chenjian Li, Ji Guan，*Vanilla Exact Synthesis of CNOT Circuits is NP-hard*。摘要：固定标签、无 ancilla、全连接下从 I 合成最小 size 电路是 NP-hard，判定版 NP-complete；并直接推出“`GL(n,2)` with elementary transvections as generators”最短字长与 Cayley 距离计算的 NP-hardness（全初等 transvections 生成集，非 LNN 相邻生成集）。
- **Kang, Yifan — *CNOT-Optimal Circuit Synthesis***，MIT Research Science Institute 报告，导师 Henry Ma，2023-08-01，URL `https://math.mit.edu/research/highschool/rsi/documents/2023KangY.pdf`（`Layer B` 本地真实 PDF 文本 `runs/theory_prover/kang.txt` 核对封面、摘要）。摘要确认其证明“NP-hardness ... under **directed** topological constraints”，并对无向约束的 NP-hardness 取得部分进展。仓库对其 Prop 3.1 远程 CNOT `4(n−2)` 最优性附录证明缝隙（中间对角元恒 1 的不当假设）的批评与独立 Z3 证明处理是审慎的，保留“`4(d−1)` 只作为已测实例 Z3 证书、不声称新一般定理”的口径即可。

### 4.3 PDB 与启发式 A* 经典文献（`P-1..P-4` 定位）

1. **Joseph C. Culberson, Jonathan Schaeffer — *Pattern Databases***，*Computational Intelligence* **14(3)** (August 1998), 318–334，DOI `10.1111/0824-7935.00065`（`Layer C`：Wiley 卷期目录、DBLP `dblp.org/db/journals/ci/ci14.html` 与 Korf–Felner 参考文献交叉核实）。PDB 作为子问题精确代价查表提供可采纳启发式的奠基论文。
2. **Richard E. Korf & Ariel Felner — *Disjoint pattern database heuristics***，*Artificial Intelligence* **134(1–2)** (2002), 9–22，DOI `10.1016/S0004-3702(01)00092-3`（ACM Digital Library 页面核对标题与摘要，卷期页码与作者由 Korf 的 Google Scholar 主页条目 `Disjoint pattern database heuristics — RE Korf, A Felner — Artificial intelligence 134(1-2), 9-22, 2002` 及多篇已发表论文参考文献交叉确认）。其 ACM 摘要逐字写道：
   > `"While many heuristics ... Existing work on pattern databases allows combining values from different pattern databases by taking their maximum. If the subgoals can be divided into disjoint subsets so that each operator only affects subgoals in one subset, then we can add the pattern-database values ..."`
   - 这直接支持本仓库的写法：`h_max = max_S h_S` 的可采纳性/一致性属标准 PDB 原理（独立重证），而列投影映射 `π_S(M)` 的等变性证明是本仓库自包含初等推导；有界 A*（`g + h_max ≤ bound` 剪枝、`unsat` 终止条件）本质是标准 branch-and-bound / IDA*-A* 最优性证明在群 Cayley 图上的实例。`column_pdb_exactness.md` 将 P-1..P-4 标为自包含证明、未声称“发明 PDB”是恰当的。

---

## 5. 可直接复制到 `formal/README.md` 与 `docs/theory/THEOREM_REGISTRY.md` 的诚实表述模板

> 以下段落可直接替换/追加。英文段供 `formal/README.md` §5，中文段供 `docs/theory/THEOREM_REGISTRY.md` 新增小节（例如“§拓扑受限 CNOT 精确直径与下界定理”）。所有文献 ID 均已 `Layer A` 打开 arXiv abs 页核对真实存在。

### 5.1 替换 `formal/README.md` 第 79–80 行“pending literature audit”提示框

```markdown
> **Literature cross-check status:** Independently audited on 2026-12-30 by opening each arXiv abstract page directly (`WebFetch` on `https://arxiv.org/abs/<id>`), cross-checked against local PDF theorem text where cited. Full audit, verbatim abstract/theorem excerpts, and exact novelty deltas are recorded in `runs/lit_theory/LITERATURE_REPORT.md`. All arXiv identifiers cited below (`quant-ph/0701194`, `1910.14478`, `1904.00633`, `2610.37045`, `2604.13812`, `2604.19717`, `2408.07898`, `2611.40889`, `2504.00634`, plus `2503.01467` and `2009.13247` recommended below) were verified to exist and match their titles/authors. None of our proofs depend on unverified external claims; the only externally credited construction is the `n² − 1` LNN reversal upper-bound circuit of KMS Theorem 5.1.
```

### 5.2 建议插入 `formal/README.md` §5 的精确文献增量段落（英文）

```markdown
- **Kutin, Moulton, Smithline (KMS)**, *Computation at a Distance*, Chicago J. Theor. Comput. Sci. 2007, Art. 1; arXiv:quant-ph/0701194 (verified on abs page and PDF). KMS Theorem 5.1 gives reversal depth `2n + 2` and **size `n² − 1`** (explicit `n+1` alternating blocks `R0, R1`, each of `n−1` adjacent CNOTs); our `LNN-GEN-UB` upper bound is theirs. KMS Theorem 5.3 proves reversal size lower bound `floor(n²/2) + n` (e.g., `7, 12, 17, 24` for `n = 3,4,5,6`) and Lemma 5.2 already uses rank changes of diagonal cut blocks under crossing CNOTs. KMS Table 2 exhaustively computes maximum **depth** (`3, 8, 10, 13, 14` for `n ≤ 6`), not size. KMS §5.2 contains the sentence "For 2 ≤ n ≤ 6, computer searches confirm that the above construction is optimal" immediately before a depth conjecture; its context and Table 2 point to depth, but we note the wording explicitly rather than claim we know what internal searches were run. Our published-literature increments are: (i) exact CNOT **size** Cayley diameter `n² − 1` and unique maximizer `R_n` over the whole of `GL(n,2)` for `n = 2,3,4,5` with full distance histograms (`3, 8, 15, 24`, distinct from KMS's depth values `3, 8, 10, 13`); (ii) an explicit, reproducible bounded-A* optimality certificate that `s_{P_6}(R_6) = 35` (size, not depth, with public witness and exhaustive lower bound). We do **not** claim `s_{P_n}(R_n) = n² − 1` or `D_CNOT(P_n) = n² − 1` for general `n`.
- **Unconstrained CNOT Cayley graphs (contrast, not covered by LNN generators):** Bataille (*Quantum circuits of CNOT gates*, arXiv:2009.13247; QIP 21(7):269, 2022) and Christensen, Fuglede Jørgensen, Pavlogiannis, van de Pol (*On Exact Sizes of Minimal CNOT Circuits*, arXiv:2503.01467, Reversible Computing 2025) study the Cayley graph of `GL(n,2)` under **all** `n(n−1)` transvections (all-to-all connectivity). Christensen et al. characterize its isometries, give sphere-size polynomials, narrow Bataille's diameter threshold question to `8 ≤ n_0 ≤ 20` for diameter exceeding `3(n−1)`, and synthesize optimally for all `n = 7` **all-to-all** matrices. Those results concern the full transvection generating set (diameter `Θ(n²/log n)` scale, long cycles at `3(n−1)`); LNN simple-root adjacent transvections generate a different Cayley graph whose exact small-`n` size diameter is `n² − 1` and whose unique extremal matrix for `n ≤ 5` is `R_n`. General simple-root LNN diameter formulas are **not** claimed for all `n`.
- **Unidirectional chain and `UT(n,2)`:** That the `n−1` adjacent transvections `I + E_{i+1,i}` generate the full unit lower-triangular group of order `2^{n(n−1)/2}` is a standard fact on generation of unipotent groups by simple root subgroups (Steinberg, *Lectures on Chevalley Groups*, Yale, 1967; Carter, *Simple Groups of Lie Type*, 1972). Our Theorem U-1 and its elementary proof are independent rediscovery/self-contained proof and machine verification, included to justify why bidirectional CNOT availability is essential—not claimed as a new group-generation theorem.
- **Bosco et al.**, arXiv:2610.37045 (submitted 27 Oct 2026; verified on abs page): Theorem 3.1 gives topology-legal **upper bound** `6d − 4` for a transposition at graph distance `d > 1` (`8` at `d = 2`); their Table 1 reports AlphaCNOT empirical mean `8.00` on distance-2 transpositions including the 4-wire Y/star topology `4Y`, and they explicitly note `6d − 4` is an upper bound "not necessarily optimal". Hence our `≤ 8` leaf-transposition block is an explicit instance of prior-art upper bound (not claimed original). Our increment is **exact optimality** `s = 8` via Z3 `QF_BV` UNSAT proofs at `k = 7` on stars `K_{1,n−1}`: proven for `3 ≤ n ≤ 8` in `verify_all.py`, and independently extended by this audit's Z3 script (`runs/lit_theory/star_z3_extend.py`, all UNSAT verified) to **`3 ≤ n ≤ 24`** (upper bound `≤ 8` holds for all `n ≥ 3`; general-`n` lower bound `≥ 8` remains unproven). Similarly, the `≤ 3(r−1)` center-cycle upper bound is standard concatenation; exact cost `3(r−1)` is claimed only where machine-certified (additionally, center 3-cycle cost `= 6` has Z3 UNSAT certificates at `k = 5` for all `4 ≤ n ≤ 21` in `runs/lit_theory/star_z3_extend.jsonl`).
- **Intermediate CNOT fusion (`S-PERM`/`S-ISO` context):** The phenomenon and name "intermediate CNOT fusion" are prior art due to Bosco et al. (arXiv:2610.37045). We do not claim to discover it. Our increment is an **exact, machine-certified quantification** on small stars: a leaf 3-cycle has exact global minimum CNOT cost `10` (`4 ≤ n ≤ 6`), whereas any concatenation of two independently optimal leaf-transposition circuits costs `≥ 16` for `4 ≤ n ≤ 8` (each leaf transposition certified `≥ 8`). Lemma `S-ISO` itself is a two-line elementary observation.
- **Cut-rank lower bounds (`TR-1`, `TR-2`, `TR-G`, `TR-GI`):** Counting rank changes of off-diagonal cut blocks per crossing CNOT is a classical linear-algebraic argument (used for LNN reversal in KMS Lemma 5.2; cut-rank lower bounds also appear in CNOT synthesis tools and literature). Our contribution is the clean general-tree closed form `LB_tree(T, M)`, the per-direction edge bounds, the exact non-overlap condition (D) for summing cut bounds on arbitrary graphs with the sharp `C_4` boundary counterexample, and exhaustive group-wide soundness checks. On LNN reversal `LB_tree = 2⌊n²/4⌋` is **weaker** than KMS's `floor(n²/2) + n`; moreover, exhaustive checks for `n ≤ 4` on paths and stars show `LB_tree(T, M) = s_T(M)` holds **only at the identity matrix** (1 out of all `|GL(n,2)|` matrices). We therefore position `TR` as simple, breadth-safe linear-algebraic bounds, not tight diameter bounds.
- **PDB/A* and SAT encodings:** Pattern databases combined by maximum (Culberson & Schaeffer, *Pattern Databases*, Computational Intelligence 14(3):318–334, 1998, DOI `10.1111/0824-7935.00065`; see also Korf/Felner disjoint-PDB work, *Artificial Intelligence* 2002, DOI `10.1016/S0004-3702(01)00092-3`) and bounded A* exhaustiveness are classical. SAT-based CNOT-optimal Clifford synthesis supporting connectivity restrictions and qubit relabeling already exists (Shaik & van de Pol, *CNOT-Optimal Clifford Synthesis as SAT*, arXiv:2504.00634, Q-Synth). Our `P-1..P-4` proofs self-containly establish admissibility/consistency of the column-projection quotient heuristics on `GL(n,2)` and use bounded A* for exhaustive UNSAT certificates. Theorem statements of Qin et al. (arXiv:2611.40889, verified on abs page) concern CNOT **depth** (`depth ≤ 2` polynomial algorithm vs `depth ≤ 3` NP-complete) on all-to-all connectivity, **not** size/diameter; CNOT **size** NP-completeness under all-to-all fixed-label ancilla-free models is in Li & Guan (arXiv:2609.04160) and Acuaviva et al. (arXiv:2608.03825) (both abs pages verified), and Kang's MIT RSI 2023 report proves NP-hardness under **directed** topology constraints. None of those hardness results is about LNN diameter exact values, and we do not cite `2611.40889` for size hardness.
```

### 5.3 可直接追加到 `docs/theory/THEOREM_REGISTRY.md` 的中文注册条目模板

```markdown
## X. 拓扑受限纯 CNOT（固定线标签、无 ancilla、GF(2) 精确矩阵）有限 n 定理（来源 `formal/`，文献独立核查 `runs/lit_theory/LITERATURE_REPORT.md`）

> 模型契约：门集为耦合图 `G` 每条无向边上的双向 CNOT（原生单向硬件模 1 比特 Hadamard 可得反向），按 size（CNOT 个数，非并行深度）计；`s_G(M)` 为 `GL(n,2)` Cayley 图距离。`LNN` 为链 `P_n`，`star` 为中心 0 的 `K_{1,n−1}`。独立文献核查已完成全部所列 arXiv ID 的 abs 页真实性核对；文献总表与模板见 `runs/lit_theory/LITERATURE_REPORT.md`。

| 标签 | 精确陈述（含有限范围前提） | 文献新颖性与诚实边界 | 证明/证书位置 |
|---|---|---|---|
| `LNN-GEN-UB`（文献已知上界） | 对所有 `n≥2`，LNN `P_n` 上反转矩阵 `R_n` 的 CNOT size `≤ n²−1`（KMS 的 `n+1` 交替块电路，`n=2..300` 矩阵级机器复核） | **独立重证已知结果**：Kutin–Moulton–Smithline, *Computation at a Distance*, arXiv:quant-ph/0701194 Theorem 5.1。严禁标为原创上界，也严禁声称一般 n 最优 | `formal/proofs/lnn_diameter_reversal.md` §1；KMS Thm 5.1 |
| `LNN-D5`（有限精确直径） | 对 `n=2,3,4,5`，双向 LNN `P_n` 上 `GL(n,2)` 的 CNOT **size** Cayley 直径恰为 `n²−1`（`3,8,15,24`），唯一达到直径的矩阵为 `R_n`（在 `S_n` 置换中也唯一最大），距离直方图精确已知 | **未见文献发表（有限 n 精确计算定理）**：KMS 穷举表（Table 2）给的是最大 **depth** `3,8,10,13`，与 size 在 n=4,5 不同；KMS 解析 size 下界仅 `⌊n²/2⌋+n` | 双实现全群 BFS（`10,019,694` 状态各算两遍）+ 纯 Python `n≤4` + Z3 抽样；`verify_all.py` 全绿 |
| `LNN-REV6`（有限精确 size） | `s_{P_6}(R_6) = 35`（显式 35 门 witness + 34 门下无电路穷举 bounded-A* 证明），故 `D_CNOT(P_6) ≥ 35` | **公开文献未给出精确 size 值与证明**：KMS 解析 size 下界在 n=6 为 24；KMS §5.2 有一句紧接深度猜想的计算机最优性说明（语境指 depth，措辞略有歧义，已在文献报告注明）。**不声称 `D_CNOT(P_6)=35`，不声称一般 n 反转精确值为 `n²−1`**。scout 另证 n=7 区间 `[39, 48]`（下界 39 证书 `runs/lit_theory/r7_fast2_b38.json`，不写入仓库定理集除非正式验收其脚本） | `lnn_diameter_reversal.md` §3；`formal/verifiers/pdb_exact_prover.rs` |
| `U-1`（标准群论事实独立重证） | 单向链仅 `CX(i,i+1)` 可达群恰为幺下三角群 `UT(n,2)`，阶 `2^{n(n−1)/2}`（BFS 核对 n≤5 群阶 `2,8,64,1024`） | **标准代数事实独立重证**（单根子群生成幂幺群，Steinberg 1967 / Carter 1972）。作用是说明双向门前提不可去，不作为新群论定理。单向生成下 Cayley size 直径闭式未断言 | `lnn_diameter_reversal.md` §4.2 |
| `S-1`,`S-2`（星图共轭轨道） | 星图 CNOT 最小 size 对固定中心 `0` 的叶子置换共轭不变；`S_n` 置换轨道由 `(含中心循环长 c0, 叶循环划分 λ)` 双射分类，轨道数 `Σ_{k=0}^{n−1} p(k)`（n=2..6 为 `2,4,7,12,19`） | **初等轨道计数独立重证**（星图自同构 = 固定中心的 `S_{n−1}`）；价值是为精确置换谱表提供 19 类等归并 | `star_permutation_cnot.md` §1 |
| `S-PERM`, `S-DIAM5`（有限精确谱与直径） | 星图上 `n≤5` 全 `GL(n,2)` CNOT size 直径为 `3,8,11,16`；`n≤6` 全部置换矩阵的最优 size 已按轨道全部精确求出（`n≤6` 置换最大代价 `3,8,11,16,19`，`n=6` 全群直径只证 `≥19`） | **未见文献发表的有限精确表**。注意星图直径 `3,8,11,16` 与全连接 CNOT Cayley 直径（Bataille/Christensen et al. 研究的 `3(n−1)` 问题）不同模型 | `star_permutation_cnot.md` §§2–3；BFS + PDB 穷举证书 |
| `S-CENTER`（标准构造 + 有限下界） | 中心-叶 SWAP 代价 `3`（全 n）；含中心 r-环代价 `≤3(r−1)`（全 n 拼接上界）；叶对换 `SWAP(i,j)` 代价 `≤8`（全 n 的 8-gate 块） | 上界均为已知/标准构造：中心 SWAP 为普通 3-CNOT SWAP；叶对换 `8` 即 Bosco et al. `2610.37045` Thm 3.1 在距离 `d=2` 处的 `6d−4=8`（其 `4Y` 表也实测 8.00），非新上界 | `star_permutation_cnot.md` §4 |
| `S-LT8`（叶对换精确最优，有限机器认证） | 星图叶对换 `SWAP(i,j)` 精确 CNOT 代价在 `3≤n≤8` 等于 **8**（原仓库 Z3/BFS 证书）。另经独立文献 scout 用相同 Z3 QF_BV 编码验证，UNSAT(k=7) 对 `n=9..24` 亦全部成立（可扩展有限认证至 `3≤n≤24`，正式并入仓库前需经 `verify_all.py` 复跑） | **Bosco `6d−4` 上界的最优性收紧（有限范围新证书）**：Bosco 明确只说上界“未必最优”而未证 `≥8` 下界。`n>24`（或一般 n）下界 `≥8` **未证明，严禁外推** | `verify_all.py`（`3≤n≤8`）；scout 复现脚本 `runs/lit_theory/star_z3_extend.py` 与 `star_z3_extend.jsonl`（`n≤24`） |
| `S-ISO` 与 3-环融合分离（现象已知、量化增量） | 纯叶 3-环在 `4≤n≤6` 精确最小代价为 `10`；而 `4≤n≤8` 上任何两段独立最优叶对换电路串联总门数 `≥16`；`S-ISO`（CNOT 原图置换矩阵间无相邻边）全 n 成立 | **中间 CNOT 融合现象及命名来自 Bosco et al. `2610.37045`（已知）**；这里只声称特定小 n 上的精确量化分离证书（10 对 ≥16），不声称首次发现该机制；加性循环分解 `f(l)` 仍为**未证猜想** | `star_permutation_cnot.md` §§4–5 |
| `TR-1`,`TR-2`,`TR-G`,`TR-GI`（树/非重叠割秩下界） | 对任意树 `T` 与任意 `M∈GL(n,2)`，`s_T(M) ≥ LB_tree(T,M) = Σ_e (|rk(W_e)−|A_e|| + |rk(Z_e)−|B_e||)`；一般图满足“每边至多跨族内一个割 (D)”时同公式可求和（含独立集隔离割推论 `TR-GI`）；`C_4` 相邻 `S={1,2}` 给出 4>3 反例 | **已知跨割子块秩变化下界机制的整理与推广（非全新原理、非更紧渐近界）**：单割秩变化论证见 KMS Lemma 5.2；`LB_tree(P_n,R_n)=2⌊n²/4⌋` 弱于 KMS `⌊n²/2⌋+n`。实测紧性很弱：n≤4 路径与星全 `GL` 中只有单位阵取等 `LB=d`；`C_4` 反例与条件 (D) 边界说明是其亮点 | `tree_cut_rank_bound.md`；全 `GL` n≤5（路径/星）零违例穷举；scout 独立 BFS 紧性统计 `runs/lit_theory/exact_checks_out.txt` |
| `P-1..P-4`（经典 PDB 框架的列投影实例） | 列子集投影 `π_S` 与左乘 CNOT 等变，秩-s `n×s` 抽象状态空间连通且阶为 `∏_{i=0}^{s−1}(2^n−2^i)`；`h_max` 可采纳一致；有界 A* 返回 `unsat_bound` 时证明长度 `≤ bound` 无解 | **方法原理经典（PDB max 组合与一致性见 Culberson–Schaeffer 1998，DOI 10.1111/0824-7935.00065）；自包含的 `GL(n,2)` 列投影形式化与 n=6 具体穷举证书是本仓库实现增量**。SAT/BV 最优电路编码本身已有先行工作（如 Shaik–van de Pol `2504.00634`）；硬度背景引用勿混 depth（`2611.40889`）与 size（`2609.04160`、`2608.03825`） | `column_pdb_exactness.md`；`pdb_exact_prover.rs` |
```

### 5.4 针对 `formal/README.md` §5 个别现有条目的微调建议（小而重要）

1. **第 89 行 Korf–Felner DOI 表述**：原文写“Culberson & Schaeffer (*Pattern databases*...) and disjoint-PDB work (DOI `10.1016/S0004-3702(01)00092-3`)”已经准确（且特意写明“sums require disjointness/cost partitioning — our `h_max` uses **max only**”），核对无误，保留即可。Culberson–Schaeffer 可补上 DOI `10.1111/0824-7935.00065`。
2. **KMS Theorem 5.3 下界写法**：`formal/README.md` 第 98 行写 `≈ n²/2 + n` 或 KMS `≈ n²/2 + n` 时建议写精确式 `⌊n²/2⌋ + n`（偶 n `(n²+2n)/2`、奇 n `(n²+2n−1)/2`，与 `≈` 含义一致但更精确）。
3. **`column_pdb_exactness.md` 第 4 条对 `2611.40889` 的引用**：已核实 `2611.40889` 主结果是 **depth ≤ 2 vs depth ≤ 3** 的复杂度，不是 size。原文仅说“related-work statement ... mentioning Shaik and van de Pol SAT encoding”是谨慎的；建议加半句 `"note: Qin et al.'s own new complexity theorems are for circuit depth (2 vs 3), not gate-count size"`，避免读者把该文当成 size NP-hardness 证据。Size 的 NP-hardness 请引 `2609.04160`（Li & Guan）、`2608.03825`（Acuaviva et al.，全连接）或 Kang 2023（有向拓扑约束）。
4. **可增列 `arXiv:2503.01467`（Christensen et al. 2025）与 `arXiv:2009.13247`（Bataille 2020）**：这是与“`GL(n,2)` Cayley 图距离/CNOT size 直径”最直接相关的近年工作（均全连接），加进 §5 能显著增强审稿人/红队对本仓库“全连接 vs LNN 相邻生成”区分的信任。模板见 §5.2 第 2 条。

---

## 6. 已核实文献 URL 清单（供一键点击复查）

- KMS：`https://arxiv.org/abs/quant-ph/0701194`（期刊 `Chicago J. Theor. Comput. Sci. 2007, Art. 1`，zbMATH `https://zbmath.org/?q=in%3A332359`，DBLP `https://dblp.org/db/journals/cjtcs/cjtcs2007.html`）
- Shende–Markov–Bullock（两比特 PRA，纠正提示编号）：`https://arxiv.org/abs/quant-ph/0308033`（DOI `10.1103/PhysRevA.69.062321`）
- Shende–Bullock–Markov（TCAD）：`https://arxiv.org/abs/quant-ph/0406176`（DOI `10.1109/TCAD.2005.855930`）
- Patel–Markov–Hayes：`https://arxiv.org/abs/quant-ph/0302002`（QIC 8(3–4):282–294, 2008）
- Wu et al.：`https://arxiv.org/abs/1910.14478`（PRR 5, 013065, 2023，DOI `10.1103/PhysRevResearch.5.013065`）
- Kissinger & Meijer-van de Griend：`https://arxiv.org/abs/1904.00633`
- Bosco et al.：`https://arxiv.org/abs/2610.37045`
- AlphaCNOT：`https://arxiv.org/abs/2604.13812`
- Meijer-van de Griend routing：`https://arxiv.org/abs/2604.19717`
- Qin, Tang, Shan, Sun（depth ≤2 vs ≤3 复杂度）：`https://arxiv.org/abs/2611.40889`
- Shaik & van de Pol（SAT CNOT-optimal Clifford）：`https://arxiv.org/abs/2504.00634`
- Christensen et al.（全连接 CNOT Cayley 精确 size/直径）：`https://arxiv.org/abs/2503.01467`
- Bataille：`https://arxiv.org/abs/2009.13247`（期刊 QIP 21(7):269, 2022）
- Bu, Fan, Joo：`https://arxiv.org/abs/2408.07898`（QIP 24, 208, 2025，DOI `10.1007/s11128-025-04831-5`）
- Acuaviva et al.（all-to-all CNOT-distance NP-complete）：`https://arxiv.org/abs/2608.03825`
- Li & Guan（vanilla exact CNOT synthesis NP-hard）：`https://arxiv.org/abs/2609.04160`
- Kang MIT RSI 2023 PDF：`https://math.mit.edu/research/highschool/rsi/documents/2023KangY.pdf`（本地文本 `runs/theory_prover/kang.txt` 核对）
- Schaeffer & Perkowski ISMVL 2012：`https://ieeexplore.ieee.org/document/6214801`（DOI `10.1109/ISMVL.2012.53`）
- Saeedi, Wille, Drechsler QIP 2011：DOI `10.1007/s11128-010-0201-2`（经 `arXiv:2506.00695` PDF 参考文献核对）
- Eberhard, J. Algebra 653 (2024) 220–256（transvections 生成直径）：`https://doi.org/10.1016/j.jalgebra.2024.05.009`（出版社 PDF `https://pureadmin.qub.ac.uk/ws/portalfiles/portal/591049454/Diameter_of_classical_groups_generated_by_transvections.pdf`）
- Culberson & Schaeffer 1998：DOI `10.1111/0824-7935.00065`（DBLP `https://dblp.org/db/journals/ci/ci14.html`）
- Disjoint PDB 论文：DOI `10.1016/S0004-3702(01)00092-3`（`https://dl.acm.org/doi/10.1016/S0004-3702%2801%2900092-3`）
- Steinberg *Lectures on Chevalley Groups* (Yale, 1967) 书目交叉核对：`https://link.springer.com/article/10.1007/s10958-012-0826-z`（参考文献 [08]）
