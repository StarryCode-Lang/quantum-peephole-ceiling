# Theorem Registry（成立结果注册表与已证伪防伪记录）

本文件只汇总**经核对数学上成立**（或明确标注为文献事实/精确有限枚举）的结果。已撤回、已证伪的旧主张统一隔离在末尾的防伪记录中，**严禁作为正面结论引用**。

**命名与引用规则（已放宽硬规矩）**：
- **允许自然命名**（例如"可曝光判据""直径界""射影交换充要条件"），也允许使用清晰的标签 ID（`EX-1`、`PC-1` 等）方便交叉引用。**不再禁止裸写描述性名称，也不再强制要求每次出现都带 namespace 前缀**；唯一要求是陈述时写清前提与适用边界。
- **全局边界提醒**：凡涉及交换/闭包/可曝光性的结论都绑定一个明确的交换关系 $\bot$（或射影关系 `I_phase`）与配对谓词 $P$。"交换闭包不动点""引擎内局部最优"只表示相对该 $(\bot, P)$ 或规则库的结论，**不等于语义酉等价上的全局电路最优**（语义酉等价可超出纯相邻排列，例如 Qsymb `L; S = S; R` 共轭规则或 MURM 整段替换）。

---

## 1. 可曝光性与交换闭包（文档：[exposability_criterion.md](exposability_criterion.md)、[closure_termination_and_optimality.md](closure_termination_and_optimality.md)）

| 标签 | 精确陈述（含全部前提） | 证明位置 | 适用边界一句话 |
|---|---|---|---|
| `EX-1` | 设 $L$ 为门序列，$\bot$ 对称反身（只依赖门实例属性），$i<j$ 且配对谓词 $P(g_i,g_j)$ 成立。该对仅靠 $\bot$ 相邻交换变为相邻 **iff** 所有中间门 $g_k$（$i<k<j$）满足 $g_k\bot g_i$ 且 $g_k\bot g_j$；充分性由 $D=j-i-1$ 次冒泡交换实现（含约简共 $D+1$ 步），必要性由迹幺半群依赖对相对次序不变给出 | [exposability_criterion.md](exposability_criterion.md) §2 | 只判单对重排可达性；相对所选 $\bot$ 完备，不判内容改写或全局最优 |
| `CL-L1` / `CL-L2`（含曝光单调性） | 闭包动作减少 2 门、保持 $[i,j]$ 外相对次序、内部仅置换（`CL-L1`）；跨度两两不交的可曝光对互不干扰（`CL-L2`）；删门保持仍存活端点配对的曝光性 | [closure_termination_and_optimality.md](closure_termination_and_optimality.md) §1 | 以"跨度不交"为前提，仅端点不交不够；删门反向不保持曝光 |
| `CL-2` | 单趟（要求所选跨度两两不交）最大门数减少为 $2\nu(L)$（$\nu(L)$ 为最大不交区间数）；按右端点 $j$ 升序贪心达到该最大值 | [closure_termination_and_optimality.md](closure_termination_and_optimality.md) §2 | 只是**单趟**区间调度最优，不承诺多趟全局最优或合流 |
| `CL-C1` | 按穿越距离 $D$（区间长度）升序贪心不保证单趟最优：反例 $[1,9],[9,11],[11,20]$（长度序取 1 对，右端点序取 2 对） | [closure_termination_and_optimality.md](closure_termination_and_optimality.md) §2 命题 `CL-C1` | 反例构造，针对单趟选对键 |
| `CL-3` | 闭包每非终止趟门数至少减 2，故在 $\le \lfloor m_0/2\rfloor$ 趟内终止；扫描复杂度存在保守总上界 $O(m_0^2 W)$（$W$ 为最大扫描跨度） | [closure_termination_and_optimality.md](closure_termination_and_optimality.md) §3 | 只证终止与上界，未证多趟终点代价与顺序无关（合流未证） |
| `CL-4` | 若闭包停于 $L^*$ 使 $\mathcal{E}(L^*)=\varnothing$，则不存在任何长度的 $\bot$ 交换序列能暴露新的 $P$ 可约相邻对 | [closure_termination_and_optimality.md](closure_termination_and_optimality.md) §3 | 仅覆盖单对谓词 $P$ 与 $\bot$ 重排；不覆盖多门模板、内容规则或全局电路最优 |

## 2. 判定边界、直径界与规则库长度下界（文档：[decidability_frontier.md](decidability_frontier.md)、[diameter_bound.md](diameter_bound.md)、[clifford_diameters_and_length_floor.md](clifford_diameters_and_length_floor.md)）

| 标签 | 精确陈述（含全部前提） | 证明位置 | 适用边界一句话 |
|---|---|---|---|
| `DF-5` | 序类可曝光性在 $O(m\cdot W)$ 内零搜索可判定（`EX-1`）；一旦 $\mathcal{E}(w)=\varnothing$，任意长度交换序列都不能暴露 $P$ 可约对，剩余收益只能来自内容规则或超出 $\bot$ 的等价变换 | [decidability_frontier.md](decidability_frontier.md) §2 | 不声称内容类判定容易；绑定 $\bot$ |
| `DF-6` | 若词 $w$ 的所有长度 $\le L_0$ 连续子窗口均无 $L_0$ 库降代价匹配、且无相邻/可曝光消去对，而 $d(w)<|w|$，则单调库 $L_0$ 下合法降代价动作数为 0、$c_{\mathcal{L}}(w)=|w|$；完备性价格 $P(L_0)\ge \rho(L_0)$ | [decidability_frontier.md](decidability_frontier.md) §3 | 连续窗口 + 单调重写前提；价格定义需要精确已知 $d(w)$ 的有限片段 |
| `T-9`（直径界） | 对有限群 $G=\langle S\rangle$、Cayley 直径 $D$ 与极大连续窗口测地库 $R_L$，单调重写完备性阈值满足 $L^*(m) \le \min(m, D+1)$ 对一切 $m$ 成立；从而 $L \ge D+1$ 时 $P(L,m)=0$ | [diameter_bound.md](diameter_bound.md) §2 | 只对有限片段、连续窗口、单调降长规则库成立；下界取等需局部刚性见证 |
| `T-9-C2` | 当 $m \ge D+2$ 时 $L^*(m) \le D+1 < m$；任何长度 $m\ge D+2$ 的词都含非测地的长度 $D+1$ 真子窗口 | [diameter_bound.md](diameter_bound.md) §2 推论 | 证伪"对所有 $m$ 有 $L^*(m)=m$"的普遍阶梯，不排除 $m\le D+1$ 的平凡长度区间 |
| `PD-1`（2q 直径=9） | 在原生基 `{h,x,rz,cx}`（`rz(π)`、`rz(π/2)` 各计 1 原生门使 `z,s` 代价为 1，双向 `cx` 原生）下，2 比特 Clifford 群（11,520 元）Cayley 直径 **$D=9$**，长度上界 $D+1=10$ | [clifford_diameters_and_length_floor.md](clifford_diameters_and_length_floor.md) §1 | 旧 `D=7` 属于 1,152 元子群，严禁当作 2q Clifford 直径引用；1q 在 `{h,x,z,s}` 下 $D=4$，加 `sdg` 后 $D=3$ |
| `PD-2` | 直径 $D$ 依赖生成元集而不只依赖群 $G$（如补入 `s` 使群阶 1,152→11,520 同时 $D$ 7→9；去反向 `cx` 使 $D$ 9→11） | [clifford_diameters_and_length_floor.md](clifford_diameters_and_length_floor.md) §1 | 数值只对应表中精确列出的生成元集 |
| `PD-3` | 即使 $D$ 不变，生成元集改变也会改变距离直方图分布，从而改变不完备价格（2q 加 `sdg` 前后 $D$ 均为 9 但直方图改变） | [clifford_diameters_and_length_floor.md](clifford_diameters_and_length_floor.md) §2 | 价格必须绑定生成元集与库规则共同报告 |
| `LF-1` | 若存在长度 $D+1$ 的词 $w$ 使其所有长度 $\le D$ 连续子窗口均测地，则任何最大源长度 $\le D$ 的连续窗口单调库在 $w$ 上零降代价动作，$c_L(w)=D+1>d(w)$，价格严格为正 | [clifford_diameters_and_length_floor.md](clifford_diameters_and_length_floor.md) §3 | 已给出 $D+1=10$（2q）与 $D+1=8$（子群）的精确验证见证词；不主张任意群都存在该见证 |
| `LF-C1` | 对 $g(n)=n^2+3n$ 生成元覆盖 $n$ 比特 Clifford 群（阶 $|C_n|=2^{n^2+2n}\prod_{j=1}^n(4^j-1)$），体积计数给出直径下界 $D(n)\ge L_{\min}(n)=\min\{L:\sum_{k\le L}g(n)^k\ge|C_n|\}=\Omega(n^2/\log n)$ | [clifford_diameters_and_length_floor.md](clifford_diameters_and_length_floor.md) §4 | 计数下界（如 $L_{\min}(2)=5$ 非真阈值 10）；$\Theta(n^2/\log n)$ CNOT 复杂度渐近是文献结果，非本项目原创 |

## 3. BV Oracle 可达构造与部分下界（文档：[bv_lower_bound.md](bv_lower_bound.md)）

| 标签 | 精确陈述（含全部前提） | 证明位置 | 适用边界一句话 |
|---|---|---|---|
| BV $k+2$ 构造可达性 | 对生成器 $C_{\mathrm{orig}}=[x(a),h(a),h^{\otimes n},\prod_{i\in S}cx(i\to a),h^{\otimes n}]$，精确算子恒等式 $U=H_a(\prod_{i\in S}CX_{a\to i})X_a$ 给出 $k+2$ 门实现 $[x(a),\{cx(a\to i)\}_{i\in S},h(a)]$，对所有 $n$ 成立 | [bv_lower_bound.md](bv_lower_bound.md) §1（另经 Qiskit `Operator` 核对） | 这是**构造上界**与酉恒等式，不声称对所有 $n$ 全局最优 |
| `BV-A` | $U$ 每列有 2 个非零振幅（非置换矩阵），故纯 CNOT 电路不可能实现 $U$，至少需 1 个单比特门（所有 $n$） | [bv_lower_bound.md](bv_lower_bound.md) §2 | 只排除纯 CNOT 电路 |
| `BV-B` | $k\ge1$ 时沿 $k+1$ 条单线切割（$w\in S$ 与 $w=a$）算子 Schmidt 秩均为 2，故 `cx` 数 $\ge \lceil (k+1)/2\rceil$，总门数 $\ge \lceil (k+1)/2\rceil+1$ | [bv_lower_bound.md](bv_lower_bound.md) §2 | 远弱于 $k+2$，不能据此证全局最优 |
| `BV-C` | 对 $n\le3$ 的全部 14 个秘密，不存在恰含 $k$ 个 CNOT 与恰 1 个单比特门的实现；故在 `cx` 数 $\ge k$ 的电路类中 $n\le3$ 时总门数 $\ge k+2$ | [bv_lower_bound.md](bv_lower_bound.md) §2（精确符号穷举） | **仅 $n\le3$ 且受限分区**；$n\ge4$ 及"更少 CNOT + 更多单比特门"分区未排除 |

## 4. 相位多项式片段旋转界与分段极限（文档：[rotation_gap.md](rotation_gap.md)）

| 标签 | 精确陈述（含全部前提） | 证明位置 | 适用边界一句话 |
|---|---|---|---|
| `RG-L1`（文献事实） | 在 $\{x,\mathrm{rz},cx\}$ 相位多项式片段 $\mathcal{F}$ 内，规范相位多项式支撑大小 $s(c)$ 是酉不变量，且旋转数满足 $R(c)\ge s(c)$；若存在实现 $R(c')=s(c)$ 则紧 | [rotation_gap.md](rotation_gap.md) §1–§2 | 下界本身为文献已知（相位多项式规范形，Amy–Azimzadeh–Mosca `1709.05547` 等），非本项目新不等式 |
| `RG-P1` | 对保酉变换 $T$（$s(Tc)=s(c)$），间隙精确分解 $g_{\mathrm{total}} = g_{\mathrm{reorder}} + g_{\mathrm{content}}(Tc)$，即 $(R(c)-s(c)) = (R(c)-R(Tc)) + (R(Tc)-s(Tc))$ | [rotation_gap.md](rotation_gap.md) §3 | 恒等式，不保证某个特定闭包 $T$ 的剩余项不可被其他重综合消去 |
| 内容间隙两机制 | 残余 $g_{\mathrm{content}}>0$ 的具体机制包括跨线重复单项式与往返奇偶阻塞；显式反例（线 2 上两个同形式 `rz` 之间夹两次 `cx(1,2)` 使奇偶形式 $6\to7\to6$）证伪"同线同单项式必可交换相邻" | [rotation_gap.md](rotation_gap.md) §4 | 未证明"除两类机制外无其他原因"的全称分类 |
| Hadamard 湮灭墙 | 按 `h` 切段的支撑和 $\Sigma(c)=\sum_k s(c_k)$ 满足固定列表不等式 $R(c)\ge\Sigma(c)$，但 `hh` 保酉对消合并片段后 $\Sigma$ 改变，故 $\Sigma$ **不是酉不变量**（实测 54/128 面板源出现 $R(Tc)<\Sigma(c)$） | [rotation_gap.md](rotation_gap.md) §5 | $\Sigma$ 只能当列表诊断量，严禁当作含 Hadamard 电路的绝对酉不变下界 |

## 5. 射影交换与全局相位边界（文档：[projective_commutation.md](projective_commutation.md)）

| 标签 | 精确陈述（含全部前提） | 证明位置 | 适用边界一句话 |
|---|---|---|---|
| `PC-1` | 局部 $d$ 维相邻两门的算子积 $U_{AB}, U_{BA}$：以下等价——(1) $U_{AB}\propto U_{BA}$；(2) $|Tr(U_{AB}^\dagger U_{BA})|=d$；(3) 对易子 $ABA^{-1}B^{-1}=\lambda I$；(4) 一切纯酉上下文 $M U_{AB} N \simeq M U_{BA} N$。且 $\lambda = Tr(U_{AB}U_{BA}^\dagger)/d$ 满足 $\lambda^d=1$（$d=2$ 时 $\lambda\in\{\pm1\}$） | [projective_commutation.md](projective_commutation.md) §1 | 纯酉上下文模全局相位；不覆盖测量/前馈分支与内容改写；局部检验成本 $O(8^u)$ |
| `PC-2` | 对 `I_phase`（$i\ne j$ 且 $A_iA_j\propto A_jA_i$）：(1) 相邻 `I_phase` 交换序列精确保酉至伸缩相位余环 $U_{w'}=(\prod_t\mu_t)U_w$；(2) 迹等价 iff 保持依赖对相对次序（线性扩展判定 $O(m^2)$，Iten Lemma 2.3 逐字适用）；(3) 对 `≃` 严格不完备：$HXHX=iY$ 与 $XHXH=-iY$（差相位 $-1$ 却无 `I_phase` 交换路径） | [projective_commutation.md](projective_commutation.md) §2 | 充分非必要的排列类证书；实证上纯射影交换扩展本身未带来超越 MURM 的端到端增量 |

## 6. 跨工具线契约与隐式排列推入（文档：[wire_contract_pushdown.md](wire_contract_pushdown.md)）

| 标签 | 精确陈述（含全部前提） | 证明位置 | 适用边界一句话 |
|---|---|---|---|
| `WC-1` | pytket 完整端口酉与显式命令酉只差由 `pd=implicit_qubit_permutation()` 决定的输出线排列（行标签按 `inv_pd[L]` 对齐）；默认 `tk_to_qiskit(replace_implicit_swaps=False)` 在标签端口上 `≃` 完整语义 **iff `pd = id`** | [wire_contract_pushdown.md](wire_contract_pushdown.md) §1；`src/wire_contract.py` | 纯酉电路、单一标签集；非恒等隐式排列被丢时完整酉矩阵永不 `≃` |
| `WC-2` | 忠实路由电路 `cr` 采用复合布局 `ip_comp[i]=ip_pre[pos_pre(l_0[i])]`、`fp_comp[i]=fp_pre[pos_pre(inv_pd[l_0[i]])]` 与完整 pytket 电路 `≃`，新增 0 量子门；**sound iff 消费者使用复合映射**（纯酉下游接口或末端测量配合经典比特映射），忽略 `fp_comp` 且 `p≠id` 时不 sound | [wire_contract_pushdown.md](wire_contract_pushdown.md) §2；`src/wire_contract.py` | 不覆盖中途测量/前馈而未显式物化或未做经典比特重映射的消费者；当前返回外部映射元数据 |
| `WC-3` | `O_pos` 与 `O_lbl` 互不支配；盲 `∃π` 输出排列接受而不导出 `π` 不 sound；GHZ 等对称态上单一初态模拟对任意输出线排列失明；Python 默认 warning 过滤器按 `(message,category,module,lineno)` 去重使 `K` 个同消息损坏电路在 stderr 最多打印 1 个警告块 | [wire_contract_pushdown.md](wire_contract_pushdown.md) §3；`tests/test_wire_contract.py` | 初等代数与文档化 Python 语义的边界刻画，非高阶新数学 |

---

## 已撤回/已证伪结果（严禁引用，仅作防伪记录）

以下旧主张已被证明撤回或证伪；对应旧文件已从 `docs/theory/` 删除，保留在本地 git 备份 tag `pre-overhaul-2026-12-30` 中仅作历史追溯。**模型在任何生成文本、注释或文档中都不得把它们当作成立结果引用。**

- **`QMA-hardness`（CODP / 本问题 QMA-hard 草稿）**：证明含三处致命缺陷已撤回；目前无本问题的 QMA-hardness 定理，属开放问题（可参考的外部已知事实仅是 Janzing et al. `quant-ph/0305050` 的非恒等检验 QMA 完全性，与本命题不同）。
- **`T-7` 普遍长度阶梯 `L*(m) = m` 对所有 `m` 成立**：被 `T-9-C2` 证伪；对 `m ≥ D+2` 必存在可约真窗口，阶梯在固定群上止于 `D+1`（仅在 `m ≤ D+1` 平凡区间和特定见证条件下成立）。
- **`T-10` / `T-10′`（pattern-span 移动数定理及其加权上界）**：`T-10`（`1 + Σ g_k` 对 `L ≥ 3`）被反例（E110）证伪；`T-10′`（相邻模式门交换前提下的 `depth ≤ H'` 或等式）证明错误地假设填充门能越过未受前提约束的外侧模式门 `s_1..s_{k-1}`，在 717 个真实冻结库实例上确认 **173 处界违例**后撤回（`L=2` 部分存活的等价内容就是 `EX-1`）。同时不再保留 `T-10″` 那套冻结引擎专用复杂侧条件契约作为主定理；一般可用且有意义的界就是 `EX-1` 的距离判据与 `T-9` 的 `min(m, D+1)` 上界。
- **非空 Aaronson–Gottesman（AG）生成器 Phase-1 动作集一般性声明**：由采样代码 bug 产生，撤回；在修正后的规范 AG 生成器实验中空动作集成立，但仅限明确写出的生成器契约而非 DAG IR 普遍性质。
- **一般深度相变假说（通用编译景观存在深度相变）**：由实测数据平坦证伪；不得把"相变"当作本项目已成立机制（文献 `arXiv:2608.00189` 用同名词汇研究 SA 自旋模型，与本假说无关）。
- **扁平原型 listing 是生产编译器默认表示的假设**：编译器审计表明 Qiskit/Cirq/tket 在检查的 126 项中 0 项使用扁平原型列表作为核心优化表示（使用 DAG 窗口/pass），因此把扁平原型相邻顺序当成编译器内禀结构天花板缺乏外部效度（旧 `framework.md` 与 `formal_results.md` 的 Phase-1/Phase-2 普遍"天花板"叙事随之删除）。
- **纯相邻语义/射影交换扩展优于 MURM**：E140 端到端实证增量为 0（相对 MURM 基线无提升）；机制归因于相位旋转归一化缺失（如 `RZ(0)`/`RZ(±π)` 未先归一化合并）而非单纯相邻交换谓词不够宽。`PC-1`/`PC-2` 只作为 soundness 边界定理保留。
- **一般随机优化器共享 Phase-1 天花板（旧 `FR-2(b)` / `Conjecture C1`）**：被 3 门反例 `[H(q0), X(q1), H(q0)]` 证伪（先做无支持重叠的 `SWAP` 使两个 `H(q0)` 相邻再消去可得 `[X(q1)]`）。仅存"初始无相邻可约对 ⇒ Greedy 无一步动作"的谓词重述与 `INSERTION+REMOVAL` 受限子系统债务引理（每插入 2 门债务、净减少非正）。
- **旧 `Theorem 5` 原高概率集中证明、旧一般 `Theorem 6`、`Theorem 8`（Haar 不可压缩/有界窗口极限）及 `Theorem 2d`**：原证明撤回/无效（`Thm 8` 不相容前提、Haar 随机酉与浅层随机门序列混淆；`Thm 2d` 多门酉按单线错误因子分解）；`phase2_lower_bound_strengthening.md` 因混淆模式匹配运行时与门数（"gate-slots"）作废删除。
