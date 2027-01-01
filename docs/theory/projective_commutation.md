# 射影交换、全局相位等价下的相邻交换与迹边界（`PC-1`、`PC-2`）

**状态**：已证。数学工具为初等有限维线性代数（Cauchy–Schwarz 迹等号条件、行列式）与经典 Mazurkiewicz 迹幺半群理论——这些经典工具本身不是本项目的新数学；本文件给出精确充要边界、显式相位余环与紧反例。

## 0. 契约与范围

固定环境寄存器 Hilbert 空间维数 $d$。写 $U \simeq V$（模全局相位相等） iff 存在实数 $\theta$ 使 $U = e^{i\theta}V$；对 $d\times d$ 酉矩阵，由 Cauchy–Schwarz 等号条件这等价于 $|Tr(U^\dagger V)| = d$（等价地 $|\mathrm{Tr}(U^\dagger V)|/d = 1$）。

- **作用域**：纯酉电路在**全局相位契约 `≃`** 下的等价；若电路含中途测量、经典前馈或分支干涉使全局相位转化为相对相位，不能直接把单段全局相位契约跨非酉操作外推。现役代码对应 [src/optimisation/certified_landscape.py](../../src/optimisation/certified_landscape.py) 中的 `semantic_pair_relation`（`commutation_mode="semantic_phase"`），独立测试见 [tests/test_projective_theory.py](../../tests/test_landscape_commutation.py) 与 `tests/test_commutation_modes.py`。
- 记相邻两门 `A`（左/先作用）与 `B`（右/后作用）在其共同比特并集（维数 $d_{\text{loc}} = 2^{u}$）上的局部算子为 $A,B$，两个顺序的局部积为 $U_{AB}$ 与 $U_{BA}$。

**文献边界**（详见 [../REFERENCES.md](../REFERENCES.md)）：
- Iten et al.（arXiv:`1909.05270`）Lemma 2.3 用对称二元关系给出交换判定（纯偏序论证，对 `I_phase` 逐字适用）；其 Lemma 2.4 证明针对严格交换 `[C_j,C_k]=0`，全局相位交换的 soundness 由本文 `PC-1` 提供。
- Qsymb（arXiv:`2609.01762`）规则形如 `L; S = S; R`，一般改变门内容；本文 `PC-1`/`PC-2` 只覆盖 `R = S` 的纯相邻排列子集。
- GTO/PCDC（arXiv:`2612.06602`）Theorem 1 交换律基于块精确相等 `UV = VU`（Pauli 旋转块），不同于单门模全局相位交换。
- MURM/`tzap`（arXiv:`2612.08014`）以射影酉最小代表元**替换整个子电路**而非排列同一多重集的门，本文结果不限制 MURM 的表达能力。实证上，单纯扩大相邻交换到射影交换并未在端到端比较中显示出超越 MURM 类超优化器的收益——`PC-1`/`PC-2` 的价值在于精确划定交换 soundness 与完备性边界。

## 1. `PC-1`：全局相位合法相邻交换的充要条件

> **定理 `PC-1`**。设 $A,B \in U(d)$ 作用在共同的局部比特并集（维数 $d$）上。以下四个条件等价：
> 1. $U_{AB} \propto U_{BA}$（存在 $\theta$ 使 $U_{AB} = e^{i\theta} U_{BA}$）；
> 2. $|Tr(U_{AB}^\dagger U_{BA})| = d$（等价地，对换子 $K = ABA^{-1}B^{-1}$ 有 $|Tr(K)| = d$）；
> 3. $K = ABA^{-1}B^{-1}$ 为标量矩阵（$K = e^{i\theta} I_d$）；
> 4. 对所有外围酉上下文 $M$（左）与 $N$（右），$M U_{AB} N \simeq M U_{BA} N$（即交换在一切纯酉电路上下文中保持 `≃`）。
>
> 此外，条件成立时 $U_{AB} = \lambda U_{BA}$ 中的相位因子满足 $\lambda = \mathrm{Tr}(U_{AB} U_{BA}^\dagger)/d$（对应 $\lambda^{-1} = \mathrm{Tr}(U_{AB}^\dagger U_{BA})/d$），且 $\lambda^d = 1$（$d$ 次单位根）；当局部并集为单比特（$d=2$）时必有 $\lambda \in \{+1, -1\}$。

**证明**。
- (1)⇒(2)：$U_{AB} = \lambda U_{BA}$（$|\lambda|=1$）给出 $U_{AB}^\dagger U_{BA} = \lambda^{-1} I_d$，迹模长为 $d$。
- (2)⇒(3)：酉矩阵 $W = U_{AB}^\dagger U_{BA}$ 可酉对角化为 $\mathrm{diag}(e^{i\phi_1},\dots,e^{i\phi_d})$，由三角不等式 $|Tr(W)| \le \sum_j 1 = d$，等号成立 iff 所有特征值相位相同，即 $W = \lambda^{-1} I_d$。
- (3)⇔(1)：$ABA^{-1}B^{-1} = \mu I$ 两边右乘 $BA$ 即 $AB = \mu BA$。
- (1)⇒(4)：标量 $e^{i\theta}$ 与一切矩阵对易，故 $M U_{BA} N = e^{-i\theta} M U_{AB} N$。(4)⇒(1)：取 $M=N=I$。
- 相位与单位根公式：由 $U_{BA} = \lambda^{-1} U_{AB}$ 得 $\mathrm{Tr}(U_{AB}^\dagger U_{BA}) = \lambda^{-1} d$。把 $A,B$ 扩张到共同的局部 $d$ 维空间记为 $A_{\mathrm{ext}}, B_{\mathrm{ext}}$，由行列式乘法性 $\det(U_{AB}) = \det(A_{\mathrm{ext}})\det(B_{\mathrm{ext}}) = \det(B_{\mathrm{ext}})\det(A_{\mathrm{ext}}) = \det(U_{BA})$。对 $U_{AB} = \lambda U_{BA}$ 取行列式得 $\det(U_{AB}) = \lambda^d \det(U_{BA}) = \lambda^d \det(U_{AB})$；由酉矩阵行列式非零得 $\lambda^d = 1$。$d=2$ 时 $\lambda^2 = 1$ 给出 $\lambda \in \{\pm1\}$。∎

**推论（严格交换充分非必要）**。`[A,B]=0` 给出 $\lambda=1$。逆命题不成立：单比特 $A=X, B=Z$ 满足 $XZ = -ZX$（$\lambda=-1$，反对易），因此 `XZ ≃ ZX`，交换 `X;Z ↔ Z;X` 在所有纯酉上下文中保持全局相位等价，尽管 `[X,Z] ≠ 0`。一般地，单比特上非平凡的 `≃` 合法交换 $\lambda = -1$ 来自绕布洛赫球互相垂直轴旋转 $\pi$ 角的门对（如 `x` 与 `z`/`rz(π)` 型 Pauli 对）。

**可判定性与代价**。条件 (2) 可在局部联合比特空间做 $O(d^3)$（$d=2^u$）次标量运算判定，对局部比特数 $u$ 是指数复杂度（小窗口局部检验可行，大比特集合不能靠蛮力矩阵）。

## 2. `PC-2`：射影迹等价的 soundness、多项式判定与严格不完备性

> **定理 `PC-2`**。给定 $m$ 个**带标签的不同出现**的门实例 $G=(g_1,\dots,g_m)$（局部酉 $A_i$），定义二元关系
> $$i\; I_{\text{phase}}\; j \iff i \ne j \ \text{且}\ A_i A_j \propto A_j A_i$$
> （作用在不相交比特上的门自动满足）。`I_phase` 对称、反自反，是合法的迹幺半群独立性关系。在 $G$ 的 $m!$ 个排列词上定义迹等价 $w \equiv_{I_{\text{phase}}} w'$ 为模 `I_phase` 相邻交换的等价类，则：
> 1. **带显式相位余环的 soundness**：任意一串相邻 `I_phase` 交换把 $U_w$ 变为 $U_{w'}$，满足 $U_{w'} = e^{i\Phi} U_w \simeq U_w$，其中相位角 $\Phi$ 是各步局部相位的伸缩和（沿长度为 $k$ 的显式交换序列，第 $t$ 步局部满足 $U_{\text{new},t} = \mu_t U_{\text{old},t}$ 时，全局累积标量因子为 $\prod_{t=1}^k \mu_t$）。标量因子与所有外围酉矩阵对易，因此 telescoping 严格成立。
> 2. **多项式时间可判定与 Iten Lemma 2.3 适用**：$w \equiv_{I_{\text{phase}}} w'$ 当且仅当 $w$ 与 $w'$ 保持每一对依赖（$\neg I_{\text{phase}}$）出现 $(i,j)$ 的相对次序（Mazurkiewicz 定理）。等价地，$w'$ 是依赖 DAG $D(w)$ 的线性扩展（对 $w$ 中每一对依赖出现，按先出现者指向后出现者连有向边），可通过 $O(m^2)$ 次相对次序比较（加 anagram 多重集核对）判定。Iten et al. Lemma 2.3 的无依赖后继判据对对称关系 $\neg I_{\text{phase}}$ **逐字适用**，因为其证明只使用 $C$ 是对称二元关系（纯偏序论证）。
> 3. **对 `≃` 严格不完备（同多重集紧反例）**。存在同一组 4 个门实例的两种排列 $w, w'$，满足 $U(w) \simeq U(w')$，却**不**满足 $w \equiv_{I_{\text{phase}}} w'$，也不存在任何 `PC-1` 合法的相邻交换序列连接它们：
> $$w = H X H X, \qquad w' = X H X H \quad (\text{单比特}).$$
> 精确计算：$HX = (I + iY)/\sqrt{2}$ 与 $XH = (I - iY)/\sqrt{2}$ 都是行列式为 $1$ 的 $SU(2)$ 矩阵（因 $\det(H)=\det(X)=-1$，乘积 $\det=-1\times-1=+1$），故
> $$U(w) = (HX)^2 = e^{i\pi Y/2} = iY, \qquad U(w') = (XH)^2 = e^{-i\pi Y/2} = -iY = -U(w).$$
> 所以 $U(w) = -U(w')$，全局相位等价 `≃` 成立；但 `H` 与 `X` 不射影交换（$HX \not\propto XH$），`w` 中没有任何一步相邻交换属于 `I_phase`，两对相邻交换均被依赖关系锁死，无法到达 `w'`。

**证明补充（第 1、2 点的 telescoping 细节）**。每一步相邻交换 $U_L U_R \mapsto U_R U_L$ 满足 $U_R U_L = \mu_t (U_L U_R)$（$\mu_t = \lambda_t^{-1}$，由 `PC-1` 局部计算）。由于这一步是在整个电路的左上下文 $M_t$ 与右上下文 $N_t$ 之间进行，$U_{\text{after},t} = M_t (U_R U_L) N_t = \mu_t M_t (U_L U_R) N_t = \mu_t U_{\text{before},t}$。标量 $\mu_t$ 与后续所有左/右酉上下文相乘仍为同一标量，归纳即得全局精确相位 $U_{w'} = (\prod_t \mu_t) U_w$。第 2 点的线性扩展等价性是 Mazurkiewicz 迹等价的直接重述：固定两个不同标签 $(i,j)$ 的词投影只能是 `ij` 或 `ji`，保持所有依赖对投影等价于保持依赖 DAG 中每条边的方向，即线性扩展。∎

**范围与非主张**：
- `PC-2` 给出的是**固定门多重集上纯排列**的多项式时间 `≃` 充分证书；它既不证明任何降门数改写，也不覆盖改变门内容的 `L; S = S; R` 共轭/超优化规则。
- 若限制 $\bot$ 为严格交换（每步 $\lambda_t = 1$），同一 telescoping 论证给出精确酉相等 $U_{w'} = U_w$（强于 Iten Lemma 2.4 的 `≃` 结论）。
- 有限视野搜索未找到路径不等于不可达（`depth = ∞`）；`PC-2` 的可判定性覆盖的是**迹等价类（保依赖次序的所有排列）**，超出该类的酉等价仍需矩阵/酉判据。
