# W6b 红队（第二批）裁决 — E123 / `T-10'` 前提审计

审阅对象：`scripts/e123_t10prime_premise_audit.py`（主控驱动）、`.workbuddy/state/r30/e123*.py`（中间脚本）、
`docs/review/science_boost/2026-12-07_w1_theory/*`（W1 产物）。
独立复算脚本：`scripts/w6b_independent_recompute.py`（矩阵 oracle，不调用引擎 `_commutes`）。

## 结论

**核心主张成立，但表述必须收窄。** 在 `T-10'` 自身陈述的假设下，`depth <= H'` 确实不成立：
454 个 `BOTH_BLOCKED` 放置（161 条规则）经独立穷举交换 oracle 证明**不可闭合**。
但主控的三个头条数字都需要修正，其中两个是 H 级。

## 攻击统计

18 条：H 3 / M 8 / L 7。逐条见 `attacks.json`。

## 最狠一条：A1 —「200/210 条规则受影响」高估 29 条规则

`summary.json` 的 `outer_blocked_distinct_rules` 用 `verdict != "NONE"` 作分子，把
`LONGER_SIDE_BLOCKED` 也算进去。但 §3 的上界构造是往**较近**一侧推，较远侧被挡**不影响**界。

独立复算（4,669 个满足假设的放置 = 2,311 规则位 + 2,358 全新辅助位）：

| 类别 | 放置数 | 是否违反 `depth <= H'` |
|---|---|---|
| `BOTH_BLOCKED` | 454 | 是（depth = ∞，454/454 独立验证） |
| `SHORTER_SIDE_BLOCKED` | 59 | 是（depth 有限但 > H'，**从未被认证**） |
| `LONGER_SIDE_BLOCKED` | 1,112 | **否** |
| `TIE_ONE_SIDE_BLOCKED` | 10 | **否**（k = L-k 时两侧代价相同） |
| `NO_OUTER_BLOCKER` | 3,034 | 否 |

规则口径分解：**200 = 171 + 29**。

* 200/210 = 95.2% —— 「至少有一个外侧阻挡门」（含 29 条界仍成立的规则）
* **171/210 = 81.4%** —— 「存在违反 `depth <= H'` 的放置」（正确口径）
* **161/210 = 76.7%** —— 「存在 depth = ∞ 的放置」
* 放置口径：513/4,669 = **10.99%**（含辅助位）或 513/2,311 = **22.20%**（仅规则位），
  而不是 1,635/2,311 = 70.75%。

## 特别回答

**1. 分母口径是否让「200/210」偏高？**
分两个独立问题：
* **辅助位分母**：不影响规则口径。全新辅助位 filler 与所有门交换，因此**永不阻挡**；
  加不加辅助位，受影响规则集合都是 200 条（已独立验证两口径均为 200）。但**放置比例被抬高 2 倍**
  （70.75% vs 35.02%）。必须加限定词。
* **较短/较长侧混淆**：这才是真正的偏高来源 —— **偏高 29 条规则（13.8%）**。修正后为 171/210。

**2. oracle 是否足够独立？`oracle_truncated` 是否有实例被截断？**
* 独立性：**够，但引擎不能当主证据**。`oracle_closing_possible` 用 qiskit `Operator` 精确酉矩阵判定交换，
  move set 是「交换相邻可交换门」，与 `_iter_exchange_actions` 语义相同但实现独立 —— 判定标准我接受。
  反过来，引擎的 `_commutes` 是**语法**分类器，我找到 3 个可验证的反例（引擎拒绝、矩阵可交换）：
  `rz(0.0)` vs `h`（`_commutes` 对 rz 的角度盲）、`rz(0.0)` vs `cx` 目标位、以及
  **`cx(0,1)` vs `cx(0,1)`（两个相同 CNOT 交换，角度无关）**。所以引擎的「无逃逸」只是可达性的**下界**。
  结论：反驳必须以矩阵 oracle 为主证据（它是穷举的），引擎作旁证。
* 截断：**0 个实例被截断**，且**不可能被截断**。最长 listing 6 门（6! = 720）<< `MAX_ORDERINGS` = 200,000；
  实际最多探索 43 个排列。`oracle_truncated` 是**永远不会触发的死字段**，应改为断言。
* 附带：oracle 的接受判据**漏掉了模式门的相对次序约束**（`pos = sorted(...)`），
  所以 `oracle_closable = 1` 不是证明（本样本 0 个假阳性，但判据本身不健全）；
  stage C 的 `oracle_closable = 1`（31/31）不得作为证据引用。

**3. 既有 543 条样本的 filler 是否真的全为全交换？**
**是，543/543 成立**（127 冻结 + 416 新）。W1 的 `applicability_domain.csv` 重建全部 543 条 listing：
filler ∈ {h@2..h@6}，全部在全新辅助位上，`all_fillers_commute_all_pattern = 1`，
`engine_matrix_agree = 1`（543/543）。
但两点必须修正：
* `protocol.json` 的 `why_previous_rounds_missed_it` 写「E110/E116 的**每个** filler 都是全新辅助位 h」
  **字面为假** —— E110 的 `build_listing(..., blocked_gap=...)` 故意把 `h` 钉在 `min(shared)`
  （两个相邻模式门的公共比特）上作负对照（`e110_gap_sum_probe.py:182-191`）。
  应改为「543 条**正样本**」。
* 冻结 CSV 无法验证该主张：`instances.csv` 的 `gates` 是**个数**、`qubits` 是宽度，不含 listing。
  主张完全依赖生成器源码。建议今后加 `fillers` 列或 listing 哈希。

**4. 31/32 而非 32/32 说明什么？**
不削弱主张。`quartz_v1:169_2`（filler `rz(2)`，gap 2，H'=3）我独立重建并枚举到深度 2，
发现**两条与标记模式无关的逃逸路径**：`quartz_v1:7_2:...from_anchor` → `quartz_v1:603_4:...to_anchor`
（cost 5→4），以及 `exchange.disjoint` → `quartz_v1:519_3:...to_anchor`（cost 5→4）。
即「另一条更便宜的规则先收掉」，属 `NON_ISOLATING` listing；矩阵 oracle 对它仍报 `oracle_closable = 0`。
但这暴露 `certification.csv` **缺 `isolated` / `root_reducing_rules` 列**，31/32 是混合口径。

## 对 W1 冻结产物的逐项审查

W1 产物尚未冻结（`summary.json` / `certification.csv` / `fatal_test.csv` / `MANIFEST.json` 均未落盘），
故只能审已落盘部分。

`protocol.json`（W1 版，13:05）预注册清单：

| 项 | 判定 |
|---|---|
| 假设 | ✔ `premise.T10prime_as_stated` |
| 替代解释 | ✔ `negative_probe` + `analytic_prediction.note`（对手规则可能先逃逸） |
| 目标量 | △ `classification` 给了 4 类，但无**数值阈值** |
| 分母 | ✔ `PREMISE_VIOLATED` 明确排除出所有分母；`selection_for_certification` 给了单位 |
| 基线 | △ 只有 `negative_probe`，无独立基线臂 |
| 阈值 | ✘ 无 |
| 样本上限 | ✔ `cap = 1000` + 说明 cap > 总体（普查而非抽样） |
| 独立采样单位 | ✔ `(rule_id, gap k)` |
| 已知反例族 | ✘ 未列（重复 CNOT、`rz(0)` 退化、tie gap） |
| 数据哈希 | △ 只有 rule library 的 path，无 sha256 |
| 代码哈希 | ✘ 无 |
| 功效 | ✘ 无（可辩护：210 条规则是普查） |
| 预算 | ✔ `state_budget` 200000 / `time_budget_seconds` 60.0 |
| 停止规则 | △ 仅预算 |
| 墙钟时间戳 | ✔ 无 |
| MANIFEST 不自哈希 | ✔ 声明正确（但文件未生成） |
| CSV LF | ✔ `premise_audit.csv` / `premise_enumeration.csv` / `protocol.json` 全部 LF |

W1 相对主控驱动的改进（应保留）：`SHORTER_SIDE_BLOCKED` / `LONGER_SIDE_BLOCKED` 分类、
`filler_qubits` 含全新辅助位（分母正确）、oracle_A 双邻接源、`horizons = H'-1..H'+2`、
`applicability_domain.csv` 的 543 条重建。

W1 仍需修正：tie gap（k = L-k）未处理，5 个放置被误标为 `SHORTER_SIDE_BLOCKED`（规则级影响 1 条）；
`filler_angle = 0.23` 与主控驱动的 `0.37` 冲突；`amendment`（CERTIFY_CAP 400→1000）需哈希链。

## 必须给出的回应（H 级）

1. **A1** 头条改为 171/210（81.4%）+ 161/210（76.7%）；200/210 仅在加限定词时使用。
2. **A2** 32/31 来自 `.workbuddy/state/r30/e123b_certify.py`，其 filler 循环是 `("h","rz")`，
   丢掉了 `x`；驱动 `FILLER_NAMES = ("h","x","rz")` 会认证 **38** 个 L=4 实例。必须用驱动重出数。
3. **A3** 两个驱动写同一个输出目录、文件名重叠、`protocol.json` 互相覆盖
   （`experiment_id` 与 `filler_angle` 均不同）；且驱动的 manifest 步骤对 `__pycache__` 目录
   调 `sha256_file` → `PermissionError`，**在共享目录下无法生成 MANIFEST.json**（已复现）。

## 证据路径

* `docs/review/science_boost/2026-12-07_w6b_redteam/attacks.json`
* `docs/review/science_boost/2026-12-07_w6b_redteam/independent_recompute.csv`（513 行，L=4/5 全覆盖）
* `docs/review/science_boost/2026-12-07_w6b_redteam/filler_robustness.csv`（6 个角度）
* `docs/review/science_boost/2026-12-07_w6b_redteam/summary.json`
* `docs/review/science_boost/2026-12-07_w6b_redteam/MANIFEST.json`
* 复算脚本：`scripts/w6b_independent_recompute.py`、`scripts/w6b_probe_overpermissive.py`
