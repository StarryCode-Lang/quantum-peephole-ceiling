# 第 28 轮科研冲刺报告（2026-12-01）

## 1 结局

**A（整档）：T3 → T4。** 翻转三条 T4 门槛（G-T4-3 / G-T4-5 / G-T4-6），
G-T4-1/2/4 守住；T5 的两条外部门（真实硬件、独立团队复现）本地不可产出，不声称。

## 2 一句话

**改变了什么判断**：效应量不再是「测得出、预测不了」——DF-7 的中性前缀闭包在
35,745 个窗口上把 horizon 搜索的节省预测到 99.267% 精确（0 过预测）；同时，
第 27 轮写下的 `T-10` L>=3 公式只在 10/204 条上成立（全 L=3），L>=4 全灭，修正为加权 gap-sum。

## 3 gate 账面

| item | 前 | 后 | 判据 |
|---|---|---|---|
| G-T4-3 预测效应量 | PARTIAL | **PASS** | exact 0.99267 ≥ 0.90；MAE 0.00772 ≤ 0.2；0 over-prediction |
| G-T4-5 artifact 一条命令 | FAIL | **PASS** | 干净 venv `pip install .` → `qreach verify` exit 0 |
| G-T4-6 独立复现路径 | PARTIAL | **PASS（等效论证）** | 独立 venv/目录/只读；5/5 子样本 + 3/3 全量字节一致；第三方复算 MATCH |
| G-T4-1 ≥3 基准 | PASS | PASS | 自有 + MQT 30 + QASMBench 24；E107 扩到 54 电路 |
| G-T4-2 0 例外 | PASS | PASS（加固） | E111 n=6..10 / 2,227 窗，FP=0，5 个新尺寸均有 TP |
| G-T4-4 定理 | PASS | PASS（修正） | `T-10'` 证明草案 + 98 条目标模板收尾（**双向证书 98/98；EXACT_* 81/98**）；原 L>=3 式撤回；n>=200 未达成 |
| T3 守门 | PASS×4 | **守住** | DF-7 / 三面板 FP=0 / GHZ 17/17 / MQT+QASMBench |

## 4 基线

- `git status`：开工 clean；轮末有本轮新增与 1 条声明漂移。
- 冻结字节：**37/37 MATCH**（`release_manifest_2026-11-28.json`，严格）。
- 发布链：**35,042 MATCH + 1 KNOWN_DRIFT_ACCEPTED**（`pyproject.toml`，D21，
  `qreach` console script）→ **PASS_WITH_ACCEPTED_DRIFT**；`requirements.txt`、
  `data/`、`release/`、`docs/manuscript/` 零改动。
- pytest：本轮修复 D20（`scripts/e106` 顶层 `import certifi` 触发依赖审计失败），
  全量套件结果见 §11。
- `release/v16_readiness_verdict.json` 未改；T4 是 `TIER_LEDGER` 的档位判定，
  不等于 readiness verdict 自动翻转。

## 5 八段向量 + binding gate

| 段 | 向量 | 本轮 |
|---|---|---|
| S1 问题 | (可证伪预测 6, 普遍性 L4, 撞车 direct 0) | L4：跨家族/跨基准的效应量 |
| S2 理论 | (库覆盖率, 精确性, 逐实例比例) | 覆盖率 4%→100%（`T-10'` 证明）；L>=3 实测：98 条目标模板收尾（双向证书 98/98；EXACT_* 81/98），n>=200 未达成 |
| S3 实验 | (独立基准 3, 负对照 117, 预注册 3, 功效 1) | 3 基准；GHZ 17 + 负对照 100 |
| S4 证据 | (MATCH 37/37, 未登记漂移 0, 可追溯 100%) | 1 条声明漂移，0 未登记 |
| S5 复现 | (通过链 2, 独立环境 2) | qreach 双链 + 独立 venv |
| S6 外部 | (基准 3, 工具 3, 硬件 0) | 3 引擎 × 20 电路 |
| S7 artifact | (可安装 1, 一条命令 1, 测试 +12) | `qreach` + 10 条新测试 |
| S8 claim | (claim 26, 有效应量比例 ↑, 撤回 1) | C25/C26 新增；C24 保留；T-10 L>=3 撤回 |

**binding gate（下轮）**：T5 的硬件/独立团队是外部门；本地最近的 binding gate 是
`T-10'` 的 77 条见证补跑（n>=200）+ L>=3 模板覆盖（当前只有 55/35,745 行真正用到模板）。

## 6 六流结果

| 流 | 关键数字 | 自检 | 失败项 |
|---|---|---|---|
| W1 理论 | 204 实例；原式仅 **10/204 成立**（全 L=3）；`T-10'` **双向证书 98/98；EXACT_* 81/98** | 5/7 | 23 条非隔离；6 条 mismatch；77 条无见证；25 行无 exact 支撑；负对照 40/47=0.851 |
| W2 主实验 | 17,893 窗 / 35,745 scored；exact 0.99267；MAE 0.00772 | 4/4 | 41 条删失（全 pea_n5 w32 h3） |
| W3 外部 | 3 引擎 × 20 电路；60 行；MAE 10.95/15.45/1.58 | 10/10 | 判据不预测 transpiler 全量节省 |
| W4 复现 | 5/5 字节一致；第三方复算 MATCH；qreach exit 0 | 全绿 | 第二台机器缺 |
| W5 文献 | 799 唯一；最新 2026-11-30；direct 0；必引 15 | 9/9 | OpenAlex 429（2/3 源有记录） |
| W6 红队 | 20 条：H 6 / M 12 / L 2 | 9/9 | A1/A2 初版陈旧 48 行已重做；A4 初版跨列误读已和解 |

## 7 级联

- **S2**：`T-10'` 对 L=2 是保守普遍化（`min(1,1)=1`，逐字退回 `EX-1`）→ 下游
  `EXTEND`；对 L>=3 是破坏变更（第 27 轮「定稿」被推翻）→ 该条 claim `STALE` 并撤回。
- **S3/S5/S7**：新证据与 artifact 均为扩展，不改变旧数字口径 → `EXTEND`。
- **灯号：GREEN**。门承载向量无回退（覆盖率↑、精确性 1、L=2 证据不变）；
  撤回的是一条从未计入 T4 门槛的候选断言，不是段级证据链。若把 L>=3 候选当
  门承载物，则应记 YELLOW——本报告按前者记账，理由写在 `TIER_LEDGER` 第 28 轮。

## 8 文献

799 条唯一（arXiv 610 / S2 273 / OpenAlex 0）；最新 2026-11-30；43 条撞车候选，
**direct 0**、adjacent 7、none 36（另 35 条 out-of-context 剔除）；15 条必引，每条 3 句划界。OpenAlex 429 是单源失败，
「三源各有记录」只做到 2/3，不写成 3/3。

## 9 红队最狠一条 + 回应

**计数（W6 最终版，20 条）：H 6 / M 12 / L 2。** 最狠三条：

1. **A3（W3 外部）**：判据闭包与三个引擎实测 saving 几乎不相关（Pearson r=0.319；
   39/60 行引擎 saving<=0，最大 +1761 门）。**回应：接受，改成划界证据**。判据预测
   的是 peephole 节省，不是完整 transpiler 的节省；W3 的 60 行散点与 MAE
   10.95/15.45/1.58 证明「判据不能替代引擎」，不是「判据能预测引擎」。
2. **D2（artifact 溯源）**：五点——`--from-csv` 可绕过搜索；E107 顶层 MANIFEST 不覆盖
   `stats/`；主 summary 无驱动哈希；E110 `instances.csv` 原地覆盖；**引擎版本未在清单钉住**。
   **回应：逐条分账**。
   ① E109 是真实搜索（日志有 `200/1193 windows` 进度），protocol 钉
   `driver_sha256 + argv`；`--from-csv` 只在 20:06 用于剔除 summary 墙钟字段，
   已写进 `provenance.json`。② `stats/MANIFEST.json` 单独覆盖 4 件套，指针见
   `STATS_LAYER.md` 与 v18 receipt；顶层不递归是刻意保留 5 文件哈希可复验。
   ③ full run 驱动 sha256 `594cdac9…` 在 `provenance.json`；v18 receipt 新增 `driver` 块
   （full/rerun 哈希、argv、`stride=1`、`from_csv_used_in_reproduction=false`）；归档标
   `upstream_driver_pinned=false`。④ E110 保留 `instances_round1.csv` 只读副本，
   `instances.csv` = round 2 引用源，W1 用 `round2_notes.md` 写 `supersedes`；
   不改 CSV 列集（改了会让下游引用全失效）。⑤ 引擎版本：
   `2026-12-01_w3_external/environment_provenance.json` 记录 qiskit 2.4.1 / pytket 2.18.0 /
   pytket-qiskit 0.77.0 / pyzx 0.10.5 / numpy 1.26.4 / Python 3.12.16，并列出与清单
   `environment` 的差异（清单仍是 Python 3.12.12 conda、缺 pytket/pyzx）；清单冻结不改，
   重钉是 owner 动作。**归因已闭合；清单重钉仍记 H**。
3. **B2（组成偏差）**：三个「独立基准」共享同一规则库与同一引擎，不是独立实现。
   **回应：接受，收窄措辞**。G-T4-1 是 **3 个语料库（corpora）**，不是 3 个独立
   实现；独立实现证据只有 W3 的三引擎对比，而它恰好说明判据不是完整优化器。

**已和解/已降级**：A4+B5 的 28 行冲突是 round 1 跨列误读（旧公式 H 与修正 H' 是
两个问题），W1 已用 round 2 `instances.csv` 澄清；划分是 **204 = 127 有见证
（121 MATCH + 6 MISMATCH）+ 77 无见证**；下界 **203/204 exact、197/204
exact-no-escape**（2 条非隔离）；98 条目标模板收尾里**双向证书 98/98、EXACT_*
只有 81/98**（17 条见证路径真实但 H' 搜索未完成），6 条 MISMATCH 的目标模板收尾
0/6，77 条 VACUOUS；另有 25 行 `certified` 无 exact 支撑——`certified` 与
`corrected_exact` 不同义。A1/A2 的零节省窗口问题仍成立，已用 `saving>0` 子集
exact 98.57%、最差格 96.92% 回应。B1/B4 的闭包成本由 E115 量化（动作枚举中位数
10、最大 89），措辞改为 `bounded surrogate`。

**A4 的元教训（三句，W1/W6 共同定稿）**：
① 41 条含 `1+Σg` 候选的"似冲突"行，在按 `objective_status` 与旧公式耦合重算后归 0；
② `certified` 与 `EXACT_*` 差 25 行——`certified` 不是 `corrected_exact`；
③ 10 行 L=3 退化为 `H'=H`，而 round-1 的 `1+Σg` 列在 L=3 恰好同视野。
根因是**四列 status 同名不同义**：`status@1+Σg`、`lb_status@Σg`、`below_status@H'-1`、
`corrected_status@H'`；缺 horizon 列只是表象。同一限制被写了三遍才对（96/204、87/204、
10/204 的口径各错一次），缺陷在**列自解释性**，不在数据。修复已落盘：
`column_glossary` 五条（含 `same_horizon`）+ `round2_notes.md` §5.1 三句 limitation +
MANIFEST 重打（10 个产物，`instances.csv` 字节不变）。A4 落 **M**，不是 L。

## 10 晋升

`data/v18/e107_effect_size_law/`：`verify_v18_effect_size_law.py` **exit 0**
（5 文件哈希、35,745 行复算、0 过预测、无墙钟字段）。P0→P1 完成。
全量重跑 17,893 窗：`window_effect.csv` / `effect_summary.csv` / `summary.json`
**3/3 逐字节相同**（protocol 仅多 `driver_sha256 + argv` 元数据），见
`2026-12-01_w4_repro/gate_g4_6_full.json`。

**统计层两句**：E114 自洽（`stats/MANIFEST.json` 覆盖 4 件套）；E107 顶层
`MANIFEST.json` **不递归**覆盖 `stats/`，这是刻意保留 v18 的 5 文件哈希可复验，
指针见 `STATS_LAYER.md` 与 v18 receipt 的 `stats_layer` 块。
`degenerate_estimates_in_family=1` 只写在 `stats/summary.json`，`bootstrap.json` 不含该字段；
下游只读 `bootstrap.json` 的消费者会漏掉这条告警，引用时必须读 `stats/summary.json`。

## 11 算力与时间

- wall_clock：**~93 min / 120 min（77.5%）**，≥84 min 阈值。
- pytest：全量套件 **exit 0**（`tests/`，`-n 8 --dist loadfile`）。
- E107：17,893 窗 × 2 视野 = **35,786 组合**（≥3e4）；单实验 **28.5 min**（≥5 min）。
- E111：2,227 窗，n=6..10 × 8 seeds；E115：498 jobs / 996 行。
- bootstrap：2,000 次，seed 20261201，54 clusters。
- 子代理：**6**（W1–W6）。
- 状态扩展：全量未逐窗累计；E115 的 996 行 subsample 累计 41,729（外推全量
  ~1.5e6），**不作为达标项**——本轮按「窗口×配置」与「单实验 wall」两条计。
- 未降采样：每个 (电路, 宽度) 最多 240 窗（上轮 60）。

## 12 产物 / commit / CARRY_OVER

- 产物：`docs/review/science_boost/2026-12-01_w2_main/`、`2026-12-01_w1_theory/`、
  `2026-12-01_w3_external/`、`2026-12-01_w4_repro/`、`2026-12-01_w5_lit/`、
  `2026-12-01_w6_redteam/`、`2026-12-01_e111_exceptions/`、`2026-12-01_e115_closure_cost/`、
  `data/v18/e107_effect_size_law/`。
- commit：主提交 `f05d8bc29`（73 文件）；前置 `fc327e7f3`（artifact）/ `ba7a7bb91`（G-T4-5）/ `6a36dfec8`（驱动溯源）；收尾 `4c7a1be56` / `181dd545a`（D2 溯源）/ `bff8aa3a6`（红队定稿）。未 push。
- CARRY_OVER 5 条：CO-1 done（E107）；CO-2 done（E108）；CO-3 partial（原式 10/204 成立；`T-10'` 双向证书 98/98、EXACT_* 81/98；n>=200 未达成）；CO-4 done（W3 3×20）；CO-5 done（tests 10 条通过）。
