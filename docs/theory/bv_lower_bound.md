# BV Oracle 电路的构造可达性与部分下界（`BV-A/B/C`）

**状态**：恒等式与 $k+2$ 可达性构造对所有 $n$ 成立；`BV-A`、`BV-B` 对所有 $n$ 已证；`BV-C` 为 $n \le 3$ 的穷举验证结果。**对一切 $n$ 的全局 $k+2$ 最优性未被证明，仍是公开问题。**

## 1. 电路族与正确恒等式

固定秘密子集 $S \subseteq \{0,\dots,n-1\}$，$|S|=k$，数据量子比特 $0,\dots,n-1$，辅助比特 $a$（线号 $n$）。生成器按从左到右的时间顺序发射：

$$C_{\mathrm{orig}} \;=\; \big[\,x(a),\; h(a),\; h^{\otimes n},\; \prod_{i \in S} cx(i \to a),\; h^{\otimes n}\,\big],$$

其中 $\prod_{i\in S} cx(i\to a)$ 表示这 $k$ 个以数据位为控制、辅助位 $a$ 为公共靶位的 CNOT 依次执行。总门数 $2n + k + 2$。

**恒等式（算子乘积约定：$U_2 U_1$ 表示先作用 $U_1$）**。
把 $C_{\mathrm{orig}}$ 翻译成右乘在输入态上的算子：
$$U_{\mathrm{orig}} \;=\; H_{\mathrm{data}}\, \Big(\prod_{i\in S} CX_{i\to a}\Big)\, H_{\mathrm{data}}\, H_a X_a .$$

**严格代数推导**（只用标准 CNOT/CZ 恒等式与不相交门对易）：
1. 对每一对 $i$ 在靶位 $a$ 上夹 H：$H_a CX_{i\to a} H_a = CZ_{i,a}$，即 $CX_{i\to a} = H_a CZ_{i,a} H_a$。由于各 CNOT 共享同一靶位 $a$，乘积中的相邻 $H_a H_a = I$ 逐步消去，得
   $$\prod_{i\in S} CX_{i\to a} = H_a \Big(\prod_{i\in S} CZ_{i,a}\Big) H_a.$$
2. 代入 $U_{\mathrm{orig}}$ 并利用 $H_a$ 与数据位 Hadamard 串 $H_{\mathrm{data}}$ 作用于不相交比特而可交换：
   $$U_{\mathrm{orig}} = H_a \Big[H_{\mathrm{data}} \Big(\prod_{i\in S} CZ_{i,a}\Big) H_{\mathrm{data}}\Big] H_a H_a X_a
   = H_a \Big[H_{\mathrm{data}} \Big(\prod_{i\in S} CZ_{i,a}\Big) H_{\mathrm{data}}\Big] X_a .$$
3. 内层括号对求和指标做伸缩：$h_i$ 与 $h_j$（$i\ne j$）在不同数据线上互相对易，$h_i$ 也与 $CZ_{j,a}$（$j\ne i$）在不同数据线上相异对易，故
   $$H_{\mathrm{data}} \Big(\prod_{i\in S} CZ_{i,a}\Big) H_{\mathrm{data}} = \prod_{i\in S} \big(h_i CZ_{i,a} h_i\big) = \prod_{i\in S} CX_{a\to i},$$
   最后一步用 Pauli 展开或标准恒等式 $H_i CZ_{i,a} H_i = CX_{a\to i}$（$H$ 作用在 CZ 的线上翻转 $Z_i \mapsto X_i$，得到 $\frac12(I + X_i + Z_a - X_i Z_a)$，即控制为 $a$、靶位为 $i$ 的 CNOT）。

因此得到精确的算子恒等式（差全局相位 1，已另由 Qiskit `Operator` 全矩阵核对）：
$$U_{\mathrm{orig}} = H_a \Big(\prod_{i\in S} CX_{a\to i}\Big) X_a .$$
按时间顺序从左到右读，这正好对应 $k+2$ 门电路：
$$C_{\mathrm{opt}} = \big[\,x(a),\; cx(a\to i)\ \text{for } i \in S,\; h(a)\,\big].$$

> **可达性结论（构造性上界，所有 $n$）**。BV oracle 酉 $U$ 在 $\{h,x,cx\}$ 门集下可由 **$k+2$ 门**精确实现（差全局相位），即 $[x(a), \{cx(a\to i)\}_{i\in S}, h(a)]$。$k+2$ 是已证的构造上界，不只是经验搜索结果。

## 2. 已证下界

> **定理 `BV-A`（非单项式性，所有 $n$）**。$U$ 不是计算基上的置换矩阵：辅助比特上的 $H_a$ 使每列恰有 2 个非零振幅。因此**纯 CNOT 电路不可能实现 $U$**，任何实现电路至少需要 1 个单比特门。

*证明*。作用于基态 $|y\rangle_a |x\rangle_d$：输入端的 $X_a$ 只翻辅助位，CNOT 扇出把某确定数据子集异或到数据线上（单射映射），末端 $H_a$ 把辅助位变成非零振幅的二项叠加。两个不同的数据输出列串正交，故每列恰有 2 个非零元。∎

> **定理 `BV-B`（算子 Schmidt 秩下界，所有 $n$，$k \ge 1$）**。沿单线切割 $\{w\}$（$w \in S \cup \{a\}$）看 $U$ 的算子 Schmidt 秩（operator Schmidt rank）均为 2。因此实现 $U$ 的电路至少含 $\lceil (k+1)/2 \rceil$ 个 `cx` 门，总门数至少为 $\lceil (k+1)/2 \rceil + 1$。

*证明*。由恒等式 $U = H_a (\prod_{i\in S} CX_{a\to i}) X_a$。局部酉 $H_a$ 与 $X_a$ 只作用在 $a$ 上，对每个单线切割两侧的局部基变换不改变算子 Schmidt 秩，故只需计算 $V = \prod_{i\in S} CX_{a\to i}$ 的算子 Schmidt 秩。利用控制投影分解 $V = P_0^{(a)} \otimes I_{\mathrm{data}} + P_1^{(a)} \otimes X_S$，其中 $P_b^{(a)} = |b\rangle\langle b|_a$、$X_S = \prod_{i\in S} X_i$。
- 对切割 $\{w\}$（$w \in S$）：两项可写成 $M_0^{(\{w\})} \otimes N_0^{(\text{补})} + M_1^{(\{w\})} \otimes N_1^{(\text{补})}$，其中 $M_0, M_1$ 在 $w$ 侧正比于 $I_w$ 与 $X_w$（线性无关），而补集侧 $N_0, N_1$ 含 $P_0^{(a)}$ 与 $P_1^{(a)}$（正交投影算子，线性无关），故算子 Schmidt 秩为 2。
- 对切割 $\{a\}$（$k\ge1$）：$\{a\}$ 侧两项算子 $P_0^{(a)}, P_1^{(a)}$ 线性无关，补集侧 $I_{\mathrm{data}}$ 与 $X_S$ 因 $S\ne\varnothing$（$X_S \ne I$）而线性无关，故算子 Schmidt 秩也为 2。

另一方面，若电路在切割 $\{w\}$ 上算子 Schmidt 秩为 2，则线 $w$ 上必须至少被一个非局域（`cx`）门触及：未被任何跨线门触及时电路在该切割上张量因子化（秩 1），单比特门又是积算子不能提高秩，而每个 `cx` 门跨其两个端点线之一的贡献是 1 个算子秩因子。令 $n_{\mathrm{cx}}(w)$ 为端点含 $w$ 的 `cx` 门个数，则 $n_{\mathrm{cx}}(w) \ge 1$ 对上述 $k+1$ 条线全部成立。对这些 $w$ 求和，每个 CNOT 至多含 2 个端点、故在求和中最多被计入 2 次，得 $2 c_{CX} \ge \sum_w n_{\mathrm{cx}}(w) \ge k+1$，即 $c_{CX} \ge \lceil (k+1)/2 \rceil$。再加上 `BV-A` 保证至少 1 个 `cx` 以外的单比特门，总门数 $\ge \lceil (k+1)/2 \rceil + 1$。∎

> **定理 `BV-C`（Case-B 排除，仅 $n \le 3$，穷尽验证）**。对 $n \le 3$ 的全部 14 个秘密组合，**不存在**恰好含 $k$ 个 `cx` 门和恰好 1 个单比特门且实现 $U$ 的电路。结合 `BV-A`，在**`cx` 数 $\ge k$ 的电路类**中，$n \le 3$ 时总门数 $\ge k+2$。

*验证方式*：穷举 $GL(n+1, \mathbb{F}_2)$ 中长度为 $k$ 的 CNOT 子序列划分 $(L_1, L_2)$（$\mathrm{len}(L_1)+\mathrm{len}(L_2)=k$），遍历单比特门放置线位与候选单比特操作，用 $\mathbb{Q}(i,\sqrt{2})$ 上精确符号算术比对目标酉，14/14 秘密均 0 见证（有限精确穷举，非随机抽样）。

## 3. 明确未证的缺口（严禁越过）

- 对 $n \ge 4$（以及 `cx` 数 $< k$、单比特门数 $\ge 2$ 的划分），尚无任何论证排除总门数 $\le k+1$ 的电路。`BV-C` 只覆盖 `cx` 数恰好 $k$、单比特门恰好 1 个的受限分区，不覆盖更少的 `cx` 加更多单比特门。
- 两个阻碍初等下界的已核实结构事实：
  1. **Pauli 不可见性**：$U^\dagger X_a U = -Z_a$ 与秘密 $S$ 无关，且对 $i\in S$ 有 $U^\dagger X_i U = \pm X_i$；$U$ 的单 Pauli Heisenberg 像支撑不超过 2 线，基于单 Pauli 支撑传播的 Clifford 式下界无法恢复与 $k$ 相关的线性下界。
  2. **Schmidt 界饱和**：单个 `cx(a→i)` 同时跨两条有效切割，使逐线 Schmidt 计数最多给出约 $k/2$ 的 `cx` 下界。
- 因此对外陈述只能是"$k+2$ 由显式构造达到；在 $n\le3$ 的指定受限电路类中经穷举验证最优；对一般 $n$ 的全局门数最优性仍开放"，**不得写成"BV 最优性定理对一切 $n$ 已证"**。
