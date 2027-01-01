# AGENTS.md — Q-research 科研仓库指南

## 1. 科学定位与目标

本仓库是**量子电路优化与理论科研仓库**，当前阶段专注科研本身，**暂不撰写论文**。

- **优化目标**：在真实硬件拓扑路由后，比较并超越强基线（MURM/`tzap`、pytket `FullPeepholeOptimise`、Qiskit L3、PyZX、受限预算下的 BQSKit），指标包括：
  - **原生有向 2q 门数**（`cx` / `ecr` / `cz`，严格对齐目标拓扑原生 `basis_gates` 与**有向** `coupling_map` 边，且 `2q 指令总数 == 原生 2q 计数`，无未展开 `unitary`/`swap` 块）
  - 电路深度、逻辑 2q 门数、`T-count`
  - **同一墙钟预算**下的 `opt_wall_s`（预算匹配臂中位须落在 `[0.5B, 1.15B]`）
- **理论目标**：发现并证明有机器证书或严格数学证明支撑的非平凡定理（放入 `formal/` 与 `docs/theory/`）。

## 2. 环境事实与已实测工具陷阱（防重踩）

- **操作系统**：Windows 11（PowerShell 5 / Git Bash）；**Python**：3.12（`.venv/Scripts/python.exe`，用 `uv pip install --python .venv <pkg>` 装包）；**Rust**：`rustc` 1.97+（`native/build.py` 纯 std 构建 DLL）。
- **硬件**：4 物理核 / 8 线程、约 16 GB 内存、无 NVIDIA GPU、无 Docker。跑 wall-clock 基准时避免后台额外 CPU 任务。
- **离线拓扑**：`qiskit_ibm_runtime.fake_provider` 离线加载 69 个 `Fake*` 拓扑（Eagle 原生 2q 常为 `ecr`，Heron 常为 `cz`）。
- **已实测确认的正确性与计时陷阱（务必遵守）**：
  1. **`qiskit_aer==0.17.2` 静默忽略 `initial_statevector`**：必须把 `initialize(psi)` 或 Aer `SetStatevector` 直接放进**已分解的基础门电路**后再 `save_statevector()` 运行（初态制备指令本身不要 `transpile` 分解，否则随机态炸成上百万 CNOT）。
  2. **未分解复合门**：`qft`/`rccx`/`CircBox`/`unitary` 跨工具前必须分解到基础门；验证器 `to_sim_basis` 对 `unitary` 块应走 `.definition` 显式分解，不要调用 stock `transpile` 触发 KAK 近似。
  3. **非恒等 `ip`/`fp` 布局**：Qiskit `optimization_level>=2` 即使在完全图/线上也会重排 `final_layout`；pytket `tk_to_qiskit` 默认按寄存器名字典序列出且 `replace_implicit_swaps=False`。跨工具必须按线标签或显式 `(ip, fp)` 对齐，禁止位置盲 `Operator` 比对。
  4. **相位对齐 Frobenius 共轭方向**：若 `tr = trace(U_ref.conj().T @ U_proj)`，则 `U_proj ≈ (tr/|tr|) * U_ref`，计算 `||U_ref - ph*U_proj||` 时**必须 `ph = conj(tr / abs(tr))`**（写反会让带非零全局相位的等价电路残差变成 √2 被误杀）。禁止使用 `1 - |Tr|/d` 重叠判据——它对 `θ ≈ 1e-4` 的旋转有平方级失明（`overlap ≈ 1 - θ²/2 ≈ 1`）。
  5. **Qiskit 2.4.1 `opt_level>=2/3` 非精确近似（上游 `#16864`）**：`two_qubit_decompose.rs` 硬编码 `DEFAULT_FIDELITY = 1 - 1e-9` 且 `generate_sequence` 忽略 `approximate=False`（上游 OPEN `#16864`，未合并 PR `#16975`）。实测 QFT_17 路由后 L3 残差达 `4.32e-5`（精确 Weyl `fidelity=1.0` 同门数可恢复 `1e-14`）；含大量 `rx` 的 trotter 电路在 `opt_level=2/3` 块合并下也有 `~2.5e-8 ~ 1e-7` 残差（`opt_level=0/1` 为 `1e-15`）。**stock L3 基线保留原样作公平外部对比，但我方候选必须经过严格 L2 验证，精确需求用 `src/optimisation/exact_kak.py` 的 `exact_transpile`**。
  6. **禁止用 Python `daemon` 线程做外部编译器超时**：pytket 冷导入 `pytket.extensions.qiskit` 需 **4.5–6.7s**，首次 `FullPeepholeOptimise().apply` 内部初始化再花 **~2.2s**；放线程内计时会 100% 在导入期“假超时”，且超时后 daemon 线程继续占用 GIL 和信号量污染后续预算（实测外部墙钟远超报告值）。**一律使用 `src/hybrid_opt/proc_sandbox.py` 的预热常驻子进程沙箱**（超时 `taskkill /F /T` 硬杀进程树，杀树后惰性同步重生，禁止后台异步批量重生 import 子进程引发 CPU 抖动）；计时钟外对所有使用方对称微电路预热。子进程的 `stderr` 必须重定向到 `DEVNULL` 或临时文件，严禁用无人读取的 `PIPE`（Windows 4KB 管道写满即死锁）。
  7. **BQSKit 局部综合风险**：BQSKit 1.2.1 在非连通/非邻接分块上可能输出特征值谱改变的电路而内部 `error=0.0`；必须局部 4x4/Operator 严格验证并检查有向边。BQSKit 默认 `compile` 在 12s 预算下在本机几乎全部超时。
  8. **PowerShell 写代码文件陷阱**：PowerShell 5 的 `(Get-Content -Raw) -replace ... | Set-Content -Encoding utf8` 会注入 UTF-8 BOM、混合 CRLF，并可能按控制台宽度硬折长行破坏 Python 语法与引号配对。**修改 Python/JSON/Markdown 一律写 `.py` 脚本用 `pathlib.write_text(..., encoding="utf-8")` 执行**，不要用 `python -c "..."` 内嵌多层引号。

## 3. 依赖版本快照

已验证共存：`numpy==1.26.4`、`qiskit==2.4.1`、`qiskit-aer==0.17.2`、`pytket==2.18.0`、`pytket-qiskit==0.77.0`、`tzap==0.8.0`、`bqskit==1.2.1`、`pyzx==0.10.5`、`scipy==1.13.1`、`z3-solver==5.5.0.0`。升级前跑相关测试验证兼容性。

## 4. 精简后的目录结构（2027-01-01 大清理后）

- `native/`：Rust 原生重写搜索引擎（`src/`、`build.py`、`crosswalk.py` 基线对照）
- `src/engine/`：原生搜索引擎 Python 封装（`search.py`、`rules.py`、`encoding.py`）
- `src/optimisation/`：`certified_landscape.py`（Python 参考重写景观）与 `exact_kak.py`（精确 Weyl 绕行 Qiskit #16864）
- `src/hybrid_opt/`：拓扑混合优化——`pipelines.py`（`H_leapfrog` 主力管线 + `H_full_orchestra` LegacyPortfolio 基线）、`logical.py`（沙箱逻辑预优化）、`proc_sandbox.py`（预热硬杀沙箱）、`equiv.py`（严验证器）、`baselines.py`、`bqskit_blocks.py`、`topologies.py`
- `src/phaseopt/`：相位多项式 / CNOT 坐标块优化（`pass_api.py`、`coords_engine.py` 等；在 H-free 奇偶相位块上有稳定收益）
- `src/rules_discovery/`：规则挖掘、Quartz 匹配、QASM 解析与 `exact_parametric_proof.py`（精确 Laurent 证明）
- `src/benchmarks/`：线标签/布局等价检查、拓扑、统计工具与自检（`tests_selftest.py`）
- `src/wire_contract.py` / `src/cli.py`：跨工具线契约与布局推入、统一 CLI `qreach`（`optimize` / `benchmark` / `verify-equiv` / `search-window`）
- `verification_suite/`：`independent_equiv.py`（精确符号等价）、`prereg_leapfrog.json`（预登记确认协议）、`leapfrog_benchmark/`（确认实验包）、`results/`（核心审计结果与 `leapfrog_conf_v1/` 正式结果归档；旧 10x 记分牌与旧红队目录已退役）
- `formal/`：形式化证明稿、Rust 验证器与机器证书
- `docs/`：`SCIENCE.md`（活科学叙事）、`LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md`（全流程审计与预登记实验详报）、`REFERENCES.md`（已核验文献）、`theory/`（`THEOREM_REGISTRY.md` 定理索引）
- `baselines/`：`benchmark_suite_v1.json` + `suite_qasms/`（180 个自包含 QASM 基准，供 `qreach benchmark`）与 `pre_overhaul/`（crosswalk 参考窗口）
- `data/`：`benchmarks/`（原始 QASM 输入）、`rules/quartz_rule_library.json`、`discovered_rules/`（`verified_rules.json` 与 `parametric_rules.json`）、`panels/leapfrog_confirm_v1.json`（预登记冻结盲测面板，勿用于调参）
- `tests/`：6 个主题合并的测试文件
- `runs/`：新实验临时输出目录（gitignored，已清空旧垃圾；预登记面板与结果已迁出到上述持久路径）

## 5. 科学诚实原则与已废除规矩

1. **不编造**数据、运行时间或文献；没跑过的不要声称已验证。区分精确最优、有限预算搜索与启发式结果。
2. **跨工具公平比较**：同拓扑、同原生基、严格有向边、显式 `(ip, fp)` 或线标签对齐、严格酉等价核验（L2 残差 `<=1e-8` 或零容差符号域），写明预算与随机种子；失败/超时/非等价用对称 ITT 填补，禁止只挑胜场。
3. **探索与确认分开标注**：先在探索/合成集上设计，再在冻结盲测面板上做预登记确认（预登记后修改须写正式 amendment 并留痕）。
4. **已废除**：强制 lock 仪式、D 编号账本、哈希链/manifest 只读门禁、tier 晋升、`≤120 分钟`/`≤4 workers` 限制、每轮唯一假说、`NOT_READY_FOR_PAPER` 门与强制五段格式。旧 10x `metrics_spec` 记分牌也已退役。

## 6. Git 安全底线

- 不擅自 rebase/force-reset 已推送历史、不删除 tag、不修改 remote；仅在用户明确要求时 `git push`。
- 历史快照：只读 tag `pre-overhaul-2026-12-30`、本审计工作基线 commit `03f49391b`。
- 新实验输出写到 `runs/<name>/`；不要覆盖 `data/` 原始基准与 `formal/` 证书（`formal/verifiers/verify_all.py` 会重写 `verification_summary.json`，重跑前注意备份证书字节）。
