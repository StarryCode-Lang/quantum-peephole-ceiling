# 治理审计：哪些规矩在保护真实性，哪些在拖住科研价值

**日期**：2026-11-24
**范围**：仓库内散落的硬性约束（`PROJECT_STATUS.md`、`docs/reproducibility.md`、
`docs/review/science_boost/README.md`、`release/*.json`、`STAGE_CONTRACT.md`、定时任务书）。
**判据**：一条规矩若保护的是"证据不可篡改"，保留；若保护的是"流程看起来干净"却挡住
证据升级、主张更新或实验规模，拆掉并给替代规则。

---

## 1 规矩清单与判定

| ID | 规矩（原文摘要） | 出处 | 它真正保护什么 | 判定 | 处置 |
|---|---|---|---|---|---|
| R1 | `data/` 冻结、哈希钉死，密封证据不重跑覆盖 | `DATA_CANONICAL.md`、`release_manifest.json` | 证据不可篡改 | **KEEP** | 不动 |
| R2 | `release/` 只读，漂移只登记不退役（现有 20 条 accepted drift） | `PROJECT_STATUS.md`、第 26 轮约束表 | 发布链可审计 | **RELAX** | 允许**版本化 re-pin**：新文件 `release/vNN_*.json`，旧文件字节不变（§5） |
| R3 | `docs/manuscript/` 只读 | `science_boost/README.md` | 防止未评审改稿 | **RELAX** | 正文只读保留；**活的主张-证据账本外置**（§6），否则 S8 永远无法闭合 |
| R4 | review-grade 证据包不在 release 链里，"引用时须说明" | `science_boost/README.md` | 区分证据等级 | **RETIRE** | 改为**晋升通道 P0→P1→P2**（§4）。原规则的实际后果是 26 轮最好的证据永远不能进正文 |
| R5 | 已 Closed 项不重开 | `PROJECT_STATUS.md` | 防止无意义重跑 | **KEEP（有例外）** | 例外：新定理改变作用域，或出现失败回归。自动化重开时必须引用例外条款 |
| R6 | 论文写作、GitHub Actions 不在 scope | `PROJECT_STATUS.md` | 聚焦 | **KEEP** | 与"不写正文"一致 |
| R7 | 单实验 ≤90 分钟、≤8 GB | 定时任务书（本人在 11-24 加） | 防止周任务卡死 | **RELAX** | 默认 90 分钟；**预注册后可到 4 小时**（带 checkpoint）；超过 4 小时必须拆阶段 |
| R8 | 连续 3 轮未升档 → 强制推翻重建 | 定时任务书、`TIER_LEDGER.md` | 防止原地打转 | **RELAX** | 改为**强制结构性评审**，三选一：换 gate / 重建 / 宣布外部阻塞。强制重建会毁掉仍有价值的资产 |
| R9 | 每轮只能有一个源头变更 | `STAGE_CONTRACT.md` §3 | 归因清晰 | **RELAX** | 一个**主**变更 + 允许并行的**独立加固项**（不共享证据链） |
| R10 | S1/S2 变更致 >50% 下游失效 → 只交 S1–S3，其余标 RED | `STAGE_CONTRACT.md` §3 | 防止混版交付 | **REPLACE** | 改为**保守变更 / 破坏变更二分**（§2）。原规则把"普遍化"误判成破坏，导致一次升级要三周 |
| R11 | `real_qpu: OPEN` 使 verdict 永久 `NOT_READY_FOR_PAPER` | `release/v16_readiness_verdict.json` | 诚实标注外部边界 | **RELAX** | 允许**作用域决策**：门数主张与硬件解耦，登记 `OUT_OF_SCOPE`（新版本 verdict，不改 v16）（§5） |
| R12 | 不 git push、不改远程 | 定时任务书 | 防误伤 | **KEEP** | 不动 |
| R13 | 不写论文正文 | 用户指令（11-24） | 聚焦资产 | **KEEP** | 不动 |

---

## 2 最重要的一条：保守变更 vs 破坏变更

原契约把所有上游变更都当破坏，一律 `STALE`。这在实际研究里是错的。

**保守变更（conservative）**：旧结论是新的特例，仍然成立。
- 例：`EX-1`（`L=2`，`h* = D+1`）→ `T-10`（任意 `L`，`1 + Σ g_k`）。`L=2` 时 `T-10` 退化为 `EX-1`，
  旧定理**没有被推翻**，只是被包含。
- 后果：下游**不需要重建**，只需要在超集上补验证（旧面板仍有效，新增 106 个残余窗作为正例）。
- 灯号：`GREEN` 可达。

**破坏变更（destructive）**：旧结论被证伪或作用域失效。
- 例：第 19 轮推翻 `L* = 4`（发现那是 8 阶群不是 Clifford 群）；第 21 轮推翻 `D = 7`
  （发现是 1,152 元子群）。
- 后果：下游必须重建，旧数字进撤回清单。
- 灯号：`RED`，半程交付。

**判定方法**（三问，必须逐条回答）：
1. 旧结论能否写成新结论的一个代入实例？能 → 保守。
2. 旧面板/旧数据是否仍在新作用域内？是 → 保守。
3. 旧数字是否需要改口径才能自洽？需要 → 破坏。

这条二分把"每周都要大改"变成"大多数周是保守扩展，少数周才是重建"。
没有它，八段级联在每周节奏下不可执行。

---

## 3 被拆掉的三条，以及它们原本在挡什么

### R4：review-grade 不可引用 → 26 轮证据是二等公民

原规则说"论文正文引用时须说明这一点，或另建版本化证据包后再引用"。
但**没有任何文档定义"如何另建"**。结果是 E103 这种 0 假阳性、深度 100% 精确的证据，
在正文里永远只能写"review-grade，未认证"。这不是严谨，这是自我封顶。

### R2：release 只读 → 改进无法反映到判定

第 16 轮之后所有新证据都停在 `docs/review/`，而 `release/v16_readiness_verdict.json`
仍是唯一权威。verdict 不变，档位判定就只能靠人工口述。漂移从 20 条开始只增不减，
因为**没有退役机制**。

### R11：`real_qpu: OPEN` → 永久 NOT_READY

第 22 轮已经论证：全部主张是**门数主张**，QPU 不在论证链上。但 verdict 仍把它列为 OPEN，
于是"准备好写论文"这件事在形式上永远不成立。这是**作用域未决策**被误记成**证据缺失**。

---

## 4 证据晋升通道（替代 R4）

三级，逐级可审计：

| 级 | 位置 | 要求 | 可引用性 |
|---|---|---|---|
| **P0 review-grade** | `docs/review/science_boost/<date>_<slug>/` | 脚本 + 自检 + `MANIFEST.json` | 内部结论可用，正文须标注 |
| **P1 versioned evidence** | `data/vNN/<slug>/` | P0 全部 + 独立 verifier 退出 0 + 确定性重跑字节一致 + schema 对齐 | 正文可用，标注 vNN |
| **P2 release-pinned** | `release/release_manifest.json` 新条目 | P1 全部 + receipt 哈希 + 既有文件字节不变 | 正文可直接引用 |

晋升判据（全部满足才升）：
1. verifier 退出 0，且 verifier 本身有负对照（喂错输入必须失败）；
2. 同一输入重跑两次，输出字节一致；
3. 不修改任何既有冻结文件；
4. 证据包自带 `protocol.json`（预注册）+ `summary.json`（含输入哈希）。

**每轮至少晋升 1 个 P0 包到 P1**（若本轮无合格包，写明原因）。
这条比"多跑一个实验"更能提升可发表性：它把已有证据从"内部结论"变成"可引用证据"。

---

## 5 版本化 re-pin 协议（替代 R2、R11）

不改旧文件，只加新版本：

1. 新 verdict 命名 `release/vNN_readiness_verdict.json`，`supersedes` 字段指向上一个。
2. 生成脚本 `scripts/generate_vNN_readiness_verdict.py` + 验证脚本 `verify_vNN_*.py`。
3. `state_upgrade_predicate` 必须写明：旧 verdict 哈希不变、无冻结文件被改。
4. 作用域决策（如 `real_qpu`）必须带论证段落，写成 `OUT_OF_SCOPE` 而不是 `PASS`。
   - 允许的写法：`"real_qpu": "OUT_OF_SCOPE_FOR_GATE_COUNT_CLAIMS"` + 引用第 22 轮论证。
   - 禁止的写法：直接把 OPEN 改成 PASS。
5. 旧 verdict 保留在原路径，永不删除。

**漂移退役**：每条 accepted drift 在 re-pin 时标注 `retired_by: vNN` 或 `still_accepted`，
漂移表因此有减有增，不再是单向债务。

---

## 6 活的主张-证据账本（替代 R3 的副作用）

`docs/manuscript/claim_evidence_table.csv` 在只读目录里，S8 无法更新。改为：

- **活账本**：`docs/review/claim_evidence_live.csv`，列增加 `status`（active/withdrawn/superseded）、
  `effect_size`、`ci`、`evidence_tier`（P0/P1/P2）、`last_verified`。
- 正文的 `claim_evidence_table.csv` 只读，作为**发布快照**；两者差异由 patch 建议承载。
- 撤回的 claim 不删行，`status=withdrawn` + 理由，保留可追溯性。

---

## 7 绝对不放松的部分

以下四条是"真实性保护"，任何情况下不改：

1. **冻结文件字节不变**：`data/`、`release/` 既有文件、`docs/manuscript/` 正文。
2. **数字必须可追溯**：没有脚本输出或冻结文件支撑，只能写"未测"。
3. **口径变更必须登记 D 编号**：改分母、改阈值、改量纲不许静默。
4. **不虚构文献/DOI/arXiv id**：检索失败写失败。

拆规矩的目的是让证据能升级、主张能更新、实验能跑够规模，不是让结论变好看。

---

## 8 对定时任务书的连带修改

| 项 | 旧 | 新 |
|---|---|---|
| 预算 | 90 分钟硬上限 | 默认 90 分钟；预注册可到 4 小时（带 checkpoint） |
| 级联 | 一律 STALE | 先判保守/破坏；保守只补验证 |
| 3 轮规则 | 强制重建 | 强制结构性评审（换 gate / 重建 / 宣布外部阻塞） |
| 每轮产出 | 实验 + 文档 | 实验 + 文档 + **≥1 个 P0→P1 晋升**（或写明为何没有） |
| verdict | 只读不改 | 可发新版本 `vNN`，旧版本不变 |
| 主张表 | 只读 | 活账本可写，正文快照只读 |
