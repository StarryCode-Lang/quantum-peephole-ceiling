# W6 红队审稿 — 第 28 轮（2026-12-01）

范围：本轮目标见 `.workbuddy/state/GATE_BOARD.md`（G-T4-3 / G-T4-5 / G-T4-6 / G-T4-4 / G-T4-2）。
方法：只读证据 CSV + 脚本源码 + 冻结清单，四类审稿人各 5 条，共 20 条。
隔离声明：未读 `2026-12-01_w1_theory/`、`2026-12-01_w3_external/`、`2026-12-01_w5_lit/` 下任何 `.md` 或 `summary.json`；
`w2_main/` 只读 `window_effect.csv` 与（经 team-lead 授权的）`summary.json` 聚合字段。

**证据状态（重要）**：本文件区分两类发现。
- **current-evidence**（现行有效）：基于完整 E107（`window_effect.csv` 35,786 行 / 17,893 windows / scored 35,745；`summary.json`: exact_rate 0.99267、MAE 0.007721）、`window_ladder.csv`、`instances.csv`、`engine_rows.csv`、`records.csv`。
- **stale-file finding（已作废，仅存档）**：初版 A1/A2 依据的 48 行 `window_effect.csv` 是冒烟测试残留（2 电路 × 2 config）。其"覆盖率 0.16%""mae=0 无判别力"等数字**不再作为结论**，只在文末"作废记录"中保留，供对照。


格式：`ID | 攻击 | 证据 | 严重度 | 需要什么才能反驳`

---

## A 统计审稿人（分母 / 多重比较 / 区间 / 采样偏差 / 截断行）

| ID | 攻击 | 证据 | 严重度 | 需要什么才能反驳 |
|---|---|---|---|---|
| A1 | **分母核对通过，但 headline 由零收益行撑起，且唯一被剔除的格子正好落在最弱层 h=3。** 恒等式成立：rows 35,786 = scored 35,745 + excluded 41；windows 17,893 × 2 horizon = 35,786；by_horizon 17,893 + 17,852 = 35,745。问题在构成：48.65% 的 scored 行 measured_saving=0（常数 0 预测器即 0.4865 exact），63.1% 的行 saving≤1；分层后最弱格子 mqt×h=3、saving>0 只有 exact 0.96922 / MAE 0.0200。41 行不计分**全部是 h=3**（41 个不同 window，全部 pea_n5 @ qasmbench width32，status=WITNESS_CERTIFIED_SEARCH_INCOMPLETE）→ h=3 的 ground truth 恰好在其唯一预算撞墙的格子上缺失，而 h=3 正是精确率最低的一层。复核这 41 行 err=0（纳入则 0.992679），方向对团队无害，但"h=3 精确"这一层实际少了 41 个 window。另 `qft_n4` 在 mqt 与 qasmbench 同名（unique 53 vs 30+24=54）。 | `window_effect.csv` 重算：measured 分布 {0:17391, 1:5167, 2:7590, 3:3148, 4:1801, 5:338, 6:310}；`exact==0` 41 行 horizon 全为 3、panel 全 qasmbench、width 全 32、circuit 全 pea_n5；`summary.json` rows/scored_rows/excluded_non_exact/by_horizon.rows | M | 给出 panel×horizon×saving>0 分层表；对这 41 个 window 的 h=3 ground truth 补跑（提高 budget）或明示"h3 分母 = 17,852/17,893"；按 (panel,circuit) 复合键重算 |
| A2 | **"闭包"确实是一次搜索，但只花搜索 ≈1% 的节点预算——所以该改的是措辞，不是结果。** 闭包每 window 的代价上界：1 次初始 greedy_reduce + ≤64 个中性节点各 1 次 greedy_reduce，每次 ≤h=3 步、每步 1 次 `iter_legal_actions` → **≤ 65×3 = 195 次动作枚举**；ground truth 的 `search_landscape_horizons_compact` 在 `state_budget=20000` 下每次扩展各枚举一次动作（返回 `expanded`/`states_seen`）。节点预算比 ≤ 195/20,000 = **0.975%**。结论：说"不跑搜索就能预测"是错的（它枚举动作 + 做有界 BFS，`e107:239-262`），但说"用更小预算复写搜索"也不成立（不是同成本重跑）；正确表述是"≤1% 预算的有界代理"。同时 35,745 行 over-prediction=0、262 条误差全为负 → 它是**单调下界**，exact_rate 度量"下界是否紧"。模板域接近空集：witness 含 L3 模板 3,347 行，闭包真正启用 55 行（0.15%），这 55 行 exact 0.96364 为全池最低（无模板行 0.99396）；而且**被剔除的 41 行 100% 落在 L3-witness 子组**（3,347 − 3,306 = 41）→ 删失与模板假设非随机相关；这 41 行的 measured_saving 非空（找到 witness 但未证最优），所以不是「无观测」，而是「已知下界、不可当精确值用」——按协议剔除无误，但 L3 子组估计必须标注「以删失为条件」，而它恰是搜索撞预算的那一格。**cap=64 是否绑定在产物中不可观测**（CSV 无 neutral_seen/cap_hit/enumerations 列）。 | 代码：`e107:218-262`（greedy_reduce / _neutral_children / closure，cap 默认 64）、`e107:112-113`（NEUTRAL_CAP=64, STATE_BUDGET=20000, 30 s）、`src/optimisation/certified_landscape.py:980, 1040-1042`（budget 与 expanded/states_seen）；数据：`window_effect.csv` error_closure {0:35483, −1:248, −2:14}；`summary.json` subgroups.closure_l3_template rows=55 / exact 0.963636、l3_template_windows=3347（与我独立重算一致）；`stats/stats_summary.csv` witness_has_l3_template rows=3306 / 22 clusters，closure_l3_template rows=55 / 3 clusters | M | 跑 T-A2a（见下）：若实测 R=mean(枚举数)/mean(expanded) <0.05 且 cap_hit<5%，则"1% 预算代理"成立、本攻击只保留措辞问题；若 R≥0.05 或 cap_hit≥5%，则必须改称"同搜索小预算"，并把 h=3 的 PASS 视为预算产物 |
| A3 | **三引擎表的"预测"与实测近乎无关，且总量不守恒。** 59 个有效行 Pearson 0.319 / Spearman 0.532 / 符号一致率 78%；Σpred=1404 vs Σactual=4141；39/60 行 saving≤0。`basis_trotter_n4` qiskit 预测 22、实测 −1739（误差 1761 门，相对 7900%）；`bell_n4` 预测 36、实测 −14。 | `engine_rows.csv` predicted_saving / saving_gates 列；n=59（`quantumwalks_n2/pyzx` 的 ENGINE_ERROR 行被 dropna 静默剔除） | H | 给出按引擎分层的误差区间与 Σpred/Σactual 差的可解释分解，或撤回"跨引擎可预测" |
| A4 | **schema 歧义（我连续读错两次），不是数据错误。** 我先报「28/210 判决矛盾」、再报「98/98 认证不可能」，两次都撤回：①`old_horizon = sum_g+1` 204/204，`corrected_horizon` 是 gaps 闭式 `H' = 1 + Σ g_k·min(k+1, L−k−1)`（204/204 复算），两列跨 horizon 同真；②`certified` 是**双向证书**（H' 处有见证 + H'−1 处精确无逃逸），`corrected_exact` 是**单次搜索状态**；对 98 条目标模板收尾，`below_exact=1` **98/98**、`below_escape=0` **98/98** → 双向证书 98/98 成立，`EXACT_*` 只有 81/98 是两个不同口径，不是矛盾。剩下的真实缺陷是「可读性/自解释性」：`certified`(121) 与 `corrected_exact`(97) 差 25 行、三列 horizon 不随行标注（96 行在不看 horizon 的读法下像下界冲突、28 行像判决矛盾）、`verdict` 命名像判决实为口径标签——一个外部审计连续踩中两次，本身就是证据。 | `instances.csv`（round 2，204 行）：目标模板收尾 98 行中 `below_exact=1` 98/98、`below_escape=0` 98/98、`corrected_exact=1` 81/98；全局 `certified=1` 121 行 vs `corrected_exact=1` 97 行（差 25）；`corrected_status` {EXACT_ESCAPE:97, RESOURCE_BOUNDED:77, INCOMPLETE:30}；partition 127+77=204；`old_horizon==sum_g+1` 204/204；H' 闭式复算 204/204 | M | 冻结期内以 `column_glossary` + limitation 三步声明替代改名（解冻后再改 `certified_two_sided` / `search_exact_at_H`）；三列各配 horizon 或加 `same_horizon`。若连 glossary 与 limitation 都不写，本条升为 H |

| A5 | **多重比较在 p 值触底时失效；3 簇子组未在产物里标记；退化估计仍占一个自由度。** 5 个子组的 bootstrap p 全部 = 0.0009995 = 2/(B+1)（B=2000），全部 `p_at_floor=true`；Holm 阈值 0.01/0.0125/0.0167/0.025/0.05 下 5/5 reject 是必然结果，多重比较**没有起任何约束作用**，正文若把 Holm 当卖点会被打。更糟：`closure_l3_template` 只有 **3 个簇 / 55 行**（按 horizon 更弱：**h2 只有 2 个 bootstrap 支持簇**、h3 为 3；见 bootstrap.json 的 bootstrap_support_clusters），CI [0.928571, 1.0]，而 `stats_summary.csv` 的 `underpowered` 列全为 0（v4 已补 cluster_power_flag；但更本质的问题在 h=2：2 个支持簇的百分位 bootstrap 只有 f(A,A)、f(A,B)、f(B,B) 至多 3 个可取值，[0.9286, 1.0] 只是**两簇之间的插值，不是置信区间**，给不出覆盖率保证）（v1 缺口；E114 v4 已加 cluster_power_flag，closure_l3_template 的 26 行全为 1，此处记为已修）；`witness_has_l3_template` 的配对差 +0.980036 的 CI [0.918706, 0.998890] 与 closure 自身 CI 逐位相同（single 恒 0，信息退化），却仍被计入 family_size=5。伪重复与集中残差同前：2406 行只来自 21 个电路，TN=458 白送 19.0% accuracy，262 条残差中 244 条（93.1%）只在 dnn_n2/grover_n4/qpeexact_n8。 | `stats/bootstrap.json`（p_value 0.0009995002498750624 ×5、p_at_floor=true、holm_threshold 0.01→0.05、family_size=5）；`stats/stats_summary.csv`（closure_l3_template pooled rows=55 / n_clusters=3 / underpowered=0（v4: cluster_power_flag=1）；v2 另有 holm_sensitivity family_size=4、4/4 reject；witness_has_l3_template diff CI 与 closure CI 逐位相同）；`window_ladder.csv` groupby(circuit)；`e105:485-491`（accuracy=(tp+tn)/total）；`window_effect.csv` error_closure<0 的 circuit 计数 | M | 给出按簇数的功效分析并把 `underpowered` 在 n_clusters<10 时置 1；把退化配对估计移出主族（v4 的 sensitivity 已做，但主族仍是 5 项）；正文改用「效应区间下界远离 0」（exact 差下界 +0.24072、MAE 差上界 −0.388527），并以电路为独立单位做 cluster bootstrap |

> A4 的两次误读都已撤回，过程本身记在这里以免后人重复：第一次把 `NO_ESCAPE@H` 与 `ESCAPE@H'` 读成矛盾（漏了 horizon 列）；第二次把 `certified` 当成 `corrected_exact`（漏了双向证书只需 H'−1 一侧精确）。可核的最终事实：98 条目标模板收尾的 `below_exact` 98/98、`below_escape` 0/98；`corrected_exact` 81/98；全局 certified 121 / exact 97。
> **limitation 三句版（主控已批准替换 §5.1 引文，W1 落盘并重打 MANIFEST；与 `round2_notes.md` §5.1 同源）**：红队在 `instances.csv` 上连续两次误读——第一次把 `lb_status@Σg` 与 `status@Σg+1` 当作同一 horizon 的冲突（96 行似冲突，耦合 `depth<=sum_g` 后为 0）；第二次把 `certified` 当作 `EXACT_*`（差 25 行）。两次都不需要重算即可消除，说明缺陷在**列自解释性**而非数据。
> **四条视野（W1 提供，我按数据抽检）**：`lb_status@Σg` / `status@1+Σg` / `below_status@H'−1` / `corrected_status@H'`，四者互不相同，且 `old_horizon−sum_g = 1` 对 204/204 成立。
> 必然出现率（本文件实测）：`below` no-escape × `corrected` escape = **96/204**；`old` no-escape × `corrected` escape = **87/204**（W1 表中写的 28/204 在当前 204 行文件里不复现，28 应是 round-1 210 行版本的数字）。
> 交叉验：**10/204 为 L=3 退化行**（L=3 时 `min(k,3−k)=1`，故 `H' = H`，两式恒等），全部 `old_status=EXACT_ESCAPE` 且 `old_depth = old_horizon` → 旧搜索本已抓到，不构成「漏解」，也不是冲突。诊断上更准的一句（W1 提出，我同意）：**真实缺陷不是缺一列 horizon，而是四列视野同名不同义**——`status` / `lb_status` / `below_status` / `corrected_status` 都叫 status，却分属 `1+Σg` / `Σg` / `H'−1` / `H'` 四个 horizon；改名治本，加列只是缓解，而改名需解冻 schema。（我一度按 `old_horizon ≥ corrected_depth` 把它们读成矛盾，已撤回：这 10 行的 `old_status` 全是 `EXACT_ESCAPE`。）
> 冻结约束：`instances.csv` 列集已被主控冻结，改名会使下游行号/列名引用失效；因此当前处置是 `summary.json.reference_source.column_glossary`（四条定义）+ 本 limitation，改名列为解冻后动作。
> 引用源规则（D2 的连带要求）：正文必须点名「round 2 的 `instances.csv`」，不得写「E110 的实例表」；`instances_round1.csv` 仅存档。

---

## B 系统 / PLDI 审稿人（判据是否只是搜索的复写 / 终止性 / 复杂度 / 规则域 / 循环论证）

| ID | 攻击 | 证据 | 严重度 | 需要什么才能反驳 |
|---|---|---|---|---|
| B1 | **"不跑搜索就能预测"不成立。** closure 的实现是 `greedy_reduce` + 对中性前缀做有界 BFS，动作集来自同一个 `iter_legal_actions`；它与 ground truth 的差别只是把 quartz 模板从动作集里拿掉。这是同一搜索的受限版本，不是独立判据，因此"预测-实测一致"是构造性的。 | `scripts/e107_effect_size_law.py:218-257`；`scripts/e105_qasmbench_third_panel.py:270-300`（certify 深度受限遍历）；`e105:282` docstring 自称 "sound by construction" | H | 给出不枚举动作的解析式（如 span law 闭式），并在留出电路上验证 |
| B2 | **判据复写了搜索的见证。** L2 的 18 条 FN **全部**在 witness_rules 里含 `quartz_v1`；而 `predicted_rule_L2` 的 2034 个非空值 100% 是 `pair_v1.{rotation_merge,self_inverse,rotation_zero}`（1504/482/48），模板规则出现 0 次。TP/FN 实际只在测"pair 规则能否表达搜索已找到的路径"，不是"能否预测逃逸"。 | `window_ladder.csv` predicted_rule_L2 值计数（pair 2034 / quartz 0）；FN 行 witness 含 quartz = 18/18 | H | 让预测器输出 quartz 模板并对这些行报 TP/FN，或把 claim 降级为"pair 规则的可表达性" |
| B3 | **终止性与复杂度未交代。** 判据依赖 `NEUTRAL_CAP=64`、`state_budget=20000`、30 s/窗；"exact"只在预算内成立。closure 对 horizon 与模板源长无上界（石英模板来自库，最长长度未在代码里设限）。超预算行被标 TRUNCATED 并从分母剔除。 | `e107:92-93, 112-113`（阈值与预算常量）；`src/optimisation/certified_landscape.py:980, 1023-1025, 1142-1146, 1050`（预算耗尽→RESOURCE_NO_WITNESS / exactness_status=INCOMPLETE） | M | 给出关于 \|actions\|、h、cap 的复杂度上界，以及预算外行的显式计数表 |
| B4 | **规则域与声明不符。** `RULE_SCOPE="e44_core_v1"`，witness 侧有 414 个 `quartz_v1` token、10 个 exchange token；预测侧只有 3 条 pair 规则 + 0 条模板。"含 L≥3 模板枚举的闭包"在预测路径上没有任何实例，规则库规模（507+ 模板）成了装饰。 | `e105:95`（RULE_SCOPE）；`window_ladder.csv` witness_rules token 计数 vs predicted_rule_* token 计数 | M | 提供含 quartz 预测的层级（L3）及其 TP/FN，或把 claim 收缩到 pair 规则 |
| B5 | **下界与上界「冲突」按耦合检查后归零，剩下的问题是视野必须同列。** 96 行（我原来算 14 行）并不冲突：`below_*` 测 horizon=sum_g，`corrected_*` 测 H'，96 行全部满足 `corrected_depth > sum_g`，因此两列可以同真；我原先缺的正是 `depth <= sum_g` 这个耦合条件，这里撤回「14/210 认证下界与上界冲突」。W1 另行指出 `instances_round1.csv` 有 2 行真冲突（`quartz_v1:169_2`、`quartz_v1:195_2`，depth = sum_g），按「下界视野被非目标规则抢先收尾」解释；该文件不在我的白名单内，我无法复核，故记为「W1 自报 2/204，待独立复核」。仍有效的攻击只有一条：下界与逃逸必须写在同一 horizon 下（或加 `same_horizon` 位），否则外部审计无法区分「真冲突」与「视野不同」，这 2 行就是证据。 | `instances.csv`（round 2）：96 行 corrected escape × below no-escape 中 `depth>sum_g` 96/96、`depth<=sum_g` 0/96；W1 自报 `instances_round1.csv:16`（`quartz_v1:169_2:6326a018b747`，L=4，Σg=4，depth=4）与 `:32`（`quartz_v1:195_2:c058427e85d3`，L=5，Σg=4，depth=4）为真冲突 | M | 把 below/corrected 合并成「同一 horizon 下的 lb 与 escape」两列，并给出那 2 行的 coupling 字段；否则 2/204 无法被外部复核 |

> B5 具体行：旧引用的 14 行（6, 103–105, 119–122, 187–190, 204, 210）在 round-2 文件中已无对应列，仅作历史记录；现文件可按 `below_status=EXACT_H_LOCAL_OPTIMUM` 且 `corrected_status=EXACT_ESCAPE` 复现 96 行，其中 0 行满足 `corrected_depth<=sum_g`。W1 的 2 行真冲突在 `instances_round1.csv`（`quartz_v1:169_2`、`quartz_v1:195_2`），我未读该文件。

---

## C 量子信息审稿人（语义等价 / 全局相位 / 测量与经典控制 / 硬件相关性 / 基准代表性）

| ID | 攻击 | 证据 | 严重度 | 需要什么才能反驳 |
|---|---|---|---|---|
| C1 | **"verified_equivalent" 不是等价。** 默认 `threshold=0.99` 保真度、数值酉矩阵比对（本项目 ≤5 qubit 全走数值法），55/60 行走 `numerical_unitary`。1% 的酉误差与 QFT 的 8.3% 门数改进（36→33）同量级，读者会把"等价"读成"精确保语义"。 | `src/equivalence.py:127-141`（threshold 0.99；"This is not a symbolic equivalence engine"）；`engine_rows.csv` equivalence_method {numerical_unitary:55, exact_structural:4} | M | 报告逐行 fidelity 与阈值敏感性（0.999/0.9999），或改用精确 Clifford/符号校验 |
| C2 | **测量与经典控制被剥离后才验证。** 预处理 `_strip_terminal_nonunitary` 去掉终点非酉门，teleportation / qrng / error_correction 的测量与条件门不参与等价证书；这些电路的 saving 恰为 0（teleportation 8→8），说明"优化"只作用于酉前缀。 | `e105:203`（_strip_terminal_nonunitary）；`engine_rows.csv` teleportation_n3 三引擎 saving 0 / −21 / −6 | M | 给出含测量与经典控制的语义等价证书（密度矩阵或采样等价），或把 claim 限定为"酉前缀" |
| C3 | **跨引擎门数不可比。** 同一电路 pytket 输出 100 门 vs 输入 23（adder_n4），pyzx 90 门；15/20 的 pytket 行、9/20 的 pyzx 行为负 saving。这是"分解到本征门集"的计数膨胀，与优化质量无关；把三家放进同一 `gates` 列比较在语义上是错的，也解释了 qft 为何被单独 barrier_stripped。 | `engine_rows.csv` output_gates / saving_gates 列；variant {as_downloaded:57, barrier_stripped:3} | H | 统一门集与代价模型（2q 门数 + depth）后重算，并单列分解开销 |
| C4 | **规模上无信息量 + 数值相位域打穿。** 最大实测节省 basis_trotter 3167 门对应的预测只有 22，且 PARTIAL_DEADLINE（greedy 只走 16 步）；`quantumwalks_n2/pyzx` 直接 `TypeError: Phase expression '-1.58730875641222e-05' contains unbound variables` —— 1.6e-5 的浮点相位就让模板匹配崩掉。 | `engine_rows.csv` basis_trotter_n4 行（pred 22 / actual 3167 / PARTIAL_DEADLINE, greedy_steps 16）；quantumwalks pyzx ENGINE_ERROR 行 | M | 在 \|saving\|>100 的行上单列误差，并给出相位归一化后的重跑结果 |
| C5 | **基准代表性不足（严重度受本轮声明限制）。** 全部引擎行 ≤5 qubit，无连通性/噪声/校准；窗口表 20 个 QASMBench + 2 个 MQT 电路；39/60 输出不省门，说明所选集偏 Clifford/模板密集。任何"真实量子程序会省门"的推论都超出数据。 | `engine_rows.csv` n_qubits max=5；`window_effect.csv` circuit 仅 bv_n4/bv_n8；`GATE_BOARD.md:16`（T5 不得声称） | L | 加入 ≥10 qubit、带连通性约束的基准，或明确把 claim 限定在无噪声逻辑层 |

---

## D 复现 / artifact 审稿人（干净环境 / 字节一致 / 数据只读 / 命令行 / 版本漂移）

| ID | 攻击 | 证据 | 严重度 | 需要什么才能反驳 |
|---|---|---|---|---|
| D1 | **产物不可字节复现，因为它是截断前缀。** window_effect.csv 止于 bv_n8，重跑会写出更长的文件；MANIFEST 只覆盖输出、不覆盖输入网格，因此"两次运行 sha256 相同"在网格对齐后必然失败。 | `window_effect.csv`（48 行终止于 bv_n8）；`e107:26-31` 预注册网格；`MANIFEST.json` 只列输出 | H | 交付完整网格的一次成功运行 + 两次重跑的 sha256 清单（含行数与输入哈希），并证明 summary 由搜索而非 `--from-csv` 产出（记录实际 `--stride` 值与驱动脚本 sha256） |

> D1/D2 旁证（工作树实测）：`scripts/e107_effect_size_law.py` 处于已修改未提交状态（`git diff --stat` = 45 insertions / 16 deletions），新增 `--stride`（第 388 行，网格可被确定性稀疏化）与 `--from-csv`（第 389/422/454 行，可从既有 CSV 重算 summary/MANIFEST，不跑搜索）。`docs/review/science_boost/2026-12-01_w2_main/protocol.json` 是未跟踪文件（`git status` 显示 `??`），只含 3 个输入哈希（mqt_manifest / qasmbench_manifest / rule_library），**不含驱动脚本哈希**，也没有 `stride` 字段 → 预注册无法证明是运行前写的，脚本漂移不可检测。
| D2 | **版本未钉与驱动未钉（MANIFEST 不递归已按 accepted risk 结案）。** 冻结清单 environment 只有 matplotlib/numpy/pandas/qiskit/scipy/tqdm，**无 pyzx、无 pytket**；`protocol.json` 未跟踪（`git ??`）、只钉 3 个输入哈希、无驱动脚本哈希、无 stride 字段；`e107` 工作树 +45/−16 未提交，新增 `--from-csv`（可从既有 CSV 重算 summary，使「两次运行字节一致」退化为「同一 CSV 两次格式化」）与 `--stride`（可稀疏化网格）。顶层 MANIFEST 不递归一事主控已裁定为 **accepted risk / won't fix this round**（理由：会破坏 3/3 全量字节一致与 data/v18 的 5 文件哈希），改用三处指针（`w2_main/STATS_LAYER.md`、`w2_main/stats_pointer.json`、`data/v18/e107_effect_size_law/receipt.json.stats_layer`）——我已逐处核验存在且内容正确，**此子项关闭**。 | `release/release_manifest_2026-11-28.json` environment（无 pyzx/pytket）；`git status` 显示 e107 `M`、protocol `??`；`git diff --stat` 45+/16−；`stats_pointer.json` 的四个哈希 = bootstrap 07043928…/stats_summary 916c16e1…/summary 10970830…/MANIFEST 30a0240d…，与磁盘一致 | H | 提供 pyzx/pytket 精确版本与本轮驱动脚本 sha256（protocol 增 `driver_sha256` 与 `stride`），或把 `--from-csv` 路径排除在「产生产物」之外；MANIFEST 递归一项已豁免，不再作为反驳条件 |
| D3 | **行级可追溯性缺失，失败行被静默丢分母。** engine_rows 与 window_ladder 都没有 engine_version/seed/耗时/机器列；`quantumwalks/pyzx` 的 ENGINE_ERROR 行在聚合时被 dropna 剔除（60→59），任何写"n=60"的统计实际分母是 59。 | `engine_rows.csv` 列集合；聚合脚本输出 n=59；ENGINE_ERROR 行 output_gates 为空 | M | 增加版本/种子/耗时列，并在聚合中显式保留失败行（分母含 ERROR） |
| D4 | **`prediction_status` 被当成准确率代理。** 57/60 标 "OK"，其中包含误差 1761 门（basis_trotter）与符号相反（bell_n4 36 vs −14）的行；dnn_n2 的 greedy 恰停在 200 步上限（greedy_steps=200）也标 OK。机器可读字段会误导第三方检查器。 | `engine_rows.csv` prediction_status / greedy_steps 列（dnn=200；basis_trotter=16 且 PARTIAL_DEADLINE） | M | 把 status 拆成 run_status 与 accuracy_status，并给出 OK 的量化定义（如 \|err\|≤1 门） |
| D5 | **数据非只读、输出路径可被环境变量改向。** `E107_OUTPUT_ROOT` / `E105_OUTPUT_ROOT` 可重定向输出，且输出目录与输入证据同树（docs/review/...），CSV 内无 input_sha 列；第三方无法判定拿到的是哪一次运行的证据。 | `e107:99-101`（E107_OUTPUT_ROOT）；`e105:97-100`（E105_OUTPUT_ROOT / E105_INSTANCES）；CSV 无 input_sha 列 | L | 固定只读 data/ 目录 + 输出旁写 input sha256 + 禁止 env 重定向（或记录实际路径） |

---

## 数字型反驳（可当场重算，共 10 条）

1. **A1**：分母恒等式 35,786 = 35,745 + 41；17,893 windows × 2 = 35,786；按 horizon 17,893 + 17,852 = 35,745；measured=0 占 48.65%（常数 0 预测器 exact 0.4865）；saving≤1 占 63.1%；最弱格子 mqt×h3×saving>0 = 0.96922；41 行剔除全为 h=3、全 pea_n5@qasmbench×32；电路唯一名 53 vs 54。
2. **A2**：闭包每 window ≤ 65×3 = 195 次动作枚举 vs 搜索 state_budget 20,000 → 比值上界 0.975%；over-prediction=0/35,745（262 条误差全负）；L3 模板启用 55 行（0.15%），3,347 行 witness 含模板；L3 启用行 0.96364、含模板未启用 0.97984、无模板 0.99396；h2 0.99551 → h3 0.96922。
3. **A3**：Pearson=0.319、Spearman=0.532、符号一致 46/59=78.0%、Σpred 1404 vs Σactual 4141；39/60 行 saving≤0。
4. **A4**：schema 歧义——`certified`(121) 与 `corrected_exact`(97) 差 25 行；三列 horizon 不随行标注，96 行像下界冲突、28 行像判决矛盾；目标模板收尾 98 行的 `below_exact` 98/98、`corrected_exact` 81/98（两个口径都对，不能混写）；partition 127+77=204。
5. **A5**：TN=458=19.0% 的 accuracy 分子；3 个电路占 29% 的行；4 个子组 n≤8；w2 残差 244/262=93.1% 集中在 3 个电路。
6. **B2**：L2 FN 含 quartz 18/18；predicted_rule_L2 非空值中 pair=2034、quartz=0。
7. **B5**：96 行「corrected escape × below no-escape」中 `depth>sum_g` 96/96 → 耦合后 0 冲突（原 14 行判定撤回）；W1 自报 round-1 真冲突 2 行（`quartz_v1:169_2`、`quartz_v1:195_2`），我未复核。
8. **C3**：pytket adder_n4 输出 100 门 vs 输入 23 门；pytket 负 saving 15/20。
9. **D3**：失败行剔除后 n=59（表内 60 行）；无版本列 = 0。
10. **D4**：prediction_status=OK 的最大误差 = 1761 门；greedy_steps 上限命中 = 200（dnn_n2）。

## Top 3（最狠）

1. **A3** — 预测与实测几乎不相关（r=0.319），39/60 次运行根本没省门，最大单项误差 1761 门（预测 22，实测 −1739）。
2. **D2** — 冻结清单 environment 无 pyzx/pytket，source_hashes 不覆盖 e105/e107/qasmbench，git dirty=true；protocol 未跟踪且无 driver hash，`--from-csv` 可旁路字节一致，`--stride` 可隐式稀疏网格。
3. **B2** — L2 的 18 条 FN 全部含 quartz witness，而预测器输出 2034/2034 全是 pair 规则；模板域在预测侧为空（w2 侧同构：template 子组 55 行、exact 0.9636 为全池最低）。

## 建议撤回 / 降级的 claim

- **G-T4-3 的措辞必须降级**：不写"不跑搜索就能预测"（闭包枚举动作并做有界 BFS），改写"以 ≤1% 节点预算（≤195 次枚举 vs 20,000 状态预算）给出的效应量下界，下界在 99.27% 窗口上紧"；35,745 行零高估（262 条误差全为负）说明它是单边下界，不是无偏估计。
- **把"含 L≥3 模板枚举的闭包"降级为"pair 规则闭包 + 模板仅在 55 行（0.15%）生效"**：3,274 行含模板 witness 未被闭包使用，且这些行 exact 0.97984 低于无模板行 0.99396。
- **撤回"跨引擎（qiskit/pyzx/pytket）预测-实测一致"**：数据方向相反（39/60 运行不省门，r=0.319）。
- **撤回 instances 表上的「认证下界冲突」与「28 行判决矛盾」表述**（我已自我撤回：耦合检查后为 0 与「跨 horizon 并列」）。改为两条可执行要求：三列各配 horizon（或加 `same_horizon`）、逃逸率分母写 127/204；负对照引用 W1 的 40/47（0.851），不得与 round-1 的 148/210 混用。
- **分层报告义务**：headline 0.99267 必须与 mqt×h3×saving>0 = 0.96922 同表出现，并披露 41 行剔除格（qasmbench×32, pea_n5）。

## 可执行的反驳预测（给出即算反驳）

- 跑 T-A2a：若 `R=mean(enum_calls)/mean(search_expanded) < 0.05` 且 `cap_rate < 0.05`，"1% 预算代理"成立，A2 只剩措辞问题；反过来若 `cap_rate ≥ 5%`，A2 升级为"预算产物"。
- 跑 h=4：若 mqt 在 saving>0 上的 exact 不低于 0.90，则 A2 的退化预测被推翻。
- 在 3,274 条"witness 含模板但闭包未用模板"的行上启用模板：若 exact 升到 ≥0.99396 或无变化，则 A2 的模板域质疑被推翻。

## 作废记录（stale-file finding，勿引用为结论）

初版 A1/A2 依据的是冒烟测试残留的 48 行 `window_effect.csv`（panel 仅 mqt、circuit∈{bv_n4,bv_n8}、width∈{6,8}、measured∈{2,4}、error_closure 全 0）。基于该文件的"覆盖率 0.16%（48/≥3e4）""目标只有 2 个取值、MAE≤0.2 无判别力"两条**已作废**：完整 E107 有 35,786 行 / 17,893 windows / 54 电路 / 5 窗宽 / 2 horizon，exact_rate 0.99267、MAE 0.007721、max_abs_error 2，判据在数字上成立。保留此段只为说明：当时无法区分"冒烟残留"与"正式产物"，交付物缺少 `run_id`/`n_windows` 头信息或 `status=RUNNING/PARTIAL` 标记，这本身是 D 类（artifact 可识别性）问题，建议在 CSV 旁加 `run_state.json`。

## T-A2a（可执行判据：闭包 vs 搜索的成本对账）

目的：判定"闭包是不是搜索"的**成本**版本，并让 `cap=64` 是否绑定可观测。W6 不改 pipeline，只给规格。

1. 在 `e107:239-262` 的 `closure()` 里累加三个计数：`enum_calls`（每次 `iter_legal_actions` 调用 +1，含 `_reducing_best` 与 `_neutral_children`）、`neutral_seen`（去重后的中性状态数）、`cap_hit`（循环因 `len(seen) >= cap` 提前 break 时记 1）。返回值扩为 `(total, path, stats)`，写到 `window_effect.csv` 三列。
2. 从 ground truth 侧读 `certificate["expanded"]`（`certified_landscape.py:1040-1042` 已返回，未被 e107 落盘），同样按 window 落一列 `search_expanded`。
3. 判据：`R = mean(enum_calls) / mean(search_expanded)`，`cap_rate = mean(cap_hit)`。
   - `R < 0.05` 且 `cap_rate < 0.05` → "≤1% 预算的有界代理"成立，A2 降级为措辞问题（建议 claim 改为 "with ≤1% of the search's node budget"）。
   - `R ≥ 0.05` 或 `cap_rate ≥ 0.05` → 必须改称"同搜索小预算"，且 h=3 的 PASS 视为预算产物。
   - 静态上界提示：R 的理论上界是 195/20,000 = 0.975%，所以预测 R 会远小于 0.05；真正的不确定性在 `cap_rate`。
4. 二级检验（不需改代码即可先做）：`e105` 的 census 已按电路记录 `actions_neutral`（`e105:232`）。若 262 条欠估集中的 dnn_n2 / grover_n4 / qpeexact_n8 的 `actions_neutral` 明显大于 64，则 cap 绑定可被追认为欠估的解释；否则欠估来自贪心 tie-break，与 cap 无关。

## 交接给 W1（round 2 对账结果）

`instances.csv` 已在 round 2 修列（`old_* / corrected_* / below_* / certified / verdict`，204 行）。对账后我撤回两条、保留一条、新增一条：
- **撤回 #1**（28 行判决矛盾）：`old_horizon = sum_g+1` 204/204，`corrected_horizon − sum_g ∈ {3:174, 2:20, 1:10}`，属跨 horizon 并列。
- **撤回 #2**（14 行下界冲突）：96 行候选全部满足 `corrected_depth > sum_g`，耦合后 0 冲突；W1 自报 `instances_round1.csv` 有 2 行真冲突（`quartz_v1:169_2`、`quartz_v1:195_2`），我未读该文件，记为待独立复核。
- **保留 #3**：`occurrence_ok` 恒为 1、`qiskit_gaps_collapsed` 恒为 1，而 `qiskit_status=OCCURRENCE_LOST` 14 行 → 两列零信息且列名会误导（W1 已承认命名缺陷）。
- **新增 #4（M，已降级）**：`certified` 是双向证书、`corrected_exact` 是单次搜索状态，二者差 25 行不是错误；但字段名会让外部审计误读（我误读两次）。要求：字段改名为 `certified_two_sided` / `search_exact_at_H`，并在表头声明 98 行目标收尾的 `EXACT_*` 为 81/98。
- **新增 #5（D 类）**：同路径 `instances.csv` 在回合内被原地覆盖，列集完全更换，旧行号/列引用（`status`、`depth`、`lb_status`）全部失效；包内无版本号或 round 标记，`instances_round1.csv` 与 `instances.csv` 并存但无 supersede 说明。
建议（round 2 落地版）：三列各配 horizon 或加 `same_horizon` 布尔；逃逸率分母写 127/204 而非 204；负对照只用 W1 的 40/47（0.851），不与 round-1 的 148/210 混用；在每个 CSV 头写 `round` 与 `supersedes`。

## 交叉复核记录（E114 v4 终版）

- `stats/MANIFEST.json` 覆盖 bootstrap.json / stats_summary.csv / stats/summary.json，三者 sha256 与磁盘实测全部一致；`stats/summary.json` 的 `input_sha256 = 9b8e0404dd70aa8054cc5958a5b9124250b72ca8190d843c018a3675da3b5535` 与 `window_effect.csv` 实测一致，也与 E107 `MANIFEST.json` 中该文件哈希一致 → 统计层「输入未变 + 两次运行字节一致」成立。
- 目录里有两个 `summary.json`：`w2_main/summary.json`（E107 主结果，无 censoring 块）与 `w2_main/stats/summary.json`（E114，含 censoring / cluster_power_flags / holm_sensitivity_excluding_degenerate）。引用字段必须带路径，否则会误判「没修」。
- E107 `MANIFEST.json` 只覆盖 4 个主产物，不覆盖 `stats/`；两层清单需同时引用才算完整。
- v4 终版哈希（实测复核，全部一致）：`bootstrap.json 070439282a3abf56…c5bdf06`、`stats_summary.csv 916c16e1f912aacc…40638b41`（与 v2 相同，仅加字段未动表）、`summary.json 109708308401dddb…1a877`、`MANIFEST.json 30a0240d1beac86b…b653f`；`stats/MANIFEST.json` 对三产物逐一匹配。
- v4 把「Holm 不可作卖点」写成了机器可读字段：`holm.degenerate_estimates_in_family = 1`、`holm.interpretation_warning = "family of 5 tests, 1 degenerate (witness_has_l3_template); every p sits at the bootstrap floor 2/(B+1), so a 5/5 rejection is not evidence that multiplicity was controlled -- quote the interval bounds of the paired contrast instead"`。A5 的措辞要求因此由字段强制，不再依赖正文自觉。
- v4 冻结后 W2 不再改动；统计层最终口径（供正文引用）：pooled exact 0.992670 [0.984180, 0.999402]、MAE 0.007721 [0.000617, 0.016285]；配对 exact 差 +0.356302 [0.240720, 0.466907]、|error| 差 −0.568051 [−0.752896, −0.388527]；分母 35,745 = 35,483 + 262，54 簇。
- MANIFEST 递归：主控裁定 `accepted risk / won't fix this round`（会破坏 3/3 全量字节一致与 data/v18 五文件哈希），已改用三处指针，我逐处核验：`STATS_LAYER.md` 说明统计层在 `stats/`；`stats_pointer.json` 钉住 E114 四文件哈希（与磁盘一致）；`receipt.json.stats_layer` 带 CI 与 Holm 触底说明。

## self-checks

- 未读禁读 `.md` / `summary.json`：w1/w3/w5 目录为 true；w2_main 的 `summary.json` 仅在 team-lead 明确授权后读取聚合字段（windows/scored_rows/effect），未读其结论文字。
- 每条攻击均带证据引用（文件:行/列或可重算数字）：20/20。
- 数字型：可当场重算的反驳 10 条（编号 1–10），带 numeric 标记的攻击 17/20，≥3 要求满足。
- stale 与 current 证据已分节，stale 数字不进入结论。
- 结论不含墙钟时间；未修改任何证据文件。
