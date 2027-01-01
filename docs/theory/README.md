# `docs/theory/` — 理论索引与定理注册表

本目录保留定理总索引、与现役代码/测试直接对应的辅助定理专题，以及 `formal/` 机器认证 CNOT 拓扑定理的文献与补充探索材料。核心非平凡机器证明定理的证明稿、验证器与一键证书位于 [`formal/`](../../formal/README.md)。

已撤回草稿、已证伪猜想、旧审稿门/预注册流程备忘录，以及重构前围绕“扁平 listing 可曝光闭包 / 完备性价格 / 长度阶梯”旧实验框架撰写的 7 篇独立专题注记，均已在大清理中移除（唯一有保留价值的初等结论已压缩并入 `THEOREM_REGISTRY.md` §2；历史全文可在本地只读 git tag `pre-overhaul-2026-12-30` 中追溯）。

## 文件与材料清单

| 文件/目录 | 内容与标签 | 定位 |
|---|---|---|
| [THEOREM_REGISTRY.md](THEOREM_REGISTRY.md) | 全部成立结果的精确陈述、前提、证明位置与边界；末尾附**已撤回/已证伪防伪记录** | 引用任何定理前先查这里确认前提与状态 |
| [projective_commutation.md](projective_commutation.md) | `PC-1`、`PC-2` | 全局相位下相邻交换的充要条件、迹等价判定与 `HXHX = -XHXH` 紧边界；对应 `src/optimisation/certified_landscape.py` 的 `semantic_pair_relation` 与 `tests/test_landscape_commutation.py` |
| [wire_contract_pushdown.md](wire_contract_pushdown.md) | `WC-1`–`WC-3` | pytket ↔ Qiskit 隐式排列追踪与零门布局推入的消费者契约；对应 `src/wire_contract.py` 与 `tests/test_wire_contract.py` |
| [`../../formal/README.md`](../../formal/README.md)（证明稿在 `../../formal/proofs/`） | `LNN-D5`、`LNN-REV6`、`S-DIAM5`、`S-PERM`、`S-LT8`、`TR-*`、`P-1..P-4` 等 | 当前理论主体：拓扑受限纯 CNOT 精确直径与最优代价定理（`verify_all.py` 一键证书 + 独立理论红队 `passed: true`） |
| [supplementary/LITERATURE_AUDIT_CNOT.md](supplementary/LITERATURE_AUDIT_CNOT.md) | 经逐条 WebFetch/PDF 核实的文献新颖性审计 | 归属边界（KMS、Bosco、Q-Synth、Qin 等）与真实 arXiv/DOI 清单 |
| [supplementary/GENERAL_N_EXPLORATION_CNOT.md](supplementary/GENERAL_N_EXPLORATION_CNOT.md) 与 [supplementary/r7_and_star_z3/](supplementary/r7_and_star_z3/) | `R_7 ∈ [39, 48]` 补充区间、星图 Z3 有限扩展证书与 `LB_tree` 紧性负结果 | 有限范围补充证据（不作一般 n 外推） |

外部文献的精简核对总表见 [../REFERENCES.md](../REFERENCES.md)；全项目实验证据与边界见 [../SCIENCE.md](../SCIENCE.md)。

## 引用纪律（简洁版）

1. **陈述必须带前提与适用边界**：
   - 纯 CNOT 拓扑定理区分 **size（门数）** 与 **depth（并行深度）**、有限 `n` 精确证书与一般 `n` 命题；
   - `PC-1`/`PC-2` 是固定门多重集上的纯排列交换判据，不排除多门模板、共轭规则或 MURM 整段替换；
   - `WC-2` 零门推入只在消费者使用复合 `ip/fp` 映射（或末端测量同步经典比特重映射）时成立。
2. **严禁引用已撤回/已证伪结论**：详见 [THEOREM_REGISTRY.md](THEOREM_REGISTRY.md) 末尾防伪记录（`QMA-hardness`、`T-7` 普遍长度阶梯、`T-10`/`T-10′`、非空 AG 一般性、深度相变、扁平原型 listing 默认假设、纯射影交换优于 MURM 等）。
3. **避免小样本外推**：如单向链 `UT(n,2)` Cayley 直径在 `n=3..5` 拟合 `4n−4` 而在 `n=6` 即偏离（`19≠20`），任何闭式直径/循环代价公式都需解析证明或穷举证书。
