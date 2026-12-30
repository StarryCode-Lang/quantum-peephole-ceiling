# AGENTS.md — Q-research 科研仓库指南

## 1. 科学定位与目标

本仓库是**量子电路优化与理论科研仓库**，当前阶段专注科研本身，**暂不撰写论文**。

- **优化目标**：在真实硬件拓扑路由后，击败最强基线（MURM/`tzap`、pytket `FullPeepholeOptimise`、Qiskit L3、PyZX、BQSKit 拓扑感知综合），比较指标包括：
  - 原生 2q 门数（`cx` / `ecr` / `cz`，按目标拓扑原生基计）
  - 逻辑 2q 门数、`T-count`、电路深度
  - 同等优化质量下的墙钟时间（wall-clock）
- **理论目标**：发现并证明有机器证书或严格数学证明支撑的非平凡定理（放入 `formal/` 与 `docs/theory/`）。

## 2. 环境事实（陈述事实，非禁令）

- **操作系统**：Windows 11（Git Bash 与 PowerShell 均可用）。
- **Python**：3.12，虚拟环境位于 `.venv/`，解释器为 `.venv/Scripts/python.exe`（由 `uv` 管理；安装包用 `uv pip install --python .venv <pkg>`）。
- **Rust**：`rustc` / `cargo` 1.97 可用，可直接编写并用 `rustc -O` 或 `cargo build --release` 构建高性能原生引擎。
- **硬件资源**：4 核 8 线程、内存约 16 GB、无 NVIDIA GPU。按任务规模自行决定并行度与 worker 数；代码默认用 `os.cpu_count()` 自适应。
- **容器**：本机无 Docker 可执行环境，不要声称做过容器验证。
- **离线拓扑**：可通过 `qiskit_ibm_runtime.fake_provider` 离线使用 IBM 69 个 `Fake*` 真机拓扑。注意 Eagle/Heron 的原生 2q 门常为 `ecr` 而非理想 `cx`，比较门数时须对齐基与方向。

- **已实测确认的工具正确性陷阱（防重踩）**：
  - `qiskit_aer==0.17.2` 的 `sim.run(circ, initial_statevector=...)` **会静默忽略 `initial_statevector`**（实际只从真空 `|0>` 演化，多探针核验会退化成重复测真空而对真空不变的线置换失明）。正确做法：把 `initialize(psi)` 或 Aer 原生 `SetStatevector` 指令直接 prepend/append 到**已完全分解的基础门电路**上，不要对初态制备指令做 `transpile` 分解（n=20 随机态 `StatePreparation` 会炸成上百万 CNOT），再 `save_statevector()` 后批量 `sim.run` 并用整数下标取态。
  - 给 `AerSimulator` 或 `pytket` `qiskit_to_tk` 的电路若含未分解的 `qft`、`rccx`、`CircBox` 等复合指令，前者抛 `AerError: unknown instruction`，后者抛 `NotImplementedError` 转换失败；跨工具前先用 `optimization_level=0` 分解到基础门，或对转换失败如实记为错误而不是丢弃。
  - Qiskit 2.4 `optimization_level≥2` 即使在完全图上也可能产生非恒等 `final_layout`（零 SWAP 线重标号），跨工具比较必须按 `ip`/`fp` 或线标签对齐酉等价，位置盲 `Operator` 比对会出 `overlap=0.5` 假阴性。

## 3. 已验证共存的依赖版本（事实快照，非永久锁定教条）

当前已验证可共存的版本：`numpy==1.26.4`、`qiskit==2.4.1`、`pytket==2.18.0`、`pytket-qiskit==0.77.0`、`tzap==0.8.0`、`bqskit==1.2.1`、`pyzx==0.10.5`、`scipy==1.13.1`；新增可用 `z3-solver`、`qiskit-qasm3-import==0.5.0`。

需要升级或新增依赖时可以升级，升级前跑相关测试验证兼容性即可。

## 4. 目录结构

- `native/`：Rust 原生引擎源码
- `src/engine/`：搜索引擎 Python 封装
- `src/rules_discovery/`：规则自动挖掘
- `src/hybrid_opt/`：拓扑混合超优化
- `src/phaseopt/`：相位多项式 / CNOT 拓扑块优化（受门控专科候选）
- `src/optimisation/`：Python 参考重写景观（`certified_landscape.py`，pre 基线）与 Quartz 规则符号证明导入器
- `verification_suite/`：等价验证器、预登记 `metrics_spec.json` 与 `verify_claims.py` 记分牌装配器、基线评测脚本与独立红队报告
- `src/benchmarks/`：基准语料、拓扑与线标签/布局等价验证
- `src/wire_contract.py`：跨工具线契约 / 布局推入工具
- `src/cli.py`：统一 CLI `qreach`（子命令：`optimize`、`benchmark`、`verify-equiv`、`search-window`；运行 `.venv/Scripts/python.exe -m src.cli --help`）
- `formal/`：新定理证明与机器验证证书
- `docs/SCIENCE.md`：唯一活科学叙事（由主控维护）
- `docs/theory/`：仅保留成立的理论，索引见 `THEOREM_REGISTRY.md`
- `docs/REFERENCES.md`：精选文献
- `baselines/pre_overhaul/`：重构前基线实测
- `data/benchmarks/`：原始 QASM 输入
- `data/rules/quartz_rule_library.json`：Quartz 规则库
- `data/discovered_rules/`：挖掘得到的规则
- `data/benchmark_corpus/`：语料清单
- `tests/`：科学正确性测试（运行：`.venv/Scripts/python.exe -m pytest tests/ -q`）
- `runs/`：新实验输出目录（gitignored）

## 5. 科学诚实原则（底线，不是官僚流程锁）

1. **不编造**数据、实验结果、运行时间或文献；没跑过的代码不要声称已验证。
2. **区分最优性语义**：明确区分精确最优（exhaustive/exact）、有限预算搜索与启发式结果。有限视野/有限预算没找到改进 **≠** 全局不可优化，也不代表 `depth = ∞` 的 ceiling。
3. **跨工具公平比较**：不同编译器/引擎比较时必须按线标签（wire labels）或显式布局（layout）对齐，并核验酉等价（或含经典控制时的经典等价）；明确写出拓扑、原生基、优化预算与随机种子。
4. **探索与确认如实区分**：探索性数据挖掘得到的规律与预先设定的确认性假设要如实分开标注（推荐先写清假设再跑确认实验，但不搞强制审批仪式）。

### 已废除的流程规矩（明确不再执行）

以下旧规矩一律**废除**，不得再主动执行或要求他人执行：
- 强制 lock 仪式、D 编号偏差账本、C1/C2 哈希链
- 层级 tier / gate 晋升制度、manifest 钉死文件只读与哈希门禁
- `≤120 分钟` 时限、`≤4 workers` 并发上限、`每轮唯一假说` 限制
- `NOT_READY_FOR_PAPER` verdict 门、强制五段汇报格式

## 6. Git 安全底线

- 不擅自改写已提交历史（rebase / force-reset 已推送历史）、不删除 tag、不修改 remote；在用户明确要求推送时正常 `git push` 到 `origin`。
- 重构前完整快照保存在 tag `pre-overhaul-2026-12-30`，可用只读 `git show` 查看历史文件。
- 新实验输出写到 `runs/<name>/`，不要覆盖原始基准输入。
