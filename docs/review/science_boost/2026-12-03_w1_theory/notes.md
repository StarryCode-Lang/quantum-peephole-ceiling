# E116 — 把 `T-10'` 的双向证书样本补到 n>=200（`G-T4-4`）

本目录是第 29 轮 W1 流的 E116 产出。驱动 `scripts/e116_witness_completion.py`，
预注册 `protocol.json` 在第一次搜索前落盘（内含 driver sha256）。E110 驱动只被 import，未改动。

## 0. 一句话结论

**主项通过、两个副项未达标 → `status = "PARTIAL"`。**

* `n_valid = 416`（新族，要求 >=200）✅
* `exact_status_rate = 1.0`（要求 >=0.95）✅
* `counterexamples = 0` ✅
* `neg_n_scored = 120`（要求 >=50）✅
* `neg_clean_rate = 0.9333`（要求 >=0.95）❌ 差 0.0167，需 <=6 条 leak，实测 8 条
* `expanded_states = 1,058,449`（要求 >=6e6）❌ 差 4,941,551
* `wall_min = 36.08`（要求 >=25）✅

**阈值、分母均未修改。** 未达标项按预注册规则如实记 `PARTIAL`，不重跑、不裁剪分母。

## 1. 三类行（`witness_completion.csv`，77 条 round-2 VACUOUS 重跑）

| 预注册状态 | 条数 | 含义 |
|---|---|---|
| `EXACT_ESCAPE` | 1 | `H'` 处见证搜索精确完成且找到深度 `H'` 的路径 |
| `WITNESS_CERTIFIED_SEARCH_INCOMPLETE` | 75 | 见证路径真实存在（上界成立），但该次搜索在 75 s 时间上限内未跑完；**不是** `EXACT_*` |
| `RESOURCE_BOUNDED` | 1 | 既无见证、又非精确（预算/时间耗尽） |

77 条中 `two_sided_valid = 48`（`H'` 处有长度 `H'` 的见证 + 目标模板收尾 + round-2 在 200000 预算下
`H'-1` 精确无逃逸）。其中 `EXACT_ESCAPE` 仅 **1** 条，其余 47 条为
`WITNESS_CERTIFIED_SEARCH_INCOMPLETE`：**证书两侧都成立，但 `H'` 侧搜索本身不精确**。

> 下界 `H'-1` **未重算**：round-2 已在同一 200000 state budget 下算过，按 `protocol.json` 记为
> carry-over（`lower_bound_source` 列写明）。重跑的是 `H'` 见证搜索，这正是 D22 说的"补见证"。

## 2. 新族与有效样本（`instances.csv`，502 条）

预注册三族（规则库冻结，按 `rule_id` 升序全取）：

| 族 | L | gap 向量 | H' | 尝试 | valid | exact | 非隔离 | 反例 |
|---|---|---|---|---|---|---|---|---|
| F1_L3 | 3 | (1,2) (2,2) (1,3) (2,1) | 4,5,5,4 | 52 | 38 | 38 | 14 | 0 |
| F2_L4 | 4 | (0,1,0) (0,2,0) (1,1,0) (0,1,1) | 3,5,4,4 | 112 | 70 | 70 | 42 | 0 |
| F3_L5 | 5 | (0,1,0,0) (1,1,0,0) | 3,4 | 338 | 308 | 308 | 30 | 0 |

* **`n_valid = 416`** 指新族里 `ISOLATED_MATCH` 且下界精确无逃逸的行（双向证书 + 目标模板收尾）。
* `exact_status_rate = 1.0`：416 条的 `H'` 搜索**全部**返回 `EXACT_*`（新族 `H'<=5`，都在预算内跑完）。
* `counterexamples = 0`：没有一条由目标模板在 `depth != H'` 收尾，也没有 `EXACT_NO_ESCAPE_AT_HP`。
  86 条 `NON_ISOLATING`（见证存在但由别的规则收尾）已剔除，不计入分母。
* **可区分性**：F1 的 `H' == 1+Sum g`（L=3 时 `min(k,3-k)=1`），**不能**区分旧式与修正式，只能验证；
  F2/F3 的 450 条全部 `H' != 1+Sum g`，全部通过——这才是对 `T-10'` 修正项的判别性证据。

## 3. 不可混写的口径（红队重点）

以下四个数**不同义**，引用时必须写明来源，禁止互相替换：

1. `n_valid = 416` —— 仅新族，双向证书 + 目标模板收尾。**这是 gate 的分母。**
2. `carry_over.two_sided_valid = 48` —— 77 条 round-2 VACUOUS 重跑后的证书成立数（含 47 条非精确）。
3. `n_valid_including_carryover = 464` —— 1+2 合并样本量（416+48）。
4. `exact_status_rate_including_carryover = 0.8987` —— 合并样本的 `EXACT_*` 占比；
   **不得**与 gate 的 `exact_status_rate = 1.0` 混用。gate 用 1.0 是因为分母只含新族。

> 为什么不把 48 条 carry-over 计入 `n_valid`：这 77 条就是 round-2 已发表的那 77 条，
> 计入等于复用旧证据而非新增证据（D22）。`protocol.json.gate.n_valid_denominator` 在跑前写明此定义。

## 4. 负对照（`negative_control.csv`，120 条）

* 红队要求的修正已预注册并执行：变异若在**根层**与同比特邻居构成 `pair_v1` 规则则作废重抽，
  根层可约亦作废。实测 `pair_redraw_rejections = 0`——**根层没有出现 pair 规则**。
* 结果：`CONTROL_CLEAN = 112`，`CONTROL_LEAK = 8`，**112/120 = 0.9333**，`scored = 120`。
* 8 条 leak：1 条 `pair_v1.self_inverse`（pair 在**一步之后**才形成，根层检查抓不到），
  7 条其它 `quartz_v1` 规则。即"变异阻止了目标模板，但变异自身在中途引入了新的可约结构"。
* **未达标**：要求 `>=0.95`（<=6 leak），实测 8 leak，差 2 条。
* **并列报告原口径**（round-2，未抹掉）：`40/47 = 0.851064`。

## 5. 算力

* `wall_min = 36.08`（要求 >=25）✅
* `sum(expanded_states) = 1,058,449`（要求 >=6e6）❌
  * 组成：新族 89,724 + 恢复 954,967 + 负对照 13,758。
  * **口径说明**：这里用引擎证书里的 `expanded`（BFS 实际弹出并生成后继的结点数），
    不是 `states_seen`（已发现状态数）。恢复批次在 75 s 时间上限内截断，单条约 12k–20k expanded，
    故总量只有 1.06e6。要达 6e6 需要约 6 倍恢复批次算力（约 3.5 h），本轮 50 min 墙钟内不可达。
  * **不以 `states_seen` 冒充实测**：两者不同义，若把 `states_seen` 当 `expanded_states` 报会虚增约 6 倍。

## 6. 差多少（机械核算，供下一轮直接补）

* `neg_clean_rate`：缺 **2 条 clean**（8→6 leak）或 **+7 条 scored**（120→127，8 leak 时 119/127=0.937 仍不够，
  实际需 scored>=160 使 8/160=0.05；更现实是修构造把 leak 压到 <=5%）。
* `expanded_states`：缺 **4,941,551**，等价于约 250 条 75 s 的 `H'=7` 恢复搜索。
* 建议下一轮：把恢复批次的 `state_budget` 与时间上限抬到能跑完（约 170k states/条），
  同时用 `state_budget` 而非 `time_budget` 报告 expanded，即可同时补齐 exact_status 与算力两项。

## 7. 复现

```
.venv/Scripts/python.exe scripts/e116_witness_completion.py
```

产物：`protocol.json` `instances.csv` `witness_completion.csv` `negative_control.csv`
`summary.json` `MANIFEST.json` `notes.md`。CSV `lineterminator="\n"`，JSON `newline=""` 且无时间戳，
`MANIFEST.json` 不自哈希。只读约束：未改 `data/`、`release/`、`docs/manuscript/`，未改 E110 驱动。

## 8. 追加测量：红队 C1 反例复核（`protocol_amendment.json` / `refutation_check.csv`）

本节是**搜索启动后追加**的测量，登记在 `protocol_amendment.json`；`protocol.json` 原文未改，
任何阈值未放宽。追加两项：(i) 独立于 `n_valid` 分母的 `refutation_check`；(ii) 把
`depth_equality_rate == 1.0` 加入 PASS 条件（G-T4-4 原文要的是"depth 精确率"，不是"搜索是否跑完"）。

**反例族（200k 预算，120 s）**：

| 子族 | 行数 | H' | 实测 depth 分布 | depth==H' | 目标模板提前收尾 |
|---|---|---|---|---|---|
| R_known（round-2 的 6 条 MISMATCH） | 6 | 7 | {6:6} | 0/6 = 0.0 | **0** |
| R_L4_121（全部 L=4 规则 ×(1,2,1)） | 28 | 7 | {4:1, 5:1, 6:18, 7:8} | 8/28 = 0.286 | **0** |
| R_L4_111（全部 L=4 规则 ×(1,1,1)） | 28 | 5 | {3:1, 4:1, 5:26} | 26/28 = 0.929 | **0** |

关键事实（不解释掉）：
* 6 条已知行全部 depth=6 < H'=7，其中 1 条由 `pair_v1.self_inverse`、5 条由其它 `quartz_v1` 收尾。
* `(1,2,1)` 的 28 条里 **18 条只能到 6、1 条到 5、1 条到 4**，只有 8 条达到 H'=7。
* **`target_early = 0`**：没有任何一条是**目标模板自己**在 `depth < H'` 收尾。即等式失败的直接原因是
  **其它规则提供了更短的收尾路径**，不是目标模板自身的交换行为违反 `min(k,L-k)`。这一点必须与
  "T-10' 被否证"区分开：作为**最小深度等式**它被否证；作为**目标模板的上界**它未被否证。

**depth 等式率（族等权，gate 分母 = F1+F2+F3+R）**：

| 族 | 行数 | depth==H' | 等式率 |
|---|---|---|---|
| F1_L3 | 52 | 52 | 1.000 |
| F2_L4 | 112 | 88 | 0.786 |
| F3_L5 | 338 | 337 | 0.997 |
| R_refutation | 62 | 34 | 0.548 |
| **族等权** | — | — | **0.8328** |
| 合并（pooled） | 564 | 511 | 0.9060 |

`F2_L4` 的 24 条不等，全部由 `(0,2,0)` 向量上的其它规则提前收尾；`F3_L5` 有 1 条同类。

**双精确率（避免用分母选择制造 100%）**：
* `exact_status_rate_target_closing = 1.0`（416/416，仅目标模板在 H' 收尾的行）
* `exact_status_rate_all_valid = 1.0`（`isolated=1` 且有实测 depth 的全部行，416/416）
两者相同是因为新族里没有"目标模板提前收尾"的行——差异全部落在 refutation 族，其行不进 `n_valid`。

**登记变更（`law_scope`）**：
* `depth <= H'` 作为**上界**：在全部新族与反例族上成立。
* `depth == H'` 作为**等式**：只在目标模板收尾的子集上成立；L>=4（`(1,2,1)`）已被否证为最小深度等式。
* 因此 `T-10'` 应从"等式定律"改登记为 **"上界 + 条件等式"**。这是本轮的科学产出，不用 PASS 掩盖。

**追加后的 gate**：`items_total = 6`，通过 4 项（n_valid 416、exact_status_rate 1.0、counterexamples 0、
neg_n_scored 120），失败 2 项（`neg_clean_rate 0.9333<0.95`、`depth_equality_rate 0.8328<1.0`），
`status = "PARTIAL"`。追加算力 `expanded += 347,767`。
