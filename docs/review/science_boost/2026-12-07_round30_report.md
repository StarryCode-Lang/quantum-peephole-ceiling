# 第 30 轮科研冲刺报告（2026-12-07）

## 1 结局与判断变化

**结局 A：科学纠偏。** `gate_flipped = 1`、**降级 2 条**；tier 保持 **T4**（账本记「半步，含 1 条降级」）。

| | |
|---|---|
| **旧判断** | 第 29 轮 `C27`：`T-10'` 的**上界** `depth <= H' = 1 + Σ_k g_k·min(k,L-k)` 成立（127 冻结 + 416 新样本 0 违例），只有等式被撤回。 |
| **新判断** | **上界在定理自身陈述的假设下也不成立。** 定理 §2 只要求 gap `k` 内的门与 `s_k`、`s_{k+1}` 交换；§3 的上界构造却要把它外推越过 `s_{k-1}…s_1`（或 `s_{k+2}…s_L`）——**外侧模式门不在假设内**。 |
| **改变的决策** | ① `C27` → `withdrawn`，登记 `C28`（条件上界，条件**搜索前可判定**）；② **`G-T4-4` PARTIAL → FAIL**；③ 手稿与所有下游不得再写「上界已证」或「543 条 0 违例」；④ 负对照的 VOID 规则必须从 root 扩到深度 ≥1（见 §3）。 |

**为什么前两轮没发现**：E110/E116 的 filler **全部**是全新辅助位上的单比特 `h`，与**全部 L 个模式门**交换 ⇒ 在全部 543 条样本上「只与相邻交换」与「与全部 L 交换」**同时恒真、不可区分**。**「0/543 违例」对假设的选择提供零支持**（W6 A5，H 级；W1 独立量化确认 543/543）。

## 2 决定性证据

| 项 | 值 | 可重跑命令 |
|---|---|---|
| 静态审计（无搜索） | 210 条筛选规则中 **171 条（81.4%）**存在**违反 `depth <= H'`** 的假设成立放置；其中 **161 条（76.7%）**存在 `depth = ∞` 的放置。**200/210 只能在加限定词时引用**（含 29 条仅较长侧被挡、界仍成立）。放置口径：**513/4,669 = 10.99%**（仅规则位 **513/2,311 = 22.20%**） | `scripts/e123_t10prime_premise_audit.py` |
| **W1 完整引擎认证（717 实例）** | **160 条 `PREMISE_OK_BOUND_VIOLATED`**（L=4 18 / **L=5 142**；111 条规则），**全部** `depth = ∞`、`isolated=1`、`resource=COMPLETE`；538 条界成立；19 条截断（全 L=5） | `2026-12-07_w1_theory/premise_audit.csv` |
| **W6b 独立复算（矩阵 oracle，513 行）** | BOTH_BLOCKED **454/454 不可闭合**；SHORTER_SIDE_BLOCKED **59 条可闭合**（有限深度 > H'，**更干净的反例类，从未被引擎认证**）；`oracle_truncated = 0`（最大排列空间 720 << cap 200,000） | `2026-12-07_w6b_redteam/independent_recompute.csv` |
| **致命测试** | 主控 31/31（L=4）；**W1 扩展版 717/717**（L=3 6 / L=4 75 / **L=5 636**）：控制组全部 `EXACT_ESCAPE` + `COMPLETE` + `depth <= H'` | `2026-12-07_w1_theory/negative_probe.csv` |
| **W6 独立合法反例** | `quartz_v1:155_2:47d8994e9695->32801e2d5768:to_anchor`，源词 `cx(2,1) x(2) cx(2,0) cx(2,1)`，`cost_delta=-1`；listing `cx(2,1) x(2) h(1) cx(2,0) cx(2,1)`，`L=4, gaps=(0,1,0), H'=3` | `2026-12-07_w6_redteam/_legit_counterexample.json` |
| **适用域量化** | 543 条已发表样本（127 冻结 + 416 新）**全部** `all_fillers_commute_all_pattern = 1` | `2026-12-07_w1_theory/applicability_domain.csv` |
| **外部效度边界** | MQT + QASMBench：**17,893 窗**（= 冻结 E107 全量单元集，missing 0 / extra 0）/ **1,060,235 出现** / 44,755 假设成立 / **被阻挡 0 个**；唯一可能发生阻挡的结构（L=4 且中间 gap `k=2` 非空、假设成立）只有 **227 窗（1.27%）**，其中 0 个真被挡 | `2026-12-07_w3_external/census_summary.json` |
| 负对照 E124 | 318 计分（每族 ≥45，总 ≥120）；clean **0.867925 < 0.95 → FAIL**；leak 42 条跨 **5/6 族** | `2026-12-07_w2b_negcontrol/` |
| E125 逐族/逐 cell | 新确认 cnot_dihedral **0.973287**、pooled 0.984996、逐 cell 最低 **0.929577**；bootstrap 2000 次按 circuit 分层 | `2026-12-07_w2_main/` |

**W6b 三条 H 级攻击全部成立，已更正（`.workbuddy/state/r30/w6b_corrections.json`）**

- **A1（H）**「200/210」高估 29 条规则：分子用了 `verdict != "NONE"`，把 `LONGER_SIDE_BLOCKED` 也算进去，
  但 §3 构造往**较近**一侧推，较远侧被挡不影响界。正确分解 **200 = 171 + 29**。
- **A2（H）**「L=4 认证 32 实例 / 31 违例」来自主控的临时探针（filler 循环 `("h","rz")`），
  **静默丢掉 `x` filler**；预注册驱动的 `FILLER_NAMES = ("h","x","rz")` 会认证 **38** 个。
  **该数字不得作为预注册驱动的输出引用**——已改用 W1 的 717 实例完整认证。
- **A3（H）**两个驱动写同一输出目录、文件名重叠、`protocol.json` 被覆盖
  （`experiment_id` 与 `filler_angle` 0.37/0.23 均不同）；驱动 manifest 对 `__pycache__` **目录**
  调 `sha256_file` → **PermissionError（已复现）**，共享目录下无法生成 `MANIFEST.json`。
- **A6（M）**oracle 的接受判据漏掉模式门相对次序约束（`pos=sorted(...)`），
  故 `oracle_closable=1` **不是证明**；**主控 stage C 的 31/31 不得作为证明引用**。
- **A13（M）**角度稳健性在 0.11 / 0.37 / π/4 / 1.0 / e 上**完全一致**；
  `θ=0` 退化（5,918 放置 / 339 违反 / 149 规则）须**显式排除**。
- **A17（M）**tie gap（`k = L−k`）不违反界；W1 误标 5 个为 `SHORTER_SIDE_BLOCKED`。
- **协议措辞更正**：「E110/E116 **每个** filler 都是全新辅助位 h」**字面为假**——
  E110 的 `blocked_gap` 负对照故意把 `h` 钉在 `min(shared)`。应改为「543 条**正样本**」。
- **引擎 move set 不是主证据**：引擎 `_commutes` 是语法分类器且**过保守**，
  W6b 找到 3 个可验证反例（`rz(0.0)` vs `h`、`rz(0.0)` vs `cx` 目标位、`cx(0,1)` vs `cx(0,1)`）。
  引擎「无逃逸」只是可达性**下界**；**反驳必须以矩阵 oracle 为主**。

**主控独立复核 12/12 通过**（`.workbuddy/state/r30/controller_checks.py`）：E123b 重算、致命测试 depth 恰等 `H'`、543 条适用域、W1 静态审计与主控一致、W6b 机制、角度稳健性、census 零阻挡 + 单元集对齐、脆弱切片（唯一未违例实例）、账本状态、E124 诚实 FAIL。

## 3 证据边界

**红队最狠异议与裁决（W6，16 条：H4/M8/L4）**

- **A5（H）**——543 条证据基在结构上无法检验该假设。**接受**：本轮已独立量化（543/543 全交换），并写入 `C28` 的 limitations。
- **A1（H）**——任务书给的诊断模式 `H₀ X₁ X₂ H₀` **不在规则库**（1,488 条中 0 条；库门集只有 `{h,x,rz,cx}`，根本没有 `z`）。**接受**：主控诊断实例作废，**但结论不受影响**——E123 认证用的是**真实冻结库规则**，且 W6 独立构造的合法反例与之完全一致。
- **A6（H）**——等式不恢复：6 条 `CORRECTED_DEPTH_MISMATCH`（`depth 6 < H' 7`）用的正是全交换 filler，**满足强化条件**。**接受**：「恰为」已删除。
- **A8（M）**——「与全部 L 个模式门交换」过强，只需与**被推向那一侧**交换。**接受**：`C28` 用的是 `min(k·[左可行], (L−k)·[右可行])`。
- **A15（M）**——「只查相邻交换性不够」是经典事实（Mazurkiewicz 迹偏序；Cartier–Foata 1969 / Mazurkiewicz 1977 / Diekert–Rozenberg 1995），`min(k,L−k)` 就是两个线性扩展间的相邻换位距离。**接受**：本项目贡献定位为「**在一个被声称已证的定理里定位到缺口，并给出搜索前可判定的条件**」，不得把该事实当新观察。
- **A3（M）**——`depth = ∞` 只能由**跨越论证**给出，不得由 `h ≤ 6` 的穷尽搜索推出。**接受**，已写入引用规则。
- **A7（红队自述失败，如实记录）**——红队试图推翻修正本身，扫 1,383 个规则实例，**0 违例**。机制：同侧门保持相对次序，永不需门-门交叉。

**W6b 发现的引擎保守性（新增 limitation）**：引擎 `_commutes` 对 `rz` 是 angle-blind 的，`θ=0` 时拒绝一个语义有效的交换 ⇒ **引擎可达集是语义可达集的真子集**。本轮「不可闭合」由**矩阵 oracle**（语义层）给出，不受影响；但不得声称两者相等。

**E124 的区分性结果（本轮新增）**：外侧阻挡 filler 的负对照 clean 率**反而最低**（0.820 vs 全交换 0.911），L=5 最低 0.745。⇒ **「无逃逸」不是由外层阻挡单独造成的**。机制：42 条 leak 中 **19 条由 `pair_v1.self_inverse` 在深度 ≥1 闭合**（V1 只在 root 检查）。**后续负对照必须把 pair 规则检查从 root 扩到深度 ≥1。**

**被证伪 / 仍未决 / 仅在声明范围内成立**

- **被证伪**：`T-10'` 的上界（在定理假设下）；`proposed_theorem.md` §6 的「204 条逐条精确」（实为 121 MATCH / 77 VACUOUS / 6 MISMATCH）；第 29 轮「8 条 leak 全落在失败族 `R_L4_121`」（实为全 `F2_L4`，gaps `0;2;0`×4 / `1;1;0`×2 / `0;1;0` / `0;1;1`，**没有一个是 `1;2;1`**）。
- **仍未决**：条件上界的**等式**是否在更强条件下恢复（已证不恢复）；L=5 的引擎侧认证（W6b 已给 oracle 侧 416/475 不可闭合，W1 引擎认证仍在跑）。
- **仅在声明范围内成立**：`DF-7` 三级阶梯与三面板 FP 恒 0 **不受影响**——外层阻挡在真实语料上出现 0 次。**W3 的 scope 限制（必须写下）**：`e44_core_v1` 源长度上限为 4 ⇒ 只有 L=3/L=4；L=3 与 L=4 的外侧 gap（`k=1`/`k=3`）较近侧只需越过 `s_1` 或 `s_4`，**已在假设内，结构上不可能被挡**；只有 L=4 中间 gap `k=2` 可能（自检 `l3_never_blocked` 穷举 3,072 配置，0 违例）。**`L>=5`（外侧阻挡的高发区）被 scope 排除，结论不可外推到源长度 ≥5 的库。** 另：forced-side（假设成立但某 gap 只有一侧整块可通）**422 窗 / 521 出现**——上界构造被迫走较远一侧，但仍可达，`depth <= H'` 不受影响。

## 4 账面变化

| gate | 前 | 后 | 计翻转 | 关键数字 |
|---|---|---|---|---|
| **G-T4-4** | PARTIAL | **FAIL** | **降级** | 定理前提被证伪；31/32 `depth=∞ > H'`；543/543 全交换 |
| **G-T4-4-NEG** | PARTIAL | **FAIL** | **降级** | clean 0.867925 < 0.95；但 C7「leak 集中单族」**已修复**（leak 跨 5/6 族） |
| **G-T4-3-OOS-CELL** | ABSENT | **PASS** | **是** | 逐族 ≥0.90 ✓、逐 cell ≥0.85 ✓（新确认 cnot 0.973287 / min cell 0.929577）；**附加 T2b 最差 (family,size,width) 切片 0.845874 未过**（预注册之外加的更细切片，不替代 T2，但必须报） |
| G-T5-L1 | PASS（哈希级） | **PASS（search-level）** | 否（口径升级） | 从原始 .qasm + 原始规则库重跑；220/220 行 16 列全一致；tier2 7,924/7,924 |
| G-T5-L2 | PASS（降级 `--no-deps`） | **PASS（完整离线依赖）** | 否（口径升级） | wheelhouse 110 包哈希复核；`uv pip sync --offline --no-index --require-hashes --no-build` exit 0；**未用 `--no-deps`**；装成 111 个 distribution；v19 三件套两次 sha256 相同 |
| T3 守门 | PASS×4 | **守住** | — | DF-7 / 三面板 FP=0 / GHZ 17/17 / MQT 30 + QASMBench 24 |

**S1–S8 级联灯号：YELLOW。** S2 破坏变更（局部）：`T-10'` 上界被证伪 → `C27` 标 `withdrawn`，`C28` 取代；`THEOREM_REGISTRY` 加 2026-12-07 块。`L=2` 证据（E103/E97/E105）不受影响，按 `EXTEND` 处理，不重建。S3/S5/S7 新增面板、独立 venv、search-level 复现均为扩展 → `EXTEND`。**`STALE` 依赖**：`C27`（上界断言）；`proposed_theorem.md` §6 的「204 条逐条精确」表述。

**内部 tier T4 / 正式 readiness `NOT_READY_FOR_PAPER`（`release/v16_readiness_verdict.json` 未改）/ 外部影响：无第二台机器、无 QPU、无独立团队。**

## 5 六流与交付

| 流 | 关键数字 | 自检 | 失败/不足 |
|---|---|---|---|
| W1 理论 | 8,826 放置枚举 → 4,669 满足假设 → **1,635 被外侧阻挡**（200/210 规则）；**717 实例完备双认证：160 违例**（151 条 `depth=∞`、9 条 `depth=4 > H'=3`；全部 `isolated`、全部 `COMPLETE`；L=3 与 `k∈{1,L−1}` 处 **0 违例**）；**条件上界的机器验证 543/543**；**致命测试 717/717**；自检 **14/14** | 14/14 | **`construction_check.csv` 必须引用 HEAD `f861d8f75` 版本**——主控核查时看到的全 0 是 W1 的**实现缺陷**（`strong_condition_ok` 遍历范围含模式门自身；冒泡终止条件写错；同 gap 内 filler 处理次序错致 39/543 条多出 filler–filler 交换），已在 13:26 修正，修正后 543/543 通过且独立 BFS 最少交换数恰等于构造值（**构造最优**）；19 条 TRUNCATED 只**低估**违例数；交叉项是否紧**未决**（未构造出非零实例）；`negative_probe.csv` 是**实例内**对照，不构成对负对照泄漏率的独立估计 |
| W2 主实验 | E125：新确认 cnot 0.973287 / pooled 0.984996 / min cell 0.929577；bootstrap 2000 按 circuit 分层 | 11 项，失败 1（T2b） | T2b 最差切片 0.845874；确认臂 `max_windows_per_cell=40`（E117 为 200），噪声更大；未引入新族、未做 width 32 |
| W2b 负对照 | 318 计分；clean 0.867925；leak 42 跨 5 族；19 条由 `pair_v1.self_inverse` 深度 ≥1 闭合 | 11 项，失败 1（clean 率） | 判据 FAIL（诚实记录）；B_L3 仅 45 条（库内 L=3 外侧阻挡放置不足 40，已预注册排除理由） |
| W3 外部 | 17,893 窗 / 1,060,235 出现 / 44,755 假设成立 / **被阻挡 0**；风险结构 227 窗（1.27%）全未挡；forced-side 422 窗 | 5 项，**0 失败** | **pass 路由 / 预算分配实验未执行**（预算耗尽）；`L>=5` 被 `e44_core_v1` scope 排除，结论不可外推；自有 E39/E44/E46 面板未纳入 |
| W4 复现 | search-level 220/220 + tier2 7,924/7,924；离线 111 包无 `--no-deps`；v19 三件套两次 sha256 相同 | 10/10 | `qreach verify` 仍需 `--root` 指向含 `data/v18` + `release/` 的仓库树；wheelhouse 仅 win_amd64/CPython 3.12；未异机 |
| W5 文献 | **720 唯一**（arXiv 401 / S2 332），322 条新增；direct **0** / adjacent 17；必引 10 | 19/19 | OpenAlex 10 条查询全 429（`retry_after≈19h`）；S2 bulk 6/12 条 429 |
| W6 红队 | 16 条：H4 / M8 / L4；独立构造合法反例 | 隔离 | — |
| W6b 红队 | **18 条：H3 / M8 / L7** + 6 条正面验证；BOTH 454/454 不可闭合、SHORTER 59 可闭合、0 截断；6 角度 | 隔离 | **三条 H 级全部成立，主控已更正**（A1 规则数高估 29、A2 认证计数来自丢 `x` 的临时探针、A3 两驱动共享输出目录 + manifest 对 `__pycache__` 报 PermissionError）；W1 产物未冻结（`summary.json`/`certification.csv`/`MANIFEST.json` 未落盘） |

**最接近文献（W5）**：① Iten et al. *Exact and practical pattern matching*（arXiv:1909.05270 / ACM TQC 3(1) 2022）—— Lemma 2.3 给出**全局**交换可达性充要判据，但对相邻交换**次数**无任何界或代价模型；② Hong et al. *Fast Template Matching Using Hypergraph*（arXiv:2610.29095 / DAC'26）—— 被解释量是**匹配时间**而非交换次数，**本轮唯一需要新增的交叉验证基线**；③ Qiang & Gu *Qsymb*（arXiv:2609.01762 / OOPSLA2 2026）—— `L;S=S;R` 是代数恒等式，**从不通过交换重排门序**；④ Barile et al.（arXiv:2401.02091）—— 只证终止性，界不可用；⑤ Huang et al. *SSR*（arXiv:2503.03227v4）—— 随机启发式，无定理无步数界。

**W5 最重要结论**：**没有任何先前工作覆盖「commutation closure 步数界」，也没有人踩同一个外推坑**（Iten 只判布尔可达；踩坑的是「只检查相邻模式门交换性」这一步数上界构造）。**更正确的修法方向**：把假设换成 Iten Lemma 2.3 的**全局闭包 / DAG 可达性**，而不是继续在局部假设上加条件——最小反例在该判据下同样无匹配，可作 `DF-7` 假阳性恒 0 的独立交叉验证。**ancilla 方向无撞车。**

**P0/P1**：本轮 `C28` 为 **P0**（`docs/theory/pattern_span_premise_correction_2026-12-07.md` + E123 驱动 + W1/W3/W6/W6b 证据）；**未做 P0→P1 晋升**——E123 正式脚本因 120 min 预算超时（`EXIT=124`），`data/vNN/` 封存未完成，已登记为下轮 P0。**复现等级**：L1 哈希 ✓ / L2 重聚合 ✓ / **L3 从原始输入重跑算法 ✓（本轮声称上限）** / L4 异机 ✗ / L5 独立团队 ✗。

**12 项历史准入检查中仍欠的适用项**：第二台机器（G-T4-6 外部门）、真实 QPU（T5 硬件门）、Docker、第四独立语料库（QSymb）、判据扩到 transpiler 动作域（A3，需改动作表示 ≥2 轮）。

## 6 执行与交接

- **墙钟**：12:40 → 约 14:00，**≈80 min / 120 min**；4 物理核 / 8 逻辑 / 16 GB。
- **唯一输入与组合数**：E123 静态 2,311 放置、L=4 认证 32 实例、致命测试 31 实例；E124 318 计分（328 尝试 / 638 VOID）；E125 新留出 **26 电路 / 3,499 唯一窗 / 6,998 窗×视野行 / 删失 0**；W3 census **17,893 窗 / 1,060,235 出现**；W4 search-level 220 + 7,924 行。
- **种子**：E125 cnot/iqp 种子 5,6,7 × n 6,8,10,12（theorem7 构造器无种子参数）；E124 6 workers。
- **状态扩展**：E124 20,780 展开态；E123 认证每实例 `state_budget=200,000`。
- **代理数**：**8**（W1 / W2 / W2b / W3 / W4 / W5 / W6 / W6b）。
- **两种 carry-over 完成率**：**本机可执行分母 5** —— CO-1 `superseded`（原任务「重写为上界+非函数性」被更强的发现取代，附反例与新任务）、CO-2 `done`、CO-3 `done`、CO-4 `done`、CO-5 `done` ⇒ **本机可执行完成率 4/5 = 80%（含 superseded 单列则为 5/5）**；**全量完成率** 4/7 = 57%（外部阻塞 2 条：第二台机器/Docker、真实 QPU，均在 owner 手里）。
- **产物路径**：`docs/review/science_boost/2026-12-07_w{1,2,2b,3,4,5,6,6b}_*/`、`docs/theory/pattern_span_premise_correction_2026-12-07.md`、`docs/theory/THEOREM_REGISTRY.md`（2026-12-07 块）、`docs/review/claim_evidence_live.csv`（C27 withdrawn / C28）、`docs/review/science_boost/TIER_LEDGER.md`（第 30 轮）、`scripts/e123_t10prime_premise_audit.py`。
- **本地 commit**：`4a73f8f75`（未 push）。
- **基线**：冻结字节 **37/37 MATCH**；发布链 **35,042 MATCH + 1 声明漂移 → PASS_WITH_ACCEPTED_DRIFT**（exit 0）；pytest **exit 0**（653 个 `def test_`）。

### 下轮优先事项（NEXT_ACTIONS）

1. **把 E123 封存到 `data/v20/` 并晋升 P0→P1**（正式脚本超时未完成；主控的 `.workbuddy/state/r30/e123b*.json` 是可用的原始证据）。
2. **重做负对照**：pair 规则检查从 root 扩到深度 ≥1（E124 已定位 19/42 leak 机制）。
3. **按 W5 建议做三向交叉验证**：`DF-7` vs Iten Lemma 2.3 的 DAG 判据 vs Hong 的超图匹配器，电路集至少含最小反例族。
4. **W1 的 L=5 引擎侧认证**（W6b 已给 oracle 侧 416/475 不可闭合）。
5. **E125 的 T2b 缺口**：最差 `(family,size,width)` 切片 0.845874 未过 0.85；确认臂 `max_windows_per_cell` 从 40 提到 200 以降噪。

### 本轮未达成项的最小解锁实验

**E123 的 P0→P1 晋升未完成**（120 min 预算内正式脚本 `EXIT=124`）。最小解锁：把 `CERTIFIED_LENGTHS` 保持 `(4,)`、`STATE_BUDGET` 降到 `50,000`，预计 ~15 min 跑完；判据＝`data/v20/e123_t10prime_premise_audit/` 三件套两次 sha256 相同 + 独立 verifier exit 0 + 被破坏输入触发失败。**预算 25 min。**
