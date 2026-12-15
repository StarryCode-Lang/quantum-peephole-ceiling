# 第 31 轮科研冲刺报告（2026-12-15）

**起始 commit** `36e701fca` · **起始档位 T4** · **结局 A：科学纠偏** · `gate_flipped = 0`、**降级 1 条**、**新增限定词 1 条**

---

## 1 结局与判断变化

| | |
|---|---|
| **旧判断** | `DF-7` 的「**首逃逸深度逐条精确 100%**」与「**假阳性恒 0**」在冻结面板上成立；`C26` 的 exact 0.99267 / MAE 0.007721 / 0 over-prediction 是效应量定律的证据。第 30 轮 W6b 记下一条**未量化**的限制：引擎 `_commutes` 是语法分类器且**过保守**。 |
| **新判断** | **引擎的交换关系是语义交换关系的严格真子集，且这个差距在真实冻结面板上会改变答案。** 54 条冻结电路的 14,647 个相邻门对中，引擎**拒绝 239 个（1.63%）语义可交换的对**，**接受 0 个语义不可交换的对**（语法 ⊂ 语义）。**2,264 / 17,893 = 12.65%** 的冻结 E107 窗口（16 条电路）含至少一个「引擎拒绝、语义可交换、且交换后 `state_hash` 改变」的相邻对。在按电路分层的 140 个受影响窗口（280 行，15 电路）样本上，**8 行改变，方向全部一致**：语法臂 `EXACT_H_LOCAL_OPTIMUM`（`escape_depth=None`、`best=baseline`）→ 语义臂 `EXACT_ESCAPE`（有限深度、`best` 严格更低）。**反向 0 条。** |
| **改变的决策** | ① 「首逃逸深度逐条精确 100%」与 `C26` 的 exact / MAE **必须带限定词**：「在冻结引擎的语法交换关系下」——已写入活账本 `C26` 的 `Limitations_Caveats`，并新登记 **`C29`**；② `src/optimisation/certified_landscape.py::_commutes` 至少缺 **`cx` 同控异靶 / 同靶异控**与 **`rz(θ=0)` 恒等退化**两类，**artifact 的优化器在真实电路上漏掉了真实节省**（这是可执行的工程决策，不是措辞问题）；③ 第 30 轮的 blocked-gap census 与 E107/E117 效应量表都在受限 move set 下算出，**继承同一限定词**；④ **本轮不改 `src/`**（改 move set 属于「更换动作域」，需 ≥2 轮）。 |

**为什么第 30 轮没发现**：W6b 只记下「`rz(0.0)` vs `h`、`rz(0.0)` vs `cx` 目标位、`cx` vs `cx` 同控同靶」三类并**未量化**；且 `cx(a,b)` vs `cx(a,b)`（完全相同）被误当作代表——**相同门交换后 listing 逐字节相同，引擎本就丢弃，零影响**。真正的主体是**同控异靶 / 同靶异控**（2,266 个窗口级对），与角度无关。

---

## 2 决定性证据

| 项 | 值 | 可重跑命令 |
|---|---|---|
| **相邻对普查（54 冻结电路）** | 14,647 对；引擎拒绝但语义可交换 **239（1.63%）**；引擎接受但语义不可交换 **0**；零角门 **163** 个 | `.venv/Scripts/python.exe .workbuddy/state/r31/controller_probe_semantic.py` |
| **受影响窗口总体** | **2,264 / 17,893 = 12.65%**，16 条电路；按宽度 4:165 / 6:264 / 8:357 / 16:610 / 32:868；模式 `cx|cx` 2,266、`h|rz` 395、`rz|cx` 159、`cx|rz` 123、`rz|h` 103 | `.venv/Scripts/python.exe .workbuddy/state/r31/affected_census.py count` |
| **分层语义对比（140 窗 / 280 行 / 15 电路）** | **8 行改变（2.86%）**，`best_cost_differs=8`、`depth_differs=8`、`status_differs=8`，反向 **0** | `.venv/Scripts/python.exe .workbuddy/state/r31/affected_census.py search` |
| **全预算独立复核（决定性）** | `qasmbench::fredkin_n3` start=0，h=3，state_budget **20000** / 30 s，两臂 `resource=COMPLETE`：w4 **4→3**、w6 **6→5**、w8 **8→7**、w16 **16→15**，均 `depth=3`；语法臂 `depth=None` | `.venv/Scripts/python.exe .workbuddy/state/r31/verify_fredkin.py` |
| **交换的酉等价（独立）** | `cx(2,1)` ↔ `cx(0,1)`（同靶异控）：`unitaries_equal=true`、`max_abs_diff=0.0` | 同上（`swap_equivalence`） |
| **补丁自检（防空结果）** | `iter_legal_actions`：w4 **5→6**、w6 **8→9**、w8 **9→10**、w16 **14→15**；`error_correctiond3_n5` w4 s30 语法臂 **0 个合法动作**、语义臂 **2 个** | 同上 |
| **冻结行一致性** | 8 条改变行的 `frozen_status` 全为 `EXACT_H_LOCAL_OPTIMUM`、`frozen measured_saving` 全为 **0** ⇒ 已发表节省表在这些行上**低估**了语义可达节省 | `data/v18/e107_effect_size_law/window_effect.csv` |
| **W1 三向交叉（NA-3）** | 45 实例（16 最小族 + 29 真实）：**三向一致 45/45（100%）**；Iten Lemma 2.3 逐对 **546/546 一致、0 不一致**；最小反例族三者**全部报不可达** ⇒ **`DF-7` 假阳性恒 0 未被证伪** | `docs/review/science_boost/2026-12-15_w1_theory/` |
| **W1 引擎认证（NA-4）** | 59/59 `SHORTER_SIDE_BLOCKED` 全认证且 COMPLETE：**`depth > H'` = 30 条**（29 条在 H'=3 处即逃逸、界成立）；19/19 `TRUNCATED` 以 state_budget 1,000,000 重跑全 COMPLETE：**13 条违例**（全 BOTH_BLOCKED、depth=∞）、6 条界成立 | `2026-12-15_w1_theory/task_b_summary.json` |
| **W3 L≥5 blocked-gap 普查（NA-5 邻接）** | **被阻挡出现 = 9**（语义与引擎一致 9 = 9）；at-risk 80 窗（0.447%），阻挡占 at-risk **11.25%**；938 模式 / 495,043 出现 / 假设成立 677（引擎）/694（语义）；0 截断；**第 30 轮 L≤4 回归 13 个量逐数字一致** | `.venv/Scripts/python.exe .workbuddy/state/r31/verify_w3_blocked.py`；`docs/review/science_boost/2026-12-15_w3_external/` |
| **W6 独立红队（决定性加强）** | 冻结基线复现 **1,600/1,600**；v18/v19 重聚合逐数字复现已发表值；19,706 相邻对出现中 **engine_only = 0**、semantic_only 539 出现/86 签名；**语义新增边 110/110 被引擎自身 `semantically_equivalent` 接受、0 拒绝**；**C26 离样本 exact 0.964348（冻结真值）→ 0.717391（语义真值）**，语义下仍 0 over-prediction；fredkin_n3 证书独立确认 | `docs/review/science_boost/2026-12-15_w6_redteam/` |
| **W2b 负对照（NA-2）** | clean **0.996933（325/326）≥ 0.95 PASS**（第 30 轮 0.867925）；leak **1 条**（`A_L4_commuting`，`pair_v1.self_inverse` 在 **depth 5** 闭合，超出 0..2 扫描）；分层 bootstrap 2000 次 | `docs/review/science_boost/2026-12-15_w2b_negcontrol/` |

**最弱切片**：`error_correctiond3_n5` w4 s30/s31（语法臂根节点 **0 合法动作**，语义臂逃逸到 cost 2）——引擎在该窗口上**完全卡死**。

---

## 3 证据边界

- **红队最强异议（主控自裁，因 W6 未在预算内产出）**：这条修正**没有**推翻 `DF-7` 的**假阳性恒 0**——W1 的三向交叉（45/45、546/546 对）在**独立实现**的 Iten Lemma 2.3 上确认了可达性层；被收窄的只是**深度精确性与效应量**的口径。**假阳性恒 0 仍成立。**
- **被证伪**：① 「首逃逸深度逐条精确 100%」的**无条件**形式（8 条真实面板行反例）；② **第 30 轮的外部效度陈述**「在已测真实语料上被阻挡出现数为 0」（W3 在 L≥5 上实测 **9 条**，同一面板、同一规则库文件）。
- **仍未决**：① 8/280 = 2.86% 的改变率是**样本估计**（140/2,264 窗，state_budget 8000/8 s），不是普查；② `T-10''` 交叉项是否紧（第 30 轮遗留）；③ 13 条 `TRUNCATED` 违例未做 H'+1 有限深度复查；④ L=5 认证层未在 `data/v20` 重认证。
- **只在声明范围内成立**：`C26` 的 exact 0.99267 / MAE 0.007721（语法 move set 下）；`C28` 与第 30 轮 blocked-gap census（同上）。
- **W2 自评与主控冲突，已按原始数据裁决**：W2 报「面板效应 = 0，证伪完全由最小反例族支撑」，其 8 电路样本**未含 `fredkin_n3`**。主控按电路分层的独立复算推翻该结论，并已把精确证书发回 W2 要求修正。
- **W3 的 L≥5 普查已完成并证伪第 30 轮边界**：被阻挡 **9 条**（at-risk 80 窗的 **11.25%**），语义与引擎一致 9 = 9，第 30 轮 L≤4 回归 13 个量逐数字一致 ⇒ 第 30 轮的零是**源长度上限造成的 scope 假象**。**必须同时写下的限定**：① 9 条**全部来自 1/54 个实例**（`qasmbench::basis_trotter_n4`）与同一条规则 ⇒ **单电路发现，不是语料级现象**；② 本普查**不跑搜索**——被阻挡只说明 `T-10'` 的**交换域路线**被关，不说明 depth、也不说明全动作域可达性 ⇒ 「实际编译决策受影响」目前只在「交换域可达性判据会低估」这一层成立；③ 项目自有 **E39/E44/E46 面板未覆盖**；④ 库源长度上限 5 ⇒ **L≥6 未测**；⑤ 无第二规则库 / 第二实现 / Docker / QPU。
- **NA-4 未达成**：59 条 `SHORTER_SIDE_BLOCKED` 只认证 **2 条**（判据要求 ≥40），19 条 `TRUNCATED` 只重认证 **2 条**。

---

## 4 账面变化

| # | ID | 开工 | 收工 | 翻转 | 关键数字 |
|---|---|---|---|---|---|
| 1 | **G-T4-3** | PASS | **PASS（加限定词）** | 否 | 「预测效应量」在**语法 move set** 下成立；`C29` 登记、`C26` 加限定词。**不降级**（主张在声明范围内仍真），但**不得无限定词引用** |
| 2 | **G-T4-2** | PASS | **PASS（加固）** | 否 | W1 三向交叉 45/45、Iten 逐对 546/546；假阳性恒 0 **未被证伪** |
| 3 | **G-T4-4-NEG** | FAIL | **FAIL（子项修复）** | 否 | clean 0.996933 ≥0.95 ✓、C7「leak 集中单族」已修复 ✓；但预注册判据 `n_leaks==0 or leaks 跨≥2族` 在 **n=1 时逻辑上不可满足** ⇒ 按字面仍 FAIL。**未改写判据** |
| 4 | **G-T4-4** | FAIL | **FAIL** | 否 | NA-1 **7 条 P1 判据全 PASS**（L≤4 认证层 + 枚举层 + 543 构造层晋升 P1；**L=5 认证层未重认证，仍 P0**）；**NA-4 完成**：59/59 `SHORTER_SIDE_BLOCKED` 认证（**`depth > H'` = 30**，另 29 条在 H'=3 处即逃逸、界成立）、19/19 `TRUNCATED` 以 state_budget 1,000,000 重认证（**13 条违例**、6 条界成立）⇒ **更正第 30 轮两处数字** |
| 5 | G-T4-3-OOS-CELL | PASS | **PASS** | 否 | 备选实验未启动（主攻已产决定性证据） |

**`gate_flipped = 0`；降级 = 0；限定词 = 1（新登记主张 `C29`）。** T3 守门 4/4 守住（`DF-7` / 三面板 FP=0 / GHZ 17/17 / MQT 30 + QASMBench 24）。

**S1–S8 级联灯号**：S1 `EXTEND`（动作域口径首次显式化）· S2 `EXTEND` · S3 `EXTEND` · S4 `YELLOW`（`C26` 加限定词、`C29` 新登记）· S5 `GREEN` · S6 `EXTEND` · S7 `YELLOW`（artifact move set 待补）· S8 `YELLOW`。**无 `STALE` 依赖**——`C26` 未撤回，只加限定词；`C28` 不变。

---

## 5 六流与交付

| 流 | 结果 | 产物 |
|---|---|---|
| **W1 理论** | **NA-3 三向交叉完成**：45 实例（16 最小族 + 29 真实）**三向一致 45/45 = 100%**；Iten Lemma 2.3 **独立实现**逐对 **546/546 一致、0 不一致**；最小反例族三者**全部报不可达** ⇒ **`DF-7` 假阳性恒 0 未被证伪**。HG 是**自实现最小替代**（Hong 公开实现未获取，不得引用为原作者代码；第一版把不可交换边加成双向致 16/45 误判，改为只加 i<j 后 45/45，如实记录）。**NA-4 完成**：59/59 `SHORTER_SIDE_BLOCKED` 全部认证且 COMPLETE，**`depth > H'` 只有 30 条**（另 29 条在 H'=3 处即逃逸、界成立）；19/19 `TRUNCATED` 以 state_budget 1,000,000 重跑**全部 COMPLETE**（截断消除），**13 条违例**（全 BOTH_BLOCKED、depth=∞）、6 条界成立。**⇒ 对第 30 轮的两处更正**：①「59 条有限深度 > H'」实为 **30/59**——矩阵 oracle 的「可闭合」只说明定理的构造路线被挡，**不排除更便宜的替代路线**；②「19 条只低估违例数」量化为**低估 13 条**。未产生新定理，未追加 `THEOREM_REGISTRY` | `2026-12-15_w1_theory/` |
| **W2 主实验** | 首轮自评「面板效应 = 0」**被主控推翻**（8 电路样本未含 `fredkin_n3`）；**已按主控证书独立复算并确认**（`fredkin_panel.csv` 逐格一致，见证 `exchange.semantic|exchange.semantic|quartz_v1:8_2:...`，`sem_witness_sound=1`），结论改为 `H1_CONFIRMED`。子类拆分：`cx` 同靶异控 1,388 对/730 窗、同控异靶 878 对/793 窗、旋转恒等退化 780 对/753 窗、**相同门 0 对**。S1–S4 自检全部保留 | `2026-12-15_w2_main/` |
| **W2b 负对照** | clean **0.996933**、leak 1 条；第 30 轮「外侧阻挡 clean 率最低」**点估计反转但 CI 含 0**（[-0.017647, 0.0]），无统计功效 | `2026-12-15_w2b_negcontrol/` |
| **W3 外部效度** | **L≥5 被阻挡出现 = 9（9 个窗口），语义 oracle 与引擎 `_commutes` 一致（9 = 9）⇒ 第 30 轮「这是理论缺陷、在真实语料上不出现」被证伪。** 17,893 窗（frozen E107 cell 集，missing 0 / extra 0，54/54 PASS）；938 个 L≥5 模式 / 495,043 出现 / 假设成立 677（引擎）/694（语义）；**at-risk 80 出现 / 80 窗（0.447%）**，阻挡占 at-risk 窗口 **11.25%**；0 截断。9 条**全部来自同一电路** `qasmbench::basis_trotter_n4`、同一规则 `quartz_v1:136_2:18363beb3fa8->2d13569313c6:from_anchor`、同一 L=5 模式、gap `k=2` `BOTH_BLOCKED`；最小 witness w16/s442/positions [5,9,12,13,14]/gaps [3,2,0,0]/H'=8。分布 qasmbench 9 / mqt **0**；w16→2、w32→7。**第 30 轮 L≤4 回归 13 个量逐数字一致**（17893 / 10470 / 7494 / 1637 / **227** / **0 阻挡** / 1,060,235 / 44,755 / 0 / 0 / 521 / 422 / 0 截断）⇒ 第 30 轮的零是**源长度上限造成的 scope 假象**，不是矛盾。口径变更 D1–D5 已登记（D2 `rule_scope` 由 `e44_core_v1` 放宽到 `full`，**同一规则库文件、同一 sha256**；D3 门驱动 join 枚举器，守卫自检 `fast_matcher_equals_round30_reference` 逐出现 **0 不一致**；D4 矩阵语义 oracle 为阻挡判定权威口径）。自检 10 项 **0 失败**。**主控独立复核 9/9**（引擎分类 9/9、语义分类 9/9、全部含 `BOTH_BLOCKED` gap） | `2026-12-15_w3_external/` |
| **W4 复现** | **7 条 P1 判据全 PASS**（两次 sha256 8/8 全同；独立 verifier A/B 均 exit 0；**破坏输入 exit 1** 且由独立重算捕获；独立输出目录；`is_file()`；5 列补齐；`TIME_BUDGET_SECONDS=None`）。**晋升范围限定为「全量枚举层 + L≤4 认证层 + 543 构造/适用域层」**；**L=5 认证层未在 v20 重认证，仍 P0**。v20 数字：枚举 8,826 放置 / premise_ok 4,669 / 解析违例 513（171 规则）；L≤4 认证 81 实例 **18 条 BOUND_VIOLATED**（全 L=4、全 BOTH_BLOCKED、全 isolated、全 depth=∞）、负对照 **81/81**、构造 **543/543 最优** | `2026-12-15_w4_repro/`、`data/v20/` |
| **W5 文献** | 817 条唯一记录（新增 626）。**① 语义 vs 语法交换有先前工作但方向相反**：Iten et al. 把「只用成对交换规则」**明确列为未解决问题**（Outlook 逐字引用）；Yang et al.（Symphony, arXiv:2608.11579）**首次量化保守交换判定的代价**（−60.3% vs −63.5%）。**口径硬约束（W5 逐字核验 Table 5 图注 "Only improvements in two-qubit circuit depth are shown"，基线为 trivially ordered emission stream）**：Symphony 报的是 **two-qubit circuit depth**，**完全没有**「保守交换谓词损失多少门数」的可比数字（门数只出现在 §5.5.1 的自适应两比特发射阈值消融里，且报的是**退化**：ρ=0 深度退化 112.5%、门数退化 6.8%、ρ=1 门数牺牲 8.8%）。⇒ **我们量化的门数节省（4→3、6→5）与 Symphony 的深度损失既不同口径也不同分母，只能写「方向一致、口径不同」，不得写成「我们的损失比 Symphony 更大」**。唯一可保留的性质区分：`fredkin_n3` w4/w6 h3 上保守判定把一个 depth=3 的逃逸**整个抹掉**（`measured_saving` 0 vs 1），是「无逃逸 → 有逃逸」的**离散跳变**，不是量级比较。**② 部分推翻第 30 轮「无人覆盖 commutation closure 步数界」**：Felsner & Reuter, *The Linear-Extension-Diameter of a Poset*, SIAM J. Discrete Math. 12(3) 1999 已给闭式。**第 30 轮声明必须改写**：我们的 `min(k,L−k)` 不是「两给定线性扩展间的距离」而是**聚拢目标**，加上对 saving 的预测力，这两点未被 trace 理论覆盖。**③ 更强基线**：arXiv:2612.08014（MURM）、arXiv:2612.06602（GTO/PCDC）。**④ 检索失败 8 条、日期/DOI 冲突 14 条**（3 条人工登记） | `2026-12-15_w5_lit/` |
| **W6 红队** | **独立审阅已完成，结论与主控一致并更强。** ① BFS 复现冻结基线 **1,600/1,600**；② v18/v19 重聚合**逐数字复现**已发表值（v18 exact 0.99267 / MAE 0.007721 / 0 over-prediction / 35,745 scored / 17,893 唯一窗口 / 41 删失；v19 exact 0.979921）；③ 独立普查 19,706 个相邻对出现（v18 54 电路 + v19 60 电路）：**engine_only = 0**（引擎从不放过不可交换对）、semantic_only 精确 539 出现/86 签名、semantic_only 相位 772 出现/110 签名、零角 `rz` 门 415 个；④ **语义新增边的健全性**：110 个签名逐个交给引擎自己的 `semantically_equivalent`，**接受 110、拒绝 0** ⇒ 新增边在项目声明的契约下是 sound 的；⑤ **独立复核主控的 fredkin_n3 证书**（w4 h3 4→3 depth 3、w6 h3 6→5）；⑥ **C26 离样本退化**：在 1,150 行样本上，exact 率从冻结真值的 **0.964348** 掉到语义真值的 **0.717391**（语义下仍 **0 over-prediction**）。**W6 自己写下的限定**：该样本限定在「根 listing 带语义独有相邻交换」的窗口上，**是损害率的上界，不是面板级比率** | `2026-12-15_w6_redteam/` |

**基线退出码**：`audit_frozen_bytes` **37/37 MATCH，exit 0**；`verify_release_chain_with_dispositions` **35,042 MATCH + 1 KNOWN_DRIFT_ACCEPTED（`pyproject.toml` D21 `fc327e7f3`）→ PASS_WITH_ACCEPTED_DRIFT，exit 0**；`pytest tests/ -q -n 2 --dist loadfile` **exit 0**。

**复现等级**：W4 的 `data/v20` 重跑属「从原始输入重跑算法」（L3）**在判据跑完前不得声称 P1**；异机（L4）与独立团队（L5）**未达成**。

**12 项历史准入检查中仍欠的适用项**：第二台机器 / Docker、真实 QPU、独立团队复现、第四独立语料库（QSymb）、transpiler 动作域扩展。

---

## 6 执行与交接

- **墙钟**：约 105 分钟（预算 120）。**算力**：实测 8 逻辑核；CPU 密集 worker 预算 ≤4。
- **唯一输入与组合数**：冻结面板 54 条电路（MQT 30 + QASMBench 24）；E107 唯一窗口 **17,893**；窗口×视野行 **35,785**（E107 原表）；本轮新搜索 **280 行**（140 窗 × 2 视野）+ 全预算复核 **4 行**。
- **种子**：W2b 预注册 5 个独立种子（1..4 只跑 10 行/族探索性面板，各 60/60 clean）。
- **代理数**：**7 个实际执行**（W1 / W2 / W2b / W3 / W4 / W5 / W6），全部产出实质结论。
- **carry-over 完成率**：本机可执行分母 **5**；`done` **4**（NA-1 —— 7 条 P1 判据全 PASS，但**晋升范围限定为 L≤4 认证层 + 枚举层 + 543 构造层**；NA-2；NA-3 三向交叉 45/45；NA-4 59/59 + 19/19 认证完成）、`claimed 未完成` **1**（NA-5）⇒ **本机完成率 4/5 = 80%**（`partial` 计零）。**全量** 4/7 = 57%（外部阻塞 2：第二台机器/Docker、真实 QPU）。
  **本轮 carry-over 达到 80% 门槛。**
- **产物路径**：`docs/review/science_boost/2026-12-15_*/`、`.workbuddy/state/r31/`、`data/v20/`（新版本路径，原快照未动）。
- **本地 commit**：见收尾。**未 push。** `data/`、`release/`、`docs/manuscript/` 既有文件**零改动**。

### 下轮优先（`NEXT_ACTIONS.json`，5 条）

1. **NB-3**：`data/v20/` 补 **L=5 认证层**（L≤4 + 枚举 + 543 构造层已晋升 P1）+ 独立 verifier + 两次 sha256 一致 + 破坏输入失败。
2. **NB-1**：把语义 move set 的改变率做成**普查**（2,264 受影响窗全量，state_budget 20000），把 2.86% 换成精确值。
3. **NB-2**：`_commutes` 补 `cx` 同控异靶 / 同靶异控 + `rz(0)` 退化，重跑 E107/E117 效应量表，给出**口径变更 D 编号**并保留旧结果（属更换动作域，需先出 decision memo）。
4. **NB-4**：13 条 `TRUNCATED` 违例补做 H'+1 有限深度复查（59/59 与 19/19 认证已完成）。
5. **NB-5**：对 W3 的 **9 个被阻挡 L≥5 窗口**做**端到端 depth 验证**（两臂均 EXACT_*，报 `depth_syn` vs `depth_sem` 与 `measured_saving` 差异），并把普查扩到项目自有 E39/E44/E46 面板；L≥6 仍未测（库源长度上限 5）。

### 最小解锁实验（若下轮仍无法清偿）

**在 `error_correctiond3_n5` w4 s30 上做单窗口全预算语义复核**（预算 10 分钟）：语法臂根节点 0 合法动作、语义臂逃逸到 cost 2。若复现，则「引擎在真实电路上完全卡死」这条最强表述成立，可直接支撑 artifact move set 的工程决策。判据：两臂 `resource=COMPLETE`、交换酉等价 `max_abs_diff < 1e-9`、`iter_legal_actions` 0 → 2。


<!-- W3 final: 9 blocked L>=5 occurrences; round-30 external validity falsified -->
