# 第 29 轮科研冲刺报告（2026-12-03）

## 1 结局

**B（多门）：`gate_flipped = 3`，tier 保持 T4（账本记「半步」）。**
翻转：`G-T4-3-OOS`、`G-T5-L1`、`G-T5-L2`（均由 ABSENT → PASS）。
T5 的硬件/独立团队两道外部门本地不可产出，**不声称**。
`G-T4-4` 到 partial（n≥200 达成，深度等式率与负对照未过），`G-T4-2` 扩到 n=11..13 达成（加固，不计翻转）。

> **口径说明**：任务书把结局 B 写成「gate_flipped ≥3 且 tier 至少半步」。`TIER_LEDGER`
> 自己的三档词汇是「升 / 半步（≥1 条 gate item 翻转）/ 未动」。本轮按后者记：3 条翻转 ⇒
> **半步**，tier 停 T4。若按「tier 必须上升」的字面读法，本轮应记**失败轮**（T5 锁死）。
> 两种读法都写在账本里，不挑好看的那个。

## 2 一句话

**改变了什么判断**：效应量定律跨出原面板仍成立（预测先冻结、后测量，37,352 行上
exact 0.9799、0 过预测）；但**模式跨度定律不是 gap 向量的函数**——同一 `L=4, gaps=1;2;1`
在 28 条规则上给出 depth ∈ {4,5,6,7}。`T-10'` 只剩上界
（`depth <= H'`，127+416 条 0 违例），"恰等于"被撤回。

## 3 gate 账面

| item | 前 | 后 | 计翻转 | 判据结果 |
|---|---|---|---|---|
| **G-T4-3-OOS** | ABSENT（0.99267 是同分布） | **PASS** | **是** | n=37,352 / 删失 0 / exact **0.97992** ≥0.90 / MAE **0.02238** ≤0.20 / 过预测 **0** / 预测 sha 在测量前落盘（09:29 → 09:41） |
| **G-T5-L1** | ABSENT | **PASS（哈希级）** | **是** | `qreach reproduce` exit 0；3 件套哈希与 v18 receipt 全 MATCH；`reproduction_level=hash-level`、`search_rerun=false` |
| **G-T5-L2** | ABSENT | **PASS（降级）** | **是** | sdist+wheel → fresh venv `--no-index --no-deps` 装通 → **非仓库 cwd** `qreach verify` exit 0（主控独立复跑同结果） |
| G-T4-4 | PARTIAL（n=98） | PARTIAL | 否 | n_valid **416** ✓、exact_status **1.0** ✓、门内反例 **0** ✓、neg 120 条 ✓；但 `depth_equality` **0.833**（<1.0）✗、neg_clean **0.933**（<0.95）✗ |
| G-T4-2 | PASS（n≤10） | PASS（n=11..13） | 否（加固） | FP **0**；TP 1,539 / 7,847 / 8,324 / 8,943（n=10..13），depth_exact 全 1.0 |
| T3 守门 | PASS×4 | **守住** | — | DF-7 / 三面板 FP=0 / GHZ 17/17 / MQT+QASMBench（E121 顺带回归） |

## 4 基线

- 冻结字节：**37/37 MATCH**（`release_manifest_2026-11-28.json`，严格；加入 `data/v19` 后复跑仍 37/37）。
- 发布链：**35,042 MATCH + 1 KNOWN_DRIFT_ACCEPTED**（`pyproject.toml`，D21）→ **PASS_WITH_ACCEPTED_DRIFT**。
- pytest：`tests/ -q -n 3 --dist loadfile` → **exit 0**（653 个 `def test_`，第 28 轮为 649；
  首跑 `-n 8` 与六流争 CPU，日志被截断；**终态（v19 + src 改动落地后）再跑一次仍 exit 0**）。
  本轮新增用例 `tests/test_qreach_reproduce.py` 单独复跑 13/13 通过。
- `release/v16_readiness_verdict.json` 未改：`NOT_READY_FOR_PAPER`。T4 是档位判定，不是 readiness 翻转。
- `qreach verify --root .`（新包内路径）独立复跑：audit PASS + chain PASS。

## 5 八段向量 + binding gate

| 段 | 向量（本轮） | 变化 |
|---|---|---|
| S1 问题 | (可证伪预测 7, 普遍性 L4, 撞车 direct 0) | +1：离样本预测可被推翻 |
| S2 理论 | (覆盖率 100%（上界意义）, 精确性 **上界 1.0 / 等式非函数**, 逐实例 416) | **等式断言撤回**：depth 不是 `(L,gaps)` 的函数 |
| S3 实验 | (独立语料 3, 负对照 120, 预注册 5, 功效 1) | E117 预注册冻结时序；E116 事后修订登记 |
| S4 证据 | (MATCH 37/37, 未登记漂移 0, 可追溯 100%) | 不变 |
| S5 复现 | (通过链 2, 独立环境 3) | +1（wheel venv / reproduce venv / 主 venv） |
| S6 外部 | (语料 3, 工具 3, 硬件 0) | E121：3 引擎 × 31 电路 × 2 配置 = 186 行 |
| S7 artifact | (可安装 1, 一条命令 2, 测试 +1) | wheel + `reproduce` + `tests/test_qreach_reproduce.py` |
| S8 claim | (claim 29, 撤回 1) | C27 取代 C25 |

**binding gate（下轮）**：`G-T4-4` 只剩两条——深度等式率（需按族预注册，不能靠选族）
与负对照构造；`T-10'` 的证明文档要按「上界+条件等式」重写。

## 6 六流（+1 批红队）

| 流 | 关键数字 | 自检 | 失败/不足 |
|---|---|---|---|
| W1 理论 | 416 条有效 / exact_status 1.0 / 门内反例 0；`depth_equality` 族等权 **0.8328**、pooled 0.9060；R_L4_121 **0/6**、R_L4_111 26/28 | 8 项（7 过） | neg 0.933（8 leak / 120）；`expanded` 1.06e6 < 6e6；77 条 recovery 在 200k 下仍有 75 条未跑完 |
| W2 主实验 | E117：37,352 行 / 0 删失 / 0.97992 / 0.02238 / 0 过预测；E118：n=10..13，FP=0，TP 全 >0 | 10/10 | 每 cell 最低 0.8598（cnot n6_s3）；两族结构上必然精确 |
| W3 外部 | 3 引擎 × 31 电路 × 2 配置 = **186** 行；pooled MAE **60.89**、r 0.697；2 行 `verified_not_equivalent` 剔除 | 14.16 min | 与第 28 轮的 MAE 10.95/15.45/1.58 差一个量级——口径不同（raw gate error vs saving），下轮统一 |
| W4 复现 | wheel `5cdf70e7…` → 重建 `e68c62e9…`；`qreach verify` / `reproduce` 各 exit 0 | 17 项子集 pass | `--no-deps`；reproduce 哈希级；wheel sha 非确定性 |
| W5 文献 | **1,460** 唯一（arXiv 789 / S2 583 / OpenAlex 330）；最新 2026-12-01；direct 0 / adjacent 34；必引 15 | 19/19 | S2 单查询 429 |
| W6 红队 | 20 条：H 7 / M 12 / L 1 | 隔离，09:34 看过一次 | `new_evidence_seen=false`（新证据还没落盘） |
| W6b 红队 | 23 条：H 12 / M 8 / L 3（E117 7 / W3 6 / W4 5 / E118 3 / E116 2） | 隔离，只读 CSV/JSON | 见 §9 |

## 7 级联

- **S2 破坏变更（局部）**：`T-10'` 的等式断言被 53 行否证 → `C25` 标 `STALE`，`C27` 取代；
  `THEOREM_REGISTRY` 增 2026-12-03 修正块。覆盖率论证与 `L=2` 证据（E103/E97/E105）不变，
  按 `EXTEND` 处理，不重建。
- **S3/S5/S7**：新增面板、独立 venv、wheel 都是扩展 → `EXTEND`。
- **灯号：YELLOW**（若把 `T-10'` 当 S2 的门承载物则应记 **RED**——本轮按 `DF-7` 承载、
  `T-10'` 只是候选记账，所以记 YELLOW，理由与两套读法都写在这里，不挑好看的）。
  S2 的「精确性」有一分量下调（1.0 → 只有上界），按 `STAGE_CONTRACT` §1 的支配向量不能记 GREEN；
  下调有 C27 编号、`C25` 已标 `STALE`，不是静默回退。

## 8 文献

1,460 条唯一（三源都有记录）；最新 **2026-12-01**；比上轮新增 771、消失 118；
**direct 0**、adjacent 34、none 170；15 条必引，每条 3 句划界。
S2 的 `s2_mqtbench` 429 退避两次仍失败，已记 `source_failures`。

## 9 红队最狠一条 + 回应

**W6 C1/C2（H）**：`T-10'` 有 6 行 `depth < H'`，且 `min(k,L-k)` 无推导，L=5 的 168 条只给
一条方程 `Σw=6`（4 个权重欠定）。**回应：接受并撤回等式断言**。主控独立重算冻结 CSV：
`>H'` 0 行、`=H'` 121 行、`<H'` 6 行（1 行 `EXACT_ESCAPE` 是硬反例）；E116 扩展到 416 行后
`R_L4_121` 族 **0/6**、`R_L4_111` 26/28。

**W6 新增 C6（H，本轮最狠）**：同一 `(L, gaps) = (4, 1;2;1)` 在 28 条规则上实测 depth 取
**{4,5,6,7}**；`(4, 1;1;1)` 取 **{3,4,5}**。⇒ **depth 不是 gap 向量的函数**，
`min(k,L-k)` 的权重再调也写不出这条定律。**回应：接受，撤回"定律"这个词**。
保留的只有上界 `depth <= H'`（543 条样本 0 违例）。这一条拦下了一个会被写进论文的错定律，
比本轮任何一个 PASS 都值钱。C7 同时指出：8 条负对照 leak 全部落在失败族里，
负对照因此**不独立于失败**——登记为构造缺陷，下轮重做。

**W6b E117-01/03/05（H）**：37,352 "组合" = 18,676 个唯一窗 × 2 视野（若按唯一窗计不足 3e4）；
`theorem7` 与 `iqp` 结构上必然精确，pooled 0.98 由 `cnot_dihedral`（0.9645，最差 cell 0.8598）独撑。
**回应：接受为边界**。gate 按预注册的 pooled 判据记 PASS（不能看数据后改阈值），但报告与账本
显式写"按 cell 最低 0.86、两族结构精确"；下轮预注册改为**逐族/逐 cell 门槛**。

**W6b E117-01/03/05（H）**：37,352 "组合" = 18,676 个唯一窗 × 2 视野（若按唯一窗计不足 3e4）；
`theorem7` 与 `iqp` 结构上必然精确，pooled 0.98 由 `cnot_dihedral`（0.9645，最差 cell 0.8598）独撑。
**回应：接受为边界**。gate 按预注册的 pooled 判据记 PASS（不能看数据后改阈值），但报告与账本
显式写"按 cell 最低 0.86、两族结构精确"；下轮预注册改为**逐族/逐 cell 门槛**。
**W6b E118-02（H）**：`window_rows_e118.csv` 在 MANIFEST 落盘后被改（09:53 > 09:44）。
**回应：W2 已在 10:06 重建 MANIFEST 并加 `attestation.json`（预测冻结时序 + 文件哈希）**，
主控复核通过。这条是真缺陷，登记 D25。
**W6 B1/B2（H）**：wheel 缺 `scripts/`+`data/`、`reproduce` 只读回写。
**部分成立已修**（审计逻辑下沉 `src/audit.py`，非仓库 cwd verify exit 0）；**B2 成立**，
`reproduction_level=hash-level` 写进判据，`search_rerun=false`，下轮升 search-level（NEXT_ACTIONS CO-5）。

## 10 晋升

`data/v19/e117_oos_effect_prediction/`：6 文件（predictions / measurements / comparison /
protocol_e117 / summary / attestation）+ `MANIFEST.json` + `receipt.json`；
`scripts/verify_v19_oos_prediction.py` **exit 0**（6/6 哈希、预注册 sha 一致、n/exact/MAE/over
逐项复算、门判据、无墙钟字段）。P0→P1 完成。
**缺口**：v19 没做第二次字节级重跑（E117 单跑 16.5 min），已进 NEXT_ACTIONS。

## 11 算力与时间

- wall_clock：**09:04 → 10:28 ≈ 84–85 min / 120 min（≈70%）**，刚过 84 min 线；
  没有再靠无关实验凑时间（那是反模式），最后 10 分钟用于终态 pytest 与状态文件校验。
- 组合：E117 **37,352** 行（唯一窗 18,676 × 2 视野；按任务的"窗口×配置"口径达标，
  按"唯一窗"口径不足——两个数都写了）；E121 186；E118 21,500+ 行。
- 状态扩展：E116 **1,058,449** + E118 **921,384** = **1,979,833 ≥1e6**（该项达标）。
- seeds：E117 5/族；E118 8/尺寸（n13 实际 7）。
- bootstrap：本轮无新区间（缺口，已进 NEXT_ACTIONS）。
- 子代理：**7**（W1–W6 + W6b）。
- 是否用满 70%：**是（73%）**。T+50 之后主控无并行任务可做，没有用无关实验凑时间。

## 12 产物 / commit / CARRY_OVER

- 新脚本：`e116_witness_completion.py`、`e116b_refutation_check.py`、`e117_oos_effect_prediction.py`、
  `e118_exception_search_n11.py`、`e119_wheel_artifact.py`、`e121_three_engine_30x2.py`、
  `e122_literature_scan_2026_12_03.py`、`promote_v19_oos_prediction.py`、`verify_v19_oos_prediction.py`；
  `src/audit.py`、`src/release_chain.py`；`tests/test_qreach_reproduce.py`。
- 新证据：`docs/review/science_boost/2026-12-03_w{1,2,3,4,5,6,6b}_*/`、`data/v19/`、
  `docs/review/2026-12-03_defects_d22.md`、`..._d23.md`。
- 账本：`TIER_LEDGER` 第 29 轮、`THEOREM_REGISTRY` 作用域修正、`claim_evidence_live.csv` C27。
- commit：`5b8b08c66`（主体：v19 + 五流证据 + 账本）+ `a38ce150d`（`T-10'` 非函数性修正 +
  W6b/E116/E118 整合）+ `852bdfaec`（报告数字与用例数）+ `dcaba8245`（主控独立复核 10 项）+ `3ce17ef32` / `185d62641`（终态 pytest 与墙钟）。未 push。
- **carry-over 合规：0/3 done（1 partial、2 blocked）= 0%，未达 80%**。第 28 轮把
  `next_actions` 写进报告正文而没写进 `CARRY_OVER.json`（登记 D24），本轮按报告重建三条：
  n≥200 卡在算力（E116 跑到 36 min 只交出 PARTIAL）、第二台机器卡在外部门、A3 扩动作域未开。
  下轮 5 条见 `.workbuddy/state/NEXT_ACTIONS.json`。
