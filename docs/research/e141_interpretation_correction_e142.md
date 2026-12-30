# E141 物理归因纠偏声明（E142 / R35 发现，2026-12-30）

本文件**不修改** E141 的任何冻结测量产物（`runs/e141_topology_superopt/raw_rows.csv`、`summary.json`、`verifier_report.json`）、不修改 `docs/research/prereg_e141_lock.json` 原字节，也不把 E141 的锁定 `Hb` 事后提升为确认性 PASS。它只更正 `CURRENT_SCIENCE.md` 与 `e141_closeout_and_redteam_response.md` 中对 E141 `G_sound` 失败根因的**物理归因解释**。

## 1. E141 当时的说法（现撤回其因果解释）

E141 收尾叙事（原 `CURRENT_SCIENCE.md` §3.4 与 §4 第 7 条、`handoff.json`）写道：
- "`pytket` 失败根因（跨工具适配器寄存器排序陷阱，非 FPO 算法近似误差）……不做 FPO 的纯转换 round-trip 也产生同样 `0.002533` 重叠……未对齐时 `pytket` 在 `qpeexact` `line8` 上看似把 CX 从 `159.0` 降到 `97.6`（约 38% 假优胜），实际路由的是错位的线排列电路。**独立酉 oracle 拦下了这一假优胜**。"
- 由此进一步断言该 38% CX 下降是"假优胜"（假阳性基线优势），并把"`qiskit_to_tk`→`tk_to_qiskit` round-trip 制造假 CX 优胜"列入已死路线。

## 2. 本轮独立复核坐实的真相（预注册前探针 `runs/probe_label_contract/probe1.py`）

1. **E141 驱动本身物化了隐式交换**：`scripts/run_e141_topology_superopt.py:87–91` 的 `run_pytket_fpo` 明确执行了 `tk.replace_implicit_wire_swaps()` 后才 `tk_to_qiskit(tk)`。因此 FPO 在 pytket 内部使用的隐式线排列**已被转成显式 SWAP 门**，不存在隐式排列被丢弃的问题。
2. **纯 round-trip 与 FPO 输出在 `(reg_name,index)` 线标签下都严格等价于输入**：
   - `qc0`（`qpeexact_n8` 经 `basis_gates=['h','x','rz','cx']`、`opt=0` 预处理）寄存器为 `[('q',7),('psi',1)]`；`tk_to_qiskit(qiskit_to_tk(qc0))` 只把寄存器按 pytket 字典序重排成 `[('psi',1),('q',7)]`，所有门仍作用在**同一个 `(reg_name,index)` 线标签**上。
   - 按位置直接比 `Operator`：重叠 `0.002533`；按 `(reg_name,index)` 标签共轭对齐后：纯 round-trip 重叠 **`1.000000000000`**，FPO（物化隐式 SWAP）逻辑输出标签对齐重叠 **`1.000000000000`**。
3. **E141 的"38% CX 下降"在标签+布局契约下是真实的路由 2q 降低，不是酉不等价的假优胜**：对 `line8`（8 物理比特链），用 Qiskit L3 同一参数路由（5 个 routing seeds）并按标签一致地映射 `initial/final_index_layout`（对每个逻辑标签 `L` 找到它在 `q_pre` 中的位置 `j`，取 `ip[j]`/`fp[j]`），独立复算得：
   - `orig_qc0` 平均路由 2q = `163.4`，5/5 种子酉重叠 = `1.0`；
   - `pytketFPO_rt`（带物化隐式 SWAP）平均路由 2q = `104.0`，5/5 种子酉重叠 = **`1.0`**（幺正误差 ~1e-15）。
   - 纯 round-trip（不做任何 FPO 优化，仅重排寄存器）平均 `162.2` CX——说明这 36% 量级的 2q 下降主要来自 **FPO 的逻辑优化本身**，而不是寄存器重排（寄存器重排只额外贡献约 1 CX 的布局初值变化）。（注：`104.0/163.4` 来自 `probe1.py` 独立环境复算，与 E141 冻结 CSV 中的具体数值因预处理/调用细节略有差异，此处只用同一脚本内的配对比较证明等价性与方向；E141 冻结 CSV 原数值原封不动保留。）
4. **真正的缺陷在 E141 的验证器 `equiv_check_one_row`（`scripts/verify_e141_topology_superopt.py:96–108`）**：
   - 该函数接收路由电路的 `ip`（`initial_index_layout`）和 `fp`（`final_index_layout`），其中 `ip[j]` 是**被路由电路 `q_pre` 的第 `j` 个位置线**对应的物理线。
   - 验证器却直接把这些位置 `j` 当作原始参考电路 `qc0` 的位置（`in_rows` 把 `qc0` 第 `i` 位的比特映射到 `ip[i]`）。由于 `tk_to_qiskit` 把 `q_out` 的位置 0 变成了 `psi[0]`（`qc0` 中 `psi[0]` 在第 7 位），`ip[0]` 实际是 `psi[0]` 的物理初位置，却被当成 `q[0]` 的物理初位置——**8 根线的输入/输出标签全部被错位了一个置换 π**。
   - 因此 E141 的独立 oracle 在该多寄存器情形**没有"拦下假优胜"，而是产生了假阴性（误杀了真实等价的电路）**；`0.002533` 与纯置换错位重叠一致，正是这个错配的特征值。对比之下，Qiskit 原生 `transpile` 本身就允许并跟踪任意非平凡 `initial_layout`/`final_layout` 排列；只要输入/输出映射在**同一标签域**内自洽，`ip`/`fp` 非平凡完全合法。

## 3. 对 E141 结论与账目的精确处置

- **撤回**"E141 `qpeexact_n8` 的 pytket 路由 CX 大降是非等价错位电路造成的假优胜、被独立酉 oracle 正确拦下"这一物理归因。保留冻结 CSV 中的原始数值作为历史测量记录，不改一个字节。
- **E141 锁定终判 `INVALID_VERIFIER_REJECTED` 与 `Hb` 隔离作为历史协议事实保留**（因 E141 锁定 oracle 在当时确实返回 `overlap < 阈值`，按事前锁定规则机械触发了 `G_sound` 失败）。我们**不**在事后把 E141 的 `Hb` 改判为 PASS（那属于锁后改口径）。但应明确：`Hb` 在 E141 未成立的原因**不是已证实 pytket 基线不等价**，而是 **E141 锁定验证器的标签-位置映射缺陷导致的误杀**，故 `Hb` 在 E141 属于**验证器伪阴性导致的未有效检验**，而不是已被证伪或已证实的基线非等价。
- **保留仍然成立的 E141 结论**：E141 关于 `f_adj` 分片 `P1` 的 n=3 退化 bootstrap 伪 PASS 撤回、`P2/P3/P4` `INCONCLUSIVE`、逻辑总门最小化不保证路由后 2q 收益的观察，均基于 `tzapO1`/`tzapO3`/`Qiskit_L3` 臂（它们 `qregs` 顺序未发生跨寄存器重排，855/855 标签/位置一致重叠通过）与统计分析，不受本次纠偏影响。
- **本轮 `WC-1`/`WC-3` 的新定理正好刻画了这类错误**：`O_pos` 与 `O_lbl` 在寄存器重排下严格分离（`WC-3`）；`pytket` 转换器保持 `(reg_name,index)` 线标签语义（issue #534 的字典序约定只改变寄存器列出顺序），真正的跨工具契约要求是**任何下游比较器（包括"独立 oracle"自身）在映射 `ip`/`fp` 或 `Operator` 时必须按线标签对齐，而不能假设位置索引不变**。同时，官方 `TketPass` 确实在另一类情形（`FPO` 留下隐式排列而不物化）造成真非等价（`WC-1(2)`，E142 在预注册样本上做确认性测量）——把"伪阴性（E141 oracle 误杀）"与"真非等价（`TketPass` 丢隐式排列）"区分开，正是本轮的核心贡献。
