# W6 红队笔记 — 第 29 轮（2026-12-03）

## 范围与隔离

只读：`data/v16`、`data/v17`、`data/v18`、`docs/review/science_boost/2026-12-01_*` 的 CSV/JSON/protocol/summary、`.workbuddy/state/GATE_BOARD.md`、`src/`、`scripts/`。未读任何 `2026-12-01_*` 的 `.md`（含 round28 报告、must_cite、round2_notes、proposed_theorem），未读任何 `2026-12-03_*` 的 md（本轮当时尚不存在）。新证据未落盘：`ls docs/review/science_boost/2026-12-03_*` 为 NONE_YET，故 `new_evidence_seen=false`。

## 总判断

这一轮真正没被作者自己讲清楚的，不是"数字算错"，而是三处**口径**：

1. **T-10' 的"depth"到底指什么。** `instances.csv` 有 6 行 `CORRECTED_DEPTH_MISMATCH`，`corrected_depth=6 < H'=7`；其中 5 行是 L=4、gap=`1;2;1`，1 行是 L=5 且 `EXACT_ESCAPE`。witness 已经证明 depth≤6，所以只要 T-10' 说的是"landscape 的最小深度"，等式就被反驳。`summary.json` 写 `counterexamples=0`，只把 `mismatch_target_closing=0` 算作反例——这是把"目标规则收尾"当成"depth"。两种读法只能选一个，不能同时保留。
2. **`min(k,L-k)` 是推导还是拟合。** 证据里没有推导。L=5 的 168 条全部是 `1;1;1;1`，只给一条方程 `Σw=6`，四个权重欠定。唯一能分开 w2 的 L=4、`1;2;1` 格 6 条里 5 条返回 depth=6，即 `w1+2w2+w3=5≠6`，正好否掉 w2=2。所以这不是"数据支持 min 形式"，而是"数据只在能判别的那一格否掉它"。
3. **复现包是不是复现。** `qreach reproduce` 只读 `data/v18/window_effect.csv` 再重打分；wheel 只有 34 个条目（src+dist-info），没有 `data/`、`release/`、`scripts/`，而 `qreach verify` 硬依赖这三者。E119/E120 的判据可以靠 `--root` 指回源码树通过，此时测的不是 artifact。`--from-csv` 更进一步：provenance 自己记录归档 summary 是 `--from-csv --workers 1` 生成的。

## 我认为作者会/应该认输的

- C1、C2：6 条 mismatch 与 1;2;1 的 5/6 是硬反例。要么把定理降为 target-closing only，要么加交互项重推。不能靠改 `counterexamples` 字段解决。
- B1、B2：wheel/reproduce 的自包含性。要么把 data/release/scripts 打进 wheel，要么承认这只是代码包/一致性检查。
- A2：负对照 40/47 已低于门；13 条 TRUNCATED 的排除与 protocol 写的 root_reducing 不符。E116 若不换构造，7 条 leak 会复现。

## 我认为作者可以辩护的

- A1 的"补新实例"：如果新实例真的变换 L 和 gap 向量，n≥200 可以达成；问题只在"若复用同一 210 条规则库"。作者应公开新实例的 gap 分布，这一条就可关闭。
- D1 的新颖性：adjacent 不等于 collision；但 OpenAlex 0 行 + citation edges 失败是事实，至少要把扫描降级为 two-source。
- A3 的 `over_prediction==0`：作者可以辩称它是结构性下界、仍是有用的安全声明；我接受它作为声明，不接受它作为 OOS 判据。

## 最狠三条

1. C1：5/6 的 `1;2;1` 格返回 depth 6，而 `summary.json` 仍写 `counterexamples=0`。
2. C2：`min(k,L-k)` 无推导；L=5 欠定，唯一判别格 5/6 反例。
3. B1：wheel 34 项、无 data/release/scripts；`qreach verify` 必须指回源码树才能过。

## 附：独立复算清单（全部可重跑）

- 204 行 verdict：121 MATCH / 77 VACUOUS / 6 MISMATCH；L 分布 168/26/10；H' 公式 204/204 自洽。
- witness 127，depth==H' 121，depth<H' 6，depth>H' 0。
- below（H'-1）：197 EXACT_H_LOCAL_OPTIMUM + 6 EXACT_ESCAPE + 1 RESOURCE_BOUNDED；no-escape 197/204。
- negative_control 60 行：40 CLEAN / 7 LEAK / 13 TRUNCATED；root_reducing 0/60。
- e107：35745 scored / 41 excluded / 0 over / 262 under；54 clusters。
- E112：MAE 78.37 / 47.56 / 45.42；n=19/18/19；mean measured 11.26 / 40.78 / 42.21。
- wheel：34 entries，data/ 与 release/ 均 False；sha256 与 gate_g4_5 claim 一致。
- MANIFEST 校验：w1/w2/e111/e115/w3/w5 的已列文件全部 MATCH；w4_repro 无 MANIFEST。

## 追加：E116 新证据（2026-12-03_w1_theory，仅读 CSV/JSON）

w1 在收到 C1 后补了 `refutation_check.csv`、`protocol_amendment.json`、`summary.json`、`MANIFEST.json`，并把 `depth_equality_rate==1.0` 以 **post-hoc amendment** 加入 PASS。要点：

- gate 现在 `n_valid=416`、`exact_status_rate=1.0`、`counterexamples=0`、`neg_n_scored=120` 全过；`neg_clean_rate=0.9333` 与 `depth_equality_rate=0.8328` 未过，status=PARTIAL。即 R28 的 n<200 与 exact 0.8265 已被 200k 预算修掉，剩下的两个失败点是负对照与深度等式。
- `depth_equality`：F1_L3 1.0（52）、F2_L4 0.7857（112）、F3_L5 0.9970（338）、R_refutation 0.5484（62）；family-equal 0.8328，pooled 0.9060。**pooled 被 L=5 均匀 gap 族抬高**。
- `R_L4_121`（28 条同 `(L=4,gaps=1;2;1)`）给出 4 种深度 {4:1,5:1,6:18,7:8}，只有 8/28 达 H'=7；`target_closing` 恰好是这 8 条。这是 C6 的核心：depth 不是 `(L,gaps)` 的函数。
- `R_L4_111`（28 条）给出 {3:1,4:1,5:26}，26/28 达 H'=5。
- carry-over：旧 77 条 VACUOUS 重跑后 `two_sided_valid=48`、`two_sided_valid_exact=1`；n_valid=416 是新增 F1/F2/F3，不是补旧洞。A7。
- 新负对照 120 条全 exact，112 clean / 8 leak；8 条 leak 的 rule_id 全部在 `R_L4_121` 内（157,158,159,162,163,166,167,169），与深度失败完全重叠。C7。
- 复核：`summary.refutation_check.R_L4_121.observed_depths` 与 CSV 一致（{4:1,5:1,6:18,7:8}，合计 28）；我早前读到 {3:1,4:1,5:26,7:8}（合计 36）是 10:10 前的旧版本，B6 撤回。

结论更新：C1/C2 已被 w1 以"降级为上界 + 条件等式"的方式实质承认；本轮红队新增的攻击重心移到 **C6（f(L,gaps) 不可能精确）**、**A7（416 是换样本不是补洞）**、**C7（负对照与深度失败同源）**，以及 **B7（amendment 与 protocol.json 判据分裂）**。
