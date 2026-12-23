# 第 32 轮科研冲刺报告（2026-12-23）

**起始 commit** `1f11a8610` · **起始档位 T4** · **结局 A：科学推进** · `gate_flipped = 0`、降级 0、新登记 **`C30`**

---

## 1 结局与判断变化

**旧判断**：第 31 轮确认引擎 `_commutes` 是语义交换的严格真子集（v18 239/14,647 对误拒；v19 533/5,059 对误拒）。
但「把交换关系换成矩阵语义后，`C26-OOS` 的效应量定律是否仍成立」**未测**：W6 的 0.7174 只是受影响窗样本上的
冻结预测×语义真值，投影 ~0.888；语义预测从未重算。

**新判断**：
1. **语义移动集下定律仍过 E117 的 ≥0.90 门**（E132，预注册 960 窗 / 1,920 行，设计加权）：
   预注册 exact-only 预测器 × 语义真值 **0.940437**（W6 独立 CI [0.927228, 0.952676]）；
   D1 phase 匹配预测器 × 语义真值 **0.979792**（CI [0.972033, 0.987102]；未加权 0.981771）。
2. **冻结（语法）预测 × 语义真值掉到 0.893720**（CI [0.873645, 0.911751]；未加权 0.905208），CI 跨 0.90 ⇒
   **inconclusive**：已发表 0.97992 **只在语法真值下成立**，不得写「语义真值下不变」。
3. **语义真值抬高 measured saving**：v19 样本加权 **8.79%** 行（CI [7.01%, 10.71%]；150/1,920 未加权）
   变大、**全部增大 0 减小**，只在 `cnot_dihedral`（15.62% 行），均值 1.537→1.6484（+7.25%）。
   v18 **全量普查**（2,264 窗 / 4,528 行）：**84 行（1.855%）best 更低**（总增益 155 门：71 行 +2、13 行 +1）、
   **83 行 depth 更低**、反向 **0**、4/16 电路（error_correction 71、basis_trotter 8、fredkin 4、randomcircuit 1）。
   ⇒ 已发表节省表在语义口径下是**逐行下界**，取代第 31 轮 8/280=2.86% 样本估计。

**改变的决策**：① `_commutes` 语义补丁（NB-2）升为**必须修**（memo：实现 0.5 轮 + 重跑 1 轮；预算/截断风险已登记）；
② 所有效应量数字继续带「冻结语法交换关系下」限定词，同时可写「语义移动集 + 语义预测器：0.9798 / 0.9404 过门」；
③ `C28` 撤回「depth = ∞」措辞（见 §2）；④ 9 个 blocked L≥5 窗端到端检验判为**零功效**，不得外推。

---

## 2 决定性证据

| 项 | 值 | 可重跑命令 |
|---|---|---|
| **E132 主终点（`C30`）** | 样本复现 seed 20261223 逐层一致（960/18,676 窗；12 层）；控制 48 行 0 不符；crosscheck 24/24；全部 `EXACT_*`（0 截断） | `.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_main/driver_e132_semantic_oos.py --phase report` |
| **E132 数字** | 预注册 exact-only **0.940437**；D1 phase **0.979792**（CI [0.972033, 0.987102]）；冻结预测×语义真值 **0.893720**（CI [0.873645, 0.911751]）；measured_change **0.087900**（CI [0.070057, 0.107068]）；MAE 0.021313；0 over-prediction（结构恒等，不作证据） | 同上；独立复算 `.workbuddy/state/r32/controller_checks.py` **22/22** |
| **E132 最弱切片** | `cnot_dihedral/w8`（240 行）：exact_sem 0.941667、exactonly 0.8625、冻结×语义真值 0.7625、change 0.183333；`iqp`/`theorem7` 全 1.0 / 0 改变 | 同上 |
| **E134 普查（NB-1）** | 2,264/2,264 受影响窗 / 4,528 行两臂全 `EXACT_*`；best 更低 **84（1.855%，CI [0.030%, 4.785%]）**、depth 更低 83、反向 0；控制 32 窗/64 行 0 不符；总增益 155 门 | `.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w2_census/e134_v18_semantic_census.py report` |
| **E135（NB-4）** | 13 条 TRUNCATED 违例在 H'+1=4（预算 1M）：**1/13 有限深度 4**（I0546）、12/13 无逃逸 ≤4，全 COMPLETE；**违例 13/13 不变**；第 31 轮「depth=∞」为外推，撤回 | `.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w1_theory/e135_truncated_hplus1.py` |
| **NB-3 封存** | `archive:pre-cleanup-2026-12-23/data/v21` 717 实例（L≤4 81 + **L=5 636**）：**173 违例**（18+155）、544 成立、TRUNCATED **0**、负对照 717/717；两次运行 8/8 文件逐字节一致；verifier exit 0/0；破坏输入 exit 1 | `.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w4_repro/run_checks_v21.py` |
| **E133（NB-5）** | 9 窗 18 行两臂一致（EXACT_ESCAPE depth 1，saving 2/3），但 9 窗根级 oracle 语义边 **0**、臂动作集相同 ⇒ **零功效** | `.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w3_external/e133_blocked_l5_depth.py` |

---

## 3 证据边界

- **W6 独立红队（子代理，只读复核）H1/M2 均成立并被采纳**：
  ① **H1**：主终点预测器 D1 是在 09:17:29 测量之后 09:19:36 重算的；原 `prediction_lock.json` 的
  “before any semantic measurement” 为假；驱动 hash 冻结版（`94b87e…`）未另存。**接受**：已写 `DEVIATIONS.md`、重写 lock 为双记录、
  双报两个预测器；**缓解**：预注册 exact-only 预测器 0.940437 也 ≥0.90，判定方向不翻转。
  无法证明「修正前未读 exact 率」——记为审计限制。
  ② **H2**：phase 预测匹配真值 0.9798 依赖接受「相差全局相位」的交换（`x ↔ rz(±π)`；项目全局相位契约下 sound，
  但是扩大的移动关系）；68 行 `cnot_dihedral` 贡献 gap；预测与真值共享 `semantic_oracle`（24 行 crosscheck 只验实现一致）。
  **接受**：不得写「已发表 0.97992 在语义真值下不变」。
  ③ **H3**：E133 零功效（根级语义边 0、深度 1 为最小可能）⇒ 不得写「端到端无影响」。已改 notes。
  ④ E134 `saving_increase_total=84` 实为行数 → 已修为 `saving_gain_total=155`。
- **被证伪/撤回**：`C28` 的「13 条违例 depth = ∞」措辞；「C26-OOS 的 0.97992 语义真值下仍成立」（inconclusive）；
  E133 作为语义缺口检验的效力。
- **未决**：D1 审计顺序不可证；v19 仅 960 窗样本非普查；`DF-7` 判据本体在语义关系下未重跑。
- **只在声明范围内成立**：`C26` 的 0.97992 为语法口径；`C30` 的三个率限 12 层 × 60 电路 × horizon 2/3 的 v19 样本，
  改变只限 `cnot_dihedral`；`T-10''` 只在冻结库 + 冻结引擎。

---

## 4 账面变化

| # | ID | 开工 | 收工 | 翻转 | 关键数字 |
|---|---|---|---|---|---|
| 1 | G-T4-3 | PASS | **PASS（加固）** | 否 | 语义移动集下 0.9798（phase）/ 0.9404（预注册）过 0.90；冻结×语义 0.8937 inconclusive；`C30` 登记 P0，`C26`/`C29` 加注 |
| 2 | G-T4-3-OOS-CELL | PASS | PASS（加固） | 否 | 最弱切片 `cnot/w8` 0.941667 ≥0.90；`iqp`/`theorem7` 全 1.0 |
| 3 | G-T4-4 | FAIL | **FAIL** | 否 | 前提证伪记录不变；证据层 v21 补齐 L=5，717 实例 173 违例 0 截断 → 本机 P1；`C28` 措辞更正 |
| 4 | G-T4-4-NEG | FAIL | FAIL | 否 | 未动（负对照 0.9969；v21 负对照 717/717 恢复） |

**`gate_flipped = 0`，降级 0，新主张 `C30`；档位 T4 → T4（`TIER_LEDGER` 记「未动（科学推进）」）。**
**S1–S8**：S1 `EXTEND` · S2 `EXTEND` · S3 `EXTEND` · S4 `YELLOW`（D1/D3 审计更正）· S5 `GREEN` ·
S6 `EXTEND`（v19 越样本面板语义复测）· S7 `YELLOW`（`src` 未改，仅 memo）· S8 `YELLOW`（C30 P0）。
**`STALE` 依赖：无**（无主张撤回；措辞更正已登记）。T3 守门 4/4 守住。正式 readiness 仍 `NOT_READY_FOR_PAPER`。

---

## 5 六流与交付

- **W1 理论**：NB-4/E135（13 条 H'+1：1 有限深度 4、12 无逃逸 ≤4）＋ NB-2 decision memo（`_commutes` 语义补丁成本/风险）。
- **W2 主实验**：E132 主攻；NB-1/E134 全量普查（84/4,528、155 门、0 反向）。**W5 文献**：补 Felsner–Reuter DOI
  `10.1137/S0895480197326139`、Iten DOI `10.1145/3498325`；未做新系统扫描。
- **W3 外部**：E133（NB-5）9 窗端到端一致但零功效（W6 指出，已降格表述）。
- **W4 复现**：NB-3 v21 全层封存（717 实例；8/8 双跑字节一致；verifier 0/0；破坏输入 1）→ 本机 **P1**。
  E132 测量二次逐字节一致（`7e1c37ee…`）、报告二次一致；E132 仍 **P0**（缺独立 verifier + 破坏输入）。
- **W6 红队**：独立子代理只读完成（attacks.md，H 1 / M 2 / L 1；重算 E132/E134/E133/E135 全部数字对上）。
- **最接近文献**：Felsner–Reuter 1999（线性扩展直径）；Iten et al. 2022；Symphony（depth 口径不同）。
- **基线退出码**：冻结字节 **37/37 MATCH exit 0**；release 链 **35,042 MATCH + 1 KNOWN_DRIFT_ACCEPTED
  （`pyproject.toml` D21 `fc327e7f3`）→ PASS_WITH_ACCEPTED_DRIFT exit 0**；`pytest -q -n 2 --dist loadfile` **exit 0**。
- **复现等级**：v21 达 ③（同机从原始输入重跑 + 字节一致 + verifier）；④ 异机 / ⑤ 独立团队**未达成**。
  **12 项历史准入检查仍欠**：第二台机器/Docker、真实 QPU、独立团队复现、第四规则库（QSymb）、transpiler 动作域扩展。

---

## 6 执行与交接

- **墙钟**约 **60 min**（预算 120）；**算力**：nproc 8 逻辑 / 4 物理；E132 4 workers（predict 9–13 s、measure 11.7 s
  首跑 / 74.8 s 争用复跑）；v21 两次单进程驱动并行 ~38 min；其余单进程。
- **唯一输入与组合数**：E132 采样 960 窗 / 1,920 行（总体 18,676 窗 / 37,352 行）；E134 4,528 行 / 2,264 窗；
  E133 18 行 / 9 窗；E135 13 条；v21 717 实例 × 2 次运行。**种子**：20261223（E132 抽样与 bootstrap，2,000 次；
  E134 bootstrap 2,000 次）。**代理数**：1 个独立红队子代理 + 主控（无 6 个并行流子代理，单会话执行）。
- **carry-over**：本机可执行分母 **5**，`done` **5**（NB-1、NB-3、NB-4、NB-5（零功效如实记）、NB-2=decision memo）
  ⇒ **100%**（达 80% 门槛；NB-2 属 ≥2 轮，本轮只交付 memo，不计完成第二步）。全量 5/7（外部阻塞 2）。
- **产物路径**：`docs/review/science_boost/2026-12-23_{w2_main,w2_census,w1_theory,w3_external,w4_repro,w5_lit,w6_redteam}/`、
  `2026-12-23_innovation_scan.md`、`2026-12-23_round32_report.md`、`2026-12-23_handoff.json`、
  `data/v21/e123_t10prime_premise_audit{,_repro_b}/`、`TIER_LEDGER.md`、`claim_evidence_live.csv`（C30）。
- **本地 commit**：见收尾提交（未 push）；`data/`、`release/`、`docs/manuscript/` 既有文件零改动。
- **下轮优先（`NEXT_ACTIONS.json` 5 条）**：① NC-1 给 E132 建独立 verifier + 破坏输入 → `C30` P0→P1（新路径 `archive:pre-cleanup-2026-12-23/data/v22`）；
  ② NC-2 实现 `_commutes` 语义补丁并先在小面板并排旧/新；③ NC-3 v19 语义全量普查（18,676 窗）；
  ④ NC-4 补 v21 D5（`l5_stratum_certified` 陈旧字面量）与 12 条违例 H'+2 复查、冻结版驱动留档；
  ⑤ NC-5 第二规则库 / L≥6（外部阻塞：QSymb 需 Docker；库源长度上限 5）。
- **最小解锁实验**（若下轮受限）：对 E132 采样 960 窗跑 `controller_checks` 式的**独立 verifier**（不 import driver）+
  破坏 `measurements_sem.csv` 一行并重写 MANIFEST 哈希须 exit 1，预算 30 min。
