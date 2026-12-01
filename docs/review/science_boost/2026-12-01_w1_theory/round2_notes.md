# E110 round 2 — 结果解读与两个未达标的点

本文件不改变任何 CSV，只解释 `instances.csv` / `negative_control.csv` 里需要人读的三类行。
**预注册判定没有被放宽**：`summary.json["corrected_law"]["verdict"]` 仍是 `"counterexample"`，
因为 n=121 < 200，未达"corrected"的门槛。这是机械判定，不是对数据的重新解释。

## 1. 三类行

| verdict | 条数 | 含义 |
|---|---|---|
| `CORRECTED_MATCH` | 121 | 见证 `escape_depth == H'`，且 `H'-1` 处精确无逃逸 → 双向证书通过。其中 **98 条由目标模板收尾（isolated）**，**23 条由其它规则在同深度收尾（非隔离，不构成支持）** |
| `CORRECTED_VACUOUS` | 77 | `H'-1` 处精确无逃逸（下界成立），但 `H'` 处见证搜索在 `state_budget=20000` 耗尽（L=5 需约 170k 状态）→ 无见证，不构成反例 |
| `CORRECTED_DEPTH_MISMATCH` | 6 | `H'-1` 处**已**逃逸，depth = 6 < H' = 7；收尾规则 **0/6** 是目标模板 |

**可对外断言的支持强度（两档，不可混写）**

* **双向证书：98/98** —— 目标模板收尾的 98 条，全部满足"`H'` 处有长度为 H' 的见证路径"+"`H'-1` 处精确无逃逸"。
* **其中 `EXACT_*` 状态：81/98** —— 另 17 条的 `H'` 搜索以 `WITNESS_CERTIFIED_SEARCH_INCOMPLETE` 结束：
  见证路径真实存在（上界成立），但该次搜索本身没跑完，**不得**引用为 `EXACT_*`。
* 全表 `corrected_exact=1` 只有 **97** 行（EXACT_ESCAPE 97 / RESOURCE_BOUNDED 77 / INCOMPLETE 30），
  因此"98/98 exact"在算术上不成立——这是本文件上一版的错误，已更正。
* `certified=1` 有 121 行，其中 **25 行没有精确搜索支撑**（121 MATCH = 96 exact + 25 非 exact）。
  `certified` 与 `corrected_exact` **不同义**，前者是双向证书，后者是单次搜索的状态。

`CORRECTED_MATCH` 的 121 条中，经过双向证书的是 **98 条目标模板收尾**（其中 81 条为 `EXACT_*`）；
另 23 条由其它规则收尾，不构成支持。**反例 0 条。**

## 2. 那 6 条 `DEPTH_MISMATCH` 不是 T-10' 的反例

逐条核对 `witness_rule`：6 条的收尾规则**都不是**目标规则本身，而是别的库规则
（`quartz_v1:6_2`、`507_3`、`600_4`、`518_3`、`519_3`、以及 `pair_v1.self_inverse`）。
即：逃逸由**另一个**重写在 H'-1 处收尾，与 T-10' 关于目标模板的断言无关——它们和第一轮的
`SKIPPED_NON_ISOLATING` 同类，应当剔除而不是计为反例。

因此：**T-10' 在本轮 204 条实例上没有发现任何反例（目标模板收尾 98 条全部通过双向证书，其中 81 条为 `EXACT_*` 状态；77 条无见证，23 条非隔离，6 条由别的规则提前收尾）**。
之所以 verdict 仍写 `counterexample`，是因为有效样本 n=98 达不到预注册的 n>=200。

## 3. 负对照（模式变异）

60 条运行，13 条在 `state_budget` 内未跑完（`TRUNCATED`，全部是 L=5 的 H'=7），
47 条计分：**40 clean / 47 = 0.851**。7 条 leak 的收尾规则全部不是目标规则
（`pair_v1.self_inverse` 4 条、其它 quartz_v1 3 条），即变异确实阻止了目标模板，但变异
本身引入了新的可约对。这 7 条应当是**构造缺陷**而非定理反例，但按预注册规则它们仍计为 leak，
且计分分母 47 < 50（最小值未达）。

**结论：负对照不达标（0.851，要求 1.0；n=47，要求 >=50），必须在正文里如实写。**

## 4. 若要补齐，需要什么

* 77 条 `VACUOUS`：把 `state_budget` 抬到 200k（单条 H'=7 约 78 s、170k 状态），或把 L=5 的
  gap 阶梯降到 Σg=4 以下（会改变实例定义，需重新预注册）。
* 负对照：变异时同时检查变异门与同比特邻居是否构成 pair 规则，剔除这类变异；并把 L=5 的
  对照预算抬到 200k 后取 50 条以上。
* 两项都是算力问题，不是理论问题：已通过双向证书的 98 条目标模板实例里，没有一条与修正式矛盾。

## 5. 溯源与引用源（本文件为 round 2 的补充说明，不改变任何 CSV）

* `H'` 的来源：**gap 向量的闭式**，`e110_gap_sum_probe.py:438-440` 的 `corrected_exchanges(gaps)`，
  由 `_run_round2` 只传入 `gaps` 后计算，搜索函数在其后才被调用；`protocol_round2.json` 在第一次
  搜索前落盘并把该公式写进 `hypothesis`。**不存在用 witness 深度反推 horizon 的循环**。
* `exact_rate = 1.0` 本身被 verdict 定义强制（MATCH 的定义即 `depth == H'` 且 `H'-1` 无逃逸），
  不含信息量；有信息量的是 H'-1 处的独立下界搜索：**203/204 精确，197/204 精确且无逃逸**。
* 引用源：**`instances.csv`（round 2 schema）**。`instances_round1.csv` 是第一轮的只读存档，
  列集不同（`status/depth/lb_status` vs `old_*/corrected_*/below_*/certified`），**不可跨文件比列**；
  关系为 `instances.csv supersedes instances_round1.csv`。
* 同理 `negative_control.csv`（round 2 变异对照）supersedes `negative_control_round1.csv`（round 1 共享比特阻挡）。

### 5.1 红队 limitation 原句（W6，2026-12-01，原样保留）

> 红队在 `instances.csv` 上连续两次误读：第一次把 `lb_status@Σg` 与 `status@Σg+1` 当作同一
> horizon 的冲突（96 行似冲突，补上 `depth<=Σg` 耦合后为 0）；第二次把 `certified` 当作
> `EXACT_*`（差 25 行）。两次误读都无需重算即可消除，说明缺陷在**列自解释性**，而非数据。

**第三次（同日，同一张表，W6 撤回）**：把满足 `corrected_depth <= old_horizon` 的 10 行读成
"旧视野本应容纳该逃逸却报 `EXACT_H_LOCAL_OPTIMUM`"，实际这 10 行全部 `old_status=EXACT_ESCAPE`、
`old_horizon == corrected_horizon`，属 `H'=H` 的 L=3 退化行。三次误读（28 行、98/98、10 行）
**全部可在不重算数据的前提下消除**，且每次都是"选错列 / 选错视野"，不是算错。

**根因**：四列都叫 status、却分属四个 horizon——`status@1+Σg`、`lb_status@Σg`、
`below_status@H'-1`、`corrected_status@H'`。缺一列 `horizon` 只是表象；同名不同义才是根因。
因此本表的整改优先级是**改名**（`certified_two_sided` / `search_exact_at_H` / `lb_at_sum_g`）
而非加列，改名列需解冻 schema，已列入解冻后第一批。

对应的事实表（`summary.json.reference_source.column_glossary.same_horizon`）：

| 列 | 测的视野 |
|---|---|
| `lb_status` / `lb_depth` | `Σg` |
| `status` / `depth` | `1 + Σg`（旧式） |
| `below_status` / `below_depth` | `H' - 1`（修正式下界） |
| `corrected_status` / `corrected_depth` | `H'`（修正式） |

`lb` 与 `status` 相差恰 1、`below` 与 `corrected` 相差恰 1，故"同一行两列矛盾"的出现率是
**必然**的 **96/204**（`below_status=EXACT_H_LOCAL_OPTIMUM` 且 `corrected_status=EXACT_ESCAPE`）与
**87/204**（`old_escape=0` 且 `corrected_exact=1`），不是异常。
（round-1 存档的同类计数是 **28/210**，round-2 的 87/204 才是引用源。）

另有 **10/204** 行满足 `corrected_depth <= old_horizon`：全部是 L=3，`min(k,3-k)=1` 使
`H' == 1+Σg`，且这 10 行 `old_status=EXACT_ESCAPE`、`old_depth == old_horizon`——
**不是旧搜索漏解**，是两个视野恰好相等。
