# Q-research：量子电路拓扑感知优化与可证理论

Q-research 是一个研究**真实硬件拓扑下量子电路优化**与**可机器验证理论**的科研仓库。

当前阶段聚焦科学问题本身（暂不撰写论文），核心目标是：

1. **击败最强编译/超优化基线**：在真实量子硬件拓扑（如 IBM Eagle/Heron，原生 2q 门常为 `ecr`）路由后，于原生 2q 门数（`cx`/`ecr`/`cz`）、逻辑 2q 门数、`T-count`、电路深度以及同等质量下的墙钟时间上，超越 MURM/`tzap`、pytket `FullPeepholeOptimise`、Qiskit L3、PyZX 和 BQSKit 拓扑感知综合。
2. **证明非平凡定理**：围绕局部优化的可达性、搜索完备性与电路结构下界/上界，建立附带严格数学证明或机器验证证书（如 SMT 证书）的理论结果。

最新科学进展、有效结论与待解问题统一见 [`docs/SCIENCE.md`](docs/SCIENCE.md)。

## 快速开始

### 环境要求

- Python 3.12（本仓库开发环境由 `uv` 管理，虚拟环境在 `.venv/`）
- Rust 1.97+（`rustc` / `cargo`，用于原生搜索引擎）
- 无 GPU 亦可运行（CPU 多核自适应并行）

### 安装与构建

```bash
# 创建环境（如已有 .venv 可跳过）
uv venv --python 3.12 .venv

# 安装依赖（按 pyproject.toml / requirements 安装）
uv pip install --python .venv -r requirements.txt
uv pip install --python .venv -e .

# 构建 Rust 原生引擎（纯 std、零第三方 crate，约 2 秒）
.venv/Scripts/python.exe native/build.py
```

### 运行测试与工具

```bash
# 运行科学正确性测试
.venv/Scripts/python.exe -m pytest tests/ -q

# 统一 CLI（子命令：optimize / benchmark / verify-equiv / search-window）
.venv/Scripts/python.exe -m src.cli --help
.venv/Scripts/python.exe -m src.cli optimize --input <circuit.qasm> --methods qiskit_l3,tzap,hybrid,phase --topology ibm_heavy_hex
```

离线环境可直接加载 IBM 69 个 `Fake*` 真机拓扑：

```python
from qiskit_ibm_runtime.fake_provider import FakeKyiv
backend = FakeKyiv()  # 查看 backend.target 获取原生门集与耦合拓扑
```

## 仓库结构

| 路径 | 说明 |
|---|---|
| `native/` | Rust 高性能原生搜索引擎源码 |
| `src/engine/` | 搜索引擎 Python 封装与接口 |
| `src/rules_discovery/` | 基于等价变换的规则自动发现与挖掘 |
| `src/hybrid_opt/` | 拓扑混合超优化（结合基线编译器与局部/全局搜索） |
| `src/phaseopt/` | 相位多项式（phase polynomial）块优化（受门控专科候选；主实验 Pauli-Z 阶梯族有效） |
| `src/optimisation/` | 证明携带局部重写景观的 Python 参考实现（`certified_landscape.py`）与 Quartz 规则符号证明导入器 |
| `verification_suite/` | 精确等价验证器、预登记记分牌规范与装配器、原生基评测脚本与独立红队报告 |
| `src/benchmarks/` | 基准语料加载、硬件拓扑、线标签/布局等价检查与相位多项式等价模块 |
| `src/wire_contract.py` | 跨工具线契约与布局推入工具，保证不同编译器输出可公平对齐 |
| `src/cli.py` | 统一 CLI `qreach`（`optimize` / `benchmark` / `verify-equiv` / `search-window`） |
| `formal/` | 新定理的形式化证明与机器验证证书 |
| `docs/SCIENCE.md` | 唯一活科学叙事：当前最强结果、基线对比与开放问题 |
| `docs/theory/` | 经核验成立的理论文档与 `THEOREM_REGISTRY.md` 定理索引 |
| `docs/REFERENCES.md` | 精选参考文献 |
| `baselines/pre_overhaul/` | 重构前基线实测数据 |
| `data/benchmarks/` | 原始 QASM 基准输入 |
| `data/rules/quartz_rule_library.json` | Quartz 等价规则库 |
| `data/discovered_rules/` | 自动挖掘得到的新规则 |
| `data/benchmark_corpus/` | 基准语料清单与元信息 |
| `tests/` | 科学正确性与等价性测试 |
| `runs/` | 实验输出目录（不入库） |

## 结果解释原则

- 区分**精确最优**、**有限预算搜索**与**启发式结果**；局部窗口未找到更优解不等于电路全局不可优化。
- 跨工具比较必须对齐物理线标签或显式布局，并核验酉等价；报告指标时注明原生门基与目标拓扑。

## 许可证

见 `LICENSE`。
