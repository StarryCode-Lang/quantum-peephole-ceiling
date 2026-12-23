# Current Science — 唯一活叙事（Last updated 2026-12-23）

本文件是仓库**唯一的活科学叙事**。更早的分阶段任务书、`STAGE_CONTRACT`、tier/gate 账本与轮次 dashboard 均已退役（完整归档在本地 tag `pre-cleanup-2026-12-23`，commit `85e52e3d1fe939c38ad88fbb3340b3a49816ac9f`）。操作规则见 `WEEKLY_PROMPT.md` 与根目录 `AGENTS.md`。

## 0. 状态定位：正式投稿就绪度 ≠ 内部 tier

- **正式 readiness**：历史正式结论为 **`NOT_READY_FOR_PAPER`**（归档于 `pre-cleanup-2026-12-23` 下的 `release/` 与 `docs/review/` 历史文件，可用 `git ls-tree -r --name-only pre-cleanup-2026-12-23 release/` 查询）。异机/Docker 实跑验证、真实 QPU 实验、独立团队复现、第四规则库与投稿级基线对比均未完成。
- **内部 tier**：后期自动化轮（R32）自评到 T4 / `gate_flipped = 0`，但这只是内部流程标签；R32 W6 红队审计已推翻其核心“预注册预测器跨语义真值稳健”的无条件读法，并坐实 `prediction_lock.json` 的“测量前锁定”声明不真实。**内部 tier 不能当作外部结论强度。**
- 当前仓库代码与数据已是干净的 **1.0.0 快照**（`data/` 共 285 个 SHA-256 钉住文件，`qreach verify` 全部 MATCH；论文正文覆盖 E1–E37 与 v12–v16 证据，正式状态见 `[manuscript.md](../../docs/manuscript/manuscript.md)`）。

## 1. 母题与外部意义

量子电路局部优化（peephole）的输出不是电路单独决定的，而是 **(电路, 表示/listing, 规则库, 动作域, 搜索引擎)** 共同决定。
外部同行真正关心的是：哪些“优化不动”是电路的物理/信息结构上限，哪些只是**表示顺序、窗口定义或模板库不完整**造成的假象；以及能否据此设计更好的编译 pass 或避免浪费编译时间。

## 2. 当前成立的主张与精确 scope

| 主张 | 精确 scope / 边界 | 证据位置 |
|---|---|---|
| **表示顺序敏感性（listing-model sensitivity）** | 对**扁平原型 listing peephole** 成立：在所述无冲突 LBL 生成契约下 `n >= 2` 时 Phase-1 动作空间为空（25,000 trials 0.0000%）；改 WCL 后同族随机电路平均归约 **7.83%**（E19，10,000 行，fidelity=1.0） | `data/canonical/` E1–E5、E19、E19_EXTENDED；`[manuscript.md](../../docs/manuscript/manuscript.md)` §3；`[THEOREM_REGISTRY.md](../../docs/theory/THEOREM_REGISTRY.md)` `MS-1` |
| **生产编译器不是 LBL 默认** | Qiskit / Cirq / t\|ket> 用 DAG/moment 按线或连通块定义窗口：15 族重排审计中 **0/126** 组合对 listing 重排敏感（原型扁列表在 42 个组合中 15 个敏感） | `docs/analysis/compiler_listing_audit.md`（`[compiler_listing_audit.md](../../docs/analysis/compiler_listing_audit.md)`）；`[manuscript.md](../../docs/manuscript/manuscript.md)` §1.2、§7.6 |
| **多族分类与 Phase-2b 模板优势** | 存在平凡可压缩、交换/模板使能、真上限（库/协议相对）与原型受限等类别；Phase-2b（逆抵消闭包 + 共轭模板）在 BV oracle 上达到 `k+2` 门构造（`n<=10` 实测 80/80，**全局 `k+2` 最优性未证**） | E10/E14/E15/E26 canonical CSV；`MS-7`、`MS-9`/`FR-9` |
| **AG 规范形与相邻逆对密度** | `MS-6`：Aaronson–Gottesman 规范形生成器下 Phase-1 动作空间为空（E23 160 电路 0.000%）；`MS-1(a)` WCL 相邻逆对期望公式（2026-08-06 修正常数后由 E30 13,500 trials 验证） | `[formal_results.md](../../docs/theory/formal_results.md)`；`[manuscript.md](../../docs/manuscript/manuscript.md)` §3.2、§4 |
| **交换可达判据与闭包性质** | `EX-1`：可消去对可经交换移到相邻 ⟺ 中间每个门都与两端交换，视野 `D+1`；`CL-L1/L2, CL-2, CL-C1(负结果), CL-3, CL-4`（`CL-4` 是**单对闭包**不动点证书，不是多门模板饱和证书） | `[THEOREM_REGISTRY.md](../../docs/theory/THEOREM_REGISTRY.md)`、`[exposability_criterion](../../docs/theory/exposability_criterion_2026-10-23.md)`、`[closure_termination_and_optimality](../../docs/theory/closure_termination_and_optimality_2026-10-24.md)`；测试用独立 O(n³) oracle 验证 `src/window_search.py` |
| **判定边界与直径上界** | `DF-5` 序类内可判定（`O(m·w)`）；`T-9` `L*(m) <= min(m, D+1)`；`PD-1` 面板基 `{h,x,rz,cx}` 的 2-qubit Clifford 直径 **D=9**（旧的 `D=7` 只是 1,152 元子群，须用 `PD-1`） | `[decidability_frontier](../../docs/theory/decidability_frontier_2026-10-28.md)`、`[diameter_bound](../../docs/theory/diameter_bound_2026-10-30.md)`、`[panel_diameter](../../docs/theory/panel_diameter_and_length_floor_2026-10-31.md)` |
| **条件模式跨度上界 `T-10″`（`C28`）** | 仅在**侧向交换条件**成立（filler 与推向一侧的全部模式门交换）时 `depth <= 1 + Σ g_k·c_k`；条件搜索前可判；**不恢复等式**；只在冻结规则库 + 冻结句法引擎下声明 | `[pattern_span_premise_correction](../../docs/theory/pattern_span_premise_correction_2026-12-07.md)` §4 |

**必须同时写明的引擎边界**：`src/` 当前使用**句法 `_commutes`**（`name, qubits, angle` 纯函数判定），它是相位正确的**语义交换**（`semantically_equivalent`，允许全局相位）的**真子集**。因此所有引擎 `EXACT_*` / `EXACT_H_LOCAL_OPTIMUM` / “视野内未逃逸”都只对**冻结规则库 + 冻结句法引擎**成立，不自动等于完整酉等价动作空间上的最优或不可达。

## 3. 最新前沿：E107/E117 效应量定律与 R32（E132–E135 / C30）审计

### 3.1 E107（C26）与 E117 OOS 的真实结论与局限

- 数据包已完整保留在 `data/effect_size/`（含 `oos/`），可用 `qreach reproduce --out <dir>` 做字节级重聚合，或用 `qreach reproduce --from-circuits --sample 8` 从原始 QASM 重跑搜索。
- **局限一（部分恒等式）**：预测器的闭包枚举与真值搜索共享 `iter_legal_actions`，闭包路径是合法动作路径的子集，因此“从不过预测（zero overprediction）”很大程度上是**定义/恒等式**，不是独立经验发现；有信息量的是漏报（false-negative）节省误差分布。
- **局限二（模板层几乎不起作用）**：48.65% 窗口零节省；`L>=3` 模板规则仅在 **55/35,745** 行触发，且 pair-only 预测优于 exact 预测（**0.9940 vs 0.9636**）。
- **局限三（省算力动机未证实）**：闭包动作枚举中位数约 **10 次** vs 搜索展开状态数中位数 **9 个**、成本比中位 **1.2**——闭包本身并不显著更便宜，尚未证明能省端到端真实墙钟或改变编译决策。
- `C26-OOS` 报告的 **0.97992** 仅在**句法真值**下成立。

### 3.2 R32 / E132（C30，960 窗 / 1,920 行，12 层×60 电路×horizon 2/3，seed 20261223）

真值改为**语义酉等价**后，预测器×真值一致率发生清晰分层（核心证据包在 `[data/supporting/r32_e132/](../../data/supporting/r32_e132)`，含完整 1,920 行 `measurements_sem.csv`、两份语义预测 JSON、lock/D1 更正与 `summary.json`；轮报/偏差/红队全文保存在 `[r32_round_report.md](../../docs/research/reviews/r32_round_report.md)`、`[r32_deviations.md](../../docs/research/reviews/r32_deviations.md)`、`[r32_redteam_attacks.md](../../docs/research/reviews/r32_redteam_attacks.md)`）：

| 预测器 × 语义真值 | 数值 | 独立区间 / 口径 | 判读 |
|---|---|---|---|
| 预注册 exact-only 预测器 | **0.940437** | W6 独立 bootstrap CI **[0.927228, 0.952676]**（未加权 0.946875） | **干净预注册终点**，通过 ≥0.90 门 |
| D1 phase 预测器 | **0.979792** | CI [0.972033, 0.987102]（未加权 0.981771） | **事后探索性结果**：09:19:36 才计算，晚于 09:17:29 测量完成；原 `prediction_lock.json` “测量前锁定”声明为假（红队 H1/D1 坐实，见 `DEVIATIONS`）。**必须在全新未触碰样本上重新确认后才可升级为预注册结论** |
| 冻结句法预测器（原 C26-OOS 同式） | **0.893720** | CI **[0.873645, 0.911751]**（跨 0.90） | **inconclusive**（不能宣称 ≥0.90 也不能宣称 <0.90） |

其他关键事实：
- **本地离线可复算性（已用 pytest 固化）**：上述四个加权主点估计（`0.940437` / `0.979792` / `0.893720` / `0.087900`）**100% 可在当前干净快照本地离线精确复算到小数点后 6 位**：`data/supporting/r32_e132/measurements_sem.csv` 提供 1,920 行语义真值 `M_sem` 与预测对照，母体 12 层规模 `N_h` 与冻结真值 `M_frozen`、冻结预测器 `P_frozen` 直接取自本地 SHA-256 钉住的 E117 面板 `[measurements.csv](../../data/effect_size/oos/measurements.csv)` 与 `[predictions.json](../../data/effect_size/oos/predictions.json)`（18,676 窗 / 37,352 行），按预注册 Hájek 设计权重 `N_h / n_h` 计算。自动核验见 `tests/test_release_manifest.py` 的 `test_r32_c30_pinned_endpoints_recompute_offline`。区间来源：D1/冻结/收益变化 CI 在本地 `[summary.json](../../data/supporting/r32_e132/summary.json)`，exact-only 独立 CI `[0.927228, 0.952676]` 记录在本地且被钉住的 `[DEVIATIONS.md](../../data/supporting/r32_e132/DEVIATIONS.md)` 第 21 行（`09:17:12` 测量前锁定）。仅 bootstrap 重抽样轨迹与辅助运行日志不在工作树（在归档 tag）。
- **语义移动使收益只增不减**：样本加权 **8.79%** 行收益增大（CI [7.01%, 10.71%]；未加权 150/1,920），**0 行减小**；只出现在 `cnot_dihedral` 层（该层 15.62% 行受影响），均值从 1.537 升至 1.6484（未加权均值 +7.25%）。
- **最弱切片** `cnot_dihedral/w8`（240 行）：exact_sem **0.941667**、exactonly **0.8625**、冻结句法×语义 **0.7625**。
- **句法 `_commutes` 误拒语义可交换对**：R31 实测 v18 **239/14,647** 对、v19 **533/5,059** 对被句法判据误拒。R32 的 NB-2（修改 `src` `_commutes`）**只交付了 decision memo，`src` 代码未改**——本仓库 `src` 至今仍是句法 `_commutes`。
- **E134（v18 全量普查，2,264 窗 / 4,528 行，全 EXACT）**：语义动作使 best 更低 **84 行（1.855%，CI [0.030%, 4.785%]）**（84 是**行数**不是门数，红队已纠正），depth 更低 83 行，反向降低 **0 行**，总节省增加 **155 门**（71 行 +2、13 行 +1）。原始 `data/v20` 大文件在 tag 归档。
- **E133 是零功效实验**：9 个窗口两臂动作集完全相同、根级语义边为 0，**不得**引用为“端到端无影响”的证据。

### 3.3 定理 `T-10` / `T-10′` / `T-10″` 的最终状态

- `T-10`（`1+Σg_k` 对 `L>=3`）在 E110 已被证伪（仅 10/204 成立，全在 `L=3`）；`L=2` 部分保留并退化为 `EX-1`。
- `T-10′` 原上界在其自身前提（只要求与相邻模式门 `s_k, s_{k+1}` 交换）下**被证伪**：证明把 filler 外推越过未被假设约束的外侧模式门；此前“0/543 违例”用的 filler 全是新辅助位 `h`（与全部 `L` 个模式门都交换），对“只与相邻交换”与“与全部交换”零区分力。
- R32 `data/v21`（已归档 tag）**717 实例**（L≤4 81 + L=5 636）本机 P1 级复现：**173 违例（L≤4: 18，L=5: 155）、0 截断、负对照 717/717**（两次运行 8/8 文件逐字节一致）。该无截断口径取代首测报告的 160 违例 + 19 条 L=5 截断。**外部效度边界**：这是定理前提的理论缺陷，W3 普查在 MQT+QASMBench 43,486 个满足旧前提的出现中观察到 **0 个**被外侧阻挡——不得夸大为“真实编译已受影响”。且目前为本机复现，非异机/独立团队。
- 修正后的 `T-10″`（`C28`）见 §2 表；其早期“13 条违例 `depth=∞`”措辞已撤回（E135 在 `H'+1=4` 下 1/13 有限深度 4、12/13 深度 ≤4 内未逃逸，违例数仍 13/13；有限视野未逃逸 ≠ `depth=∞`）。

## 4. 已死路线与死因（不再投入）

1. **深度驱动的“相变”假说**：深度 1–50 数据平坦，被证伪（`[manuscript.md](../../docs/manuscript/manuscript.md)` §7.1 历史注记）。
2. **与优化器/规则无关的一般天花板**：被 3 门 `SWAP+REMOVAL` 反例证伪（`MS-2` 只保留受限部分）。
3. **非空 AG 生成器的一般性声明**：早期采样 bug（`P(Sdg)` 0.21 而非 0.3）与 `n=2, seed=35` 反例导致撤回；勿与修正后的 `MS-6`（规范形空动作空间）混淆。
4. **CODP 的 QMA-hardness**：草稿 `QMA_hardness_draft.md` 三处致命缺陷，已撤回证明地位（文件保留于 `docs/theory/` 仅供反例审计参考，不可引用为结果）。
5. **`T-7` 一般长度阶梯**：`m >= D+2` 被 `T-9-C2` 证伪。
6. **`T-10` / `T-10′`（无条件与仅相邻交换上界）/ `C27`**：均已证伪/撤回。
7. **把句法引擎上的高准确率直接外推到语义编译真值**：C26-OOS 在语义真值下跌到 0.8937（跨 0.90）。
8. **纯账本/配额动作冒充科研**：`gate_flipped`、P0→P1 数量、tier 升降、只写 decision memo、零功效对照跑完记 PASS、改口径后重称“预注册”——一律不算科研进展。

## 5. 强基线与文献对照（W5 检索级线索，正式引用前必须核对原文与 DOI）

以下条目来自检索记录（部分仅读到摘要/片段），写进论文参考文献前**必须读取原文核对定理号、页码与 DOI**：
- **Iten et al.** 精确模式匹配 / peephole 最短路方法（记录含 Lemma 2.3，DOI `10.1145/3498325`）——任何“最小聚拢交换步数”判据都必须与它做等价性或复杂度对比，避免重新发现已知结论。
- **Quartz / Qsymb**（规则库与等价类/e-graph 综合）：QSymb 尚未作为第四规则库导入。
- **超图匹配重写**、**GTO / PCDC**（检索号 `arXiv:2612.06602`）、**Symphony**（`2608.11579`）、**MURM**（`2612.08014`）——对照时必须同输入、同门基、同拓扑、同预算；自实现 stand-in 必须标注“不等于原方法”。
- **Trace monoid / 线性扩展偏序**：Mazurkiewicz（1977）、Cartier–Foata（1969）、Diekert–Rozenberg（1995）、Felsner–Reuter（1999，DOI `10.1137/S0895480197326139`）。可达交换序列的线性扩展与相邻换位距离是经典数学，`min(k,L-k)` 本身不是本项目新定理。
- **生产编译器真实 pass**：Qiskit（实测版本见 `[manuscript.md](../../docs/manuscript/manuscript.md)` §1）、t|ket>、Cirq 原生 pass；比较口径必须对齐基向量翻译后的 2q 门数 / T 数 / 深度或同等质量端到端耗时。

## 6. 最大未决风险与下轮候选真问题

当前瓶颈判断：项目卡在**动作域语义正确性 + 独立外部验证 + 编译决策相关性**，而不是算力不够或实验行数太少。围绕母题，下轮优先级最高的三个候选问题（任选其一为主假说，开工前做 30 分钟文献核查后预注册）：

1. **语义交换引擎（显式开关 + 保留 legacy 默认）能否改变真实编译判断？**
   - 做法：给 `_commutes` 加显式模式参数（默认保留句法 legacy 以做对照），所有 rewrite 与规则通过 `semantically_equivalent` 酉等价 oracle 抽检/全检；同步 `rule_id` / proof 映射与测试。
   - 最快致命测试（≤30 分钟出信号）：先在独立酉等价 oracle 上核对 R31 的误拒对集合（v18 239、v19 533）并跑小规模配对窗口精确搜索，测“解锁更低 best cost”的比例与节省幅度。若收益只局限于已知 `cnot_dihedral` 小众切片、或在更大基准上 best cost 改变率低于预注册阈值，则收窄主张而不是扩样灌水。
2. **“最小聚拢交换数 vs discordant-pair / trace 距离”与 Iten Lemma 2.3 的等价性/复杂度交叉验证**
   - 做法：读透 Iten 与 Felsner–Reuter 原文；用不共享 `src` 枚举代码的独立实现对照“最少聚拢交换步数”与已知精确匹配/线性扩展距离公式。
   - 致命测试：若在随机 trace 样本上 100% 重合于已知定理（预期概率不低），则不包装为新定理，转为把它实现为**强快速基线**与窗口 BFS 比墙钟/内存。
3. **效应量定律能否真正省墙钟或改变编译路由决策？**
   - 做法：在未见过的电路上预注册比较“先跑闭包预测再按需精确搜索”与“直接跑窗口搜索/生产编译 pass”的端到端墙钟与输出质量。
   - 止损规则：若闭包+验证开销 ≥ 直接搜索开销，或在预注册的路由任务上没有改变任何 pass 决策，则将 C26 降级为辅助描述统计并停止投入。

外部资源型缺口（非单轮代码能独自闭合）：Docker/异机冷启动实跑、真实 QPU 任务、独立外部团队复现、QSymb 第四规则库、超越 peephole 的 transpiler 动作域扩展。这些在达成前不得写成已完成。

---
相关文件：`CURRENT_SCIENCE.md` 同目录的 `WEEKLY_PROMPT.md`、`CLEANUP_2026-12-23.md`、`reviews/` 下 4 份 R32 原始 Markdown 记录（内部旧路径以 tag `pre-cleanup-2026-12-23` 为出处）。
