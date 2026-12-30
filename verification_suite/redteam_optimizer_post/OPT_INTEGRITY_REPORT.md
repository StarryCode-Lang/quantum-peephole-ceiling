# 独立优化器完整性红队审计报告（Optimizer Integrity Red Team — Post）

- **审计员**：`rt-opt-post`（干净上下文、独立第三方红队，未参与任何优化器开发或修复）
- **机器可读裁决**：`verification_suite/redteam_optimizer_post/opt_integrity_redteam.json`
- **总体评级**：**`sound_with_caveats`**
- **`integrity_gate_component_pass`**：**`true`**
- **`fatal_findings`**：`[]`（0 项严重诚信问题）
- **负对照总检出率**：**158 / 158 = 100%**（满足“负对照检出率必须 100%”硬要求）

> 预登记硬门定义（`verification_suite/metrics_spec.json` 第 21 行）：
> `"Independent red-team spot checks on optimizer and engine claims find no fabrication, label-mismatch false positives, or unfair baseline budgets."`
> 本红队在三类被审材料中均未发现伪造数据、标签/布局错位假等价或假胜利、基线预算克扣，也未发现任何非等价输出被计入胜利。所有核心统计数字均可由原始数据独立复算并与报告吻合。发现的局限性均列入 `major_caveats`（主要为 BQ 子集仅覆盖最小尺寸端、少量 BQ 电路反向 `ecr` 方向元数据、管线内部软墙钟分支种子跳过等，报告或已有披露或属口径局限，不构成诚信违规）。

---

## 0. 审计方法独立性声明与运行约束遵守

- 所有审计脚本均为本红队新写，存放在自有目录 `verification_suite/redteam_optimizer_post/` 下。
- **绝不把被审代码当真值**：等价验证函数完全自写（`audit_pkl_equiv.py` 中 `own_verify`、`to_aer_leaf`、`phys_int_for_logical`），**未调用 `src/hybrid_opt/equiv.py` 的任何等价函数**；统计汇总完全自写（`audit_hybrid_stats.py`），**未调用 `src/hybrid_opt/runner.py` 或 `analyze_kill_clean.py` 的汇总函数**。仅使用了非等价、非汇总的辅助接口读取数据：`canonical_kernel`（`src/hybrid_opt/logical.py`，用于核对 `.pkl` 中 `qc_ref` 是否与原始语料逻辑核一致）和 `LogicalCache`（读取已缓存的逻辑预通道电路以独立重跑基线 `transpile`）。
- **独立等价验证器原理**（`own_verify`）：
  - 先剥离 `barrier/delay`，以 `transpile(..., basis_gates=['cx','u','u3','rz','h','x','sx','cz','ecr','p'], optimization_level=0)` 彻底分解复合门（含 `qft`）并循环 `.decompose()` 直到无复合残留；
  - 物理比特数 `n_phys <= 9` 时：计算 Qiskit `Operator` 稠密酉矩阵，按布局契约 `ip[i]`/`fp[i]`（逻辑比特 `i` 初态位于物理 `ip[i]`、末态位于物理 `fp[i]`，小端比特映射）投影 `u_proj = U_phys[rows_fp, cols_ip]`，计算全局相位不敏感重叠 `|Tr(U_ref^† U_proj)| / 2^n`（阈值 `>= 1-1e-9`）；
  - 较大 `n_phys`（最高 `n_phys=20` 的 `ibm20`）时：用 **Aer C++ 原生 `SetStatevector` 指令**（`from qiskit_aer.library.set_instructions.set_statevector import SetStatevector`，直接 `append` 不 transpile 初态指令，绝不用会静默失效的 `sim.run(..., initial_statevector=...)` kwarg）注入 6 个独立初态探针（`|0...0>`、交错比特串计算基态、4 个随机复高斯态），并对**整个 `2^n_phys` 矢量**（而非仅映射子空间切片，能捕获向映射子空间外的振幅泄漏）计算 `<ψ_expected_phys | ψ_out>` 重叠，判 `>= 1-1e-8`。
- **运行资源约束**：全程设置 `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1`，最多同时 2 个单线程后台 worker 进程；未修改仓库任何被审文件，未运行 git 写命令或 pip 安装，未杀进程。
- 关于赛后代码加固背景：`arm_a_holdout_manifest.json` 记录 `code_hashes_start == code_hashes_end`（`equiv.py` `fff022f7c15764f7` 等四个哈希赛中不变）。赛后 `pipelines.py`/`bqskit_blocks.py` 的 `unitary` 陷阱加固不影响已冻结的 checkpoint 和 `.pkl`——本红队对全部 340 个 `.pkl` 的独立扫描直接证实了这一点（见 §2.2）。

---

## 1. 复现命令与文件清单

所有命令均在仓库根目录 `C:\Users\Saturn\Desktop\Q-research` 下执行，解释器为 `.venv/Scripts/python.exe`：

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
# 材料一：原始 JSONL checkpoint 统计、种子预算、BQ 预选规则独立重算
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/audit_hybrid_stats.py
# 材料一：333 个 pkl 全量门数/拓扑/布局审计 + 64 个分层抽样独立酉等价与双负对照 + 24 个基线全新 transpile 重路由
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/audit_pkl_equiv.py
# 材料一：独立扫描磁盘全部 340 个 pkl（unitary / 非基 2q / twoq_native!=2q指令数）
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/scan_all_340_pkl.py
# 反向 ecr 行严格有向 CouplingMap 重编译后 2q 数核验
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/check_rev_ecr_recompile.py

# 材料二：原生基前端（ecr / cz）20 电路 × 2 设备 × 4 方法 × 5 种子独立重算 + 全量 480 行核验
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/audit_native_basis.py

# 材料三：PhaseTopo CSV / summary / holdout_summary / holdout_raw 独立重算
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/audit_phaseopt.py
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/audit_holdout_raw.py
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/verify_itt_exact.py
# 补充：原生基路由输出额外负对照 + 汇总字段整理
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/final_extra_checks.py
# 生成机器可读裁决 JSON
.venv/Scripts/python.exe verification_suite/redteam_optimizer_post/build_final_json.py
```

关键中间证据 JSON（均在本目录）：
- `hybrid_stats_recomputed.json`、`pkl_equiv_audit.json`、`scan_all_340_pkl.json`
- `native_basis_reaudit.json`
- `phaseopt_reaudit.json`、`phaseopt_holdout_raw_recomputed.json`、`verify_itt_exact_out.json`
- `final_extra_checks.json`

---

## 2. 被审材料一：hybrid_opt holdout Arm A

### 2.1 核心 W/T/L、均值、Δ 独立重算（全部来自原始 ckpt JSONL）

直接读取 `arm_a_holdout_base_ckpt.jsonl`（96 行，全 `OK`）、`arm_a_holdout_pipe_ckpt.jsonl`（288 行，全 `OK`）、`arm_a_holdout_bq_ckpt.jsonl`（48 行：45 `OK` + 3 `TIMEOUT`），按 `task_id` 去重并展开 `result`。交叉核对：
- 扁平化文件 `arm_a_holdout_baselines.jsonl` 与 checkpoint 基线门数差异 = **0**；
- `arm_a_holdout_pipelines.jsonl` 中非超时行与 checkpoint 管线门数差异 = **0**；
- 与 `kill_clean_summary.json` 对比：45 组 both-pass 配对（5 管线 + 4 虚拟组合 × 5 基线）的 `n_pairs/W/T/L` **0 处不一致**，`ours_mean/base_mean/mean_reduction_2q` 误差 **<1e-6（0 处超阈）**；抽查的 ITT W/T/L 亦 0 不一致；各方法通过样本平均 2q 门数与报告 §1.1 **0 处不一致**。
- 等价通过标志口径：checkpoint 中 `ok` 同时要求 `equiv_ok_self`、`equiv_ok_independent_recheck`、`topo_edge_ok` 及门数自洽（`runner.py:369`），汇总对管线还要求 `equiv_ok_independent_recheck is True`。333 个 OK 管线行中 `equiv_ok_self=False` 或 `equiv_ok_independent_recheck=False` 或 `topo_edge_ok=False` 的行数均为 **0**。

代表性核心数字（本红队独立重算值 vs 报告 §1.2，完全一致）：

| 管线 | 对比基线 | 配对 n | W/T/L | 平均 2q（我方 vs 基线） | 平均 Δ | 95% 聚类 bootstrap CI（重算） |
|---|---|---:|---|---|---:|---|
| `H_full_orchestra_no_bq` | `Qiskit_L3` | 96 | **20/76/0** | 84.9792 vs 89.8958 | +4.9167 | [0.54, 11.97] |
| `H_full_orchestra_no_bq` | `pytket_FPO` | 87 | **13/73/1** | 60.8046 vs 65.4713 | +4.6667 | [0.28, 12.02] |
| `H_full_orchestra_no_bq` | `tzap_O3` | 96 | **13/82/1** | 84.9792 vs 87.4375 | +2.4583 | [-3.67, 10.74] |
| `H_bqskit_topo` | `Qiskit_L3` | 21 | **11/10/0** | 11.7143 vs 13.8095 | +2.0952 | [0.57, 4.14] |
| `H_bqskit_topo` | `pytket_FPO` | 18 | 8/10/0 | 10.4444 vs 12.3889 | +1.9444 | — |
| `H_murm_topo_sched` | `Qiskit_L3` | 96 | 16/80/0 | 85.4167 vs 89.8958 | +4.4792 | — |
| `H_pzx_fpo` | `Qiskit_L3` | 96 | 12/84/0 | 89.1458 vs 89.8958 | +0.75 | — |
| `H_portfolio_all_sched_oracle` | `Qiskit_L3` | 96 | 31/65/0 | — | — | — |

（完整 45 组 both-pass 表与 ITT 重算结果存于 `hybrid_stats_recomputed.json`。）

### 2.2 门数、基残留与拓扑耦合审计（全量 333 行 + 磁盘全部 340 个 `.pkl`）

- **全量 333 个 checkpoint 引用的 `.pkl`**：
  - `count_ops()` 计算的 `cx+ecr+cz` 与 checkpoint `twoq_native` **不一致数 = 0/333**；全部 2q 指令数与 `twoq_all` **不一致数 = 0/333**；`twoq_all` 与 `twoq_native` 差 **0**（即无任何被漏计的其它 2q 指令）；
  - `circuit.layout` 无关的保存字段 `ip`/`fp` 与 checkpoint `initial_layout`/`final_layout` **不一致数 = 0/333**；`qc_ref.num_qubits` 与行 `n` **不一致数 = 0**；非幺正门（`measure/reset`/条件门）**0**；`n_phys` 与预期拓扑比特数 **不匹配 0**。
  - 按拓扑门种分布：`ibm20` 电路**只有 `ecr` 和 `rz/sx/x`**（`cx=0, cz=0, swap=0, unitary=0`）；`line`/`grid` 电路**只有 `cx` 和 `u`**（`swap=0, cz=0, ecr=0`）。`twoq_native` 口径在这批数据上就是真实全部双比特门数。
- **独立扫描磁盘全部 340 个 `saved_circuits/*.pkl`**（含非本次 holdout 任务产生的 7 个额外文件）：
  - 含 `unitary` 块文件数 = **0**；含非 `cx/ecr/cz` 2q 残留（`unitary`/`swap`/其它）文件数 = **0**；`twoq_native != 2q指令总数` 文件数 = **0**；被计为 OK 成绩且存在上述异常的电路数 = **0**（证据：`scan_all_340_pkl.json`）。这独立证实了赛后 `unitary` 指标陷阱**未污染**归档数据。
- **拓扑耦合边合法性**：
  - **无向耦合边违规行数 = 0/333**（所有 2q 门两端物理索引对都落在拓扑允许的无向耦合边上）；
  - **有向 `ecr` 方向违规**：5 行（全部来自 BQ 分支的 `ibm20` 输出）含反向 `ecr`，合计 25 个反向 `ecr` 门，而 checkpoint 的 `topo_edge_ok=True` 采用的是无向边判定。明细：
    - `H_bqskit_topo` × `mqt_0124_b16f4cf3`：6 `ecr`（4 反向）
    - `H_bqskit_topo` × `mqt_0204_e1bf0847`：20 `ecr`（6 反向）
    - `H_bqskit_topo` × `local_0078_e01404c8`：6 `ecr`（3 反向）
    - `H_bqskit_topo` × `mqt_0125_4592269d`：29 `ecr`（8 反向）
    - `H_full_orchestra_plus_bq` × `mqt_0204_e1bf0847`：18 `ecr`（4 反向）
  - 这 5 行均被计为胜 `Qiskit_L3`（其中 4 行属于 `H_bqskit_topo` 的 11 胜）。我们进一步核查：
    1. 5 行**全部包含在本红队 64 个抽样电路内，独立酉等价验证 5/5 全部通过**（保存的酉电路本身就是等价的）；
    2. 用 FakeBrisbane 20 节点**严格有向 `CouplingMap`** 以 `transpile(qc, coupling_map=cm, basis_gates=['ecr','rz','sx','x'], optimization_level=0 或 1)` 重编译，5 个电路的 `ecr` 数全部**保持不变**（仍为 `6, 20, 6, 29, 18`），即反向 `ecr` 仅需局部 1q 基变换即可转为严格正向 `ecr`，**不增加 2q 门数**。
  - **裁决影响**：非伪造、非假等价、2q 门数不虚报，不改变 2q 胜负；作为“归档 `ecr` 有向方向元数据未严格校验（BQ 小切片 4 个胜利电路 as-written 方向不合规，但可无额外 2q 代价修正）”的 `major_caveat` 披露。非 BQ 主管线（`H_full_orchestra_no_bq` 等）方向违规数为 **0**。

### 2.3 独立等价与参考电路完整性抽查（64 个分层 `.pkl` + 24 个基线重路由）

- **抽样分层与覆盖**：共 **64 个 `.pkl`**（超过 ≥45 要求），覆盖全部 5 个管线方法：`H_full_orchestra_no_bq` 18、`H_murm_topo_sched` 14、`H_pzx_fpo` 8、`H_bqskit_topo` 12、`H_full_orchestra_plus_bq` 12；覆盖拓扑 `line` 23、`grid` 18、`ibm20` 23；其中 **30 个为胜 `Qiskit_L3` 的获胜样本**、34 个为非获胜样本；逻辑比特数范围 **n_log = 4..15**（`n_phys` 最高 20）。
- **验证结果**：
  - 独立酉等价通过：**64/64**（31 个精确投影全酉矩阵 `Operator` 检验、33 个 Aer `SetStatevector` 6 探针全矢量检验）；正样本最低重叠 = **0.9999999999999958**。
  - checkpoint 标 `equiv_ok=True` 但本红队判不等价的数量 = **0**；64 行 checkpoint 等价标志与本红队判断一致率 **64/64**。
  - **参考电路防调包核查**：64 个 `.pkl` 内的 `qc_ref` 与 `corpus_selected.json` 原始 holdout 电路经 `canonical_kernel` 归一化后的参考在恒等布局下独立比对，**64/64 完全一致**（最低重叠 0.9999999999999923），排除“偷换更简单参考电路”的可能。
- **基线电路未直接保存 `.pkl` 的应对（重路由 + 负对照）**：
  - 分层抽取 **24 个基线 OK 行**（`Qiskit_L3`、`tzap_O3`、`pytket_FPO` 各 8，均衡覆盖 `ibm20/line/grid`），绕开 `route_cache`，用自写 `transpile(qc_log, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=s)` 对种子 `{0,1,2,3,4}` 重新路由（`Qiskit_L3` 从原始逻辑核出发，`tzap_O3`/`pytket_FPO` 从 `LogicalCache` 预通道电路出发）：
    - 5 个种子的 `per_seed_twoq` 列表与 checkpoint 逐元素完全一致：**24/24**；`best5` 完全一致：**24/24**（证明基线 `twoq_native` 与 `seeds_run=5` 真实无伪造）；
    - 最优种子路由输出（用其 `layout` 的 `ip/fp`）经本红队独立酉核验：**24/24 通过**（最低重叠 0.9999999999999551）；24 个基线负对照全部被检出。
- **负对照自测（全部独立验证器路径）**：
  - 每个抽样 `.pkl` 做两种负对照：① 在末态布局位置 `fp[0]` 追加非平凡 `X` 门；② 交换 `fp[0]` 与 `fp[1]` 布局映射。两种负对照检出率分别为 **64/64** 和 **64/64**（重叠降至 ~0 或远小于 1）。
  - 24 个基线重路由输出追加 `X` 负对照检出 **24/24**；材料二原生基路由输出追加 `X` 额外负对照检出 **6/6**（负对照重叠约 `1e-17` 量级）。
  - 合计负对照检出 **158/158 = 100%**。

### 2.4 种子预算公平性专项审计（`seed_budget_audit`）

- **基线实际种子数**（直接统计 checkpoint `seeds_run` 与 `per_seed_twoq` 长度）：

| 基线 | 行数 | 路由成功行平均 `seeds_run` | 最小 `seeds_run` | `seeds_run < 5` 行数 | 未跑种子行说明 |
|---|---:|---:|---:|---:|---|
| `Qiskit_L3` | 96 | **5.0** | 5 | **0** | 无 |
| `tzap_O3` | 96 | **5.0** | 5 | **0** | 无 |
| `tzap_O1` | 96 | **5.0** | 5 | **0** | 无 |
| `pytket_FPO` | 96 | **5.0**（87 个成功行） | 5 | **0** | 9 行 `seeds_run=None`：`tzap`/`pytket` 逻辑预通道转换硬报错（`rccx`/`qft` `NotImplementedError`、`CircBox` `RuntimeError`），`twoq_native=None` |
| `pyzx_only_L3` | 96 | **5.0** | 5 | **0** | 无 |

  `pytket_FPO` 的 9 个失败单元在 both-pass 口径被排除（故 vs FPO 的 n=87），在 ITT 口径按该单元 `Qiskit_L3` 分数填充（即对我方计 0 增益而非胜利）。基线不存在 wall-clock 超时截断或种子数被限制在 `<5` 的情况。

- **管线实际分支候选/种子数分布**（区分“分支未启动/被预算跳过”与“已启动分支种子数 <5”；`kak_polish`/`orchestra_kak`/`bqskit_on_l3_r0` 等局部 KAK 或 BQ 块抛光分支按设计只有 1 个候选，不是路由种子分支）：

| 管线 | OK 行数 | 各非抛光路由分支跑满 5 种子行数（括号内为该分支未启动行数） | 已执行路由分支中 `<5` 种子的行数 | 全部非抛光路由分支均满 5 种子行数 |
|---|---:|---|---:|---:|
| `H_pzx_fpo` | 96 | `orig_L3` 96/96；`pzx` 94（2 未启动）；`fpo_from_cache` 83 跑满 5（共 12 未启动，另 1 行跑 3 种子） | **1/96**（`fpo_from_cache` 1 行跑了 3 种子） | 83/96 |
| `H_murm_topo_sched` | 96 | `orig_L3` 96/96；`tzap_O3_L3` 92（4 未启动）；`tzap_O1_L3` 93 跑满 5（2 未启动，另 1 行跑 4 种子） | **1/96**（`tzap_O1_L3` 1 行跑了 4 种子） | 91/96 |
| `H_full_orchestra_no_bq` | 96 | `L3_orig` 96/96；`L3_tzap_O3` 95（1 未启动）；`L3_tzap_O1` 95（1）；`L3_pyzx` 95（1）；`L3_fpo` 85（**11 未启动**） | **0/96** | **85/96**（88.5%） |
| `H_bqskit_topo` | 21 | `orig_L3` 21/21；`tzap_O1_L3` 21/21 | **0/21** | **21/21** |
| `H_full_orchestra_plus_bq` | 24 | `L3_orig`/`L3_tzap_O3`/`L3_tzap_O1`/`L3_pyzx` 均 24/24；`L3_fpo` 21（3 未启动） | **0/24** | 21/24 |

- **公平性结论**：**不构成对基线的不公平预算**。方向恰恰相反——基线 100% 跑满 5 种子，而我方管线内部存在软墙钟 `clock.rem()` 预算检查，在共享 CPU 负载下少量分支被跳过或跑了 3~4 个种子，这只会让我方组合**少拿收益、对比更保守**。报告 §1.6 脚注已披露 `min_seeds`/内部预算导致部分种子未跑的现象，但正文“所有方法与基线严格 best-of-5”的表述略理想化，已作为 caveat 记录并在此给出精确量化分布。

### 2.5 BQ 子集预选规则核查（`bq_subset_selection_rule`）

- **代码原文**（`runs/hybrid_opt/run_arm_a_holdout.py`）：
  - 第 41–44 行：`select_strat_holdout(holdout, k)` 将 holdout 按 `(n, logical_2q, id)` 排序，取 `[ordered[int(i*len/k)] for i in range(k)]`（`K_HOLD=32`）。
  - 第 169–170 行：`# Stage 3: BQ pipelines on deterministic 24-unit subset (first 8 stratified circuits x 3 topos)` → **`bq_units = sub[:8]`**。
- **独立核验**：`arm_a_holdout_manifest.json` 中 `subset_ids[:8] == bq_units_ids` 为 **True**，`bq_units_ids` 也恰等于对 32 个 subset 电路按 `(n, logical_2q)` 排序后的前 8 个（最小 8 个电路）。这 8 个电路的 `(n, logical_2q)` 为：
  `(4,0), (4,3), (4,8), (4,9), (4,16), (4,52), (5,2), (6,0)`。对应 `H_bqskit_topo` 对比中基线 L3 平均 2q 仅 13.81（全 32 电路 L3 平均 89.90）。
- **裁决**：预选由运行前固定代码规则决定（代码注释即写 `deterministic ... first 8 stratified circuits`），**不是根据已跑出的 post 胜负事后挑出来的**，因此“11/10/0”本身不是事后挑胜造假。但这是**最小尺寸端切片（N=4~6 比特）**，仅覆盖尺寸分布低端，BQ 优势结论只能限定在该小电路子集上，不宜外推为全尺寸优势（作为 `major_caveat` 标注，无需将该数字判伪，报告中已写明 BQ 只在 8 电路×3 拓扑子集调度）。

---

## 3. 被审材料二：原生基前端对比（`ecr` / `cz` 硬件原生基）

被审文件：`verification_suite/results/native_basis_frontends.json`、`native_basis_frontends_rows.jsonl`。

1. **全量 480 行归档 JSONL 机械一致性核验**（`audit_native_basis.py` 自写统计）：
   - `seeds_twoq` 长度非 5 的行 = 0；`best5_twoq != min(seeds_twoq)` 行 = 0；`mean5_twoq` 均值不符行 = 0；`equiv_all_ok=False` 行 = 0（480 全 True）。
   - 从 JSONL 重算全部均值与 W/T/L，与 `native_basis_frontends.json` 的 `methods` 均值和 `wtl_vs` 对比：**0 处不一致**。
   - 全 40 电路独立重算均值（best5）与 W/T/L：
     - `brisbane`（原生 `ecr`）：`fpo` best5 均值 **110.4** vs `orig` **115.3** vs `tzap_o3` **117.375**；`fpo` vs `orig` = **11/29/0**；`tzap_o3` vs `orig` = 12/20/8（平均 `+2.075` 门，即 `tzap_o3` 更差）；`tzap_then_fpo` vs `tzap_o3` = **10/30/0**（零负）。
     - `torino`（原生 `cz`）：`fpo` best5 均值 **110.2** vs `orig` **114.6** vs `tzap_o3` **117.725**；`fpo` vs `orig` = **11/29/0**；`tzap_then_fpo` vs `tzap_o3` = **9/31/0**（零负）。
2. **独立全新重算**（≥15 电路×2 拓扑要求，实际做 **20 电路 × 2 拓扑 × 4 方法 × 5 种子**）：
   - 从归档 40 电路中按序隔位分层取 20 个电路（覆盖多个族），用自写 `transpile` 路由逻辑、`tzap` O3 / pytket `FullPeepholeOptimise` 预通道调用与自写 `my_count_2q` 计数，对 `orig`、`tzap_o3`、`fpo`、`tzap_then_fpo` 共 **160 个 method-unit 行（800 个 transpile 电路）** 重算 `seeds_twoq`（每方法 5 个种子 `{0,1,2,3,4}`）。
   - 结果：`seeds_twoq` 与归档 JSONL **逐元素完全一致 = 160/160**；`best5` 一致 = **160/160**；所有路由输出非原生 2q 残留门数最大值 = **0**（`ecr`/`cz` 计数与含 `cx/swap` 的广义 2q 计数完全一致）。
   - 对这 160 行的最优种子和次优种子路由电路共 **320 个物理电路**用本红队 `own_verify`（全 2^n 矢量探针重叠 + 精确酉检验）独立核验等价：**160/160 行两个种子均通过（320/320 电路通过）**。额外抽取 6 个原生基路由输出做 `X` 负对照：**6/6 全部检出**。
   - 20 电路子集上的独立重算统计同样复现方向：`fpo` best5 均值 98.8/98.05（brisbane/torino）低于 `orig` 106.25/105.15 和 `tzap_o3` 116.05/116.35；`fpo` vs `orig` = 9/11/0（两设备）；`tzap_then_fpo` vs `tzap_o3` = 8/12/0 和 7/13/0（均零负）。`tzap_o3` 在子集上 best5 均值高于 `orig`（W/T/L 6/8/6 和 7/7/6，说明 `tzap_o3` 单实例胜负互有但均值更差，全 40 均值结论稳健）。
3. **小口径披露**：归档 `equiv_all_ok` 定义为最优与次优两个种子通过（非全部 5 种子逐个核验），而 `best5` 指标所用的正是已核验的最优种子；`mean5` 均值涉及其余 3 个种子未逐一核验（本次抽样的 20 电路次优/最优全部通过，未发现问题）。列为一般性披露说明，不影响门结论。

---

## 4. 被审材料三：PhaseTopo 专科胜切片声明

被审文件：`runs/phaseopt/benchmark_results.csv`、`summary.json`、`PHASEOPT_ANALYSIS.md`、`corpus.py`、`runs/phaseopt/followup/` 下审计与原始文件、`src/phaseopt/pass_api.py`、`runs/phaseopt/followup/equiv_helpers.py`。

### 4.1 `pauli_z_trotter` 切片数字与族标签来源

- 从 CSV 原始行按 `part == 'main'`、`family == 'pauli_z_trotter'`，要求双方 `audit_equiv_ok == True` 且 `included_in_verified_stats == True` 且 `routed_2q` 非空（基线 `routed_2q > 0`）独立配对重算 `PhaseTopo_pure_L3` vs `orig_L3`：
  - **n = 22，W/T/L = 19/0/3，平均相对降低 = 9.048%（+9.05%）**——与报告完全一致。
  - Wilcoxon p（`zero_method='pratt'`, two-sided）= **1.463890e-4（报告 1.46e-4，完全一致）**。
  - `summary.json` 归档 CI 精确值为 `[5.2487, 13.1193]`（四舍五入即报告 `[5.25, 13.12]`）。本红队自写独立 20,000 次 bootstrap CI 为 `[5.24, 13.00]`（区间略差源于 bootstrap 重采样随机种子/行序的蒙特卡洛波动，下界 ~5.2% 远离 0，统计显著性稳健）。
  - 对 `tzap_O3_L3` 的族内 verified 对比重算：n=12、W/T/L=11/0/1、+14.4887%（报告 +14.49%）、p=9.77e-4——完全一致。
- **族标签来源**：`runs/phaseopt/corpus.py:166` 在语料生成函数 `build_main_corpus()` 中写死 `add("pauli_z_trotter", ..., pauli_z_evolution_circuit(...))`，`family` 在电路生成时即由生成器家族名赋予，**不可能根据 PhaseTopo 跑分胜负事后筛出**。这属于**按预定义 `family` 字段的探索性分层分析**（而非全库确认性假设检验）。
- **报告诚实性核查**：`PHASEOPT_ANALYSIS.md` 明确写出主集整体不占优和负收益区，本红队从 CSV 重算确认全部属实：
  - 主集整体 `PhaseTopo_pure_L3` vs `orig_L3`：n=170，W/T/L = **31/110/29**，平均 **-1.0647%**（报告 -1.06%），CI 跨 0，p=**0.677**（报告 0.68，不显著）；
  - vs `tzap_O3_L3`（verified n=120）：W/T/L = 36/47/37，平均 **-6.3043%**（报告 -6.304%），p=0.949；
  - `qaoa_er` vs `orig_L3`：n=16，W/T/L = 0/9/7，平均 **-14.5016%**（报告 -14.5% 负收益），p=0.0089。
  因此该切片是诚实披露的探索性优势区间，非伪造。

### 4.2 `audit_equiv_ok` 等价证明来源与严密性

- 22 个 `pauli_z_trotter` 的 `PhaseTopo_pure_L3` 行的 `audit_equiv_method` **100% 为 `selfcontained_exact_dyadic_blocks_global_phase`**。
- 阅读 `runs/phaseopt/followup/equiv_helpers.py` 的 `_FracPhaseBlock` 与块比对逻辑（第 39–145 行及 235–272 行）：
  - 使用 Python `fractions.Fraction` **精确有理数算术**（非浮点抽样）表示相位多项式系数（弧度单位）；
  - 先按 `{cx, rz}` 相位块与非相位边界门切分，要求两侧边界门序列完全一致（`bd1 == bd2`）、块数一致；
  - 每块分别比对 GF(2) 仿射线性变换（`rows` 掩码异或表与 `offsets`）以及每个非零奇偶掩码 `m` 的相位系数 `terms[m]` 模 `2π` 相等（`_angle_close_pi` 做 `diff % 2π` 包绕检查）；
  - **显式核对全局相位与块常数相位项之和**：`diff_const_rad + dgp_circuit_rad`（`pt_out.global_phase - orig.global_phase` 之差）模 `2π` 接近 0，防止差一个非平凡全局相位时误判等价（该标签本身含 `global_phase`）。
  - 对 H-free `{cx,rz}` 块，相位多项式是精确解析表示，因此这是**含全局相位的严格数学等价证明**（非状态向量抽样近似）。基线 `orig_L3` 的 `audit_equiv_ok` 则来自 `identity_logical_input_to_qiskit_route_l3`（恒等输入直接信任 Qiskit L3 路由酉保持，未逐行独立重验）——属已声明的口径约定，我们也在 hybrid 材料中独立重路由验证了 Qiskit L3 基线 24/24 等价通过，此约定列为小口径披露。
- 顺带确认：`tzap` 预通道在 CSV 审计与 holdout 原始行中确实有 **30 行（6 个任务 × 5 种子）被状态向量探针实测为不等价**（`equiv_logical_method` 含 `mintf_0.000000`/`0.00000187`，`equiv_logical_ok=False`），这些行全部被标为 `included_verified=False` / `audit_equiv_ok` 非 True 而**未进入 verified 统计**（verified 行中 `equiv_logical_ok=False` 数为 0）。这也反向证明本审计材料中“不等价不计为 verified 胜利”执行到位。

### 4.3 原生 holdout `tzap` 未核验子集与 ITT 口径核查

- 从 `runs/phaseopt/followup/holdout_raw.jsonl` 原始 5 种子行（种子 `[42,1,7,123,2024]`）独立重算：
  - `PT_pure` 与 `orig`：每个拓扑基下 39 任务 × 5 种子 = 195 行全部 `included_verified=True`（`orig` 的 `equiv_logical_method='identity'`）；`tzap` 与 `tzap_PT` 在每个拓扑基下各有 **85 行（17 个任务 × 5 种子）** 为 `included_verified=True`，其余 110 行中 **95 行（19 个任务 × 5 种子）为未核验 `None`**（`unverified_n_gt_22_non_h_free`，即 N>22 非 H-free 电路未做超大规模酉证明）和 **15 行（3 个任务 × 5 种子）为实测不等价 `False`**（合计 17 + 19 + 3 = 39 任务）。按“5 种子全部 verified 才取 mean5”计算，`tzap` 和 `tzap_PT` 各在 17 个任务上满足条件；取双方两成员均核验交集后为 **16 个任务**。
  - 严格“双方两成员均核验”口径下 `PT_port2` vs `base_port2`：从原始行独立重算得 **n=16，W/T/L = 1/13/2，平均相对变化 -0.157%（报告 -0.16%）**——与 `PHASEOPT_ANALYSIS.md` 表 3.1 完全一致。
  - 对称 ITT 口径（`fix_holdout_itt.py` 定义：未核验/超时成员独立回退到共同 `orig` 分数，再对组合内两成员取 min）：从原始行独立重算得 **n=37，W/T/L = 2/33/2，平均 -0.0376%（报告 -0.04%）**——与报告完全一致（注：`holdout_summary.json` 顶层旧 `comparisons` 里还残留旧版非对称 ITT 数字如 `PT_port2_vs_tzap` `[12,23,2]`，报告**没有**引用该旧数字，而是引用了 `clean_itt_and_by_family.clean_itt_symmetric_fallback` 中的对称回退版本，且 `n=37` 中有 33 个平局按 0% 计入、报告中明示平局口径，**没有把 ITT 平局冒充胜利**）。
  - `PHASEOPT_ANALYSIS.md` 明确写明 `tzap` verified n=16、ITT n=37、1 个超时按平局计入、2 个电路基线 2q 为 0 不计百分比，文字与原始数据、`holdout_summary.json` `clean_itt_and_by_family` 均吻合。

---

## 5. 汇总裁决与 caveat 清单

- **`overall_rating`**：`sound_with_caveats`
- **`integrity_gate_component_pass`**：`true`
  - 未发现伪造数据（基线重路由 24/24 种子列表精确复现，原生基 160/160 行 `seeds_twoq` 精确复现，全量 340 pkl 门数精确复现）；
  - 未发现标签/布局错位假等价或假胜利（布局契约独立验证器 64/64 pkl 通过、64/64 参考电路防调包一致，158/158 负对照 100% 检出）；
  - 未发现不公平基线预算（基线严格 5 种子，我方内部软墙钟预算偶尔少跑对我方自己更保守）；
  - 未发现非等价输出被计入胜利（本红队独立核验非等价且被标 OK 的样本数为 0；PhaseTopo 中 tzap 不等价行均被正确排除）；
  - 核心统计独立重算与报告全部吻合（允许浮点/bootstrap 蒙特卡洛舍入级差异）。
- **`major_caveats`（详见 `opt_integrity_redteam.json`）**：
  1. BQ 子集为 `sub[:8]` 运行前固定的**最小尺寸端切片**（n=4~6），`H_bqskit_topo` 11/10/0 外部有效性仅限小电路；
  2. 5 行 BQ `ibm20` 电路（含 4 行 `H_bqskit_topo` 胜场）as-written 含反向 `ecr`（无向边合规、酉等价与 2q 门数真实、严格有向重编译后 2q 数不变，`topology_edges_ok` 采用无向口径）；
  3. 管线内部软墙钟导致少数分支未启动或少跑种子，标题级“全部严格 best-of-5”表述略理想化（报告脚注已披露）；
  4. PhaseTopo +9.05% 为预定义族的探索性分层（整体 -1.06% 不显著、QAOA 负收益报告已如实披露）；基线 `orig` 等价标记采用信任 Qiskit 路由的恒等约定；
  5. 原生基归档 `equiv_all_ok` 仅核验最优与次优两个种子（`best5` 所用最优种子本身已核验）。
