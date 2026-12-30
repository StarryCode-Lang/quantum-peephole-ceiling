# E142（R35）收尾核验、偏差 D1 与独立红队处置报告

本报告记录 E142 的锁定链、确认测量、独立 Level-3 验证、偏差 D1、干净上下文独立红队审查与逐项实质处置。E142 锁定原始测量产物（`raw_rows.csv`、`circuit_status.csv`、`stage_metrics.json`、原 C2 `prereg_e142_lock.json` 与 48 个锁定输入 QASM）字节从未改动；首轮验证器结果原字节保存在 `runs/e142_wire_contract/first_verifier_snapshot/`。

## 1. 锁定时间线与实测退出码

- **C1** = `7598e2d0664874b00c6aed7058240ce0ed8a565f`（预注册 md、选题四问笔记、驱动、独立验证器、锁生成脚本、`src/wire_contract.py`、玩具单元测试、`WC-1`–`WC-3` 定理文档与 `THEOREM_REGISTRY.md` 登记）。
- **C2** = `572a17ade108034cabd55d8ab5639b47f6b164a7`（`docs/research/prereg_e142_lock.json` 与 `docs/research/e142_locked_inputs/circ_00..47.qasm` 及 `PROVENANCE.json` 逐字节提交，原锁 SHA-256 = `c39bc63f1ef0292b72536bd3a427df9ee524c0eab25f9ba5796fa81e1ceb2034`）。**C2 之后、任何确认性测量之前未触碰任何确认样本的优化/路由输出**。
- **确认性驱动**于 2026-12-30 `09:30:26` 在 `HEAD = C2` 启动，`09:34:14` 完成（墙钟 **228.7s**，仅写入 `logs/wallclock.json`），实测退出码 **`0`**：48/48 电路 `OK`（0 `TIMEOUT`），1,920/1,920 计划路由单元状态 `OK_EQUIV`。驱动 `stage_metrics.json` 明确标为 `DRIVER_STAGE_METRICS_NOT_VERDICT`。
- **首轮独立验证器**于 `09:39:03` 完成（约 275s），实测退出码 **`0`**，`integrity_pass=true`、`soundness_pass=true`、`tamper_all_passed=true`（6/6）。当时 L3 覆盖 47/48 电路（`c13` 因验证器慢速 numpy 双算触发 180s harness 超时，1,880 单元对账 0 不一致）。首轮文件 SHA-256 见 `e142_lock_deviations_d1.json` 并已原字节快照归档。
- **干净上下文独立红队**：子代理独立会话（最小证据目录 `runs/redteam_e142_minimal/`，1 CPU worker，自报墙钟 **292.577s**），报告已入库 `docs/research/e142_redteam_report.json` 与 `runs/e142_wire_contract/redteam_report.json`。这是同机干净上下文 AI 红队，**非外部人类团队（不构成 Level 4）**。
- **偏差 D1（测量与首轮验证器、红队全部完成之后发生）**：收尾跑全量 `pytest tests/ -q -n 2 --dist loadfile` 时，`tests/test_script_entrypoints.py` 对所有 `scripts/*.py` 运行 `--help`（C1 前我们只跑了 `tests/test_wire_contract.py` 局部测试，漏检此仓库级测试——已记为流程教训）：
  - `scripts/finalize_e142_manifest.py --help` 未解析参数报错（pytest 失败 1 项）。
  - `scripts/make_e142_lock.py` 未处理 `--help`，被 `--help` 调用时执行了 `main()`，**覆写了工作树上未提交的 `prereg_e142_lock.json` 副本**并令该测试 60s 超时失败（当时 `PYTEST_EXIT=1`）。
  - **影响核查**：确认测量与首轮验证器均早已完成；pytest 后冻结 `raw_rows.csv`、`circuit_status.csv`、`stage_metrics.json`、首轮 `summary.json`、`verifier_report.json` 的 SHA-256 与首轮验证器 `MANIFEST.json` **5/5 完全一致（测量数据零改动）**。立即执行 `git restore --source=572a17ade -- docs/research/prereg_e142_lock.json docs/research/e142_locked_inputs` 恢复 C2 原字节并实测 SHA-256 回到 `c39bc63f...`。
  - **D1 修复内容**（只改 3 个非测量脚本，写 `docs/research/e142_lock_deviations_d1.json` 并在测量后提交于 **D1 commit = `e0705a6d017b8920dcedae5228c89ad3dba76745`**）：① `make_e142_lock.py` 加 `--help` 立即返回与强制 `--write-lock` 防覆写门；② `finalize_e142_manifest.py` 改用 `argparse`（`--help` 退出码 0）；③ `verify_e142_wire_contract.py` 将可选的慢速 numpy 交叉核对限制在逻辑 ≤700 门 / 路由 ≤900 门电路上（Aer C++ oracle 仍覆盖 100% 单元，消除 `c13` harness 超时），并加入对已提交 D1 哈希链（校验 `git show C2:<path>` 等于原锁哈希且磁盘等于 D1 清单哈希）与钉死冻结数据哈希的核对、第 7 项破坏测试 `T_G`。**驱动脚本、`src/wire_contract.py`、测试、预注册 md、阈值、种子、样本、原 lock 字节全部逐字节未变**。
  - **D1 后复跑**：全量 `pytest tests/ -q -n 2 --dist loadfile` 实测退出码 **`0`**；独立验证器重跑实测退出码 **`0`**（3m50s，墙钟记录于日志），覆盖 **48/48 电路 Level-3 全量重算**与 **1,920/1,920 单元对账 0 不一致**，7/7 破坏测试全捕获。
- **锁完整性诚实表述**：当前状态是“**原 C2 lock 字节不变 + 已提交 D1 脚本哈希链 + 钉死的冻结测量数据哈希**”，**不是**字面意义上所有脚本当前磁盘哈希等于原锁 `file_sha256`。红队在 D1 之前已独立核对 57 项 `file_sha256` 与磁盘及 C2 提交全部相符（0 不符）。另如实记录两处无关数值的文字瑕疵：lock 注释字段 `known_counterexamples` 第 4 条残留旧名字对字符串 `('q','psi')/('r','s')`，实际锁定电路 `reg_names` 为 `('pa','qb')`/`('ra','sa')`（以 `circuits` 数组与 QASM 文件为准）；预注册 md T1 第 40 行多写“或 ERROR”与第 41 行“ERROR 绝不算作失败”表述冲突，验证器与 lock `denominator_rule` 一致按“不计入分子”执行（L3 ERROR=0，无数值影响）。

## 2. 权威测量结果（以 D1 后 `runs/e142_wire_contract/summary.json` 为准）

- **完整性与独立 oracle**：`integrity_pass=True`、`soundness_pass=True`、`tamper_all_passed=True`（7/7）、`oracle_agreement_ok=True`；外部 C++ `AerSimulator(method='unitary')`、验证器自写纯 numpy 模拟器与 Qiskit `Operator`（子集）交叉最大重叠误差 **`1.03e-13`**。复现级别：**Level 3（从 git 锁定 QASM 在全新 3-worker 进程池原始输入独立重算）+ ① CSV 独立重聚合 + ② 同代码核对 + 红队独立 `Operator` 核对**；未达 Level 4。
- **主假说 `H1`：`final_H1_verdict = FAIL_OR_PARTIAL_NOT_FULL_FAMILY`（全家族未通过）**：
  - **`T1` FAIL**：标签级非等价 `k1 = 4/48` ITT（`8.33%`；同时 CP 区间 `[1.53%, 23.46%]`；单侧精确二项 `p = 0.218` 对 `p0=0.05`，预注册临界 `k>=7`）。
  - **`T2` FAIL**：单寄存器标签级非等价 `k2 = 2/24` ITT（`8.33%`；CP 区间 `[0.49%, 32.43%]`；`p = 0.0826` 对 `p0=0.02`，需 `k>=3`）。
  - **`T3` 机械 PASS（`k3=14/48` ITT，`29.17%`，CP `[14.38%, 47.98%]`，`p=4.17e-13`）但撤回新现象解释**：14 例全部为非字母序 `multi_split` 寄存器壳、`pd==id`（无隐式排列）、`ov_label=1.0`（线标签语义等价）、零警告是因为本无隐式排列警告可发；单寄存器层 `0/24`。本质为已知 issue #534 寄存器列出顺序的位置坐标表象。
  - **`T4` PASS**：`G_sound` 100%（`SafeTketPass` 48/48 位置等价且 `qubits` 顺序保持；三修复臂逻辑等价 48/48；路由 1,920/1,920 等价、0 非 NAM 门；`pushdown` 额外 SWAP = 0）。`line` 上 `mean(twoq_push - twoq_mat) = -0.083` CX，`q_{0.9875} = 0.025` CX `< δ_NI = 1.0`，LOCO 最大 `-0.043`，W/Z/L = `4/42/2`（对显式物化 `matSWAP` **仅非劣，42/48 平局**）。
- **`WC-1` 与默认过滤器实测**：`pd==id` 44 个省略后全标签等价、`pd≠id` 4 个省略后全标签非等价（`44+4=48/48` 精确吻合定理充要条件）。默认 warning 过滤器全新子进程跑 48 电路：4 个标签非等价、18 个位置非等价，stderr 仅 **1** 个 `UserWarning` 块（4 个真损坏电路合并为 1 条可见警告；属 Python 标准按位置去重语义）。
- **备选假说 `Hb` PASS**（独立 `m_b=1, α=0.05` 家族，不救 `H1`）：`line` 全部 `n_cc=48` 电路上 `mean(twoq_noSwaps - twoq_push) = +1.683` CX，bootstrap 95% CI `[0.25, 3.64]`（单侧下分位 `0.429`），MC 符号翻转 `p=0.00391`，精确符号检验 `p=0.0107`，LOCO 最小均值 `+0.970` CX，`W/Z/L = 9/38/1`。相对 `Qiskit_L3` 的差异仅作 `secondary_descriptive_unadjusted` 未校正描述，不作强基线优胜主张。

## 3. 红队最强异议与实质处置（不是只加免责声明）

1. **`major`：T3 构念效度坍塌到已知 #534 且 100% 来自人造 `multi_split` 壳** → **采纳并撤回 T3 新现象主张**。在 `CURRENT_SCIENCE.md`、`handoff.json` 和本报告中，`T3` 只作为机械预注册数字披露并紧随撤回说明，`H1` 明确判全家族 FAIL；母题决策从“测位置重排率”`pivot` 离开。
2. **`major`：`multi_split` 不是天然多寄存器基准** → **采纳**。明确标注 24 个 `multi_split` 为纯寄存器壳投影（酉矩阵逐元素不变），所有结论外推严格限定；下轮改用天然末端测量多寄存器电路。
3. **验证器 `c13` TIMEOUT 掩盖 40 个 CSV OK 行对账、summary 中 13+4 与 18 口径并列差 1** → **实质修复而非解释掩盖**。通过 D1 限定慢速 numpy 交叉核对范围消除 harness 瓶颈，重跑验证器后 **L3 48/48 全 `OK`、1,920/1,920 单元对账 0 不一致**（原首轮 47/48 报告也完整快照保留）。D1 后权威结果下 Mode A = 14、Mode B = 4、位置非等价合计 = 18，与默认过滤流 18 完全一致，不再存在 17 vs 18 差异。
4. **`Hb` 集中度高（`top1=43.35%`、`top3=84.48%`、4 个 `pd≠id` 贡献 71.4% 正收益）与幅值符号翻转对称假设偏强** → **采纳**。同时并列精确符号检验 `p=0.0107`、明确写出 `9/38/1` 平局结构与 `top1/top3` 占比，并写明 `Hb` 不意味着 `pushdown` 优于 `matSWAP`。
5. **理论深度与 pushdown 物理可执行性边界**：采纳红队校准——`WC-1`–`WC-3` 在叙事中明写为初等排列代数/接口契约而非基础新数学；明确 `pushdown` 返回外部映射列表、消费者必须严格执行 `(ip_comp, fp_comp)`（或末端测量经典比特映射），`n_phys=n` 下 `leak=0` 平凡、未测 `n_phys>n` 辅助比特泄漏；`WC-1` 的 48/48 是接口实现与数学契约一致性核验。
6. **验证器“三路全量核验”措辞与默认警告归因**：已更正为“Aer C++ 覆盖 100% 单元，numpy 与 `Operator` 交叉覆盖适中门数子集（误差 ≤1.03e-13）”；明确 1 条 stderr 警告源于 4 个真隐式排列丢失电路的 Python 标准去重，14 个位置重排不发警告是因 `pd==id` 而非被默认过滤器吞掉。

## 4. 恢复命令

- 仓库健康：`.venv/Scripts/python.exe -m src.cli verify --root .`、`scripts/generate_release_manifest.py --check`、`pytest tests/ -q -n 2 --dist loadfile`、`scripts/audit_doc_links.py`。
- 锁定与冻结数据核验：见 `handoff.json` `recovery_commands.verify_original_C2_lock_and_frozen_data_hashes`。
- 独立验证器重跑：`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/Scripts/python.exe scripts/verify_e142_wire_contract.py --lock docs/research/prereg_e142_lock.json --out runs/e142_wire_contract`（注意：若在已归档目录原地重跑，会先覆盖当前 `summary.json`；要完全保留现结果请先复制目录到 `runs/` 新路径并对新路径 `--out` 运行；在新路径运行时 `lock_anchor.json` 已存在且哈希链与冻结数据哈希不变，可独立重算）。干净克隆上没有 `runs/`，先在不存在的 `--out` 目录跑 `scripts/run_e142_wire_contract.py --lock ... --out runs/<fresh>`（驱动自己生成 `lock_anchor.json`），再跑验证器 `--out runs/<fresh>`。
