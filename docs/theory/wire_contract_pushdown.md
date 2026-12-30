# 跨编译器边界上的线标签与隐式排列契约（`WC-1`–`WC-3`）

**状态**：在明确陈述的消费者契约下已证（初等排列矩阵代数与 Python 标准库行为）。实现与测试对应 `src/wire_contract.py`（`PushdownContract.composed_layout_pos`）及 `tests/test_wire_contract.py`（均保留且通过）。**理论深度声明**：`WC-1`–`WC-3` 是初等排列矩阵引理与已文档化的语言/工具语义在跨工具接口上的精确边界表述，不宣称是高深的新数学突破；pytket 字典序寄存器约定（issue #534）、默认不展开隐式交换（issues #411/#421）以及输出排列可吸收进布局（SABRE、QCEC、弱等价文献）均属**已有先验**（见 [../REFERENCES.md](../REFERENCES.md)）。

## 0. 设定与记号

- 纯酉电路，无参数自由变量，量子比特用单一标签集 $\Lambda = \{(\text{reg\_name}, \text{index})\}$ 标记，$|\Lambda| = n$。等价记号 `≃` 为模全局相位相等（`PC-1` 的 `|Tr(U†V)| = d` 判据，$d=2^n$）。
- `S_π` 表示排列 $\pi$ 对应的置换算子，把线 $l$ 上的态移到线 $\pi(l)$（$\pi \ne \mathrm{id} \iff S_\pi \ne I$）。
- 对 pytket 纯酉电路 `C_tk`，记 `pd = C_tk.implicit_qubit_permutation()`（标签上的双射），`src/wire_contract.py` 采用的代码约定为：`pd_map[l] = m` 表示从输入边界单元 `l` 沿量子线追踪到输出边界单元 `m`（输出端口标签对应关系由同一双射给出）。代码与测试固定了如下精确指标公式（无需凭文字猜测方向，以下式子即代码实现）：
  - 参考逻辑标签顺序为 `ref_labels = l_0[0..n-1]`；`pre_labels[j]` 为显式适配器电路 `q_pre = tk_to_qiskit(C_tk, replace_implicit_swaps=False, perm_warning=False)` 的第 $j$ 个位置上的标签；`pos_pre(l)` 为标签 $l$ 在 `pre_labels` 中的位置索引。
  - 记 `inv_pd` 为 `pd` 的逆映射（即 `pd[inv_pd[L]] = L` 的标签对应），则复合布局索引为：
    `ip_comp[i] = ip_pre[pos_pre(l_0[i])]`，`fp_comp[i] = fp_pre[pos_pre(inv_pd[l_0[i]])]`。

## 1. `WC-1`：隐式排列分解与默认转换非等价 iff 条件

> **命题 `WC-1`**。
> 1. **路径追踪分解**：对纯酉 pytket 电路 `C_tk`，由 `replace_implicit_wire_swaps()` 物化后的完整 pytket 端口酉 `U_tk`（即 pytket 后端在端口标签上的语义）与仅含显式命令的 `q_pre` 的酉 `U_exp` 满足：按参考逻辑标签 `l_0[i]` 选输入列 `pos_pre(l_0[i])`、选输出显式线标签 `inv_pd[l_0[i]]` 所在行，所得子矩阵等于 `λ U_tk`（`|λ| = 1`），且在这些行之外零泄漏。等价地，完整端口语义与 `U_exp` 只差一个由 `pd` 决定的输出线排列算子 `S_p`（`U_tk ≃ S_p ∘ U_exp` 的端口对齐形式，具体行标签对应以本节 `inv_pd` 公式为准）。
> 2. **默认转换合法的充要条件**：默认 `tk_to_qiskit(C_tk)`（`replace_implicit_swaps=False`）在标签化端口上与完整 pytket 语义全局相位等价（`≃`），**当且仅当** `pd` 为恒等双射（`p = id`，对无隐式交换的电路等价于 `has_implicit_wireswaps == False`）。非平凡隐式排列被静默丢弃时，**无论 `U_exp` 多么对称，都不可能保持完整酉矩阵的 `≃`**。

**证明**。
1. 在 pytket DAG IR 中，量子操作由有向量子线连接，边界 `UnitID` 标记外部端口。`implicit_qubit_permutation()` 从每个输入边界单元沿量子边追踪到终端边界单元。仅含显式命令的 DAG（不插入输出 SWAP）把从输入端口送入的值送到内部终端边上的单元；`replace_implicit_wire_swaps()` 的作用正是在输出单元之间插入显式 SWAP，使追踪终点与外部端口标签对齐（pytket 文档与代码定义）。因此输出端口 `L` 上的值对应显式电路中由 `inv_pd[L]` 指定的线标签，按上述行列选择即还原 `U_tk`（独立状态矢量/酉矩阵仿真误差为 0，测试覆盖正逆排列与非自逆电路）。
2. 默认转换省略了排列算子 `S_p`。若 `U_exp ≃ U_tk ≃ S_p U_exp`，则存在 `|λ|=1` 使 `U_exp = λ S_p U_exp`；右乘 `U_exp^{-1}` 得 `λ S_p = I`，即 `S_p = λ^{-1} I` 是标量矩阵。但置换矩阵 `S_p` 为标量矩阵 **iff 排列本身为恒等**：若 `p(l) ≠ l`，则基矢满足 `S_p e_l = e_{p(l)} ⟂ e_l`，不可能等于 `λ^{-1} e_l`（此时标量模为 1 也矛盾）。反之 `p = id` 时无隐式交换可丢，显然等价。∎

## 2. `WC-2`：零量子门布局推入定理及其消费者契约边界

> **命题 `WC-2`**。设 `q_pre` 与 `pd` 同 `WC-1`，`cr` 是 Qiskit `transpile(q_pre, ...)` 在 `N_phys ≥ n` 个物理比特上产生的酉路由电路，`ip_pre[j]`、`fp_pre[j]` 分别是 `q_pre.qubits[j]` 的物理初/末线索引（如 `TranspileLayout.initial_index_layout` / `final_index_layout`），且 `cr` 忠实执行 `q_pre`（在 `(ip_pre, fp_pre)` 行列下子矩阵与 `U_exp` 满足 `≃` 且零辅助泄漏）。定义 `ip_comp[i] = ip_pre[pos_pre(l_0[i])]`、`fp_comp[i] = fp_pre[pos_pre(inv_pd[l_0[i]])]`，则：
> 1. `cr` 配合布局映射 `(ip_comp, fp_comp)` 与完整 pytket 电路 `C_tk` 全局相位等价（迹内积模长为 1，无泄漏）；
> 2. 推入**新增 0 个量子门、0 个 SWAP**（只修改整数布局/读出元数据），因此 `cr` 的路由 2q 门数与单独路由 `q_pre` 完全相同；
> 3. **消费者契约必要性（充要边界）**：零门等价成立，当且仅当下游消费者按 `(ip_comp, fp_comp)` 解释逻辑端口——具体包括：(a) 纯酉下游块用复合后的输入/输出映射衔接口逻辑线；或 (b) 末端测量，把逻辑位 `k`（对应标签 `l_0[k]`）的经典读出记到物理线 `fp_comp[k]`（或在后处理中按同一双射对经典比特索引置换，同样零额外量子门）。反之，若消费者忽略 `fp_comp` 而按固定物理线或 `q_pre` 原线标签读输出（例如 `measure fp_pre[pos_pre(L)] -> c[L]`），则在 `p ≠ id` 时推入**一般不 sound**（电路输出差了非平凡输出排列）；`p = id` 时退化为普通标签映射而仍 sound。

**证明**。1：将 `(ip_comp, fp_comp)` 代入子矩阵提取即取到 `U_cr` 对应行/列，由 `cr` 对 `q_pre` 的忠实性得 `U_exp` 的相应行列，再由 `WC-1` 得 `U_tk` 的对应端口元素；`fp_comp` 是 `n` 个互异物理线的子集，零泄漏性由 `fp_pre` 在物理线上的单射性保持。2：构造过程只生成整数列表，未调用任何加门操作。3：`p ≠ id` 且消费者忽略 `fp_comp` 时，等价于读取 `WC-1(2)` 中被证明与 `U_tk` 不 `≃` 的未对齐酉；对测量分布情形，选取在该输出排列下边缘分布不同的积态输入即得严格不同的经典结果分布（负向对照已测试）。`p = id` 时 `inv_pd` 为恒等，`ip_comp/fp_comp` 退化为普通端口映射。∎

## 3. `WC-3`：验证 oracle 的可分性与默认警告护栏的失效

> **命题 `WC-3`**。比较三种二元检查：
> - `O_pos`：按 `q_out.qubits` 的位置顺序算迹内积 `|Tr(U(q_out)† U(q_in))|/d ≥ 1−ε`（不看标签、不看隐式排列或布局）；
> - `O_lbl`：仅按 `(reg_name, index)` 标签把操作数重排对齐到 `q_in` 位置后再算同一迹内积（处理寄存器列出顺序，但不追踪隐式排列或 transpile 布局）；
> - `O_lay`：用显式复合映射 `(ip_comp, fp_comp)` 抽取逻辑端口子矩阵后算迹内积并同时核对酉性与零泄漏。
> 则有以下具体结论（均由有限构造反例或文档化算法给出）：
> 1. **`O_pos` 与 `O_lbl` 互不支配**：`O_pos` 会误拒良性的寄存器顺序变化（如 `qregs=[('z',2),('a',2)]` 经 pytket 往返后按字典序重排，非对称酉使 `O_lbl=True` 而 `O_pos=False`）；反过来，若外部序列化改了标签名而保持位置，`O_lbl` 因标签集不匹配报错而 `O_pos` 通过。
> 2. **盲接受输出排列不是编译证书**：存在性检查 `O_∃π`（接受 iff 存在 `π` 使 `P_π U_out ≃ U_in`，但不把获胜的 `π` 导出到执行/布局契约）作为编译 pass 正确性证书是 **unsound** 的——`q_def` 虽在某个 `π` 下等价于输入，在固定标签线上它算的是 `U_exp` 而非 `U_tk`（`WC-1(2)`）。此外若对称性导致最优 `π` 不唯一，任意 argmax 平局打破也不能替代真实应用的输出映射。
> 3. **单一状态/statevector 检查对对称态上的输出排列是盲的**：GHZ 制备电路 `H(0); CX(0,1); ...; CX(0,n−1)` 在任意输出线排列 `π ∈ S_n` 下制备出的计算基态都是同一个 `|GHZ_n⟩`（测量分布完全相同），尽管作为电路酉作用在其他输入基态上不同。因此只跑 `|0...0⟩` 初态模拟不能发现输出线排列错误；在全部输入上 sound 的检查必须用完整酉/基完备的验证并绑定显式布局契约。
> 4. **Python 默认 warning 过滤器不是批量损坏的护栏**：`tk_to_qiskit` 在固定源码行调用 `warnings.warn(<常量文本>, UserWarning)`。Python 默认过滤器（action `"default"`）以 `(message_text, category, module, lineno)` 为键存入 `__warningregistry__` 去重；由于消息文本为常量（不含电路大小或排列信息），同一进程内任意 `K ≥ 2` 个电路经过同一行发出警告时，**stderr 最多只输出 1 个警告块**（干净子进程实测：5/5 标签不等价电路，退出码 0，stderr 仅 1 条 `UserWarning`）。即便 `simplefilter("always")` 也照样不能区分"寄存器重排（`imp=id`、0 警告但 `O_pos` 失败）"与真正健全的电路。

**证明要点**：1–3 为构造性小电路精确矩阵反例（见 `tests/test_wire_contract.py`），不可行性来自 `WC-1` 与迹内积等号条件；第 4 项直接由 Python `warnings` 模块文档化的 `_showwarnmsg_impl` 去重键算法推出（首次发出后 registry[key] 置位，后续同键全部抑制）。∎

## 4. 工程边界提醒

- `PushdownContract` 当前返回外部 Python 索引/映射结构，并未内嵌重写 Qiskit `TranspileLayout` 对象；跨 `mid-circuit` 测量/前馈场景必须显式物化 SWAP 或同步处理经典比特映射，不能套用 `WC-2` 的零门结论。
- `allow_swaps=False` 并非"免费的隐式排列安全补丁"：在 1D line 拓扑等受限连线上禁用隐式交换会丢掉 `FullPeepholeOptimise` 借隐式排列获得的 2q 优化收益（稀疏分布、电路间差异大），而布局推入至少在对齐契约内不损失这部分逻辑优化。
