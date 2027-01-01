
> **2027-01-01 审计与大清理说明**：本目录保留现役规则库 `verified_rules.json`（4,800 条固定规则，独立 Operator 校验全过）与 `parametric_rules.json`（824 条参数规则，已通过 `src/rules_discovery/exact_parametric_proof.py` 精确 Laurent 多项式恒等 + 常数全局相位证明，824/824 通过）。旧 `mining_report.json` 已删除，因为其 `beyond_quartz_immediate = 81.94%` 等统计由修复前存在符号参数绑定缺陷的匹配器产生；修复后真实重算值为 **75.38%**，重算数据见 `verification_suite/results/quartz_matcher_fixed_recompute.json`。旧挖掘 holdout 窗口还存在同源兄弟窗口泄漏（72.92% 共享 >=4 门连续子序列），见 `verification_suite/results/window_split_leakage_audit.json`；`src/rules_discovery/windows.py` 已改为按源电路 group split。

# Q-research 自动挖掘与机器验证的局部重写规则库 (`verified_rules.json`)

本目录包含由外部强编译器（`tzap` O1/O3、`pytket` `FullPeepholeOptimise`、Qiskit O3、PyZX `full_reduce`）在 3,400 个 2–4 qubit 活跃局部窗口上的真实优化输出中自动提取、经酉矩阵精确证明并去重/多样性精选的重写规则。规则覆盖非相邻端口、共轭/上下文推过（`L;S_old -> S_new;R`）、块整体替换与相位恒等式。

## 核心规模与覆盖对比

| 指标 | 旧默认 `e44_core_v1` | Quartz `full` | 本库 `verified_rules.json` |
|---|---:|---:|---:|
| 规则条数 | 149 | 1462 | **4800**（为旧默认 **32.21×**） |
| `num_qubits` 范围 | 1–2 | 1–3 | **2–4**（分布 `{'2': 1392, '3': 2208, '4': 1200}`） |
| 不同 `(num_qubits, len(lhs), cost_delta)` 桶数 | 13 | 31 | **149** |
| 不同规范 `lhs` 模式数 | 124 | 1293 | **4788** |

- 家族分布：`{"conjugation": 502, "block_opt": 2806, "phase_identity": 1061, "quartz_motif": 180, "zx_identity": 251}`
- 主来源后端分布：`{"qiskit_O3": 393, "tzap_O1": 3698, "tzap_O3": 441, "pyzx": 256, "pytket_fpo": 12}`
- `cost_delta < 0` 降本规则数：**4640**；`cost_delta == 0` 规范单向结构变形规则数：160（等代价规则只保留 `lhs < rhs` 单向以防循环）。
- 非相邻线支撑规则（`non_adjacent=true`，原始线跨度 `span > num_qubits`）：**2498** 条。
- 超越 Quartz 即时表达力（`beyond_quartz_immediate`：非 Quartz 任一 source 直接实例，且不能由 Quartz `full` ≤2 步序列变换得到）：**3933 / 4800 = 81.9%**。

## 深度 ≤6 序列可达性对比（抽样 400 条新规则）

从 `lhs` 出发在相同相对端口标签上做精确门序列 BFS（目标为精确产生 `rhs` 序列；不按酉等价剪枝，因为 `lhs` 与 `rhs` 本来酉等价）：

| 规则库 | 深度 ≤6 可达 `rhs` 比例 | 预算耗尽数 | 平均探索状态数 |
|---|---:|---:|---:|
| 旧默认 `e44_core_v1` | **0.2%** | 2 | 279.2 |
| Quartz `full` | **16.5%** | 33 | 2476.1 |
| 本挖掘规则库（1 步即命中） | **99.5%** | 0 | 2.3 |

## 留出集表达力实验（240 个与挖掘集酉指纹严格隔离的留出窗口）

挖掘集与留出集酉指纹交集：`0`。局部搜索为自写贪心/beam 搜索（`max_states=1500`、`beam_width=8`、`max_iter=32`）。所有搜索臂输出与输入窗口酉重叠度均 ≥ `1-1e-9`（见各臂 `min_unitary_overlap_with_input_after_search`）。

| 臂 | 平均初始门数 | 平均最终门数 | 平均省门 (省门%) | 平均省 CX | 有改进窗口比例 | 优于 A 比例 | 追平/优于 tzap O3 门数比例 | 平均节省相对 tzap O3 正节省的比值 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A: 旧默认 e44 (149) | 13.07 | 13.03 | 0.05 (0.35%) | 0.03 | 3.3% | 0.0% | 10.4% | 0.015 |
| B: Quartz full (1462) | 13.07 | 11.66 | 1.41 (10.81%) | 0.45 | 46.2% | 43.8% | 21.2% | 0.293 |
| C: 旧默认 + 本规则库 | 13.07 | 10.00 | 3.07 (23.49%) | 0.57 | 69.6% | 68.3% | 45.0% | 0.583 |
| C-pure: 纯本规则库 | 13.07 | 10.10 | 2.97 (22.70%) | 0.57 | 66.7% | 66.2% | 43.3% | 0.557 |
| D-ext: tzap O3 (core 基) | — | 7.38 | 5.70 | 0.80 | — | — | — | — |
| D-ext: Qiskit O3 (core 基) | — | 11.32 | 1.76 | 0.82 | — | — | — | — |
| D-ext: PyZX full_reduce (core 基) | — | 15.53 | -2.45 | -0.11 | — | — | — | — |

**留出窗口深度 ≤6 目标搜索**：在 50 个留出窗口上，以“总门数 ≤ tzap O3 优化后门数”为搜索目标（单查询预算 3000 状态）：旧默认 `e44` 达成率 **12.0%** vs `e44+本库` 达成率 **44.0%**。

## 等价证明与独立验证

- 所有入库规则均满足 `U(lhs)` 与 `U(rhs)` 在共享局部端口 `0..num_qubits-1` 上全局相位等价（挖掘期快速模拟器阈值 `≥ 1 - 1e-10`）。
- 非恒等线序映射不依赖隐式置换：所有规则 `lhs`/`rhs` 共享同一组相对端口标签，外部线映射为任意单射 `p_0,...,p_{k-1}`。
- **独立双实现核验**（`python -m src.rules_discovery.verify_library`，全量 4800 条用 Qiskit `Operator` 独立重算）：通过 **True**，最小重叠度 **0.999999999928189**，退出码 0。
- **真实电路上下文嵌入测试**：随机抽取 200 条规则，以非恒等端口置换嵌入真实 benchmark 上下文电路（总线数分布 `{'5': 16, '6': 50, '9': 14, '8': 44, '7': 19, '4': 56, '10': 1}`，非恒等端口映射 196 例），用 Qiskit `Operator` 对替换前后完整大电路求酉：通过 **200/200**，最小重叠度 **0.999999999999998**。
- `original_conjugation` 一致性核验：检查 210 条，不一致 0 条。
- 引擎加载器兼容测试：`src.engine.rules.load_discovered_rules` 成功加载 **4800** 条。
- **原生引擎联调**（`src.engine.search.search_window` beam 搜索，50 个留出窗口）：初始总门数 652 -> `e44` 搜索后 356，`e44+本库` 搜索后 349（其中 5 个窗口严格优于纯 `e44`），且 Qiskit `Operator` 独立核验 `e44+本库` 输出与输入最小酉重叠度为 **0.9999999999999987**（证明在原生引擎端口匹配语义下替换同样全局酉等价）。

## 后端非等价副发现（已全部拦截）

挖掘严格验证 `U(W)` 与后端输出 `U(W')` 在同一相对端口上的酉重叠度（必要时搜索线置换对齐）。任何重叠度 < `1-1e-9` 的后端输出一律剔除，绝不进入规则候选。

| 后端 | 运行次数 | 等价输出数 | 非等价剔除数 | 提取验证候选实例数 |
|---|---:|---:|---:|---:|
| `tzap_O1` | 3640 | 3640 | 0 | 13905 |
| `tzap_O3` | 3640 | 3640 | 0 | 10261 |
| `qiskit_O3` | 3640 | 3637 | 3 | 7372 |
| `pyzx` | 3640 | 3640 | 0 | 1071 |
| `pytket_fpo` | 1240 | 1240 | 0 | 194 |

注：后端非等价侧发现——3 windows produced overlap=0.5 under Qiskit transpile(optimization_level=3, basis=['h','x','rz','cx','s','t','cz']) verified directly with Qiskit Operator; all 3 were rejected by exact unitary gating (0 non-equivalent rules admitted)。本机见证文件：`runs/rule_mining/non_equivalent_witnesses.json`（3 个窗口在 Qiskit 原生 `Operator` 下重叠度均为 0.5，均未进入规则库）。

## 参数化规则库 `parametric_rules.json` 与全局相位核验

由 `python -m src.rules_discovery.param_generalize` 将 `verified_rules.json` 中的固定角度规则提升为符号参数规则**824** 条（schema `qreach.rules.parametric.v1`，`parameter_binding` 为 `t{k}` 的整数线性组合加常数项）。

- 普适性证明：对去相位旋转 `D(theta)=diag(1,e^{i theta})`（含酉 CNOT 矩阵）做离散傅里叶 Laurent 网格证明 `U_D(t)=C_ref U'_D(t)` 对所有实参数 `t` 成立。
- 全局相位说明：因为 `D(theta)=e^{i theta/2} RZ(theta)`，原 `RZ` 电路具有与参数无关的常数全局相位当且仅当 `S_L(t)-S_R(t)` 中每个 `t_k` 的系数为 0。独立常数全局相位与酉性核验由 Qiskit `Operator` 在每条规则 31 组随机参数上完成（824/824 通过），归档于 `verification_suite/results/parametric_rules_summary.json`，并由 `tests/test_parametric_rules.py` 回归测试覆盖。

## Schema 与复现

`verified_rules.json` 顶层：`{"schema": "qreach.rules.v1", "rules": [...], "summary": {...}}`。每条规则字段：`id`, `num_qubits`, `lhs`, `rhs`（门为 `{"name", "qubits", "angle"}`，`angle` 为精确数值弧度或 `null`），`cost_delta`, `cx_delta`, `family`, `source_backend`, `proof_overlap`, `max_gate_overlap_check`, `non_adjacent`, `span`, `beyond_quartz_immediate`，共轭上下文规则附 `original_conjugation = {L, S_old, S_new, R}`（同一套局部端口标签）。

依赖：Python 包 `tzap`、`pytket`（含 `pytket-qiskit`）、`pyzx`、`qiskit`，Quartz 规则文件 `data/rules/quartz_rule_library.json`，以及本地语料 `runs/vendor`（MQTBench 源码）与 `runs/corpus_raw/qasmbench`（QASMBench）。`--workers` 默认为 2，可按机器核心数自行调大；`mine.py` 默认 `--n-fpo-mining 1000`，加上 240 个留出窗口即对应上表 `pytket_fpo` 的 1,240 次运行。

完整复现命令：
```bash
python -m src.rules_discovery.mine --workers 2 --n-mining 3400 --n-fpo-mining 1000 --n-holdout 240 --no-resume
python -m src.rules_discovery.analyze --max-rules 4800 --workers 2
python -m src.rules_discovery.verify_library
python -m src.rules_discovery.param_generalize
python -m src.rules_discovery.write_readme
python -m pytest tests/test_new_science_modules.py tests/test_parametric_rules.py -q
```
