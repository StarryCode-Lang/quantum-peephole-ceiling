# E141（R34）收尾核验与独立红队处置报告

本文件记录 E141 确认性测量的锁定元数据、**最终权威判定**、独立 verifier 结果、干净上下文红队的全部实质异议与逐项处置。它**不修改**任何冻结测量产物（`summary.json`、`raw_rows.csv`、`raw_circuits.jsonl`、`prereg_e141_lock.json` 原字节均未改动）。

## 1. 锁定与时间线（全部为本地提交，未 push）

- 预注册与脚本提交 **C1** = `0612173c4756db82e7f1b87dae10a977c916f9ff`（`docs/research/prereg_e141_topology_superopt.md`、driver、verifier）。
- 锁定文件提交 **C2** = `bfd4975f071e2f6128d2f6b363be5d3f5422d89c`；原锁字节 SHA-256 `lock_sha256` = **`3edb73e9575a63b526fe35411f8501cdc93e3d08a5dd73536cd11fa7fd87a327`**，至今逐字节未变。预注册 md SHA-256 始终等于 lock 内记录值（未改协议/阈值/分片/种子）。
- **D1**（提交 `f9191cee6c276574373fa23ae9818051c907b068`，02:58 +0800）：首次驱动在 `qasm2.load` 打开第 0 个输入电路前因 `ROOT / rel` 缺 `data/` 前缀崩溃（`FileNotFoundError`），**0 个电路被加载、0 个指标被计算**（`summary.json` 从未写出）。仅修输入路径并引入已提交的哈希链清单 `docs/research/e141_lock_deviations.json`。driver 哈希 `0d69...` → `f79b...`（完整哈希见清单与红队报告）。
- 确认性测量在 **C3（`f9191cee...`）** 执行：单进程顺序测量（`driver_workers = 1`，BLAS=1），墙钟 **69.8s**，产出 `2,432` 行（2,280 routed + 152 logical），驱动退出码 **0**，初步 `summary.json` 的驱动阶段 `H_main_verdict = "INCONCLUSIVE"`（注意：这是**尚未施加 verifier `G_sound` 硬门的驱动阶段值**）。
- **D2**（提交 `2be7190d6...`，03:06 +0800）与 **D3**（提交 `7965842d0...`，03:15 +0800）：仅修 verifier 内部解包（两处返回元组未解包）与失败行号去重/避免重复 `Operator` 计算。**verifier 修改发生在 `summary.json` 生成之后**（如实披露，红队亦指出）；但 D2/D3 记录的 `summary.json` 与 `raw_rows.csv` SHA-256 与磁盘冻结文件完全一致（红队独立复核确认），未改任何阈值、分片或测量数据。
- 最终独立 verifier（D3 后）完整跑完：墙钟 **321.6s**（worker pool ≤4），**退出码 = 2**（非零，诚实反映锁定 `G_sound` 未过）。`integrity_pass = true`（静态行/哈希/CSV-JSONL 一致率 100%、独立 Level-3 重算布局与指标一致、独立 bootstrap 重算与 `summary.json` 点估计/区间/判定误差 `<1e-9`、分片特征复核 0 不一致），`soundness_pass = false`，**`verifier_report.json` 的最终字段 `final_H_main_verdict = "INVALID_VERIFIER_REJECTED"`、`final_Hb_backup_verdict = "INVALID_VERIFIER_REJECTED"`、`verifier_overall_pass = false` 为权威终判**。

## 2. 最终权威判定与关键数据（精确分母）

**锁定协议最终判定：`H_main = INVALID_VERIFIER_REJECTED`，`Hb = INVALID_VERIFIER_REJECTED`（根因：`G_sound` 在 `pytketFPO` 基线的 16 个唯一行上失败）。**
`summary.json` 内的 `H_main_verdict="INCONCLUSIVE"`、`P1="PASS"` 仅是驱动未验 `G_sound` 前的机械阶段值，**收尾叙事一律采用 verifier 覆盖后的终判，且额外撤回 `P1` 的确认性 PASS 解释（见 §3 红队异议 2）**。

### 2.1 单元等价与 Level-3 独立重算结果

- 失败行精确构成：**15 条唯一 routed 行（`qpeexact_n8` 的 `pytketFPO_then_R`，3 拓扑 × 5 seeds）+ 1 条 `logical_pytketFPO` 行 = 16 个唯一 `row_id`**（不是“16 条 routed”）。它们的酉重叠 `overlap ≈ 0.002533`，不是全局相位差。
- 其余全部行通过酉检查：`P1`–`P4` 所涉 `tzapO1`/`tzapO3`/`Qiskit_L3` 臂共 **855/855 routed 行酉等价通过（0 失败）**。逻辑行 `151/152` 通过。总 routed 行 `2,280` 中通过 `2,264`、失败 `15`（verifier 采用两阶段划分：先在 Level-3 重跑池用**验证器自己重算的新鲜布局**对 1,140 个主臂单元做 `Operator` 检查，再在第二池对剩余 1,140 个非主重跑臂行用 CSV 布局做 `Operator` 检查；两者无重叠，合起来覆盖全部 2,280 行——**覆盖边界**：其中 1,140 个次要臂行的 `init_phys/fin_phys` 依赖 CSV 所给映射而非验证器独立重算布局，红队异议 7b 成立，已如实记录）。
- **Level-3 原始输入独立重算**：验证器从原始钉住 `data/*.qasm` 重新加载，在独立进程池重跑 `tzap O1/O3`、`pytket FPO` 与主路由臂，共核对 **1,140 个重算路由单元**（19 电路 × 3 拓扑 × 5 seeds × 4 主臂）：重算指标与 CSV 完全一致、`pre_sha256` 一致，主非 pytket 臂新鲜布局酉检查 0 失败。**复现级别：Level 3（原始输入独立重算）+ ① CSV 独立重聚合 + ② 同代码确定性核对；未达到 Level 4（异机/独立人类团队）**。另独立 verifier 复核 100% 行指标、`circuit_sha256`、行数 `2,432` 与 `row_id` 唯一性（0 不一致），红队也独立复核确认 0 不一致。
- 破坏测试：verifier 6 项破坏测试全部捕获（`tamper_all_passed = true`）。红队指出 T6 只测了角度扰动后，本轮追加 `runs/e141_topology_superopt/oracle_extra_negative_controls.json`（脚本快照在 `scripts_snapshot/`）：对两个真实 `tzap` 行测试 (a) 篡改 `fin_phys` 元数据交换两线、(b) 电路末端追加物理 `SWAP`，干净行均通过（`True`）、两类破坏**全部被拒绝**（重叠均降为 `0.5`），`all_extra_negative_controls_passed = true`。

### 2.2 `P1–P4` 与 `Hb` 的冻结数值（仅作机械重算事实报告，非确认阳性主张）

区间均为锁定 `m = 5` 双侧同时 Bonferroni 分位点（`0.005, 0.995`）的电路聚类 bootstrap（`B=10,000`，seed `20261230`），电路先对 5 个 routing seeds 取均值。

| 端点 | 定义（正值方向） | 点估计 (CX) | Bonferroni CI | LOCO 均值范围 | W/Z/L（电路数） | 驱动阶段值 | 最终解释 |
|---|---|---|---|---|---|---|---|
| `P1` | `H_frag`（n=3），`line8`，`Y(O3)-Y(O1)` | `39.2` | `[1.2, 107.8]` | `[4.9, 58.2]` | 3/0/0 | 驱动 `PASS` | **撤销确认性 PASS**（n=3 退化 bootstrap + 单电路集中，见 §3） |
| `P2` | `L_frag`（n=16），`line8`，`Y(O3)-Y(O1)`，等价界 `±2.5` | `-1.2625` | `[-4.0125, 0.375]` | `[-1.48, -0.61]` | 1/12/3 | `INCONCLUSIVE` | **等价未证**（区间越出 −2.5），不能写成“`O1`/`O3` 等价” |
| `P3` | `H_frag`（n=3），`hh8`，`Y(O3)-Y(O1)` | `21.133` | `[-17.4, 82.6]` | `[-9.6, 40.4]` | 1/0/2 | `INCONCLUSIVE` | `INCONCLUSIVE`（3 电路中 2 个为负：`-1.8`、`-17.4`） |
| `P4` | `L_frag`（n=16），`hh8`，`Y(O3)-Y(O1)`，等价界 `±2.5` | `0.1125` | `[-3.9, 4.5]` | `[-1.09, 1.16]` | 1/13/2 | `INCONCLUSIVE` | **等价未证**（越出 `±2.5` 两侧） |
| `Hb` | 全部 19 电路，`line8`，`Y(O3)-Y(pytketFPO)` | `7.968` | `[-2.0316, 30.221]` | `[0.94, 9.21]` | 5/11/3 | `INCONCLUSIVE` | **锁定 `Hb` 与全部锁定 `pytket` 比较数据隔离作废**（`pytket` 在 `qpeexact` 非等价；且 `d_c=134.4` 占 `top1=72%` 来自非等价行；剔除该电路的未对齐均值仅 `0.94`） |

描述性背景（明确标注 `secondary_descriptive_unadjusted` 或未校正次要量，不作确认主张）：
- 未路由 NAM 逻辑 CX 均值（19 电路）：`input` `38.68`、`Qiskit_logL3` `34.63`、`tzapO1` `35.53`、`tzapO3` `31.05`、`pytketFPO` `34.42`（但 `pytket` 总门均值高达 `402.95` vs input `187.21` / `tzapO3` `107.0`，总门大幅膨胀）。
- 路由后 `twoq` 均值：`line8` 上 `Qiskit_L3 = 72.43`、`tzapO1 = 70.13`（相对 Qiskit 节省 `2.31`，未校正 95% CI `[-0.61, 6.75]`，2 胜 1 负 16 平）、`tzapO3 = 75.25`（**比 `Qiskit_L3` 差 2.82 CX**）；`hh8` 上 `tzapO1 = 57.59` vs `Qiskit_L3 = 62.47`（节省 `4.88`，未校正 CI `[0.00, 14.06]` 触 0）vs `tzapO3 = 61.02`；`grid2x4` 上次要未校正 `tzapO1` 节省 `3.54`（CI `[0.08, 9.55]`）——`grid2x4` 本就被排除在主 `H_main` 之外，不能升格。
- `pytket` 多寄存器错位根因（经独立红队无 `Operator` 复现与转换 round-trip 双重验证）：`qpeexact_n8.qasm` 的原始/预处理寄存器为 `qc0.qregs = [('q', 7), ('psi', 1)]`（`q[0..6]` 占位置 0..6，`psi[0]` 在位置 7）；经 `qiskit_to_tk` → `tk_to_qiskit` 后变为 `qregs = [('psi', 1), ('q', 7)]`（`psi[0]` 移到位置 0，`q[0..6]` 移到位置 1..7），**8 根线位置全部错位**。即使**不做 FPO、纯 `qiskit_to_tk`→`tk_to_qiskit` round-trip**也得到同样 `overlap = 0.002533`；`replace_implicit_wire_swaps()` 只处理 pytket 内部隐式 SWAP，不能修复返回 Qiskit 时的**跨寄存器排序重排**。因此这是**跨工具适配器的寄存器/标签排序契约问题**，不是 pytket 优化器本身把电路改错了（对齐 `(register.name, index)` 后 19/19 电路 `overlap = 1.0`）。E140 当时 20 个电路为单寄存器结构，未触发该陷阱，E140 的 `equiv_ok` 结论在其原 scope 内仍有效，但任何跨寄存器管线若不复核酉等价就会被静默污染——例如未对齐 `pytket` 在 `qpeexact` 上看似把 `line8` CX 从 `159.0` 降到 `97.6`（约 38% 假优胜），实际跑的是错位的线排列电路。
- **事后探索性**标签对齐 `pytket`（`exploratory_pytket_label_aligned.json`，明确标注 `POST_HOC_EXPLORATORY`，非预注册结果，绝不替代锁定 `Hb`）：对齐后 19/19 电路等价通过；`line8` 上 `pytket_aligned` 均值 `67.35`（优于 `Qiskit_L3` `72.43` 达 `5.08` CX，未校正 95% CI `[0.32, 12.47]`），也低于 `tzapO3` `75.25`（`O3 - py_aligned = 7.91` CX，但未校正 CI `[-1.14, 23.15]` 跨 0）与 `tzapO1` `70.13`；在 `hh8` 与 `grid2x4` 上 `tzapO1`（`57.59`、`49.83`）均值低于 `pytket_aligned`（`60.31`、`50.91`）。这些只作下一轮设计的探索性线索。

## 3. 独立红队结论与逐项实质处置（不是只加免责声明）

- **红队形态**：干净上下文子代理（`Agent` 子会话，独立上下文、未接收主控结论或期望答案，最小证据目录 `runs/redteam_e141_minimal/`，`1 CPU worker`，自报墙钟约 `238.2s`），报告 `redteam_report.json` 已复制入实验目录。**这是同机干净上下文 AI 红队，不是外部人类团队（不构成 Level 4）**。红队总体评级：`major_flaw`（指若按表面 PASS/`INCONCLUSIVE` 汇报则有重大夸大缺陷）。红队独立确认：原锁字节哈希、预注册 md 哈希、协议哈希、19 个输入 QASM 哈希全部未变；D1 崩溃发生在任何输入加载前；`summary.json` 与 `raw_rows.csv` 哈希与 D2/D3 记录完全一致；`f_adj` 阈值 `τ=5` 落在确认集自然间隙 `{H_frag: 21,23,30}` 与 `{L_frag: -1,0,2}` 之间（非贴边硬凑阈值），但指出 `f_adj` 是处理输出 `O1/O3` 的函数且锁前对全部 19 个确认电路做了协变量接触，限制了分层独立性。
- **红队 8 项最强异议与实质处置**：
  1. **终判不一致**（`summary.json` 写 `INCONCLUSIVE`/`P1 PASS` 而协议 `G_sound` 未过应 `INVALID_*`）：**采纳**。冻结 `summary.json` 不篡改；在 `CURRENT_SCIENCE.md`、`handoff.json`、本报告中明确采用 verifier 终判 `INVALID_VERIFIER_REJECTED`，并把 `summary.json` 的阶段值仅标注为“驱动未过 `G_sound` 前的机械阶段值”。设计规则修改：未来驱动在 `G_sound` 未验前只写原始行，最终 verdict 只由完整独立门流程统一出具。
  2. **`P1` PASS 是 n=3 bootstrap 离散伪象**：**采纳并撤回 `P1` 确认性 PASS 解释**。数学事实：`n=3` 有放回重抽样均值只取 10 个离散值，`P(三次全为最小值) = 1/27 = 3.70%`，端点处概率质量 `3.70%` 同时大于普通 95% 尾概率 `0.025` 和 Bonferroni 尾概率 `0.005`，故任何尾 `α ≤ 0.037` 的分位数区间都机械退化为 `[min(d), max(d)] = [1.2, 107.8]`（这解释了 `ci_bonf == ci95_unadj`，独立 verifier 与红队重算数值完全一致）。于是 `ci_lo > 0` 等价于 `min(d_c) > 0`，`LOCO_min > 0` 又自动被全正蕴含（冗余门，零额外保护）。精确符号翻转检验单侧 `p = 0.125`（双侧 `0.25`），远高于未校正 `0.05`。且 `d_c = [1.2 (grover), 107.8 (qpeexact), 8.6 (randomcircuit)]`，`top1 = 91.7%` 来自单电路 `qpeexact_n8`；去掉 `qpeexact` 后均值只剩 `4.9` CX。处置：撤回 `P1` 阳性解释，并在下轮设计硬规则中禁止小簇分片主检验（见第 9 条）。
  3. **`pytket` 基线多寄存器错位污染 `Hb`**：**采纳，锁定 `Hb` 与全部锁定 `pytket` 对比列隔离作废**（判 `INVALID` / quarantined，不参与强基线主张）。只在独立小节报告事后标签对齐的 `pytket`（标明 `POST_HOC_EXPLORATORY`），且同时报告其 `Hb` 区间跨 0（`[-1.14, 23.15]`）。
  4. **次要未校正区间易被误读为强基线优势**：**采纳**。所有次要区间只放在 `secondary_descriptive_unadjusted` 标签下，明写 `tzapO3` 在 `line8` 均值（`75.25`）劣于 `Qiskit_L3`（`72.43`），`grid2x4` 的 `O1` 区间不在主假说测试范围内。
  5. **锁前 `f_adj` 协变量接触与 `n=3` 处理定义分片**：**采纳**。锁前接触已在预注册中披露且未看路由结果，`τ=5` 落在自然间隙内；但确认分片 `n=3` 且由处理输出定义、电路异质（Grover/QPE/随机），不足以支撑一般“高碎裂机制”结论——不作为成立机制规律写入主张表。
  6. **`L_frag` 等价未证**：**采纳**。`P2`、`P4` 均 `INCONCLUSIVE`，只写“等价未证（含 12/16 精确平局的大量平局质量）”。
  7. **oracle / 覆盖盲点**：
     - (a) `G_sound` 全臂一刀切让一个坏基线臂程序性作废主臂：协议设计教训采纳，下轮采用**按臂/单元隔离的等价门与预注册 complete-case 分母**（失效基线单元标 `INVALID_CELL` 隔离，绝不把非等价基线算进均值；主端点的分母规则在 lock 中写死）。
     - (b) 1,140 个非主重跑次要臂行使用 CSV 布局：如实写为覆盖边界（主臂 855 行非 pytket `H_main` 行中，主臂已通过 1,140 个 Level-3 新鲜布局重算覆盖，次要臂行未独立重算布局）。
     - (c) 负对照只测角度扰动：已补做并落盘“伪造 `fin_phys` 元数据”和“末端物理 SWAP”两类破坏，全部被 oracle 拒绝（`oracle_extra_negative_controls.json`）。
  8. **D2/D3 在测量后修改 verifier 与 `G_lock` 字面偏差**：**采纳**。明确写为“经 D1–D3 哈希链桥接的脚本修订（原锁字节未变，预注册 md 与阈值未变，冻结测量 CSV/summary 哈希未变），并非 `G_lock` 字面意义上的全文件逐字节相符”。下轮规则：将 D 编号偏差修订脚本的新哈希写入**新的版本化 lock supersedes 文件**（新增文件并标 `supersedes`，不改原 lock 字节，且仍在测量前提交），消除“带外清单桥接字面 `file_sha256` 不符”的歧义。

## 4. 本轮结局判定与赛道决定

- `outcome`：**`未跃迁`**。旧判断（handoff 候选 `H_topo` 或直观假设“更强的 `tzap O3` MURM 逻辑超优化在拓扑路由前引入应优于只开 `O1` 相位折叠”）没有被确认性证据推翻成另一个已证命题；我们的分片主假说 `H_main` 最终锁定判定为 `INVALID_VERIFIER_REJECTED`（且撤回 pytket 后统计本身也是 `P1` 撤回、`P2/P3/P4` 未决），没有产生同口径稳定优于强基线的 pass，也没有可确认的广泛机制定理。
- 卡点归因：**主要是科学本身的混杂与小分母机制识别困难**（MURM 逻辑总门/CX 最小化与 SABRE 布局+KAK 路由后 2q 成本之间没有简单单调映射，电路间异质性极大；`f_adj` 单特征不足以分离块重排的收益与危害），叠加**执行层适配器契约缺陷**（跨工具多寄存器排序未对齐即进路由，造成基线污染）。非外部算力瓶颈（全程 CPU 很轻）。
- 据此改变的具体决定：
  - **对**“`f_adj` 分片判断 `tzap O1` vs `O3` 在 `N=8` 小样本上谁更优”**停止（stop）**投入。
  - **母题 `pivot`**：从无约束超优化档位比较，转向**跨工具编译适配器的线序/标签契约与等价门如何制造假基准结论及其规模化发生率**（`H_label_contract`）——这是本轮红队与独立 oracle 共同坐实、外部编译评测直接关心、且可用大分母严格检验的问题；下轮在预注册前先把“标签对齐契约”与“按臂等价隔离”写成显式参数和单元测试。
