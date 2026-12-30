# Post-Fix 数据与指标独立红队复审报告（rt-data-post）

- 审计对象：修复后的 `independent_equiv.py`、`src/benchmarks/equivalence.py`、`equivalence_scale.json`、6 轴记分牌与预登记契约。
- 旧报告（保留不动）：`verification_suite/redteam_metrics/data_metrics_redteam.json`（原判 `fatal_flaw`）。本报告为其后继独立审计。
- 机器可读裁决文件：`verification_suite/redteam_metrics_post/data_metrics_redteam_post.json`。
- **本次 `overall_rating`: `fatal_flaw`**
- **本次 `integrity_gate_component_pass`: `false`**
- 触发范围：`independent_equiv.py` **域外（含 H/cp 等门）`n<=10` 稠密矩阵数值回退**的 `1e-11` 硬编码残差容差假阳性（仅微小于 `2.8e-11` rad 的微扰，**非符号精确域、非宏观错误、不影响 r5 N=256 符号能力本身**）。

---

## 1. 硬规则触发项：域外数值回退假阳性（mpmath 80 位独立确证）

严格按委托硬规则“只要发现经独立高精度/精确真值确认的 1 例假阳性（验证器判等价而真实电路非等价），等价验证器完整性判 `fatal_flaw`”，我们必须如实判 `fatal_flaw`。但任何读者必须同时看清它**发生在哪里、没发生在哪里**：

| 探针（n=3 为例） | `independent_equiv` 判等 (`mod=True/False`) | 返回 method | mpmath 80 位最大矩阵差（相位对齐后） |
|---|---|---|---|
| `h(0)` vs `h(0); rz(2e-11, 1)` | `True / True` | `dense_operator_exact_fallback` | `7.0711e-12` |
| `h(0)` vs `h(0); rz(1e-12, 1)` | `True / True` | `dense_operator_exact_fallback` | `3.5355e-13` |
| `h(0)` vs `h(0); rz(1e-14, 1)` | `True / True` | `dense_operator_exact_fallback` | `3.5355e-15` |
| `cx(0,1);h(0)` vs `cx(0,1);h(0);cp(1e-11,0,1)` | `True` | `dense_operator_exact_fallback` | `5.3033e-12` |

- 代码位置：`verification_suite/independent_equiv.py:285` 与 `:288`（`res <= 1e-11`），域外回退函数 `_fallback_outside_symbolic`。
- 这些角度扰动真实改变了酉矩阵（mpmath 用 `mp.exp` 和精确 `pi` 按 80 位十进制独立构造矩阵，残差比 `1e-60` 大几十个数量级，绝非数值舍入为零）。但回退容差 `1e-11` 把它们合并为 `equivalent=True` 并标称 `exact_fallback`。
- 边界扫描：`eps=5e-11`（矩阵差 `1.77e-11`）判 `False`；`eps=2e-11`（矩阵差 `7.07e-12`）起判 `True`。
- **影响边界**：所有此类假阳性的矩阵差都 `< 1e-11` rad；在 2,000 对随机/结构化模糊测试和所有宏观负对照中，`independent_equiv` 域外回退 **宏观假阳性 = 0**；`n>10` 域外电路明确弃权 `supported=False, equivalent=None`（不猜 `True`）。在 `verification_suite/run_end_to_end_benchmark.py` 中，`exact_equivalent` 也只作为 `verify_pair` 返回 `None` 后的符号补充检查使用。
- `src/benchmarks/equivalence.py` 的 `check_phase_polynomial_equivalence` **零假阳性**：域外门默认抛 `UnsupportedGateError`（`raise_on_unsupported=False` 时返回 `unsupported=True`），从不使用这种容差合并回退。
- **修复建议**：域外回退若在 `0 < max_abs_resid <= 1e-11` 命中容差，应返回弃权/非精确标记（如 `equivalent=None, supported=False` 或显式 `exact=False`），不要把容差匹配标成精确等价。修复后或预登记硬规则明确限定为“符号精确域”后，本项裁决即可消除（其余问题均属 `sound_with_caveats` 级披露）。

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

## 6. 给 PI 的结论（精要）

预登记干净：spec 单次提交未改、早于 post 结果；r4 分子改 1474->1462 更保守属实。旧 FF1–FF4 全解除：符号域 2000 对模糊测试（无理角、1-ulp、中途 L·L^-1）两验证器 FP=0/FN=0，N=256 内存复现（r5=25.6x）。但按“1例确认假阳性即 fatal_flaw”硬规则：independent_equiv 的 n<=10 含 H 域外回退用 1e-11 容差把 1e-12 微扰判等价（mpmath 证实非等），故 overall_rating=fatal_flaw、integrity_gate_component_pass=false；仅限该数值回退容差，非符号域、无宏观作弊。官方六轴 (41.21,1.085,1.123,42.03,25.6,34.46)、G=11.09、4轴>=10x；对称 r4 为 3.16–4.25x 时 G=6.87–7.57、仅3轴>=10x。r2/r3 未达10x但无 pre 偷换；r1 暖测 17.4–51.4x；r6 含角度去重 1808 更多但主要是 MQT 网格。

---

## 7. 复现脚本（全部位于 `verification_suite/redteam_metrics_post/`）

- `audit_prereg_and_axes.py` -> `prereg_and_axes_audit.json`（git 契约、r4 库/抽验、r1 暖测、r2/r3 原始核对、r6 全量重载、几何均值）
- `check_e44_sym_detail.py` -> `e44_sym_detail.json`（e44 对称模板去重细节）
- `equiv_redteam_post.py` -> `equiv_redteam_post_results.json`（自写真值判定器、2,000 对双模态模糊测试、定向探针、mpmath 80 位真值交叉验证、自造 N=256 规模探针）
- `confirm_fallback_probes.py` -> `fallback_probe_confirmation.json`（域外数值回退 `1e-11` 容差边界扫描与 mpmath 80 位残差确认）
- `scale_repro_in_memory.py` -> `scale_repro_in_memory.json`（严格内存复现 `run_equivalence_scale.py` 检查，不写被审文件）
