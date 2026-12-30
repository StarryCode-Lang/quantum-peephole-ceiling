# E142 选题四问笔记（预注册前，≤1 页；2026-12-30）

1. **外部谁在乎？**
   - 用 Qiskit 编译栈并把 pytket pass 插进 `PassManager` 做混合编译的研究者与工具维护者。`pytket-qiskit` 官方 `TketPass` 的 docstring 明确写着 *"The tket compiler to be plugged in to the Qiskit compilation sequence"*，`TketAutoPass` 同样继承这条路径。IBM Benchpress（Nation et al., *Nat. Comput. Sci.* 2025, DOI `10.1038/s43588-025-00792-y`, arXiv:2409.08844）对各 SDK **只用原生管线**分别评测、且文中只报告拓扑结构验证而不做酉等价核验；因此混排管线（pass 插件）层面的正确性既不被 Benchpress 覆盖，也容易被"只跑原生栈"的评测漏掉。
2. **改变哪项具体判断或编译决策？**
   - 纠正两个错误直觉：(a) "跨工具错位只会发生在多寄存器命名/排序约定上（已知 issue #534）"——实测单寄存器电路只要 pytket pass 留下隐式线排列，`TketPass` 默认 `replace_implicit_swaps=False` 就静默删掉排列，改变电路酉矩阵；(b) "`tk_to_qiskit` 有 warning 就够了"——Python 默认 warning 过滤器在同一调用点对任意多损坏电路只打印 1 次警告（实测 5/5 非等价只出 1 条 `UserWarning`）。
   - 改变具体编译/评测决策：把 `FullPeepholeOptimise(allow_swaps=False)`（看起来最安全的"禁隐式交换"改法）与"在最终布局/经典读出映射里零门复合隐式排列"（pushdown，`WC-2`）区分开——`allow_swaps=False` 会丢掉 FPO 借隐式排列换来的 2q 优化收益（试点 `qpeinexact_n4` 路由 2q：`push` 18.6 vs `allow_swaps=False` 27.0；`qpeexact_n4` 9.2 vs 15.2）。同时纠正 E141 自身错误叙事：E141 在 `qpeexact_n8` 上把 `pytket` 名义 38% 路由 CX 下降称为"线错位造成的假优胜被 oracle 拦下"，但标签共轭后重叠为 **1.0**（含布局后路由酉重叠全为 1.0），真相是 **E141 oracle 按位置索引对齐 `ip/fp` 误杀了真实等价的优化结果**（pytket 寄存器重排只改变容器列出顺序，未改变 `(reg_name,index)` 线标签语义）。
3. **最强基线同口径做到什么？**
   - 路由强基线：Qiskit 2.4.1 原生 `transpile(..., backend=be, optimization_level=3, seed_transpiler=s)`（`s ∈ {0..4}`，同电路、同 NAM 基 `{h,x,rz,cx}`、同 `n` 物理比特拓扑 `line`/`hh`、同拓扑预算无限制截断）。
   - pytket 侧对照臂：官方 `TketPass(FullPeepholeOptimise())`（被审计对象）、`FPO(allow_swaps=False)` + 对齐、`FPO(allow_swaps=True)` + 显式 `replace_implicit_wire_swaps` 物化（严格等价基线）以及我们新增的 `SafeTketPass`（保持 `dag.qubits` 身份/顺序并物化隐式排列）。不把自实现替代冒充 `TketPass`：主假说直接调用官方 `pytket.extensions.qiskit.tket_pass.TketPass`。
4. **最快致命测试（已做预锁探索，不冒充确认）与 kill 条件；备选假说**：
   - 预锁探索（45 个探索电路，40 完成 5 超时；这些酉指纹全部排除出确认集）：官方 `TketPass` 在 6 个产生隐式排列的电路上 **6/6** 标签级非等价（`ov_label` 0.25–0.5）；单寄存器独立酉也有 3 个电路标签级非等价。若确认集（48 个两两酉指纹互不相同、从未被任何试点/探针 FPO 触碰的电路）的保守 ITT 标签级非等价率低于阈值（T1 < 5% 分位检验不过）、单寄存器非等价率过不了 2% 阈值（T2），或无声位置级重排过不了 T3，则相应分量诚实判 `FAIL`；若 T4 的 `pushdown` 相对显式物化非劣界失败或 `G_sound` 失败，则 `pushdown` 工程优势未获确认。
   - 备选假说 `Hb`（独立 α=0.05 家族，单独预注册）：`pushdown`（保留 FPO `allow_swaps=True` 且零额外量子门）在 `line` 上严格优于从源头禁隐式交换的 `noSwaps`（`allow_swaps=False`）——判据为预注册的 bootstrap 单侧下界 > 0、符号翻转检验 p < 0.05、LOCO 下界 > 0 且 `n_cc >= 30`。
