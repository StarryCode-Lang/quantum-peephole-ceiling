# `docs/theory/` — 成立理论专题索引

本目录只保留经核对数学上成立（或明确标注为文献事实/精确枚举）的专题理论文档，以及权威结果注册表。所有已撤回草稿、已证伪猜想、审稿门/预注册合同/P 编号流程备忘录与旧论文阶段材料均已删除（完整快照见本地只读 git tag `pre-overhaul-2026-12-30`）。

## 阅读顺序与文件清单

| 文件 | 内容与标签 | 一句话定位 |
|---|---|---|
| [THEOREM_REGISTRY.md](THEOREM_REGISTRY.md) | 全部成立结果的精确陈述、前提、证明位置与边界；末尾附**已撤回/已证伪防伪记录** | 引用任何定理前先查这里确认前提与状态 |
| [exposability_criterion.md](exposability_criterion.md) | `EX-1`：相邻交换可曝光 iff 中间门与两端均独立 | 基础交换可达性判据（`O(m·W)` 零搜索判定） |
| [closure_termination_and_optimality.md](closure_termination_and_optimality.md) | `CL-L1/L2`、`CL-2`、`CL-C1`、`CL-3`、`CL-4` | 闭包终止性、单趟区间调度最优与交换饱和不动点证书 |
| [decidability_frontier.md](decidability_frontier.md) | `DF-5`、`DF-6`（含 `⟨h,x⟩` 8 阶群参数更正） | 序类/内容类判定边界与规则库源长度不足的下界 |
| [diameter_bound.md](diameter_bound.md) | `T-9`：`L*(m) ≤ min(m, D+1)` 与 `T-9-C2` | 用片段 Cayley 直径封顶完备性阈值，证伪普遍长度阶梯 |
| [clifford_diameters_and_length_floor.md](clifford_diameters_and_length_floor.md) | `PD-1`–`PD-3`、`LF-1`、`LF-C1` | 2q Clifford 在 `{h,x,rz,cx}` 下直径为 **9**（非 7）与长度下界计数 |
| [bv_lower_bound.md](bv_lower_bound.md) | BV $k+2$ 构造恒等式、`BV-A`、`BV-B`、`BV-C` | BV 电路显式 $k+2$ 构造与受限下界（全局最优仍开放） |
| [rotation_gap.md](rotation_gap.md) | `RG-L1`、`RG-P1`、阻断机制、Hadamard 湮灭墙 | 相位多项式片段内绝对旋转下界与 `Σ` 非酉不变量证明 |
| [projective_commutation.md](projective_commutation.md) | `PC-1`、`PC-2` | 全局相位下相邻交换的充要条件、迹等价判定与 `HXHX = -XHXH` 紧边界 |
| [wire_contract_pushdown.md](wire_contract_pushdown.md) | `WC-1`–`WC-3`（初等排列矩阵引理与接口契约） | pytket ↔ Qiskit 隐式排列追踪与零门布局推入的消费者边界 |
| [`../../formal/README.md`](../../formal/README.md)（证明稿在 `../../formal/proofs/`，本表登记见 [THEOREM_REGISTRY.md](THEOREM_REGISTRY.md) §7） | `LNN-D5`、`LNN-REV6`、`S-DIAM5`、`S-PERM`、`TR-*`、`P-1..P-4` 等 | 拓扑受限纯 CNOT 精确直径与最优代价定理（一键 `verify_all.py` 全绿证书 + 独立理论红队 `passed: true`） |
| [supplementary/LITERATURE_AUDIT_CNOT.md](supplementary/LITERATURE_AUDIT_CNOT.md) 与 [supplementary/](supplementary/) | `formal/` 定理的独立文献新颖性审计、一般 n 探索记录与 `R_7∈[39,48]` / 星图 Z3 补充证书 | 文献边界与有限范围补充证据（不含未经证明的一般 n 外推） |

相关外部文献核对结果（arXiv/DOI 与定理边界）汇总在 [../REFERENCES.md](../REFERENCES.md)。

## 引用纪律（简洁版，不设繁琐流程规矩）

1. **允许自然命名，允许清晰标签**：可以直接写"可曝光判据""直径界"，也可以写 `EX-1`、`T-9`；不强制 namespace 前缀，也不要写孤立的 `"Theorem 5"` 这种在旧稿间编号冲突的裸数字编号。
2. **引用结论必须带上它的适用边界**：
   - 交换类结果绑定交换关系 $\bot$；闭包不动点只排除单对可曝光重排，不排除多门模板或 MURM 等子电路替换；
   - 有限片段直径与阈值结论绑定具体生成元集（2q Clifford 在原生 `{h,x,rz,cx}` 下是 $D=9$；旧 $D=7$ 是子群）；
   - BV $k+2$ 是已证构造，对一切 $n$ 的全局最优未证；
   - `WC-2` 零门推入只在消费者遵守复合布局/经典比特映射契约时成立。
3. **严禁引用已撤回/已证伪结论**：详见 [THEOREM_REGISTRY.md](THEOREM_REGISTRY.md) 末尾防伪记录（`QMA-hardness`、`T-7`、`T-10`/`T-10′`、非空 AG 一般性、深度相变、扁平原型 listing 默认假设、纯射影交换优于 MURM 等）。这些结论已证伪或撤回，任何论文、注释、提示词中都不得复活。
4. **与当前主战场的关系**：当前研究主线是**拓扑感知的电路优化与对强基线（真实 `tzap`/MURM、tket FPO、Qiskit L3、BQSKit 等）的超越**。本目录的交换/相位多项式/线契约结果提供可靠的**正确性判据、下界工具与接口安全边界**，而不是旧"表示天花板"论文叙事。
