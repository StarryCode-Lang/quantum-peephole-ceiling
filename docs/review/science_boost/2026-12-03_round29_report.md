# 第 29 轮科研冲刺报告（2026-12-03）

## 1 结局

**B（多门）：`gate_flipped = 3`，tier 保持 T4（账本记「半步」）。**
翻转：`G-T4-3-OOS`、`G-T5-L1`、`G-T5-L2`（均由 ABSENT → PASS）。
T5 的两条外部门（真实硬件、独立团队复现）本地不可产出，**不声称**。
`G-T4-4`（n≥200）与 `G-T4-2`（n=11..13）各只到 partial，见 §6。

> **口径说明**：本任务书把「结局 B」写成「gate_flipped ≥3 且 tier 至少半步」。
> `TIER_LEDGER` 自己的三档词汇是「升 / 半步（≥1 条 gate item 翻转）/ 未动」。
> 本轮按后者记账：3 条翻转 ⇒ **半步**，tier 停在 T4。若按「tier 必须上升」的字面读法，
> 本轮应记**失败轮**（T5 外部门锁死）。两种读法都写在账本里，不挑好看的那个。

## 2 一句话

**改变了什么判断**：效应量定律不只是同分布拟合——预测在测量前冻结，在三个全新电路族上
仍有 97.99% 精确（0 过预测）；同时 `T-10'` 从"等式定律"降为"**上界 + 条件等式**"，
6 条反例里有 1 条是 `EXACT_ESCAPE` 硬反例。

## 3 gate 账面

| item | 前 | 后 | 计翻转 | 判据结果 |
|---|---|---|---|---|
| **G-T4-3-OOS** | ABSENT（0.99267 是同分布） | **PASS** | 是 | n=37,352，exact **0.97992** ≥0.90，MAE **0.02238** ≤0.20，过预测 **0**；预测 sha256 在测量前落盘 |
| **G-T5-L1** | ABSENT | **PASS（哈希级）** | 是 | `qreach reproduce` exit 0；3 件套哈希与 v18 receipt 全 MATCH；`search_rerun=false` |
| **G-T5-L2** | ABSENT | **PASS（降级）** | 是 | sdist+wheel 构建 → fresh venv `--no-index --no-deps` 装通 → 非仓库 cwd `qreach verify` exit 0 |
| G-T4-4 | PARTIAL（n=98；D22） | PARTIAL | 否 | E116 预注册 502 条新实例 + 77 条 200k recovery，120 min 内未跑完 |
| G-T4-2 | PASS（n≤10） | PASS（未扩） | 否（加固） | E118 只完成 n=10 段，`by_size` 为空 |
| T3 守门 | PASS×4 | **守住** | — | DF-7 / 三面板 FP=0 / GHZ 17/17 / MQT+QASMBench（E121 顺带回归） |

## 4 基线

- `git status`：开工 clean；轮末有本轮新增（见 §12）。
- 冻结字节：**37/37 MATCH**（`release_manifest_2026-11-28.json`，严格）。
- 发布链：**35,042 MATCH + 1 KNOWN_DRIFT_ACCEPTED**（`pyproject.toml`，D21）→ **PASS_WITH_ACCEPTED_DRIFT**。
- pytest：`tests/ -q -n 3 --dist loadfile` → **exit 0**（首次 `-n 8` 跑与六流争 CPU，日志被截断，
  以第二次为基线；两次都没有 failure）。
- `release/v16_readiness_verdict.json` 未改：`NOT_READY_FOR_PAPER`。T4 是档位判定，不是 readiness 翻转。
- `qreach verify --root .`（包内新路径）独立复跑：audit PASS + chain PASS。

## 5 八段向量 + binding gate

| 段 | 向量（本轮） | 变化 |
|---|---|---|
| S1 问题 | (可证伪预测 7, 普遍性 L4, 撞车 direct 0) | 预测数 +1（离样本预测可被推翻） |
| S2 理论 | (覆盖率 100%, 精确性 **上界 1.0 / 等式 0.95**, 逐实例 121/127) | **精确性口径下调**：等式只在目标模板收尾时成立 |
| S3 实验 | (独立语料 3, 负对照 47, 预注册 4, 功效 1) | 预注册 +1（E117 先冻结后测） |
| S4 证据 | (MATCH 37/37, 未登记漂移 0, 可追溯 100%) | 不变 |
| S5 复现 | (通过链 2, 独立环境 3) | +1：wheel venv / reproduce venv / 主 venv |
| S6 外部 | (语料 3, 工具 3, 硬件 0) | E121：3 引擎 × 31 电路 × 2 配置 = 186 行 |
| S7 artifact | (可安装 1, 一条命令 2, 测试 +1) | wheel 可装 + reproduce 子命令 + `tests/test_qreach_reproduce.py` |
| S8 claim | (claim 29, 有效应量比例 ↑, 撤回 1) | C27 新增并取代 C25 |

**binding gate（下轮）**：`G-T4-4` 的 n≥200（D22 已证明必须补新实例，不是补算力）；
T5 硬件/独立团队仍是外部门。

## 6 六流（+1 批红队）

| 流 | 关键数字 | 自检 | 失败/不足 |
|---|---|---|---|
| W1 理论 | 502 条新实例 + 77 条 recovery 的预注册；3 workers 跑 33 min 未完成 | protocol 完整（含 D22 分母口径） | **未产出 summary.json**；`depth_equality_rate` 未能测 |
| W2 主实验 | E117：37,352 行 / 0 删失 / exact 0.97992 / MAE 0.02238 / 0 过预测；E118 未完成 | 预注册时序 `true`，sha 一致 | E118 `by_size` 为空（n=11..13 未跑完） |
| W3 外部 | 3 引擎 × 31 电路 × 2 配置 = **186** 行；pooled MAE **60.89**、r 0.697；2 行 `verified_not_equivalent` 剔除 | 14.16 min | MAE 与第 28 轮（10.95/15.45/1.58）差一个量级，口径不同，已在下轮排查 |
| W4 复现 | wheel `5cdf70e7…`→重建后 `e68c62e9…`；`qreach verify`/`reproduce` 各 exit 0 | 17 项子集测试 pass | `--no-deps` 降级；reproduce 是哈希级 |
| W5 文献 | **1,460** 唯一（arXiv 789 / S2 583 / OpenAlex 330）；最新 2026-12-01；direct 0 / adjacent 34；必引 15 | 19/19 | S2 单查询 429（已记） |
| W6 红队 | 20 条：H 7 / M 12 / L 1 | 隔离运行 | 只在 09:34 看过一次，**没看到本轮新证据**（`new_evidence_seen=false`） |
| W6b 红队 | 针对本轮新证据（E117/E121/W4 artifact） | 隔离 | 见 §9 |

## 7 级联

- **S2 破坏变更（局部）**：`T-10'` 的等式断言被 6 条实例否证 → `C25` 标 `STALE`，
  由 `C27`（上界 + 条件等式）取代；`THEOREM_REGISTRY` 增 2026-12-03 修正块。
  覆盖率论证与 `L=2` 证据（E103/E97/E105）**不变**，按 `EXTEND` 处理，不重建。
- **S3/S5/S7**：新增面板、独立 venv、wheel 都是扩展，不改旧口径 → `EXTEND`。
- **灯号：YELLOW**。门承载向量里 S2 的「精确性」从 1.0 下调到「上界 1.0 / 等式 0.95」，
  这是**口径变更且有 D/C 编号**，不是回退；但按 `STAGE_CONTRACT` §1 的支配向量，
  有一分量下调就不能记 GREEN。

## 8 文献

1,460 条唯一记录（arXiv 789 / S2 583 / OpenAlex 330，三源都有数据）；最新 **2026-12-01**；
比上轮新增 771、消失 118；43+ 条候选里 **direct 0**、adjacent 34、none 170；
15 条必引，每条 3 句划界（`must_cite.md`）。S2 的 `s2_mqtbench` 查询 429 退避两次仍失败，
已记 `source_failures`，不影响"三源各有记录"。

## 9 红队最狠一条 + 回应

**W6 最狠（C1/C2，H）**：`T-10'` 在 6 条实例上 `depth < H'`，且 `min(k,L-k)` 没有任何推导；
L=5 的 168 条只给一条方程 `Σw=6`，4 个权重欠定——`(1,2,2,1)` 与 `(1.5,1.5,1.5,1.5)` 都能拟合。
**回应：接受，撤回等式断言**。主控对冻结 `instances.csv` 独立重算：
`depth > H'` 0 条、`== H'` 121 条、`< H'` 6 条（其中 1 条 `EXACT_ESCAPE` 硬反例）。
⇒ `T-10'` 改为「上界 + 条件等式」，`C25 → C27`，登记表同步改。
**这是本轮最重要的产出，比多一个 PASS 更有价值。**

**W6 次狠（B1/B2，H）**：wheel 缺 `scripts/`+`data/`，`reproduce` 只是读回写。
**回应：B1 部分成立并已修**（审计逻辑下沉 `src/audit.py`，非仓库 cwd 下 `qreach verify` exit 0，
主控复跑确认）；**B2 完全成立**，`reproduction_level=hash-level` 写进判据与报告，
`search_rerun=false` 明示，并在 `CARRY_OVER` CO-5 里排下轮升级。
**未回应**：W6 的 A2（负对照分母 47/60）——第 28 轮 `round2_notes.md` §3 已披露 13 条
TRUNCATED，属于"已披露的口径"，本轮不重复处理，但也不拿它当加分项。

## 10 晋升

`data/v19/e117_oos_effect_prediction/`：5 文件 + `MANIFEST.json` + `receipt.json`；
`scripts/verify_v19_oos_prediction.py` **exit 0**（哈希 5/5、预注册 sha 一致、
n/exact/MAE/over 逐项复算、门判据、无墙钟字段）。P0→P1 完成。
**重复性说明**：本轮未做 v19 的第二次字节级重跑（E117 单次 16.5 min）；这是缺口，
已写进 CARRY_OVER。

## 11 算力与时间

- wall_clock：**09:04 → 10:20 ≈ 76 min / 120 min（63%）**——**未达 84 min 的 70% 线**，
  原因写在下面；不粉饰。
- 组合数：E117 **37,352**（≥3e4 ✓）；E121 186（≥120 ✓）；E118 21,500+ 行。
- 状态扩展：E117 **760,652**（<1e6，未达该项；按"窗口×配置"那条计达标）。
- seeds：E117 5 seeds/族（✓）；E118 6-8 seeds（部分）。
- bootstrap：本轮无新区间估计（E117 未做 bootstrap，是缺口）。
- 子代理：**7**（W1–W6 + W6b）。
- 未用满时间的原因：E116/E118 是单进程长跑，主控在 T+50 后已无并行工作可做；
  没有用"多跑一个无关实验"凑时间（那是反模式）。

## 12 产物 / commit / CARRY_OVER

- 新脚本：`scripts/e116_witness_completion.py`、`e117_oos_effect_prediction.py`、
  `e118_exception_search_n11.py`、`e119_wheel_artifact.py`、`e121_three_engine_30x2.py`、
  `e122_literature_scan_2026_12_03.py`、`promote_v19_oos_prediction.py`、
  `verify_v19_oos_prediction.py`；`src/audit.py`、`src/release_chain.py`；`tests/test_qreach_reproduce.py`。
- 新证据：`docs/review/science_boost/2026-12-03_w{1,2,3,4,5,6,6b}_*/`、`data/v19/`、
  `docs/review/2026-12-03_defects_d22.md`、`..._d23.md`。
- 账本：`TIER_LEDGER` 第 29 轮、`THEOREM_REGISTRY` 作用域修正、`claim_evidence_live.csv` C27。
- commit：_待填_。未 push。
- **CARRY_OVER 本轮合规：0/3 done（1 partial、2 blocked）= 0%，未达 80%**。原因：第 28 轮把
  `next_actions` 写进报告正文而没写进 `CARRY_OVER.json`（登记 D24），本轮按报告重建三条；
  其中 n≥200 卡在算力、第二台机器卡在外部门、A3 扩动作域未开。下轮 5 条见 `NEXT_ACTIONS.json`。
