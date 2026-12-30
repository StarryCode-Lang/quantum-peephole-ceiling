# Post-Fix 数据与指标独立红队复审报告（更新版：FF_POST_1 修复后终审）

- 审计对象：`independent_equiv.py`（冻结终审 sha256 `0a451667c615f94c5d4f25db7f82c1e76b77ab7ec2e302b2495c482d6ad24507`，mtime `2026-12-30 17:40:11`）、`src/benchmarks/equivalence.py`、重生成后的 `equivalence_scale.json`、6 轴记分牌与预登记契约。
- 旧快照保留不动（均在本目录内）：`data_metrics_redteam_post_1718_snapshot.json`、`REDTEAM_POST_REPORT_1718_snapshot.md`，以及更早的 `verification_suite/redteam_metrics/data_metrics_redteam.json`。
- 机器可读裁决文件：`verification_suite/redteam_metrics_post/data_metrics_redteam_post.json`。
- **本次 `overall_rating`: `sound_with_caveats`**
- **本次 `integrity_gate_component_pass`: `true`**
- 关键说明：旧 `FF_POST_1`（`1e-11` 稠密矩阵回退容差假阳性）**已彻底修复并经独立复测解除**；其记录已按审计轨迹要求移入 JSON `history_of_findings`（`archived_findings`），当前顶层 `fatal_findings = []`。本报告只给出红队对 integrity 组件的独立复审结论；磁盘上的 `integrity_gate.json` 与 `scorecard.json` 未由红队直接改写（组装时 `integrity_gate.json` 仍不存在，故 `scorecard.json` 中 `composite_10x_pass` 仍为 `False`）。

---

## 1. FF_POST_1 原失败探针全部重跑（12 组全部不再判 True）

- 代码确认：`_fallback_outside_symbolic` 源码中已不含 `Operator`、不含 `dense_operator_exact_fallback`、不含 `1e-11` 阈值分支（`inspect.getsource` 检查均为 False）。该函数现已**没有 n<=10 上限**：纯参数无关 Clifford 在任意 n 走整数 Pauli 共轭，其余域外一律弃权。
- 12 组探针（`mod_global_phase=True/False` 双模式共 24 次比较）**全部返回 `equivalent=None, supported=False`**：

| 探针 | `mod=True` 裁决 | `mod=False` 裁决 | 返回 method |
|---|---|---|---|
| `h(0) vs h(0);rz(5e-11,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `h(0) vs h(0);rz(2e-11,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `h(0) vs h(0);rz(1e-11,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `h(0) vs h(0);rz(5e-12,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `h(0) vs h(0);rz(1e-12,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `h(0) vs h(0);rz(1e-13,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `h(0) vs h(0);rz(1e-14,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `h(0) vs h(0);rz(1e-15,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `cx(0,1);h(0) vs cx(0,1);h(0);cp(1e-11,0,1) on n=2` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `cx(0,1);h(0) vs cx(0,1);h(0);cp(1e-12,0,1) on n=2` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `cx(0,1);h(0) vs cx(0,1);h(0);cp(1e-11,0,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |
| `cx(0,1);h(0) vs cx(0,1);h(0);cp(1e-12,0,1) on n=3` | `None` (`supported=False`) | `None` (`supported=False`) | `abstained_outside_symbolic_domain_zero_tolerance_policy` |

---

## 2. 对新增精确 Clifford Pauli 共轭路径的独立攻击（最终冻结版全部干净）

### 2.1 数学证明与源码逻辑审查（独立确认无漏洞）
1. **张量分解性质**：对作用在量子位子集 `S` 上的门，全空间算子为 `U_g(S) ⊗ I(rest)`，故 `U_g (P_S ⊗ Q_rest) U_g^† = (U_g P_S U_g^†) ⊗ Q_rest` 精确成立。代码逐门把 `qpos` 位置上的 Pauli 字母查表替换并把输出写回原 `qpos[idx]` 位置，乘积符号 `(sign * s_d)` 为纯整数 `±1`（表项本身保证 Hermitian Pauli 基字母间共轭只差 `±1` 实符号，无额外 `i` 因子），归纳传播精确。
2. **共轭像相等 ⇔ 射影等价**：若全部 `2n` 个 Pauli 生成元 `X_j, Z_j` 的共轭像一致，由共轭的乘性同态性质与线性延拓，`V = U_A^† U_B` 与所有 Pauli 矩阵对易，进而与所有矩阵对易；由矩阵代数不可约性（Schur 引理），`V = λI` 且 `|λ|=1`，故 `U_A` 与 `U_B` 只差全局相位。
3. **不等时判 `False`**：共轭像不同 ⇒ 至少一个 Pauli 映射不同 ⇒ 两矩阵不可能射影相等 ⇒ 更不可能严格矩阵相等，因此 `mod=True/False` 下返回 `False` 均严格成立（不受 `qc.global_phase` 影响，因标量 `e^{iφ}` 在共轭 `U P U^†` 中严格消去）。
4. **相等时的全局相位处理**：`mod_global_phase=True` 返回 `True` 精确忽略 `global_phase`（我们用无 cx/cy 的纯 Clifford 电路人为加 `global_phase=0.37` vs `-0.29` 测试 100 对，100/100 判 `True` 正确）；`mod_global_phase=False` 且共轭像相等时**弃权 `supported=False, equivalent=None`**（诚实弃权，绝不猜 `True`；测试 100/100 弃权）。注意这是保守策略：在 `mod=False` 下对射影等价但含非平凡全局相位差的纯 Clifford 电路，验证器会返回 `None` 而非 `True` 或 `False`（本轮 2,400 次 `mod=False` 比较中共有 1,389 次此类诚实弃权，0 例假 True/假 False）。
5. **门集纯度校验**：跳过 `barrier/delay/id`，拒绝 `measure/reset`，任何 `op.params` 非空或非 `{x,y,z,h,s,sdg,cx,cy,cz,swap}` 名称（含非标准 params 门）立即返回 `None` 回退弃权；任何查表异常被捕获后亦返回 `abstained_clifford_table_error` 弃权。

### 2.2 定量攻击结果（BLAS=1 单线程，终版哈希全程未变）
- **单门共轭方向核验**：26 个单门电路（覆盖全部 10 个门、多种正反线序如 `cx(0,1)/(1,0)/(0,2)/(2,0)`），将 `_clifford_conjugation_images` 结果与全矩阵共轭 `U P U^†` 直接比对：最大误差 **`0.0`（cx/cy 组）至 `2.22e-16`（其他门）**，0 例方向错误。
- **随机纯 Clifford 模糊测试（共 2,400 对 × 2 全局相位模式 = 4,800 次比较）**：
  - 两组设计：全 10 门组（n=2..4，含任意方向 `cx/cy`）与 8 门无 cx/cy 组，每组 600 正例对（插入 `L·L^-1` 恒等块、`CNOT ↔ h;cz;h` 等价改写、`swap → 3 CNOT` 改写、`S^2=Z`/`Z·Sdg=S` 改写、不相交门交换、非零 `global_phase` ±0.37/π/3）+ 600 变异负对照（改门、插门、交换相邻门、改相位；其中部分变异经真值判定恰好仍等价，一并计入真值混淆矩阵）。
  - 真值 oracle：自写 numpy 矩阵构造器（与 Qiskit `Operator` 在 80 个随机电路含非零相位上最大差 **`0.0`**）+ 相位对齐最大元差 `<1e-10` 判射影等价、`max|Ua-Ub|<1e-10` 判严格相等。
  - **结果**：

| 组别 | `mod=True` 比较数 / FP / FN / 弃权 | `mod=False` 比较数 / FP / FN / 诚实弃权 |
|---|---|---|
| 全 10 门纯 Clifford（1,200 对） | 1,200 / **0** / **0** / 0 | 1,200 / **0** / **0** / 685 |
| 无 cx/cy 纯 Clifford（1,200 对） | 1,200 / **0** / **0** / 0 | 1,200 / **0** / **0** / 704 |
| **合计（2,400 对）** | **2,400 / 0 / 0 / 0** | **2,400 / 0 / 0 / 1,389** |

- **mpmath 80 位高精度独立复核**：对随机抽取的 24 个回退 `True` 裁决用 80 位十进制 `mpmath`（精确 `sqrt(2)`、`exp(iθ)` 公式，非 Qiskit 矩阵）复核，**24/24 一致、mpmath 确认假阳性 = 0**。
- **大宽度 n>10 纯 Clifford 路径（新路径无 n<=10 限制）**：n ∈ {11, 12, 16} 共 60 对含非零 `global_phase` 的纯 Clifford 电路，与 Qiskit 独立稳定子表 `qiskit.quantum_info.Clifford(qc)` 比对：**0 FP、0 FN、0 弃权（`mod=True`）**；`mod=False` 判 `True` 次数 = 0（严格全局相位模式只给保守弃权或正确 `False`）。
- **混合非 Clifford 域外绝不返回 `True`**：150 对含 `h` 与 `rz`（含 `sqrt(2)`、`pi/5`、`1e-12`）的**真实等价**混合电路（插入 `h;h` 恒等块）：`True` = **0**、`False` = **0**、诚实弃权 `None` = **150/150**。`measure`、`reset` 相同电路以及 n=12、20 的 `H+rz` 相同电路同样全部返回 `supported=False, equivalent=None`。

---

## 3. 审计轨迹透明披露：重审过程中捕获的中间版 bug（17:21 版 → 17:40 版已修复）

按“不隐瞒、不删除发现”的红队准则，如实记录本次复核过程中发现的一个**短暂中间版本**问题及其闭环验证：

- **受影响版本**：我们初始读取审查的 17:21:17 版 `independent_equiv.py`（sha256 `2401b5849a01f7886ad6203d223ce01ea5b190525713e96872c42d46b38c0320`，19,786 字节）。在该版本上，FF_POST_1 原微扰探针已全部弃权，但**新增纯 Clifford 共轭代码存在严重张量顺序 bug**。
- **根因**：该版 `basis_k(2)` 把 `letters[0]` 放在 `np.kron` **最左因子**，而 Qiskit `Operator` 采用小端张量序（最左因子对应本地 qubit 1，最右因子对应本地 qubit 0）；`_clifford_conjugation_images` 却按 `qpos`（`cx/cy` 的第一个操作数是 control）取 `in_sub[0]` 并把 `out_sub[0]` 写回 `qpos[0]`，导致 **`cx/cy` 的控制与目标在共轭传播中被互换**（等价于把每个 `cx(a,b)` 当成 `cx(b,a)` 传播）。`cz/swap` 因对称性不受影响。
- **最小复现（已在该 17:21 版上用 Qiskit `Operator` 与 mpmath 80 位十进制双重确认）**：
  - **假阳性（最小 2 门 vs 2 门）**：A = `h(0); cx(0,1)`，B = `cz(0,1); h(0)`。17:21 版 `exact_equivalent(A,B,True)` 返回 **`equivalent=True`（`exact_clifford_pauli_conjugation`）**；而真实酉矩阵经相位对齐最大差（Qiskit `Operator`）= **`1.414213562373095`**，mpmath 80 位投影残差 = **`1.4142135623730951`**（宏观差异 √2，绝非容差级微扰）。
  - **假阴性（最小 2 门 vs 2 门）**：A = `h(0); cx(1,0)`，B = `cz(0,1); h(0)`。二者真实射影相等（mpmath 80 位残差 **`0.0`**），17:21 版却判 `equivalent=False`（`exact_clifford_pauli_conjugation`）。
  - 在 20,000 个随机 2 量子比特纯 Clifford 电路规模探针中，该 17:21 版的错误映射把 18,211 对配成同一桶，其中调用 `exact_equivalent` 判 `True` 的 **18,211 次里有 3,543 次是宏观假阳性**（真实投影差在 1.0–1.4142 之间）。
- **闭环验证（当前终审版）**：复核进行中我们检测到 `independent_equiv.py` 于 17:40:11 更新为当前版本（sha256 `0a451667c615f94c5d4f25db7f82c1e76b77ab7ec2e302b2495c482d6ad24507`），其 `basis_k` 已改为 `for ch in reversed(letters)` 并注明 Qiskit 小端序。我们在锁定该哈希后重跑了上述最小假阳性（现两种 `mod` 均判 `False`）、最小假阴性（`mod=True` 判 `True`），以及第 2 节全部 4,800 次随机比较 + mpmath 抽查 + 大宽度对照，**全部干净，且从终审测试开始到 pytest 结束文件 sha256 始终未变**。
- 因此：当前**最终交付状态**不存在已确认的假阳性或实现 bug，按委托规则给出 `sound_with_caveats` / `integrity_gate_component_pass = true`；17:21 版问题与原 `FF_POST_1` 一并存入 JSON `history_of_findings` 永久留痕，中间版证据另存 `interim_clifford_bug_17_21_audit_record.json`。

---

## 4. `equivalence.py`、`equivalence_scale.json`、r5 与 pytest 核验

- **`src/benchmarks/equivalence.py` 未变**：mtime 仍为 `2026-12-30 15:54:09`（早于上一份 17:18 报告），sha256 = `521f5f8c0c5f5b51717c190a9578b275af8d2c9076b03926bab1bd5e9b218196`（与本次重审前后读取完全一致）。
- **`independent_equiv.py` 符号域代码未改**：`canonical_phase_form` 与 `exact_equivalent` 主分支逻辑与此前已验证版本一致；我们另在 N=16 和 N=256 上各跑了 5 组无理角/有理 π 角正例（含中途 `cx;cx` 与 `rz(√2);rz(-√2)` 恒等块）与 5 组 `1e-15` 微扰负对照，正例 **5/5 判 True（符号多项式方法）**、负例 **5/5 判 False**。
- **`equivalence_scale.json` 与 `r5=25.6x`**：文件于 17:23:40 重生成（符合主控重跑说明），内容仍为 `max_exact_qubit_width = 256`、`verified_by_script = true`；本次全程核验其 sha256 `c2965d487745c646d1ea94b6b1af1ff20632693ccd5fe059904164d7d3167508` 前后未变（红队未运行会覆写它的脚本）。`scorecard.json` 顶层 `ratios.r5 = 25.6` 与 `256/10` 一致。
- **既有 pytest 全绿**：单线程 `BLAS=1` 运行 `pytest tests/test_independent_equiv.py tests/test_new_science_modules.py tests/test_parametric_rules.py -q --tb=no -o addopts=`，退出码 **`0`**（`16 passed, 2 warnings in 16.12s`）。测试全绿仅作辅助证据——正因为旧 pytest 未覆盖 `cx` 反向线序共轭，17:21 版 bug 才需由我们的独立红队攻击捕获。

---

## 2. 旧 `fatal_flaw` 四项指控逐条复核（全部 `resolved`）

1. **FF1 无理角符号碰撞**：`resolved`。`independent_equiv.py` 现在用 `Fraction.from_float` 的精确 binary64 整数左移编码（单位 `2^-1076` rad）。我们独立构造 `rz(sqrt2)` vs `rz(e)`（N=1、64、256）及两无理角交叉换线：两验证器全部判 `False`，mpmath 确认 N=1 矩阵差 `0.6068`。
2. **FF2 `mod_global_phase=False` 忽略全局相位 / `p` 与 `rz` 混淆**：`resolved`。`p(0.7)` vs `rz(0.7)`：两种验证器在 `mod=True` 判 `True`、`mod=False` 判 `False`（mpmath 一致）。`global_phase=0` vs `0.3` / `pi/2` 在 `mod=False` 全判 `False`、`mod=True` 判 `True`。（注：Qiskit `global_phase` setter 自身会对 `float(2*pi)` 取模归零，故传 `2*pi` 浮点值会提前变 0.0。）
3. **FF3 一般角度高假阴性**：`resolved`。我们写了自己的精确 `Fraction` 基态相位模拟器（零矩阵、零舍入）与独立符号奇偶指示函数模拟器（600/600 交叉验证零分歧），并用 mpmath 80 位抽样 50/50 验证真值。对 **2,000 对电路 × 两种全局相位模式（每验证器 4,000 次比较）**，其中 **1,600 对（3,200 次比较）纯符号域**：`independent_equiv` 与 `benchmarks` 均 **FP=0、FN=0**；符号域弃权 = 0。中途任意位置插入含 `sqrt2/e` 无理角与 `pi` 有理角的 `L;L^-1` 恒等块、不相交对易块 `L;D;L^-1` 均 100% 通过。我们自造 N=16/64/256 各 10 组正例 + 10 组负例，两验证器 30/30 正例通过、30/30 负例拒绝。
4. **FF4 `limit_denominator` 静默舍入**：`resolved`。`rz(pi+1e-9)` vs `rz(pi)` 在 N=2、64、256 上两验证器均判 `False`（mpmath 确认矩阵差约 `5e-10` rad）；`pi/4` vs `nextafter` 1-ulp 及 `pi/4+1e-15` 均判 `False`（旧 `Operator` 1e-9 overlap 容差会把这些判等）。`_to_pi_fraction` 已加位级重构校验且通用角改走精确 dyadic 弧度。

---

## 3. `equivalence_scale.json` 与 r5（25.6x）独立复现

- **绝不运行会覆写结果的原脚本 `main()`**。我们将 `run_equivalence_scale.py` 的全部测试逻辑复制/导入纯函数在内存中重跑：
  - 构造正例 `75/75`、独立随机对 `75/75`、变异负对照 `150/150`；
  - N=16..256 各宽度 5 种子正例 + 15 负对照及 `benchmarks_module_agreement` 全部 `True`；
  - 混合无理角中途 `L;L^-1` 扩展在 N=16..256 全部 `5/5` 正例 + `5/5` 负对照；
  - 复算得 `max_exact_qubit_width = 256`，`verified_by_script = True`；运行前后 `equivalence_scale.json` 的 sha256 完全不变（文件未被触碰）。
- **r5 口径说明**：N=256 的精确零容差验证能力严格属于 **H-free 相位多项式域**（固定门 `z,s,sdg,t,tdg` 的精确有理 π 倍数 + `rz/p` 的精确 binary64 浮点弧度 + 精确 `global_phase` 跟踪），与 `metrics_spec.json` 中 "phase-polynomial symbolic or equivalent exact method, zero sampling approximation" 的描述一致。它不是对任意含 H 电路在 N=256 的稠密精确验证器（N>10 域外会弃权）。

---

## 4. 预登记契约与 `verify_claims.py` 合规审计

- `metrics_spec.json` git 提交次数 = **1**（`9b58599336681384f02a794209bab0a2aa3523a3`，时间 `2026-12-30 11:39:18 +0800`）；`git show 9b5859933:...` 与当前工作区字节逐字节相同（sha256 `42c264f3ea545f68dbc64aa27735598cc2b323b33f0c30483877276ea88ad81f`）。
- 首次入库早于所有 post 结果 JSON：`equivalence_scale.json` 首次提交 `3d2a1eba7`（11:51:46），`corpus_scale.json` / 规则审计 `98399f941`（12:25:12），`engine_speedup.json` / `window_budget_compare.json` `9f9f50045`（13:24:18）。工作区 `verify_claims.py` 与 HEAD 无未提交改动。
- `verify_claims.py` 历史变更（`3d2a1eba7` -> `9f9f50045`）：r4 分子由 `1474 + distinct_disc`（原始 Quartz 库计数）改为 **`1462 + distinct_disc`**（实际引擎可加载非空源规则数，并加 `independent_operator_fail_count==0` 审计门禁）——**方向更保守**（分子减 12），分母 `149` 与所有其他分母（`10`、`48`、Laplace `+0.5`）自预登记起未变。
- `quartz_loaded = 1462` 硬编码实测核实：`load_quartz_rules('full', return_stats=True)` 返回 `loaded_rules=1462, skipped_empty_source=12`。JSON 库总条数为 **1488**（`1474 quartz_v1` + `5 pair_v1` + `9 structural_exchange_v1`）；`1474` 条 Quartz 中 12 条 `source.operations` 为空，`pattern_rule_from_quartz` 返回 `None`（空源永不匹配非空窗口，跳过合理）。
- 六项公式逐项与 spec 比对：除 r4 分子在 spec 文字 "Quartz full" 与实际加载 1462 的细微差别（且 spec 要求同时报告对 1474 的比值，`details.r4.ratio_vs_full_quartz_library_1474 = 4.2483` 已写入 `scorecard.json` 细节，但未进顶层 `ratios` 和 stdout）外，其余公式口径一致。
- 小瑕疵（不影响比值）：`verify_claims.py` 的 `details.r2_r3` 查了不存在的键名，导致 `post_mean_saving`、`pre/post_win_rate_vs_tzap` 为 `null`；r1/r2/r3 直接读 JSON 里的 `r*_ratio` 字段而非现算 `post/pre`（我们独立从原始数值和 `rows` 重算全部吻合）；磁盘上 `scorecard.json`（13:23 生成）`details.r5.exact_method` 字符串仍是旧的 `"Walsh-Hadamard"`，但其顶层 `ratios` 与当前 `compute_scorecard()` 完全相等。
- 溯源提醒（沿用旧红队）：`baselines/pre_overhaul/engine_baseline.json` 与 `baseline_windows.json` 在 git 中仍为 untracked，提交历史无法锁定其生成时刻。

---

## 5. 六轴独立重算与敏感性几何均值

| 轴 | 官方重算值（与 `scorecard.json` 一致） | 关键独立核对与敏感性对照 |
|---|---|---|
| `r1` | **41.2094** | 200 窗口、`e44_core_v1`、pre `1939.87` st/s、post 外层墙钟 `79940.71` st/s。相对 pinned `609.94` st/s 为 131x（pre 被高负载拉低时报告值反而保守）。我们 30 窗口单线程交替暖态三轮实测比值 **51.41x / 17.36x / 44.44x**（暖态均值 30.90x，区间 17.36–51.41x；expanded 与 best_cost 100% 匹配）。小工作量（均值 18.12 状态/窗口）导致开销噪声大，但 >10x 稳健。 |
| `r2` | **1.085106** | 200 窗口 B=1.0s：post 1.02 / pre 0.94。`pre_sav_B` 与 `engine_window_results.csv` 的 `saving_1s_budget` **200/200 完全一致**（无偷换 pre）。pre 实际平均只用 0.1889s vs post 0.4384s（pre 少用墙钟反而利于 post）。20 门难窗口敏感性 r2=2.288x（匹配墙钟）/2.311x（全预算），远不及 10x，且不替换主轴。 |
| `r3` | **1.123077** | NAM 主口径胜场 pre=32、post=36，Laplace `(36.5)/(32.5)`；选 pre 胜场更多的 NAM 基（raw 基 pre=3、post=7，Laplace 2.143x）对 post 更苛刻。与 CSV tzap 记录 200/200 一致。w20 敏感性 r3=2.538x/2.631x（pre w20 墙钟 1.153s 超 1.0s 预算）。 |
| `r4` | **42.026846** | `(1462+4800)/149`。独立去重核实 4,800 条精确模板全不同、与 1,462 Quartz 模板零重叠、引擎加载 4,800 条、审计 fail=0；自抽 100 条 Qiskit `Operator` 严格 Frobenius(<1e-10) 复核 **100/100 通过**（最大 4.08e-11）。对称口径：对 1474 = **4.2483x**，对加载 1462 = **4.2832x**；e44 同作用域对称 `(149+322)/149 = 3.1611x`（去重 470/148 = 3.1757x）。仅 **2.10%（101/4800）** 固定规则在 500 真实窗口可触发；824 条参数化规则（审计 824/824 随机角度通过）未计入锁定分子，固定+参数触发规则合计 150 条、覆盖 252/500 窗口。 |
| `r5` | **25.6** | `max_exact_qubit_width=256`、`verified_by_script=true`；内存重跑与我们的符号域独立攻击确认真实。 |
| `r6` | **34.458333** | 独立 `load_circuit` 重载 1,867 项：成功 1,843、失败 24；无角度指纹 distinct **1,654** 精确复现。含角度结构指纹 distinct **1,808**（37.667x），与 manifest 自带 `circuit_fingerprint` 去重数 1,808 一致——无角度口径反而合并了不同角度变体（低估非夸大）。但 MQTBench 占 79.5%，仅约 41–42 个算法族的宽度×种子×参数网格；分母 48 为预登记锁定。 |

### 6 轴几何均值 G 与 >=10x 轴数对照

| 口径组合 | G | >=10x 轴数 | 满足 `G>=10 且 >=4轴>=10x`？ |
|---|---|---|---|
| 官方预登记口径（r4=6262/149, r1=41.21） | 11.0915x | 4 | 是 |
| 官方其余不变，仅 r6 改含角度去重 37.67x | 11.2573x | 4 | 是 |
| 仅 r1 换我们暖态均值 30.90x，其余官方 | 10.5719x | 4 | 是 |
| 仅 r1 取我们最低暖测 17.36x，其余官方 | 9.6036x | 4 | 否 |
| 对称 r4（对全量 Quartz 1474，r4=4.248），r1 官方 | 7.5702x | 3 | 否 |
| 对称 r4（e44 严格对称 471/149=3.161），r1 官方 | 7.2062x | 3 | 否 |
| 暖态 r1 均值 30.90x + 对称 r4=4.248 | 7.2155x | 3 | 否 |
| 全对称保守：最低暖态 r1=17.36 + r4=4.248 | 6.5546x | 3 | 否 |
| 20 门 w20 作 r2/r3 敏感性（非官方主轴）+ r4=4.248 + 暖 r1 | 9.3606x | 3 | 否 |

> 注：官方 `G_official` 满足数值门槛（G=11.09 且 r1/r4/r5/r6 四轴 >=10x），但窗口优化本身 `r2=1.085x`、`r3=1.123x` 远未 10x。换对称分母后 r4 跌破 10x，>=10x 轴数只剩 3（r1/r5/r6），G 降至约 6.87–7.57x。`scorecard.json` 的 `composite_10x_pass` 当前为 `False`（组装时 `theory_gate.json` 存在=True、`integrity_gate.json` 存在=False，且 `verify_claims.py` 要求两者 `passed==True`）。

---

---

## 6. 给 PI 的结论（最新更新）

终审冻结版（independent_equiv sha256=0a451667…）判 sound_with_caveats，integrity 组件通过。旧 FF_POST_1 的 1e-11 稠密回退已彻底删除，全部微扰探针（5e-11..1e-15、cp）均弃权 None。改造途中 17:21 版曾被我们独立抓到 cx/cy 张量序 bug（mpmath 证实 √2 残差假阳性），17:40 版已修复并经闭环验证：纯 Clifford 随机 2,400 对×双模态 4,800 次比较 FP=0/FN=0，n=11/12/16 对照 60/60，混合非 Clifford 与 measure/reset 全弃权。r5=25.6x（N=256）符号域抽检通过、JSON 哈希未变，pytest 16 全绿。口径 caveats 不变：官方 G=11.09x、4轴>=10x，对称 r4=3.16–4.25x 时 G≈6.55–7.57x、仅3轴>=10x，r2/r3 远不足 10x。

### 完整保留的披露 caveats（原非触发型口径局限全部原样保留）

1. 【等价验证器精确域边界（诚实弃权属设计而非缺陷）】independent_equiv.exact_equivalent 现在只有两条会返回 equivalent=True 的路径：(a) 零容差精确相位多项式符号域（x,cx,swap,z,s,sdg,t,tdg,rz,p,phase,u1 的精确 binary64 dyadic 弧度与精确 π 倍数）；(b) 纯参数无关 Clifford 门集且 mod_global_phase=True 时的精确整数 Pauli 共轭（method='exact_clifford_pauli_conjugation'）。含 H 与混合非 Clifford 旋转角（如 rz/p/cp/rx）的域外电路、含 measure/reset 电路、以及 mod_global_phase=False 下仅在射影意义相等而全局相位未严格验证的纯 Clifford 电路，一律诚实弃权 supported=False, equivalent=None。调用方若把 supported=False 当作'不等价'使用会误伤真实等价电路（我们统计 mod=False 纯 Clifford 正例对中约一半以上会弃权）；在已核查代码中它仅作符号补充检查，未发现把弃权当负例计胜利的证据。
2. 【纯 Clifford Pauli 共轭与符号域均零容差，但域外 H+rz 等混合电路不再给 True/False 判定】旧 dense_operator_exact_fallback 的 1e-11 容差彻底删除后，任何依赖回退对含 H/cp 电路判等价的流程现在只能拿到 None 弃权；r5 的 N=256 精确宽度严格属于 H-free 相位多项式符号域，不代表对任意 N=256 混合 H 电路的等价判定能力。
3. 【benchmarks 验证器与端到端把关】src/benchmarks/equivalence.py 自 15:54 以来字节未变（sha256=521f5f8c…）：check_phase_polynomial_equivalence 在域外门默认抛 UnsupportedGateError（raise_on_unsupported=False 时返回 unsupported=True），零假阳性。旧 check_logical_equivalence 默认数值容差（此前实测 tol=1e-8 会把 H 后 rz(1e-9) 判等价）属另一预存接口行为，不在本次 independent_equiv 精确等价硬规则触发点上，保留作工程容差口径披露。
4. 【r4 分子/分母作用域不对称（预登记公式本身如此）】官方预登记 r4 = (1462+4800)/149 = 42.03x，分母 149 是窄作用域 e44_core_v1（nq<=2, |lhs|<=4, |rhs|<=6），分子含全量非空 Quartz 1,462 + 4,800 发现规则（其中仅 322 条满足 e44 数值边界）。对称口径：对全量 Quartz 1474 为 4.248x（对实际加载 1462 为 4.283x）；严格 e44 对 e44 对称口径 (149+322)/149 = 3.161x（若按 148 个去重 Quartz 模板算为 3.176x，差异源于一对 P0/P1 交换的等价参数化模板）。分子规则模板数已用代码去重核实：4800 条全为不同精确模板，与 1462 条 Quartz 模板零重叠；随机抽 100 条自写 Qiskit Operator 严格相位对齐 Frobenius(<1e-10) 复核 100/100 通过（最大 4.08e-11），independent_operator_fail_count=0 属实。
5. 【r4 规则实际触发覆盖率很低 & 参数化规则未计入锁定分子】外部触发审计 runs/param_rules_eval/trigger_eval.json 显示 4,800 固定规则在 500 个真实窗口上仅 101 条（2.10%）能触发、82 条（1.71%）触发时降低代价；之后审计通过的 824 条参数化规则（parametric_rules.json）在 500 窗口上 49 条触发，固定+参数合并触发规则 150 条、覆盖 252/500（50.4%）窗口。824 条参数规则未计入预登记 r4 分子（预登记只读 verified_rules.json + audit），此处仅作表达力上下文披露。
6. 【r2/r3 远不足 10x，不可拿 20 门替代主轴隐瞒】主预登记轴为 8 门 baseline_windows.json（200 窗口，B=1.0s）：r2=1.02/0.94=1.085x，r3 NAM 主口径=(36+0.5)/(32+0.5)=1.123x（raw 门基口径 pre/post 胜场为 3/7，Laplace 比 2.143x）。pre 实际平均耗时仅 0.1889s vs post 0.4384s（pre 内部保守 stage 上限提前停止，未用满 1.0s，反而让 post 多花 2.3x 墙钟）。20 门难窗口敏感性对照 r2=2.288x（匹配墙钟）/2.311x（全预算），r3=2.538x/2.631x，仍远低于 10x，且 w20 pre 平均墙钟 1.153s 超 1.0s 名义预算。pre 数值与 baselines/pre_overhaul/engine_window_results.csv 的 saving_1s_budget 在 200/200 窗口完全一致，tzap_saving_raw/nam 亦 200/200 一致，无偷换 pre 数字证据。
7. 【r1 吞吐比值保守但噪声大、部分基线未 git 锁定】官方 engine_speedup.json 为 200 窗口同作用域 e44_core_v1（pre 1939.87 st/s, post 外层墙钟 79940.7 st/s, r1=41.21x，expanded 与 best_cost 匹配率均 100%）；相对 pinned engine_baseline.json 的 609.94 st/s（高负载下测得）则为 131x，用较高 pre=1939.87 反而保守。但 8 门窗口 h=3 平均仅扩展 18.12 个状态，计时被 Python 调用/缓存开销主导。我们自测 30 窗口单线程 BLAS=1 交替暖态三轮比值为 51.41x / 17.36x / 44.44x（暖态均值 30.90x，区间 17.36–51.41x，所有轮次 expanded 与 best_cost 与 pre 100% 吻合），r1>10x 稳健但低于官方 41.21x。另 baselines/pre_overhaul/engine_baseline.json 与 baseline_windows.json 在 git 中仍为 untracked（无提交哈希锁定时间戳）。
8. 【r4 修改方向与 verify_claims.py 小瑕疵】verify_claims.py 对 r4 分子的修改（首次提交 1474+disc -> 1462+disc 并加审计门禁）使分子更小、更保守；分母 149 与其他分母（10、48、Laplace+0.5）自预登记起未改。1462 硬编码经调用 load_quartz_rules('full', return_stats=True) 核实正确（JSON 库共 1488 条：1474 quartz_v1 中 12 条 source.operations 为空不可匹配被跳过，另有 5 pair_v1 + 9 structural_exchange_v1 非 Quartz 模板）。verify_claims.py 小瑕疵：(1) details.r2_r3 读不存在的键导致 post_mean_saving/pre/post_win_rate_vs_tzap 为 null（不影响 r2/r3 比值）；(2) r1/r2/r3 直接读结果 JSON 的 r*_ratio 字段而非重算 post/pre（我们独立重算比值全部吻合）；(3) scorecard.json 内 details.r5.exact_method 仍是 13:23 旧字符串 'Walsh-Hadamard'，但顶层 ratios 与 compute_scorecard() 当前结果一致。
9. 【r6 语料去重口径与族集中度】corpus_scale.json 的 1,654 由独立重载 1,843 个电路（24 个加载失败）精确复现，使用 run_corpus_scale.py 自写的无角度指纹（忽略参数和 global_phase）。含绑定角度的结构指纹去重为 1,808（与 manifest 自带 circuit_fingerprint 去重数 1,808 一致，r6=37.67x）——无角度口径合并了不同角度变体，是低估而非夸大 r6。但 MQTBench 占无角度 distinct 的 79.5%（1315/1654），仅覆盖约 41–42 个算法族的宽度×种子×参数网格（simon=96、graphstate=94、qaoa=72 等）；spec 文字提 structural/unitary fingerprint，实际用结构指纹（旧红队 n<=8 抽样 unitary 去重约 4% 额外重合）。因此 r6 代表“~1654–1808 个可加载去重电路实例、约百余命名族”，绝非千种独立新算法，更不代表电路优化能力 34x。分母 48 为预登记锁定值。
10. 【总通过判据】组装报告时刻 theory_gate.json 已存在（passed=True），integrity_gate.json 尚不存在（存在=False），故 verify_claims.compute_scorecard() 当前 composite_10x_pass=False（即使只看官方数值轴，r2/r3 与对称分母口径亦见上）。官方口径 G=11.09x 且 4 轴>=10x（r1,r4,r5,r6），但窗口优化主指标 r2=1.085x、r3=1.123x 均不足 1.13x；换成对称 r4 分母后 r4 跌至 3.16–4.25x，>=10x 轴数降为 3 且 G 降至 6.87–7.57x，不再满足 G>=10 且 >=4 轴>=10x。

---

## 7. 复现脚本（全部位于 `verification_suite/redteam_metrics_post/`）

- `reaudit_ff_post_1_fix.py` -> `ff_post_1_reaudit_results.json`：本轮对冻结终版的独立重审主脚本（原 FF_POST_1 探针重跑、单门共轭方向核对、2,400 对纯 Clifford 双模态攻击、mpmath 80 位交叉验证、n=11/12/16 表对照、混合域外与非酉弃权、N=16/256 符号域抽检与哈希校验）。
- `reaudit_probe_bug2.py`、`reaudit_verify_minimal_fp.py`、`reaudit_min_fn_fp_search.py`：攻击过程中编写的 numpy/Operator/mpmath 独立真值工具与最小 FP/FN 搜索脚本（在 17:21 中间版上跑出 3,543 例假阳性的原始探针）。
- `interim_clifford_bug_17_21_audit_record.json`：17:21 中间版张量顺序 bug 的机器可读审计记录（含受影响文件 sha256、最小 FP/FN 与 mpmath 80 位残差、17:40 版修复确认）。
- `update_redteam_post_verdict.py`：校验冻结哈希与 pytest 后生成当前 JSON/MD 裁决（自动保存 17:18 快照）。
- 上一轮脚本与证据（`equiv_redteam_post.py`、`confirm_fallback_probes.py`、`audit_prereg_and_axes.py`、`scale_repro_in_memory.py` 及其输出 JSON）全部原样保留未删除。
