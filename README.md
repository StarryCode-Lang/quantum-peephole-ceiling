# Q-research：拓扑感知量子电路优化与可证理论

聚焦真实硬件拓扑下的量子电路 2q 门数优化与机器可证理论（当前阶段只做科研与机器验证证据，不撰写论文）。

## 快速开始

```bash
# Python 3.12 环境（.venv）
uv pip install --python .venv -r requirements.txt
uv pip install --python .venv -e .

# 构建 Rust 原生重写引擎（纯 std，约 2 秒）
.venv/Scripts/python.exe native/build.py

# 运行测试（tests/ 下 6 个主题合并测试文件 + 两个自检模块）
.venv/Scripts/python.exe -m pytest tests/ src/benchmarks/tests_selftest.py src/hybrid_opt/tests_local/test_basic.py -q
```

## 统一 CLI（`qreach`）

```bash
.venv/Scripts/python.exe -m src.cli --help
# 优化单个 QASM（hybrid 默认走 H_leapfrog 管线）
.venv/Scripts/python.exe -m src.cli optimize --input <in.qasm> --methods qiskit_l3,tzap,hybrid,phase --topology line
# 在 180 个自包含基准套件上对比
.venv/Scripts/python.exe -m src.cli benchmark --limit 10 --topologies line,ibm_heavy_hex --methods qiskit_l3,phase
# 严格酉等价验证（线标签 / 布局契约对齐）
.venv/Scripts/python.exe -m src.cli verify-equiv --help
```

## 目录结构

| 路径 | 说明 |
|---|---|
| `native/`、`src/engine/` | Rust 原生重写搜索引擎及 Python 接口 |
| `src/hybrid_opt/` | 拓扑混合超优化（`H_leapfrog` 主力管线、`proc_sandbox.py` 硬超时沙箱、严验证器） |
| `src/phaseopt/` | 相位多项式与坐标 CNOT 块优化（H-free 相位块专科优化） |
| `src/optimisation/` | 参考重写景观 `certified_landscape.py`、精确 Weyl 综合 `exact_kak.py` |
| `src/rules_discovery/` | 规则挖掘、Quartz 匹配、QASM 解析与精确 Laurent 参数规则证明 |
| `verification_suite/` | `independent_equiv.py` 精确符号验证、`prereg_leapfrog.json` 与 `leapfrog_benchmark/` 预登记实验包、`results/` 核心审计与正式实验结果 |
| `formal/` | 拓扑受限纯 CNOT 精确直径/最优代价定理、Rust 验证器与机器证书 |
| `docs/SCIENCE.md` | 活科学叙事（结论、边界与下一步方向） |
| `docs/LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md` | 2027 全流程审计、bug 修复清单与正式盲测详报 |
| `docs/theory/THEOREM_REGISTRY.md` | 定理索引、前提边界与已证伪主张防伪记录 |
| `data/panels/leapfrog_confirm_v1.json` | 冻结的 36 电路预登记盲测面板（切勿用于调参） |
| `baselines/`、`data/` | 自包含 QASM 基准套件、Quartz 规则库、挖掘规则与原始基准 |

## 预登记确认实验复现

面板已持久化在 `data/panels/leapfrog_confirm_v1.json`；正式首轮结果归档在 `verification_suite/results/leapfrog_conf_v1/`。
重新跑一轮新实验（默认写到 `runs/leapfrog_bench/<tag>`，约 75 分钟）：

```powershell
.venv/Scripts/python.exe -m verification_suite.leapfrog_benchmark.run --tag conf_new --budget 12 --workers 3 --bq-cx-max 120
.venv/Scripts/python.exe -m verification_suite.leapfrog_benchmark.audit_outputs conf_new data/panels/leapfrog_confirm_v1.json
.venv/Scripts/python.exe -m verification_suite.leapfrog_benchmark.analyze conf_new data/panels/leapfrog_confirm_v1.json 12
```

## 结果解释原则

- 等价性按相位对齐 L2/Frobenius 残差或零容差符号域核验（拒绝 `rz(1e-4)` 微扰），禁止仅凭 `overlap ≈ 1` 判等价；跨工具对齐 `ip`/`fp` 或线标签，严格检查有向耦合边与原生基。
- 区分精确最优、有限预算搜索与启发式；盲测主结论以预登记 Holm 校正多重比较与 ITT 对称填补为准，不因均值离群拉动夸大优势。
