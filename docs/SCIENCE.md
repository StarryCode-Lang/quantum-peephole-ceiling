# SCIENCE.md — Q-research 活科学叙事（唯一权威科学状态文档）

最后更新：2026-12-30（跨会话大清理与科研重构收口版；只记录已由原始实验文件、精确矩阵/代数计算或独立红队复核核验的事实，未完成或未复现项明确标注边界）。
本文档**不是论文**，当前阶段**只推进科学本身与机器可验证证据，暂不撰写论文**。

旧流程枷锁已全部废除：强制 lock 仪式、D 编号偏差账本、C1/C2 哈希链、manifest 哈希只读门禁、tier/gate 晋升、`≤4 workers`、`≤120 min`、每轮唯一假说、`NOT_READY_FOR_PAPER` verdict 门、强制五段汇报格式（见 `AGENTS.md` §5）。重构前完整快照在本地只读 tag `pre-overhaul-2026-12-30`（未 push、未改写历史、未删 tag），gitignored `runs/` 冷备份在仓库外 `C:\Users\Saturn\q-research-overhaul-backup-2026-12-30\`。

---

## 1. 科学目标与主战场

1. **真实硬件拓扑上的电路优化**：在目标拓扑路由后，以**目标硬件原生 2q 门基**（IBM Eagle heavy-hex 的 `ecr`，Heron 的 `cz`；理想拓扑的 `cx`）门数为核心指标，兼顾逻辑 2q、深度与墙钟时间，与强基线比较——真实 `tzap`/MURM（`tzap==0.8.0`）、pytket `FullPeepholeOptimise`（FPO）、Qiskit `optimization_level=3`（L3）、PyZX `full_reduce`、BQSKit（`1.2.1`）拓扑感知综合。
2. **拓扑受限非平凡可证理论**：在固定线标签、无 ancilla、精确 `GF(2)` CNOT 模型下证明拓扑约束 CNOT 综合的精确直径、最优代价谱与可证下界，提供严格数学证明 + 可一键复现的机器验证证书，并通过独立对抗性红队。
3. **零假阳性的精确等价验证与大规模可信评测**：把无抽样精确酉等价证明从稠密 `Operator` 的 `N≤10` 推进到符号相位多项式的 `N=256`，严格区分布局/线标签对齐与位置盲比对，所有计入胜负的输出必须经过等价核验。

---

## 2. 软硬件与工具链事实（含本轮实测确认的环境陷阱）

- **本机硬件**：Intel i7-11370H（**4 物理核 / 8 逻辑线程**，不是 8 物理核），15.8 GB RAM，无 NVIDIA GPU，无 Docker；`rustc` 1.97.1 可用（`native/build.py` 与 `formal/verifiers/verify_all.py` 均可零第三方 crate 编译 Rust 验证器/引擎）。
- **核心依赖（实测共存）**：Python 3.12（`.venv/Scripts/python.exe`）、`qiskit==2.4.1`、`qiskit-aer==0.17.2`、`pytket==2.18.0`、`pytket-qiskit==0.77.0`、`tzap==0.8.0`、`bqskit==1.2.1`（含 `bqskitrs`）、`pyzx==0.10.5`、`numpy==1.26.4`、`scipy==1.13.1`、`z3-solver==5.5.0.0`、`qiskit-ibm-runtime==0.47.0`（可离线加载 69 个 `Fake*` 设备拓扑）。版本是可共存事实快照而非永久锁定教条。
- **工具链正确性陷阱（全部经本轮实测/红队验证，写进 `AGENTS.md` §2 防重踩）**：
  1. **`qiskit_aer==0.17.2` 静默吞掉 `initial_statevector`**：`sim.run(circ, initial_statevector=psi)` 实测只从真空 `|0…0⟩` 演化（传 `psi[12]=1` 返回的是 `|0⟩` 的输出）！这使旧版所有靠 `initial_statevector` 传探针的“2 探针 / 4 探针 statevector 等价检查”**退化为重复测真空**，对真空不变的线置换/布局错位失明。本轮在 `baselines/circuit_methods.py`、`src/hybrid_opt/equiv.py`、`src/phaseopt/verify.py` 与原生基评测脚本中已全部改为显式 `initialize(psi)` 或 Aer C++ 原生 `SetStatevector` 指令（**不对初态制备指令做 `transpile` 分解**——n=20 随机 `StatePreparation` 会炸成上百万 CNOT）后 `compose` 电路再 `save_statevector()`，批量 `sim.run` 按整数下标取态。负对照必须用“真空上不可见、非真空可见”的线路（如纯 CNOT 差、控制-on-0 结构、改布局 `ip`/`fp`）检验验证器。
  2. **未分解复合指令**：`AerSimulator` 遇未分解 `qft`/`CircBox` 抛 `AerError: unknown instruction`；pytket `qiskit_to_tk` 遇未分解 `qft`/`rccx`/`CircBox` 抛 `NotImplementedError`（本轮 holdout 中 3 个电路因此 FPO 适配失败，已按失败如实计入分母，绝不静默丢弃）。跨工具模拟/转换前先 `optimization_level=0` 分解到基础门。
  3. **位置盲比较与隐式线排列**：Qiskit 2.4 `optimization_level≥2` 即使在完全图或线上也可能给出非恒等 `final_layout`（零 SWAP 线重标号）。实测最小例：位置盲 overlap `0.25` 或 `0.5`，按 `initial_index_layout`/`final_index_layout`（`ip`/`fp`）对齐后 overlap `1.0`（`verification_suite/qiskit_layout_alignment_note.py`）。pytket `tk_to_qiskit` 默认 `replace_implicit_swaps=False` 丢隐式排列，统一经 `src/wire_contract.py` 处理。
  4. **KAK `UnitarySynthesis` 基陷阱**：`basis_gates` 不含 `u`/`u3`（如 `['cx','h','x','rz']`）时，`UnitarySynthesis` 可能把未分解块留成裸 `unitary` 门；若 `native_twoq_count` 只数 `cx/ecr/cz`，一个未分解 `unitary` 块会被算成 **0 个 2q 门**（实测 9 个 `unitary` 块分解后真实为 `cx=109` 而非少算的虚低值）。本轮已加固 `src/hybrid_opt/bqskit_blocks.py` 与 `_Selector`（拒绝任何 `2q指令数 != twoq_native` 或非拓扑边候选），并用红队独立扫描归档 340 个电路确认 holdout 数据 **0 例受影响**（见 §6.2、§8）。
  5. **BQSKit 近似输出陷阱**：`QSearchSynthesisPass` 未收敛（达到 `max_layer` 或 frontier 耗尽）时默认可能静默返回近似酉而不抛错；BQSKit `Compiler` 默认端口冲突与同步 `QSearch(max_layer=None)` 不受软 `timeout_s` 约束。`hybrid_opt` 采用自定义空闲端口 `start_attached_server` + 独立进程树硬杀（`TreeKillPool` 用 `taskkill /F /T` 连子 server 一起清理）+ 局部/全局酉等价把关。
  6. **`independent_equiv` 精确域外无容差原则**：任何用浮点矩阵范数容差（哪怕 `1e-11`）判 `equivalent=True` 的回退都会被 `mpmath` 80 位高精度证伪（红队已抓出并修复，见 §8）。现在纯 Clifford 用精确符号 Pauli 共轭（任意 N 无浮点），其余域外一律显式弃权 `equivalent=None`。

---

## 3. 大清理与写死规矩清除成果（已完成）

相对重构前只读 tag `pre-overhaul-2026-12-30`（585 个 git 跟踪文件）：
- **删除 345 个旧跟踪文件（占旧跟踪文件 59%）**，包括：
  - 旧流程官僚与锁账本：`docs/research/`（70 个，含 `CURRENT_SCIENCE.md`、`WEEKLY_PROMPT.md`、预注册锁、D 编号账本、E140–E142 备忘录）、`release/` 哈希 manifest 门、`scripts/` 一次性合规脚本（14 个）、`data/certified_landscape/` 旧账本；
  - 已证伪/撤回/误导理论稿与手稿：`docs/theory/` 删 25 个（含 `QMA_hardness_draft.md`、`length_ladder_*`、`pattern_span_*` 等），删除 `docs/manuscript/`、`docs/supplementary/`、`docs/results/`、`docs/verification/`、`docs/analysis/`、`docs/references/`、`docs/EXPERIMENT_HISTORY.md`、`data_dictionary.md`、`reproducibility.md` 等；
  - 死数据与死代码：`analysis/`（53 个）、`experiments/`、`data/canonical`（35 个旧 CSV）与 `data/supporting`/`data/effect_size` 旧面板、`src/optimisation/` 11 个死模块（`phase1/2`、`window_search.py`、`ceiling_aware.py`、`rewrite_exposure.py`、`ag_canonical.py` 等）、`src/config.py`（指向不存在目录的死配置）、`src/circuits/hardness_families.py`（绑定已撤回 `Theorem 7` 的误导生成器 `make_theorem7_hardness_family`）及对应测试；
  - 根目录 Docker/mypy/`SECURITY.md`/`CONTRIBUTING.md`/`environment.yml`/`CITATION.cff`、过期哈希锁文件 `requirements-lock.txt/.in`、Docker 验证与 tier 晋升规矩。
- **重写/更新权威入口**：`AGENTS.md`（明确废除旧流程锁清单、只保留 4 条科学诚实底线与 git 安全底线）、`README.md`、`docs/SCIENCE.md`（本文件）、`docs/theory/THEOREM_REGISTRY.md`（§1–§6 保留成立结果并修正 2q Clifford 直径 `D=9` 非 `D=7`，新增 §7 新定理组，末尾防伪记录完整保留）、`docs/REFERENCES.md`（仅收经核实的文献）、`pyproject.toml`（`pytest` `addopts="-q"` 无隐藏跳过/并发写死，`qreach = "src.cli:main"`）、`.gitignore`。
- **第二轮清理与 CLI 修复**：删除冒烟 checkpoint `verification_suite/results/ckpt_*.jsonl` 与无主调试临时目录；移除 `run_end_to_end_benchmark.py` 写死的 `seed_i<300` 与 `min(budget, 30s)` 基线卡顶，`--workers` 默认改为 `os.cpu_count()`；修复 `src/cli.py` 多个真实运行 bug（`Path.open(lineterminator=...)` 崩溃、`hybrid` 已路由电路被二次路由、按 `ecr` 基请求却按 `cx` 计 `hybrid` 门数、`benchmark` 未核验等价与基线漏写 `equiv_ok`、位置盲误读无 `.layout` 的 KAK 电路）。统一 CLI `qreach` 四个子命令（`optimize`/`benchmark`/`verify-equiv`/`search-window`）均已通过**真实 QASM 端到端运行**验收（正例 exit 0 / 负例 exit 2、原生 `ecr` 计数准确、`equiv=True`、`two_q == all_2q`）。

---

## 4. 预登记 10 倍记分牌：官方结果与对称口径敏感性（并列公开）

### 4.1 预登记契约与官方机械装配结果

- 规范文件 `verification_suite/metrics_spec.json` 在 git 中**仅一次提交**（`9b5859933`，2026-12-30 11:39:18），早于所有 post 结果入库；当前工作区字节与首次提交**逐字节一致**（经 `rt-data-post` 独立 `git show` 哈希核对）。`verify_claims.py` 公式从未事后改松（唯一一次分子改动是把 Quartz 分子从 `1474` 改为实际非空加载的 `1462`，方向更保守）。本轮**未改 `metrics_spec.json` 或 `verify_claims.py` 任何一行**。
- 运行 `.venv/Scripts/python.exe verification_suite/verify_claims.py` 生成 `verification_suite/results/scorecard.json`，当前机械输出：

| 轴 | 定义摘要 | 官方实测比值 | ≥10x？ |
|---|---|---:|---|
| `r1` | 单核精确 BFS 状态扩展吞吐（同 `e44_core_v1` 作用域、同 200 窗口 `baseline_windows.json`） | **41.209x**（Rust 外层墙钟 `79,940.7 st/s` vs 热 Python `1,939.9 st/s`） | 是 |
| `r2` | 同 1.0s 名义预算窗口平均省门（200 个官方窗口，**宽度 8 门**） | **1.085x**（`1.02/0.94`） | 否 |
| `r3` | 对 `tzap` 胜率 Laplace 平滑比（同 200 个 8 门窗口，NAM 口径） | **1.123x**（胜场 `36 vs 32`，Laplace `(36+0.5)/(32+0.5)`） | 否 |
| `r4` | 引擎可用已验证重写规则模板数（分子 `1462+4800=6262`，分母 `149`） | **42.027x**（分母为窄 `e44_core_v1` 149 条） | 是 |
| `r5` | 零抽样精确数学等价验证最大量子比特宽度（分母 `10`） | **25.60x**（`N=256 / 10`，`verified_by_script=True`） | 是 |
| `r6` | 独立真实来源可加载基准电路去重数（分母 `48`，E140–E142 最大确认池） | **34.458x**（`1654/48`，无角度结构指纹去重） | 是 |
| **综合** | `G = geometric_mean(r1..r6)`；要求 `G≥10`、≥10x 轴数 `≥4`、`theory_gate` 与 `integrity_gate` 均 True | **`G = 11.0915x`**，≥10x 轴数 **4/6**；`theory_gate=True`、`integrity_gate=True` | **官方 `composite_10x_pass = True`** |

小注（不影响比值）：`verify_claims.py` 的 `details.r2_r3` 显示子字典有几个键名与 `window_budget_compare.json` 字段名不匹配导致显示 `null`；顶层 `r2`/`r3` 比值计算正确，红队已独立核对无误（`rt-data-post` 报告披露）。为彻底保持 `verify_claims.py` 零事后改动，保留原脚本未动。

### 4.2 对称分母与指标敏感性（绝不拿官方 G=11.09x 冒充“每个维度都提升 10 倍”）

独立红队指出 `r4=42.03x` 的分子是全量域（1,462 非空 Quartz + 4,800 全 `nq≤4` 发现规则），分母却是窄子集 `e44_core_v1`（`nq≤2, |lhs|≤4, |rhs|≤6` 的 149 条）——**分子分母作用域不对称**。用 `verification_suite/scorecard_sensitivity.py`（只读原始文件计算，不改官方公式）机械算出的并列口径见 `verification_suite/results/scorecard_sensitivity.json`：

| 情景（仅改变列出的口径，其余轴保持官方） | `r4`（若变） | `G` 几何均值 | ≥10x 轴数 |
|---|---:|---:|---:|
| **预登记官方原样口径** | 42.03x | **11.09x** | **4/6** |
| `r4` 全量对全量：分子 `6262` / 全量 `quartz_v1` 分母 `1474` | 4.248x | **7.57x** | 3/6 |
| `r4` 对引擎实际加载 Quartz `1462` | 4.283x | **7.58x** | 3/6 |
| `r4` 严格 `e44` 同作用域对称：`(149 Quartz-e44 + 322 disc-e44)/149 = 471/149` | 3.161x | **7.21x** | 3/6 |
| 非饱和 20 门窗口 `r2=2.31x, r3=2.63x`（盲抽 200 个 20 门窗口，`window_hard_w20.json`）+ `r4` 对 1474 | 4.248x | **9.90x** | 3/6 |
| 非饱和 20 门窗口 `r2/r3` + 官方 `r4`（上界敏感性） | 42.03x | 14.50x | 4/6 |

补充红队独立实测口径（详见 `verification_suite/redteam_metrics_post/data_metrics_redteam_post.json` 的 `sensitivity_geometric_means`）：
- `r1` 暖机噪声与基线溯源：`engine_baseline.json` 钉死吞吐为 `609.94 st/s`（高负载下测得），官方 `engine_speedup.json` 同进程热 Python 分母为 `1,939.87 st/s`（更保守）。引擎红队 `rt-engine-rules` 认定公平保守端到端提速区间为 **40x–130x**（对干净自写 Python BFS 同工作量中位约 120x，尾部最低约 32–35x），否定早期偏乐观的 `321.7x`（慢分母）。`rt-data-post` 自测 30 窗交替暖测三轮比值为 `51.41x / 17.36x / 44.44x`（均值 `30.90x`）——`r1 > 10x` 稳健，但精确倍数有 17–51x 噪声（8 门窗口平均仅扩展 `18.12` 个状态，调用开销占比大）。此外 `engine_baseline.json` 与 `baseline_windows.json` 生成后在 git 中尚未提交锁定（本轮收尾一并提交入库以固定溯源），它们的 pre 逐窗数值经红队核对与 `window_budget_compare.json` 的 pre **200/200 完全一致**（无偷换 pre 证据）。
- `r4` 补充说明：原始 `quartz_rule_library.json` 共 1,488 个条目 = `quartz_v1` **1,474** 条 + `structural_exchange_v1` **9** 条 + `pair_v1` **5** 条；引擎过滤 `quartz_v1` 后跳过 12 条空源规则，实际加载 **1,462** 条（`e44_core_v1` 恰 149 条且全非空加载）。4,800 条发现规则与 1,462 条 Quartz 模板**零重叠**、内部 4,800 全 distinct、`Operator` 全量独立审计 0 失败。红队另指出 Quartz-e44 的 149 条里有 1 对参数化等价模板（去重后 148）。
- `r2`/`r3` 窗口含义：官方 8 门窗口**严重天花板饱和**（pre 平均只用 `0.189s` 就拿到 `0.94` 平均节省，远未用满 1s），测不出深搜索优势，所以 `r2/r3` 只有 ~1.09x/1.12x；20 门非饱和盲抽窗口（不筛 post 结果）上 pre 平均省 `2.41`、post（Rust+全量规则 1s 预算）省 `5.55–5.57`（`r2≈2.29–2.31x`），对 `tzap O3` 战绩从 `32/46/122`（胜率 16%）变为 `85/66/49`（胜率 42.5%，`r3≈2.63x`）——但仍**未在 20 门窗口平均省门上反超 `tzap O3`（`5.55` vs `6.035`）**。`r2/r3` 在 10x 意义上未达成，如实公开。
- `r6` 语料规模：`data/benchmark_corpus/manifest.jsonl` 共 1,867 条索引（`1,843` 可加载且 100% 经 `load_circuit` 实载通过，24 个不可加载附具体原因）。无角度结构指纹去重为 **1,654**（`r6=34.46x`，官方保守口径）；含绑定角度指纹去重为 **1,808**（`37.67x`，低估而非夸大）。纯酉主战场 `1,664` 实例 / `1,629` 指纹，宽度 `N=2–433`（纯酉桶 `3–8/9–16/17–32/33–64/65+` 分别 `502/340/320/293/194`），覆盖 MQTBench **42/42** 族、QASMBench 252 全索引（228 可加载）、本地 188 全加载。边界：MQTBench 占约 79.5%，规模扩张主要来自约 41–42 个算法族的宽度×参数种子网格，不能等同于 1,800 种完全不同算法思想。

**结论**：预登记官方口径 `COMPOSITE 10x PASS` 由机械脚本判为 `True`（两个硬门均经独立红队通过）；同时我们明确披露该 G 值依赖不对称 `r4` 分母与饱和 8 门窗口，换对称分母时 `G≈6.55–7.57x`。真正构成**数量级实质跃迁**的是定理与机器证明深度、无抽样精确等价证明宽度与零假阳性能力、原生搜索引擎吞吐与精确搜索深度、以及可验证规则泛化（见 §5、§7），而**整电路优化收益是结构性、分场景/族/基底的，不是对一切最强基线的全面碾压**（§6）。

---

## 5. 原生引擎、规则库泛化与精确等价验证（已独立复核）

### 5.1 Rust 原生重写搜索引擎（`native/` + `src/engine/`）

- **精确对齐**：在 `horizon=3` 精确配置下，Rust BFS 与 Python `certified_landscape.search_landscape` 在 140 个测试窗口（`Quartz full` 与 `e44_core_v1` 两域）及官方 200 窗口上，`best_cost` **100% 一致**且 `expanded` 扩展状态数逐窗 **100% 一致**（官方 200 窗总扩展两边同为 `3,624`）。独立引擎红队 `rt-engine-rules` 自写 BFS 在额外 300 个边界/随机窗口（含 `RZ(0/π/5π/负角)`、`rx/ry/cz/y`、非连续线标签 `H=0..4`）与官方 200 窗 ×2 作用域上再次确认 **100% 一致，0 不一致**（`verification_suite/redteam/engine_rules_redteam.json`，裁决 `sound_with_caveats`）。最优路径与输出酉重叠复核 100% 通过。
- **吞吐**：单线程 BLAS=1 保守外层墙钟 `41.21x`（红队认可保守可信区间 `40–130x`，见 §4.2）；`rt-data-post` 暖测确认 `r1 > 10x` 稳健。精确可达视界（`state_budget=20000`）：旧 Python 100% 精确完成最大 `H=4`（90% 到 `H=5`），Rust 100% 到 **`H=6`**、90% 到 **`H=8`**。
- **已知小约定差异（红队 caveat）**：`max_expansions=0` 在 Rust 表示“不限扩展”而 Python `state_budget=0` 表示“0 扩展”；预算在 frontier 半途截断时 `best_cost` 依赖双方动作顺序（`expanded` 仍一致）。精确一致声明限定于“搜完相同前沿”的条件。

### 5.2 规则库：从红队抓出的“2.1% 触发率水分”到参数化泛化证明

- **固定角度 4,800 规则的诚实边界**：`data/discovered_rules/verified_rules.json` 入库 4,800 条（`nq=2/3/4` 分别 `1,392/2,208/1,200`），全部经 `Operator` 复核等价（注意约 17.7% 是差常数全局相位的等价而非严格逐元素矩阵相等，嵌入大电路物理安全）。但独立红队发现 **4,029 条为固定具体角度**，在红队协议（500 个新真实窗口，`contiguous` 连续切片 + 单射端口映射）下**只有 `101/4,800 = 2.10%` 能触发**（其中降本触发 82 条；至少一条触发的窗口仅 `124/500 = 24.8%`）。按 `e44` 作用域仅 322 条符合。`r4` 按总条数论表达力确实水分大，本文明确披露，不再用“32x/42x 规则数”暗示等比例泛化能力提升。
- **参数化规则 `824` 条（已修复原证明脚本 bug 并双重复核）**：`src/rules_discovery/param_generalize.py` 把固定角度提升为符号参数 `t_k`，用离散傅里叶 Laurent 多项式网格定理证明参数恒等式。
  - **审计抓到原脚本两个致命错误并已修复**：(1) 原 `simulate_dephased` 构造 CNOT 矩阵从 `np.eye(4)` 出发写 `G[tout,tin]=1` **没清对角**，产生秩 3 的**非酉奇异矩阵**（原网格证明在非酉矩阵上计算！）；(2) 原 `proof_theorem` 关于“参数相关相位因 `C_ref` 恒定而抵消”的全局相位论断写错——正确关系是 `U_RZ_L(t) = C_ref · exp(i(S_R−S_L)/2) · U_RZ_R(t)`，原 RZ 电路全局相位为常数要求 `S_L−S_R` 每个 `t_k` 系数严格为 0。改用 `D(θ)=diag(1,e^{iθ})=e^{iθ/2}RZ(θ)` 后矩阵元为纯整数频率 Laurent 多项式（无半整数周期歧义），`L_k=2M_k+3` 网格密度在整数频率下成立。
  - **修复后重证与独立矩阵复核**：修正 CNOT 模拟器后全部 **824/824 重新通过完整傅里叶网格证明**（最大残差 `3.21e-15`，最大网格点 `539≤600` 无截断），且 `S_L−S_R` 的 `t_k` 系数在 **824/824** 上全部严格为 0（799 条常数相位 `φ0=0`、24 条 `π/2`、1 条 `π`——均为与 `t` 无关的常数全局相位，嵌入大电路只差整体标量，物理安全）。独立用 Qiskit `Operator` 对每条规则 1 基准点 + 30 个 `(-20,20)^K` 随机角度（共 `24,720` 个矩阵样本）复核：**824/824 全通过**，最小射影重叠 `0.9999999999999987`，全局相位漂移 `< 2.45e-16` rad，剔除 0 条。RPN 引擎求值与 AST 求值最大误差 `0.0`。
  - **真实触发率提升（严格复刻红队 `101/4,800` 协议，精确复现 `101`）**（证据归档 `verification_suite/results/parametric_rules_summary.json`）：
    - 参数 824 条单独：触发规则比例 **`49/824 = 5.95%`**（单规则触发效率为固定规则 `2.10%` 的 **2.83 倍**）；至少一条触发的窗口 **`161/500 = 32.2%`**——**仅用 824 条规则就覆盖了比 4,800 条固定规则（24.8%）更多的窗口**。
    - 固定 + 参数联合：窗口任意触发覆盖率从 `24.8%` 提升到 **`252/500 = 50.4%`（2.03 倍）**（净增 128 个覆盖窗口）；降本触发窗口覆盖从 `21.4%` 提升到 `30.0%`（+40%）。静态池总触发规则比例（`150/5624 = 2.67%`）被大量从不触发的固定规则稀释，已如实并列。
  - **确定性预算搜索增益（固定扩展预算不受 CPU 抢占影响，避免墙钟污染）**：280 个窗口（200 个 `w20` + 80 个 14–18 门高相位窗），Rust `beam(20k) + bfs(20k)` 取最优：仅 Quartz full 平均省门 `4.964`（对 `tzap O3` NAM W/T/L `103/80/97`），+参数 824 为 `5.018`（参数规则在 **119/280 = 42.5%** 最佳路径中被真实使用），+固定+参数为 `5.043`（W/T/L `110/76/94`），全部 `1,120/1,120 = 100%` 经 `Operator` 酉核验通过。**诚实结论**：参数化显著解决角度泛化与覆盖问题，但对 Quartz full 的平均省门增益是温和的（+0.05~0.08 门），整体平均省门仍略低于 `tzap O3`（该混合集上 `5.71`）；下一瓶颈已从角度转移到具体 LHS 门序列拓扑。测试 `tests/test_parametric_rules.py` 与 `src/engine/selftest.py` 全过。

### 5.3 精确等价验证达 N=256 且零假阳性（红队多轮攻防后终审通过）

- **预登记 `r5` 验证器 `verification_suite/independent_equiv.py`**：
  - **精确符号域**：`{x, cx, swap, rz, p/phase/u1, z, s, sdg, t, tdg}`（H-free 相位多项式片段，递归内联纯相位复合门），维护精确 `GF(2)` 仿射输出映射与奇偶指示函数线性组合。系数严格分两通道：
    (a) **π 通道**（固定 `z/s/sdg/t/tdg` 的代数角）：`Fraction` 存 π 的系数并精确 **mod 2** 约简；
    (b) **弧度值通道**（`rz`/`p` 参数与 `qc.global_phase`）：直接取输入浮点的精确 binary64 有理值 `Fraction.from_float(a)`（实现用 `as_integer_ratio` 统一成 `2^-1076` 整数单位精确整数运算），**绝不取模、绝不用 `limit_denominator` 或任何容差合并不同浮点角**。
  - **零假阳性数学证明**：奇偶指示函数 `{P_m(x)}` 与常数 `1` 在 Q 上线性无关，所以两电路相位函数对所有基态相差常数当且仅当非零奇偶项系数差全为 0（无表示法假阴性）。模全局相位（`mod_global_phase=True`）时忽略常数项；严格矩阵相等（`mod_global_phase=False`）时还要求常数项 `π·a + b`（`a,b∈Q`）满足 `a` 为偶整数且 `b=0`——因为若 `π·a + b = 2πk`（`k∈Z`）且 `a−2k≠0`，会推出 `π = b/(2k−a) ∈ Q`，与 **π 无理**矛盾！因此无需数值容差即严格证明 `exp(iΦ_A(x))` 与 `exp(iΦ_B(x))` 逐基态相等。`p(θ)=e^{iθ/2}RZ(θ)` 的 `-θ/2` 常数项与 `qc.global_phase` 被精确追踪，故 `p(0.7)` vs `rz(0.7)` 在 `mod=True` 判 True、`mod=False` 判 False（与 `mpmath` 一致）。
  - **域外回退（零数值容差策略）**：对纯参数无关 Clifford 电路（`x,y,z,h,s,sdg,cx,cy,cz,swap`）用**精确符号 Pauli 共轭**（全部 `2n` 个生成元 `X_j, Z_j` 的共轭像纯整数与 ±1 传播；表项由 2×2/4×4 矩阵构造并经 `<1e-12` 残差断言校验）。共轭像不同 ⇒ 必不射影相等 ⇒ 两种 `mod_global_phase` 下都精确判 `False`；共轭像相同且 `mod_global_phase=True` ⇒ 由 Pauli 表示不可约性精确判 `True`（任意 N，零浮点、零 `2^N` 矩阵）；`mod=False` 下共轭像相同则弃权不猜全局相位。**其余一切域外电路（含非 Clifford 旋转与 H/cp 混合、`measure`/`reset`）一律显式弃权 `equivalent=None, supported=False`**，绝不返回基于容差的 True。
  - **规模成绩**：`verification_suite/results/equivalence_scale.json`：`max_exact_qubit_width = 256`、`verified_by_script = True`（`r5 = 25.6x`）。`N = 16,32,64,100,128,192,256` 每个宽度 5 个种子正例全过且 15/15 负对照全拒、与 `src/benchmarks/equivalence.py` 模块一致率 **100%**；混合无理角（`sqrt2, e, 0.7, -sqrt3`）与中途任意位置 `L·L⁻¹` 插入扩展在全部宽度正例 5/5、负例 5/5。N=100 万门级验证约 `0.2s`（N=256 百万门含无理角约 `12–15s`）。
- **`src/benchmarks/equivalence.py` 相位多项式验证器**：`_to_pi_fraction` 与角度处理已同步修正（不再用 `limit_denominator` 把 `pi+1e-9` 四舍五入成 `pi`），域内（含任意实数浮点角）`FP=0, FN=0`；域外门默认抛 `UnsupportedGateError`（或显式返回 `unsupported=True`），**从不硬猜 True**（红队实测 822 次域外调用全部正确弃权/抛错）。非 H-free 或非酉比较请使用其 `check_logical_equivalence` / `check_routed_equivalence`（布局对齐 `Operator`）。
- **独立红队终审结论**（`verification_suite/redteam_metrics_post/data_metrics_redteam_post.json`，报告 SHA 记录于 `verification_suite/results/integrity_gate.json`）：
  - 旧 `fatal_flaw` 四项指控（FF1 无理角局部符号碰撞、FF2 全局相位忽略与 `p/rz` 混淆、FF3 无理角大量假阴性、FF4 `pi+1e-9` 四舍五入）**全部确认解除（resolved）**；原微扰容差回退假阳性（FF_POST_1）与修复中途一次 kron 小端序笔误（17:21 中间版 `basis_k` 张量键序与 `qpos` 不匹配导致 `cx/cy` 控制目标互换，红队独立用 80 位 `mpmath` 抓到最小反例 `h(0);cx(0,1)` vs `cz(0,1);h(0)` 残差 `√2`）**均已在冻结最终版（SHA-256 `0a451667…`）彻底消除**，完整历史审计轨迹保留在 `data_metrics_redteam_post.json` 的 `history_of_findings` 与 `verification_suite/redteam_metrics_post/*snapshot*`。
  - 红队对终审冻结版独立运行 **4,800 次纯 Clifford 比较（含 cx/cy 方向）FP=0/FN=0**（`mod=True` 零弃权，`mod=False` 对未严格验全局相位的 1,389 例诚实弃权）、大宽度 `n=11/12/16` 对照 `60/60` 零 FP/FN、24 个 `True` 判决经 `mpmath` 80 位复核 `24/24` 一致（0 假阳性）、原 12 组微扰探针 24 次比较全部弃权 `None`、150 对混合 `H+rz` 等价电路全部弃权从不误判 True；主控另独立跑了 21,044 个单生成元共轭矩阵精确对比（最大误差 `1.78e-15`）与 5,000 对随机 Clifford（FP=0/FN=0），脚本 `tests/test_independent_equiv.py` 固化全部回归。数据红队最终 `overall_rating = sound_with_caveats`、`integrity_gate_component_pass = true`。

---

## 6. 端到端电路优化结果：基线依赖、原生基反转与真实胜负边界

**核心一句话**：在端到端整电路优化上，**不存在“我们全面碾压一切最强基线”的证据**。真实图景由三个重要新认识构成：(1) **基线强弱强烈依赖目标原生门基与路由拓扑**；(2) 混合 orchestra 能稳定打赢单跑 `Qiskit L3` 与单跑 `pytket FPO`（正增益且 CI 显著），但打平最强基线组合 `min(L3, tzap O3, FPO)` 的整体 oracle，只有局部拓扑 3q 精确重综合在最小电路切片上显示显著互补增益（但受 QSearch 超时拖累 ITT）；(3) 拓扑相位综合（PhaseTopo）是**特定 Pauli-Z 长阶梯族的高效专科工具**而非通用前处理。

### 6.1 原生硬件基（Eagle `ecr` / Heron `cz`）下的基线强弱反转（独立红队 100% 复现）

此前理想基实验常在 `{cx,h,rz}` 下评测，得出“`tzap O3` 较强”的印象。本轮在主控独立实验中，把输入前端经同一个 Qiskit L3 后端（`optimization_level=3`、种子 `{0,1,2,3,4}`）路由到**真实离线 IBM 设备诱导子图原生 `Target`**：FakeBrisbane（heavy-hex，原生 **`ecr`**，基 `ecr/rz/sx/x`）与 FakeTorino（**`cz`**，基 `cz/rz/sx/x`），在 40 个真实套件电路（`N=5–12`、初始门数 `30–600`、盲抽每族最多 3 个）上比较。
所有对比输出均通过 `ip/fp` 布局对齐的 4 探针（2 计算基态 + 2 复高斯随机态，显式 `initialize` 批量 Aer 执行）等价核验（所有方法 `n_equiv_ok = 40/40`；该验证器自检含 12 正例、12 普通负例与 12 个“保持真空 `|0⟩` 但非恒等”的 CX 负对照，**全部检出/通过**）。
证据与复现：脚本 `verification_suite/run_native_basis_frontends.py`（2 电路冒烟 24/24 种子列表与归档精确一致），汇总与逐行结果归档 `verification_suite/results/native_basis_frontends.json` 与 `native_basis_frontends_rows.jsonl`。

| 原生基 | 指标（best-of-5 均值 / mean-of-mean5） | `orig`（直接路由） | `tzap O3` + 路由 | `pytket FPO` + 路由 | `tzap → FPO` + 路由 |
|---|---|---|---|---|---|
| Brisbane `ecr`（40 电路） | best5 平均 `ecr` / mean5 平均 `ecr` | **115.30** / 118.23 | 117.38 / 119.61 | **110.40** / 113.02 | 113.28 / 115.71 |
| Torino `cz`（40 电路） | best5 平均 `cz` / mean5 平均 `cz` | **114.60** / 118.91 | 117.73 / 119.90 | **110.20** / 113.08 | 113.15 / 116.34 |

配对 best-of-5 W/T/L（双方核验通过，n=40）：
- **`pytket FPO` vs `orig`**：Brisbane **11 胜 29 平 0 负**（best5 平均少 `4.90` 个 ecr，mean5 平均少 `5.20` 个 ecr），Torino **11 胜 29 平 0 负**（best5 少 `4.40` 个 cz）——**0 负场**。
- **`tzap O3` vs `orig`**：在理想 `{cx,h,rz}` 路由中占优的 `tzap`（见 §6.3 N≤10 子集），**在原生 `ecr`/`cz` 基下反而比不做预处理的 `orig` 平均多用 `2.08` 个 ecr / `3.13` 个 cz**（best5 均值更高；W/T/L 为 `12/20/8`（Brisbane，`tzap` 视角 12 胜 8 负但负场损失更大）与 `13/19/8`（Torino））。**`tzap` 在原生基上的“平均省门”相对理想基优势发生反转。**
- **`tzap → FPO` vs 单独 `tzap`**：Brisbane **10/30/0（0 负）**，Torino **9/31/0（0 负）**；但相对单独 `FPO` 没有优势（FPO 直接做最简）。
- **机理理解**：`tzap`（MURM）在抽象无拓扑模型上最小化总门数、不感知 `ecr`/`cz` 原生基与方向；而 FPO 面向物理门/Clifford+旋转结构优化，转到 IBM `sx/rz/x + ecr/cz` 原生基时损失更小。
- **独立复核（`rt-opt-post`）**：红队用自写 `transpile` 与计数代码独立重跑 `20 电路 × 2 设备 × 4 方法 × 5 种子`（共 `800` 个路由电路），`seeds_twoq` 与归档 **160/160 行逐元素完全吻合**，`best5` 吻合 **160/160**，独立等价核验 **160/160 全过**（并额外重验最优与次优种子共 320 个电路等价全过、非原生 2q 残留 0）——**原生基基线反转结论被完全独立复现**。

### 6.2 混合超优化（`src/hybrid_opt/`）holdout Arm A（等种子 k=5）结果

- **验证器与公平性保障**：
  - 修复了 `qft` 崩溃（`to_sim_basis` 完全分解）与 Aer `initial_statevector` 真空漏洞（改用 Aer C++ 原生 `SetStatevector` 注入，4 探针，SV 重叠与精确 `Operator` 重叠最大误差 `1.33e-15`，30/30 随机负对照全拒）；**旧 checkpoint 的 `equiv_ok` 一律作废重判**。
  - **样本与预选**：发现旧 `run_kill_clean.py` 实际读的是 `tuning` 而非 `holdout`（旧 `kill_base_ckpt.jsonl` 0 条 holdout）。本轮全部在干净新 checkpoint 从头跑 holdout：从 160 个留出电路按 `(n, logical_2q, id)` 排序后固定分位公式**运行前等距抽 32 个电路**（`N=4..18`），乘 3 个拓扑（`ibm20` 20 节点 FakeBrisbane `ecr` 子图、`line`、`grid`）= **96 单元**。holdout 上不做调参。BQ 管线子集在 `run_arm_a_holdout.py:170` 以 **`bq_units = sub[:8]`** 硬编码预选（恰为排序列表前 8 个最小电路，`n=4..6`、L3 平均 2q `13.81`，**运行前固定、绝非按 post 胜负挑选**——`rt-opt-post` 已核对 manifest 证实）。
  - **预算口径**：采用 **Arm A 固定种子集 `S={0,1,2,3,4}`**（确定性路由，门数不受 CPU 抢占与共享 `route_cache` 命中影响）；受并行 CPU 负载影响，未跑受墙钟干扰的 Arm B（如实说明）。所有基线 `ok` 行 **`seeds_run=5` 比例 100%**（无任何基线少跑种子；我方锚点分支 `<5` 种子 0/96，非锚点种子路由分支仅 `2/1,022` 次评估 `<5` 种子——**对我方更保守，绝无克扣基线预算**）。
  - 代码一致性：实验运行首尾 `equiv.py`/`pipelines.py`/`runner.py`/`baselines.py` SHA-256 不变（`arm_a_holdout_manifest.json`）。
  - 原始证据：`runs/hybrid_opt/kill_clean_summary.json`、`KILL_CLEAN_REPORT.md`（汇总副本归档 `verification_suite/results/hybrid_holdout_arm_a_summary.json`）、`arm_a_holdout_*ckpt.jsonl`、340 个保存电路 `runs/hybrid_opt/saved_circuits/*.pkl`（独立红队可直接重算）。

**ITＴ 完成与等价核验**（满格单元 96；BQ 两条管线仅调度预选 24 单元）：
- 基线：`Qiskit_L3`、`tzap_O3`、`tzap_O1`、`pyzx_only_L3` 均 **96/96 等价通过、0 超时**；`pytket_FPO` **87/96**（其余 9 行是 3 个含 `qft/rccx/CircBox` 电路的 pytket 适配转换报错，**0 超时、`not_in_cache=0`**——如实作为适配失败，不伪装成等价）。
- 非 BQ 管线（`H_pzx_fpo`、`H_murm_topo_sched`、`H_full_orchestra_no_bq`）：**全部 96/96 任务完成、0 超时、96/96 独立等价通过**。
- BQ 管线（预选 24 单元）：`H_bqskit_topo` **21 OK / 3 TIMEOUT（超时率 12.5%，均在 `local_0076` 的 3 个拓扑上，因 `QSearch(max_layer=None)` 同步编译忽略软超时）**；`H_full_orchestra_plus_bq`（限 `max_layer=5` 等）**24/24 完成**。

**核心配对结果（正 Δ = 我方 2q 更少；CI 为电路簇 bootstrap 95% CI）**：

| 方法（性质如实标注） | 对比基线 | 配对 n（both-pass / ITT） | W / T / L（both-pass） | 平均 2q 或相对表现与 CI |
|---|---|---|---|---|
| `H_full_orchestra_no_bq`（混合编排管线，内部含 L3/tzapO3/FPO/tzapO1/pzx/KAK 分支，**非纯原创单算法**） | `Qiskit_L3` | 96 / 96 | **20 / 76 / 0** | 平均 `84.98 vs 89.90`（Δ=`+4.92` 门，聚合 **−5.47%**），CI `[+0.54, +11.97]` **不含 0** |
| 同上 | `tzap_O3` | 96 / 96 | 13 / 82 / 1 | Δ=`+2.46`（聚合 −2.81%），CI `[−3.67, +10.74]` 含 0 |
| 同上 | `pytket_FPO` | 87 / 96 | both-pass **13/73/1**；ITT **17/78/1** | both-pass Δ=`+4.67`（**+7.13%** 缩减），CI `[+0.28, +12.02]` **不含 0**；ITT Δ=`+4.50`，CI `[+0.48, +11.04]` **不含 0** |
| 同上 | **最强基线 oracle `min(L3, tzapO3, FPO)`** | 96 / 96 | **4 / 91 / 1** | 平均 Δ=`−1.31`（比 oracle 平均略差 1.31 门），CI `[−4.23, +0.21]` **含 0** → **不能声称打败最强基线组合** |
| `H_bqskit_topo`（单算法：L3 锚点 + KAK + BQSKit 3q 重综合；**仅预选最小 8 电路子集**） | 各单基线及 `oracle3`（both-pass n=21） | 21（配对通过） | vs `L3`、`tzap_O3`、`FPO`、**`oracle3` 全部 11/10/0** | vs `oracle3` 平均 `11.71 vs 13.81` 门（相对降低 **15.17%**，CI `[+0.57, +4.14]` **不含 0**） |
| 同上（计入 3 个超时的 **ITT 口径**） | `oracle3` | 24（ITT，超时按 L3 填充） | **11 / 10 / 3** | 平均 Δ=`−2.17`，CI `[−11.38, +3.42]` **含 0** → **超时把优势抵消** |
| `H_full_orchestra_plus_bq`（限深度 BQ 分支） | `oracle3` | 24（同子集） | both-pass 与 ITT 均 **1/23/0** | Δ=`+0.12`（CI `[0.00, +0.38]`），基本打平 |

**重要边界与细节（经 `rt-opt-post` 独立复核确认）**：
- **独立复核**：`rt-opt-post` 自写代码从原始 checkpoint 重算全部上表 W/T/L、均值与 ITT，与报告 **`0` 不一致**（`comparison_mismatches=0, quality_mismatches=0, itt_wtl_mismatches=0`）；独立抽查 64 个 `.pkl`（含 30 个胜 `L3` 样本）用自写精确酉子块/`SetStatevector` 6 探针核验 **64/64 等价通过**（最小重叠 `0.9999999999999958`，0 非等价计为胜利），24 个基线全新重路由逐种子 2q 列表 **24/24 精确一致**；全部 340 个 `.pkl` 扫描 `unitary`/非基 2q 残留 **0**、门数不符 **0**、`ip/fp` 与 checkpoint 不符 **0**、无向耦合边违规 **0**。负对照检出率 **158/158**。`rt-opt-post` 裁决 **`overall_rating = sound_with_caveats`、`integrity_gate_component_pass = true`、`fatal_findings = []`**（`verification_suite/redteam_optimizer_post/opt_integrity_redteam.json`）。
- **`H_full_orchestra_no_bq` 唯一负场的机理**：1 个负场是 `multiplier_n15`（`qasmbench_0122`）在 `ibm20` 上内部 **25s 软墙钟预算在 L3 锚点阶段耗尽导致 `tzap_O3` 分支根本没启动**（基线单跑 `tzap_O3` 得 357 门，我方组合未跑 O3 拿到 494 门）。在 `tzap_O3` 分支实际执行的其余 **95** 个单元上，组合对 `oracle3` 平均 Δ = **`+0.116` 门**（略优于 oracle 但仍接近平）。按拓扑看：`line` 上组合对 `oracle3` 为 `1/31/0`（Δ=`+0.12`，0 负）、`grid` 为 `1/31/0`（Δ=`+0.06`，0 负），`ibm20` 的 2/29/1 全来自那个软预算饥饿单元（其余 31 个 `ibm20` 单元 0 负）。选择器内部一致性检查 96/96 无选错分支 bug。
- **5 行 BQ 电路反向 `ecr` 元数据问题（红队发现，非假等价）**：`rt-opt-post` 发现 5 行 BQ `ibm20` 保存电路（`H_bqskit_topo` 4 行、`H_full_orchestra_plus_bq` 1 行）含 25 个**反向方向 `ecr`**（均落在 heavy-hex **无向**耦合边上，当次按无向边口径检查合法）。它们经独立酉等价验证全部等价、2q 门数真实；用**严格有向 `CouplingMap`** 重编译（`opt_level=0/1`）后 `ecr` 数**完全不变**（`6,20,18,6,29`），仅需局部 1q 基变换即可修正方向、不增加 2q 成本。非 BQ 主对比（`H_full_orchestra_no_bq` 等）方向违规为 **0 行**。本文保留该 caveat 并提醒在真机部署前必须用严格有向 `Target` 最后做一次方向合规检查（`ibm20_ecr` 耦合方向目前部分允许反向转换吸收在 1q 门里，严格硬件接口需显式方向合规）。
- **BQ 最小切片不可外推**：`H_bqskit_topo` 的 `11/10/0` 只在预选的最小 8 个电路（`n=4..6`）的 21 个非超时配对上成立，且 ITT 下超时抹平优势；这只是“小规模 3q 块存在可被精确 QSearch 重写的结构互补”的证据，**不能外推为全尺寸电路超越最强基线**。未来方向是给 BQSKit QSearch 加严格有界搜索（小 `max_layer`、限 frontier 与硬进程超时并行化）以消除超时。
- **赛后引擎加固说明**：主控赛后加固了 `twoq_kak_cleanup`（防止无 `u` 基时残留 `unitary`）与 `_Selector`（拒绝非原生展开 2q 与离拓扑边候选），并修复了 `src/cli.py` 多处接口问题（新增 `tests/test_cli_and_selector_regression.py` 固化）。`rt-opt-post` 已独立确认归档 340 个 holdout `.pkl` 0 例受该潜在陷阱影响、归档 checkpoint 统计零不一致。

### 6.3 240 电路标准基线实测（`baselines/pre_overhaul/`）与“逻辑赢、路由输”实证

- **规模与 ITT 完整性**：240 个电路（`benchmark_suite_v1.json`：MQTBench 60、QASMBench 60、本地 60、合成 60，宽度 `N=4..64`）× 3 个固定拓扑（`line`/`grid`/`ibm_heavy_hex`，边列表固定于 `topology_edges.json`）× 5 个路由种子，在理想 `{cx,h,x,rz}` 基（全部 2q 门为 `cx`）下测量。`circuit_baselines.csv` 共 **12,000 行**（每电路 50 行，`bench_id` 240/240 唯一无重复）；`circuit_baselines_summary.json` 为最新全量汇总。四个预分母锁定文件（`baseline_windows.json`、`engine_baseline.json`、`engine_window_results.csv`、`topology_edges.json`）经 SHA-256 前后比对**一字节未改**。
- **ITT 完成与超时（`n_attempted=240`，分母绝不缩小）**：`orig` 240 ok；`Qiskit_L3` 240 ok / 0 超时；`tzap_O3` **237 ok / 3 timeout**；`pytket_FPO` **228 ok / 12 timeout**（FPO 在 12 个大电路上真实超时）；PyZX **225 ok / 15 timeout / 0 error**（22 个旧转换器报错行已用新转换器重测修复为 0 报错，其中 20 变 ok、2 变真实超时）。所有 timeout 行计入 ITT 分母。
  - **严禁引用未配对的全体均值**：`pytket_FPO` 因 12 个大电路超时而只在 228 个较易电路上有均值（如 `line` 全体均值 198 对比 Qiskit 全体均值 336），这是典型的**超时幸存者偏差**。必须看**共同 ok / 共同核验配对子集**。
- **真实 4 探针核验覆盖与旧标签清理**：`baselines` 的旧检查器同样踩了 Aer `initial_statevector` 真空坑（旧标签 `aer_statevector_2probes/4probes` 实际只测了真空）。修复为显式 `initialize` 的 `aer_sv_real_probes_4probes_*`（40/40 正例与 `Statevector` 一致、200/200 篡改布局/加门负样本全部检出）。现在 **5,290 行**非 orig 行具有真实 4 探针核验（`equiv_ok=1`）；**全部 155 个 `N≤10` 电路的所有 `ok` 非 orig 行 100% 真探针核验**；未能重算复现的 2,942 行统一诚实改标 `aer_sv_vacuum_only_legacy` 且 `equiv_ok` 留空（绝不把真空检查或未核验标成通过），`N>12` 标 `unverified_large_n`（3,273 行）。主 ITT 均值含未酉核验但 `status=ok` 的大电路行，同时提供**严格真核验子集**与 **`N≤10` 100% 真核验子集**。
- **`N≤10` 100% 真核验子集（n=155，`{cx,h,rz}` 理想 CX 基路由）**：`tzap O3` 在理想 CX 基下确实强于 `Qiskit L3` 与 `FPO`：

| 拓扑 | `Qiskit_L3` mean5 / best5 平均 CX | `tzap_O3` mean5 / best5 平均 CX | `pytket_FPO` mean5 / best5 平均 CX | `tzap` vs `Qiskit` mean5 W/T/L | `tzap` vs `FPO` mean5 W/T/L |
|---|---|---|---|---|---|
| `line` | 136.51 / 134.80 | **104.16** / 102.57 | 129.57 / 127.73 | **73 / 64 / 18** | 71 / 61 / 23 |
| `grid` | 93.68 / 91.62 | **67.21** / 65.45 | 89.24 / 87.34 | **79 / 66 / 10** | 79 / 61 / 15 |
| `ibm_heavy_hex`（`cx` 基） | 136.39 / 134.88 | **104.01** / 102.70 | 129.58 / 127.76 | **72 / 65 / 18** | 70 / 62 / 23 |

  **与 §6.1 对照的核心科学结论**：同一 `tzap O3` 前端，在**理想 CX `{cx,h,rz}` 基**路由下大幅优于 L3（N≤10 平均省 CX 约 24%），但换到 **Eagle 原生 `ecr`（`sx/rz/x`）或 Heron 原生 `cz` 基**后优势消失甚至反输 `orig`，而 `FPO` 在原生基上跃升为第一——**评估量子编译器“强弱”时，目标原生门基的选择本身就是一个足以反转排名的变量**。这一点与本项目早期只盯 `{cx,h,rz}` 的叙事形成鲜明对照，也直接回应 `AGENTS.md` §1 要求按 `ecr/cz` 原生基公平比较的动机。

- **“逻辑上 `tzap` 省门、路由后反而更差”实测**（237 个双方逻辑与路由都 ok 的电路）：
  - `tzap_O3_logical` CX 少于 `Qiskit_L3_logical` 的电路共 **88** 个（`tzap` 逻辑平均 CX `97.03` vs L3 `115.12`）。
  - 这 88 个逻辑获胜电路中，路由后 mean5 CX 反而更差的比例为：**`line` 8/88 = 9.09%**、`grid` 5/88 = **5.68%**、`ibm_heavy_hex` **9/88 = 10.23%**（占全部 237 个对比电路的 3.38% / 2.11% / 3.80%）。
  - 最典型见证 **`B037`**（`rg_qft_multiplier`，`N=16`）：逻辑 CX `tzap=495` vs `Qiskit L3=592`（省 **97** 个 CX），但路由后 mean5 CX **`line` 2,871.8 vs 1,623.6**（**多 1,248.2 个 CX**，接近翻倍），`grid` 多 76.2，`ibm_heavy_hex` **2,171.0 vs 1,427.8（多 743.2）**——三个拓扑全部大幅反超！其他见证：`B076`（`qpe` N=9，逻辑 35 vs 43，line 路由后 121.6 vs 90.4）、`B183`（逻辑 37 vs 38，line 112.2 vs 93.0）等（完整 top15 见 `circuit_baselines_summary.json` 的 `logic_lower_route_worse_circuit_level`）。
  - 这从 240 电路规模**严格证实**了 E141 观察到但未大样本确认的现象：纯逻辑、无拓扑感知的 MURM 压缩可能破坏路由局部性，在真实耦合图上被路由 SWAP 开销吞没并反转（与文献 TopAS `2206.13645` 对 SABRE 布局扰动的警告一致）。

### 6.4 相位多项式 / CNOT 拓扑协同优化（PhaseTopo，`src/phaseopt/`）

- **重大实验完整性审计发现（必须先披露）**：上一会话的 `runs/phaseopt/raw_*.jsonl` 虽然日志打印 `ALL BENCHMARK PARTS COMPLETE`，但 `bench_worker.py` 的 `pre_cache` 只初始化了 `"orig"`，而 PhaseTopo 任务用 `pre_key="pure"` 去 `pre_cache.get("pure")` 读取——导致 **218/218 个 PhaseTopo 行全部是 `routed_2q=None, pre_error="not_computed"` 空占位**，原 `summarize_full.py` 若直接跑所有 PhaseTopo 对比都是 `n=0`！此外 `src/phaseopt/verify.py` 的 `verify_statevector_overlap` 生成了 `psi0` 却根本没传给 `sim.run`，且受 Aer 0.17.2 `initial_statevector` 失效叠加影响（三重初态失效），原 300 个基线 `aer_statevector` 的 `equiv_ok=True` 实际只测了真空。
- **修复与重算**：原始 `raw_*.jsonl` 一字未改（保留在案），原始汇总备份在 `runs/phaseopt/followup/summary_as_written.json`；已修复 `verify.py`（自测 10/10 正例通过、20/20 负例拒绝，含 3 个纯 CNOT 线性映射在真空上完全一致的负例），并在 followup 中对全部 218 行**重新真实计算 + 独立等价核验**。对 `PhaseTopo_pure_L3` 用自包含 `Fraction` 精确逐块 + 全局相位证明（H-free 相位多项式精确符号证明，无抽样）复核：**218/218 行精确等价通过**；另做端到端布局对齐 routed statevector 检查 `174/174` 通过。独立复核还在 `PhaseTopo_tzap_L3` / `PhaseTopo_tzap_peephole_L3` 中抓到 **各 2 行非等价输出**（已被等价门拦下不计胜利）——证明端到端等价把关真实有效。
- 证据：`runs/phaseopt/PHASEOPT_ANALYSIS.md`、`runs/phaseopt/equiv_audit_results.json`；归档汇总 `verification_suite/results/phaseopt_audited_summary.json`、逐行结果 `verification_suite/results/phaseopt_audited_results.csv`、原生 holdout `verification_suite/results/phaseopt_native_holdout_summary.json`。

**结果（仅等价核验通过行计入胜负；`mean_rel_reduction_pct` 正 = PhaseTopo 更省 2q）**：

1. **通用 pre-pass 整体不优于基线**：170 个主任务（统一 `{cx,h,rz}` L3 路由）上 `PhaseTopo_pure_L3` vs `orig_L3`（n=170 全核验）**W/T/L = 31/110/29**，平均 **−1.065%**（95% CI `[−2.72, +0.52]%`，Wilcoxon p=`0.677`，非负率 82.9%）——**整体不优于 L3**。vs `tzap_O3_L3`（共同核验 n=120）平均 −6.30%（不显著）。`tzap` 本身在该主集 verified 上对 `orig` 也为 −4.72%（并不稳赢 L3）。
2. **显著胜出的预定义族 / 规模切片（探索性族分层，非全库确认性假设）**：
   - **`pauli_z_trotter`（多体 Pauli-Z 长奇偶阶梯，`N` 对应大 `{cx,rz}` 块）**：`pure` vs `orig_L3`（n=22）平均减少 **`+9.05%`** 路由 2q 门（95% CI `[5.25%, 13.12%]`，**W/T/L = 19/0/3**，Wilcoxon **p = `1.46e-4`**）；`pure` vs `tzap`（n=12）**`+14.49%`**（11/0/1，p=`9.8e-4`）；`tzap+PT` vs `tzap` **`+7.75%`**（8/4/0，p=`0.0063`）。
   - **大尺度 `large` 切片（`N=32/48/64`，n=24）**：`pure` vs `orig` **`+2.06%`**（CI `[0.68, 3.69]%`，W/T/L **6/18/0 零负**，p=`0.0146`）；主集 `N>22` 桶 `+1.70%`（10/37/1，p=`0.006`）。
   - **显著负收益区（必须同时报告）**：`qaoa_er` vs `orig` **−14.50%**（p=`0.0089`）、`qaoa_3reg` **−3.78%**（p=`0.024`）——`auto` 模式接受了逻辑 CX 降低但非拓扑稠密重排的块候选，扰乱了下游 Qiskit L3 的布局导致路由后变差。QFT 主输入为 `cp`，块 `cx_before=0` 未触发（0 变化）。`pass_api.py` 的块接受条件只是**逻辑 CX 严格下降**（`c["cx"] < cx_before`），不保证路由后 CX 下降。
   - 块级相位证明本身经过严格源码与独立 `Fraction` 复核（13 个支持门全部建模，含全局相位因子 `equivalent_to` 判断），`pure` 的结果可信；`pt_wall_s` 很快（主集均值 `0.405s`、中位 `0.062s`），瓶颈在布局扰动而非优化器速度。
3. **真实硬件原生 `ecr`/`cz` holdout（40 个新电路，未在主集用过）**：拓扑取 FakeBrisbane heavy-hex 壳层连通子图；基 `['ecr','rz','sx','x']`（数 `ecr`）与 `['cz','rz','sx','x']`（数 `cz`），5 个种子 `[42,1,7,123,2024]`，比较 `orig`、`tzap`、`PT_pure`、`tzap_PT` 及对称 2 方法 portfolio `PT_port2` 与基线组合 `base_port2=min(orig, tzap)`。39/40 完成（1 个 `bell` 电路超 10 分钟终止，在 ITT 按 0% 平局计入）；`N` 覆盖 `8–40`。
   - 所有输出原生基纯度 100%（`bad_2q_count=0, cx_left=0`），320 项端到端 routed statevector 检查全过；含 `tzap` 的严格双方核验子集仅 n=16（原因有两部分：`N>22` 非 H-free 电路的 `tzap` 保守未计入 verified，但进 ITT；另 `rt-opt-post` 独立核查确认 `tzap` 有 30 行跨两基的种子行实测 `equiv_logical_ok=False`——每基 3 个任务 × 5 种子——**全部 `included_verified=False` 未混入 verified**，0 例非等价计入胜利）。
   - 结果（ecr 与 cz 几乎相同）：`PT_pure` vs `orig` verified mean5（n=37）`+0.20%`（CI `[−0.85, +1.49]%`，p=`0.46` 不显著；真实电路子集 0/17/0 全平）；对称 portfolio `PT_port2` vs `base_port2` **对称回退 ITT（n=37）`2/33/2`、−0.04%（精确 −0.0376%，p≈1.0）**（严格 verified n=16 为 `1/13/2`、均值 −0.157% ≈ −0.16%）；`tzap_PT` vs `tzap`（verified n=16）`+0.99%`（p=`0.56` 不显著）。
   - 字段引用防混淆注：本段引用的对称回退 ITT 来自 `holdout_summary.json` 的 `clean_itt_and_by_family` 口径（`rt-opt-post` 已从 1,560 行原始 `holdout_raw.jsonl` 重算确认 `2/33/2, −0.0376%` 一致）；`holdout_summary.json` 顶层旧 `comparisons` 字段里还残留早期非对称 ITT 数字（如 `[12,23,2]`），那是旧版把基线未核验行非对称处理的旧口径，**报告与本节均未采用**，特此标明以免误读。
   - **可复现性边界**：holdout 的轻量 Pauli-Z 参数（权重 3–6）只得到 `+1.23%`（2/0/4，p=1.0），**未在原生路由 holdout 复现主集 `+9.05%` 的大幅提升**——`+9%` 属于主集中重阶梯参数配置下的效果，不能外推为所有 Pauli-Z 电路都省 9%。followup 未含 FPO 5 种子臂（共享机预算保护，已在报告说明）。
4. **独立红队复核（`rt-opt-post`）**：从 CSV 独立重算 `pauli_z_trotter` 切片得 **`19/0/3`、`+9.048%`、`p=1.46e-4` 完全吻合**，确认 `family` 为预先定义标签（非按 post 筛选）、块证明含全局相位严密；从 `holdout_raw.jsonl` 1,560 行独立重算对称 ITT 与严格 verified 结果与报告一致；红队确认报告已如实披露整体不显著与 QAOA 负收益，仅将其定位为“探索性族分层信号”而非普遍优势（记入 caveat 而非违规）。

---

## 7. 非平凡新定理与机器证明（`theory_gate` 已通过）

- **预登记门状态**：独立理论红队 `rt-theory` 已将裁决写入 `verification_suite/results/theory_gate.json`：**`passed = true`、`overall_rating = "sound_with_caveats"`、`fatal_findings = []`**。
- **定理注册表**：完整精确陈述与边界见 **`docs/theory/THEOREM_REGISTRY.md` §7** 及 `formal/README.md`（含非主张清单）；文献新颖性独立审计全文归档于 `docs/theory/supplementary/LITERATURE_AUDIT_CNOT.md` 与 `docs/REFERENCES.md` §6。
- **一键复现机器证书**：
  ```bash
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/Scripts/python.exe formal/verifiers/verify_all.py
  ```
  最终实测 **exit code 0**，总耗时 `235.9s`，证书 `formal/certificates/verification_summary.json` 中 **`all_passed: true`**（所有证明稿、3 个 Rust 源码与 fixture 的 SHA-256 与磁盘文件当前值 **100% 匹配**；`verify_all.py` 内 95 处检查全部改为 `require()` 显式抛错、不受 `python -O` 影响，且异常退出时写 `all_passed:false` 杜绝陈旧绿证书残留）。
- **模型契约**：耦合图双向 CNOT、固定线标签、无 ancilla、精确 `GF(2)` 矩阵相等；度量 **CNOT size（门数）**，不是并行深度（depth）。

| 定理组 | 精确结论（有限范围与全 n 严格区分） | 机器证明与独立红队交叉验证 | 文献新颖性定位（已核实） |
|---|---|---|---|
| `LNN-D5`（链全群直径） | 双向链 `P_n` 上 `GL(n,2)` 的 CNOT **size** 直径在 `n=2,3,4,5` 精确为 **`n²−1 = 3, 8, 15, 24`**，**唯一**达到直径的是完全反转矩阵 `R_n`（置换中也唯一最大），完整距离直方图精确 | 两套独立 Rust 全空间 BFS（hash `u64` 精确 key vs 混合秩完美哈希数组 + 前驱局部证书）各跑 `10,019,694` 态（line）**100% 一致**；红队**第三套自写 Rust 全群 BFS**（含逐点局部最短路径证书 `local_cert_bad=0`、群阶精确 `6,168,20160,9999360`）再次 100% 复现 | **`likely_new`**（有限精确 size 计算定理）：KMS `quant-ph/0701194` Table 2 给的是最大 **depth**（`3,8,10,13,14`），`n=4,5` 处 `10≠15`、`13≠24` 铁证区分；KMS 解析 size 下界仅 `⌊n²/2⌋+n` |
| `LNN-REV6`（n=6 反转精确 size） | `s_{P_6}(R_6) = 35`（显式 35 门 witness + 34 步穷举 `unsat_bound`），故全群 `D_CNOT(P_6) ≥ 35`（**不声称 `=35`**）；另 20 个 n=6 特定矩阵（15 置换 + 5 一般矩阵）精确 size 证明 | PDB bounded-A* 34 门 `unsat_bound`（扩展 `970,273` 态，`expanded_pops == unique_states`、确定性校验和 `f9b17b0…`）；红队自写**第二套独立 PDB A*** 复现并证明 **39/39** 个 n=6 下界（21 LNN + 18 星非平凡轨道），其中 **15/39** 另获红队 **Z3 `QF_BV` 跨范式** `unsat@cost−1` + `sat@cost` 证明；182 个 `bound=d` 负向对照 **0 假 unsat** | **`likely_new`**（附 KMS §5.2 紧接深度猜想的 computer searches 歧义句诚实注脚）；KMS 解析 n=6 size 下界仅 24 |
| `S-DIAM5` 与 `S-PERM`（星图直径与置换全谱） | 星 `K_{1,n−1}` 全 `GL(n,2)` size 直径在 `n=2..5` 精确为 **`3, 8, 11, 16`**（极值数 `1,1,7,3`）；**`n≤6` 全部 `n!` 个置换矩阵的最优 size 按 19/12 等共轭轨道全部精确求出**（`n=6` 最大置换代价 **19**，15 个置换达到；全群 n=6 只证 `≥19`，`GL(6,2)` 共 `20,158,709,760` 矩阵未全穷举） | `S-1`/`S-2` 全 n 解析共轭不变性与 `(c0,λ)` 轨道计数；n≤5 双 BFS 全群穷举（红队第三 BFS 复现）；n=6 全 19 类 witness + PDB `unsat_bound`；红队显式 120 叶共轭独立核对全部 `720` 个置换划分与轨道大小 | 精确谱与直径表 **`likely_new`**；`S-1/S-2` 为初等轨道计数独立重证 |
| `LNN-GEN-UB` 与 `U-1`、`S-CENTER` 上界 | `s_{P_n}(R_n) ≤ n²−1`（全 n，机器模拟核对至 n=300）；单向链 `CX(i,i+1)` 只生成完整幺下三角群 `UT(n,2)`（阶 `2^{n(n−1)/2}`）；星上中心-叶 SWAP 精确 `3`（全 n）、中心 r-环 `≤3(r−1)`、叶对换 `≤8`（全 n） | 一般 n 解析构造证明 + 大规模机器核对（KMS 电路 n≤300、单向生成 190 随机矩阵构造、8-gate 块 4,060 对、2,604 条中心循环构造模拟） | **明确标为已知/标准结果独立重证（`independent_rediscovery`），不作新定理吹**：KMS Thm 5.1（`quant-ph/0701194`）、Steinberg/Carter 单根生成幂幺群、Bosco `2610.37045` Thm 3.1 在 `d=2` 的 `6d−4=8` |
| `S-LT8` 与中间 CNOT 融合量化分离 | 叶对换精确代价 **`8`**：`verify_all.py` 内证于 **`3≤n≤8`**（Z3 `unsat@7` + BFS）；纯叶 3-环精确最小代价 **`10`** 证于 **`4≤n≤6`**；两段独立最优叶对换串联 **`≥16`**（`4≤n≤8`）→ 精确省 **≥6** 门分离 | Z3 `QF_BV` 46 查询全过（含叶对换各组 `unsat`）；循环代价加法公式仅作 **`n≤6` 上验证成立的公开猜想**标注，绝不写为定理 | 叶对换 `≤8` 上界为 Bosco `6d−4` 已知实例（Bosco 未证 `≥8` 下界且明说“未必最优”），增量为有限范围**精确最优性下界**；融合现象与命名归 Bosco（已知），我们只证 `10 vs ≥16` 精确量化 |
| `TR-1`/`TR-2`/`TR-G`/`TR-GI`（树/非重叠割秩下界） | 任意树 `T` 任意 `M∈GL(n,2)`，`s_T(M) ≥ LB_tree(T,M)`（一般 n 线性代数证明）；满足非重叠条件 `(D)` 的一般图可求和；`C_4` 上 `S={1,2}` 给出 `4 > d=3` 反例证明“树/非重叠”前提不可去 | 红队在**全部 16 棵标号 n=4 树 × 全部 20,160 个矩阵**（共 **322,560 次**比较，非抽样）上独立 BFS 核验 **0 违例**；独立 BFS 确认 `C_4` 反例真实 `d=3`；`TR-G`/`TR-GI` 随机图检查 0 违例 | **`refines_known_bounds`**（跨割秩变化机制见 KMS Lemma 5.2 等，非全新原理且**弱而不紧**）：`LB_tree(P_n,R_n)=2⌊n²/4⌋` 弱于 KMS `⌊n²/2⌋+n`；n≤4 路径/星全群**只有单位阵取等** |
| `P-1..P-4`（列投影 PDB 精确性） | 列子集投影 PDB 状态空间连通、阶 `∏(2^n−2^i)`、`h_max`（**只取 max 不求和**）可采纳一致、bounded-A* `unsat_bound` 精确性（预算耗尽返回 `budget_exceeded`） | 自包含数学归纳证明；红队逐行源码审计确认：只用 `max` 无重复计数陷阱、Table 按精确 `u64` key 比较无哈希碰撞误配、所有预算/内存/70% 负载耗尽在插入前显式返回 `budget_exceeded`（修补了 70% 上限静默丢 key 隐患） | 方法原理经典（Culberson–Schaeffer 1998 PDB max 组合；SAT 最优编码已有 `2504.00634`），自包含 `GL(n,2)` 列投影实例化与 n=6 穷举证书为本仓库实现增量 |

**理论边界与防伪红线（必须遵守）**：
- **严禁外推一般 n**：没有证明一般 n 的 `D_CNOT(P_n) = n²−1` 或 `s(R_n) = n²−1`，也没有证明 `D_CNOT(P_6) = 35` 或星 `D_CNOT(K_{1,5}) = 19`；循环代价加法公式是未证猜想。
- **`R_7` 补充探索区间（非 `formal/` 定理）**：`s_{P_7}(R_7)` 严格位于 **`[39, 48]`**（下界 39 证书 `docs/theory/supplementary/r7_and_star_z3/r7_fast2_b38.json`：`heap_remaining=0`、`expanded_pops=unique_states=8,658,289`、确定性重跑 checksum 一致；上界 48 来自 KMS `n²−1` 并经独立基矢模拟验证）。四种独立启发式搜索均未找到 `< n²−1` 的 `R_7`/`R_8` 电路。四种补充证书复核脚本 `docs/theory/supplementary/r7_and_star_z3/verify_lit_theory_results.py` 已实测全部 PASS。
  - **作废数据警示**：早期 `runs/lit_theory/` 中的 `r7_astar_b40_40.json` 等 `unsat_bound` 记录是探索脚本“超时 break 后未重置默认 status”的标签 bug 产物（heap 还剩数百万状态却标 unsat），给出的 `s(R_7) ≥ 41` **无效、严禁引用**；该批假标签 JSON 已在大清理中彻底删除销毁（不再保留于工作区），唯一有效下界证书 `r7_fast2_b38.json` 已归档至 `docs/theory/supplementary/r7_and_star_z3/`。`formal/` 的正式 PDB prover 已经红队逐行核实无此 bug。
- **补充外部 Z3 有限扩展（未纳入 `verify_all.py`）**：叶对换 `=8` 的 Z3 `unsat@7` 另扩展证到 **`n=9..24`**（合起来 `3≤n≤24`，`n>24` 下界未证！）；含中心 3-环精确 `=6` 扩展证到 **`4≤n≤21`**。证书与脚本归档 `docs/theory/supplementary/r7_and_star_z3/`。
- **小样本拟合反例警示**：单向链幺下三角群 `UT(n,2)` 在相邻单向门下的 Cayley size 直径实测 `n=2..7` 为 **`1, 4, 8, 12, 19, 26`**——`n=3,4,5` 完美拟合 `4n−4`，`n=6` 立即偏离（`19≠20`）。这是防止“拿 3–5 个点拟合当定理”（本仓库历史多次犯此错误）的活教材。
- **红队文献真实性结论**：`formal/` 引用的所有 arXiv 编号（含 `quant-ph/0701194`、`2610.37045`、`2611.40889`、`2504.00634` 等）经文献审计与红队双重 WebFetch/PDF 核实**全部真实存在且标题/内容匹配，零捏造文献**。红队提醒 `2611.40889`（Qin 等）的新定理是关于 **depth**（≤2 多项式 vs ≤3 NP 完全）而非 size，我们已核查引用语境恰当并在文档中显式注明 size NP 完全应引 `2609.04160` / `2608.03825`。
- **`theory_gate` 保留的主要 caveat**（`rt-theory` 如实记录，非致命）：39 个 n=6 下界中 24 个的第二重独立验证来自独立重写的 PDB A*（同启发式族，39/39 一致），其余 15 个有 Z3 跨范式证明；`LNN-D5`/`LNN-REV6`/`S-PERM`/`S-DIAM5` 的 `likely_new` 受 KMS §5.2 那句 computer searches 措辞歧义的小幅不确定性约束。另附 `LNN-GEN-UB` 解析上界引用 KMS Thm 5.1（已核实原文 `size n²−1`），`formal/README.md` 已写明归属且公式机器验证到 n=300。
- **与重构前理论水平的对比**：重构前仅有的非撤回结果是初等排列矩阵恒等式（`WC-1..3`）与基础射影交换判据（`PC-1/2`），大定理（QMA-hardness、`T-7`、`T-10/T-10′`）全部因错误撤回。现在拥有的是**经过 ≥3 套独立全群穷举代码、第二套独立搜索器与跨范式 SMT/Z3 交叉验证、并经干净上下文红队逐行源码与 80 位精度/独立 BFS 对抗审查的非平凡精确 Cayley 直径与最优谱定理族**——数学深度、机器可验证性与外部抗反驳能力相对重构前发生了阶跃式（数量级以上）提升。

---

## 8. 独立红队总账与 `integrity_gate` 结论（历史报告全保留）

我们保留了所有历史红队报告（**从不删除不利裁决**），并在每次修复后用**新的干净上下文红队**复审，全部记录如下：

| 审计轮次与主体 | 报告位置 | 裁决 | 核心发现与后续处理 |
|---|---|---|---|
| 引擎与规则红队 `rt-engine-rules`（第一轮） | `verification_suite/redteam/engine_rules_redteam.json` | `sound_with_caveats`（`fatal_findings=[]`） | 确认 Rust BFS 精确等价、规则酉真实与 `r1` 保守 40–130x；抓到 **4,800 固定规则只有 2.10% 触发**的表达力水分。已用参数化规则与覆盖数据回应（§5.2），并在叙事中取消把总条数当泛化能力。 |
| 数据与指标红队 `rt-data-metrics`（第一轮） | `verification_suite/redteam_metrics/data_metrics_redteam.json`（`redteam_metrics_post` 对比基线） | **`fatal_flaw`** | 抓到旧 `independent_equiv.py` 无理角局部符号编号假阳性（`sqrt2` vs `e`）、`mod_global_phase=False` 漏全局相位、`limit_denominator` 把 `pi+1e-9` 当 `pi`、大比例假阴性，以及 `r4` 分子分母作用域不对称与 G 敏感性。**该历史报告原样保留**（旧进程 `equiv_fuzz.py` 已在本次会话清理孤儿进程前终止，其输出为修复前结果）。 |
| 干净数据红队 `rt-data-post`（修复后全新红队，含一轮 resume 复审） | `verification_suite/redteam_metrics_post/data_metrics_redteam_post.json`（早期 17:18 快照另存 `*_1718_snapshot`） | 初审 `fatal_flaw` → **终审 `sound_with_caveats`、`integrity_gate_component_pass = true`、`fatal_findings=[]`** | 独立确认旧 FF1–FF4 **全部 resolved**、符号域 3,200 比较 FP=0/FN=0、`r5=256` 内存复现成立、规则与 6 轴数值独立重算一致。随后严格按“1 假阳性即 fatal”抓出两处中间问题：FF_POST_1（域外 `1e-11` 数值回退容差把 `2e-11` 扰动判 True）与中间版 kron 小端位序 bug（`cx/cy` 互换）。两者均通过**删除一切数值容差 True 回退（精确 Pauli 共轭 + 弃权）**与 `reversed(letters)` 修复，红队对冻结 `sha256=0a451667…` 版独立 4,800 比较 **FP=0/FN=0** 后签署 `passed` 分量。`r4` 对称口径、`r2/r3` 不足 10x 等作为诚实 caveat 保留。 |
| 理论红队 `rt-theory`（干净上下文） | `verification_suite/rt_theory/RT_THEORY_AUDIT.md` 与 `verification_suite/results/theory_gate.json` | **`passed = true`（`sound_with_caveats`）** | 自写第三套全空间 BFS、第二套 PDB A*（证 39/39 下界）与 Z3 跨范式复核（15/39），182 负向对照 0 假 unsat，322,560 次割秩穷举 0 违例，SHA-256 全匹配；文献逐篇核实 0 捏造。直接写出 `theory_gate.json`。 |
| 优化器完整性红队 `rt-opt-post`（干净上下文） | `verification_suite/redteam_optimizer_post/opt_integrity_redteam.json` 与 `OPT_INTEGRITY_REPORT.md` | **`sound_with_caveats`、`integrity_gate_component_pass = true`、`fatal_findings=[]`** | 独立重算 hybrid holdout W/T/L 与 checkpoint **0 不一致**；158/158 负对照检出；64 个抽样电路（含 30 胜）独立酉核验全过；基线全部满 5 种子无克扣；BQ 预选 `sub[:8]` 确为赛前规则；340 `.pkl` 0 `unitary` 异常；原生基 160 组新跑 160/160 吻合且等价全过；PhaseTopo `19/0/3`、+9.048% 吻合。如实记录 5 行 BQ 反向 `ecr`（有向重编译后 2q 数不变）与软墙钟导致少数分支未满 5 种子等 caveat。 |

- **`integrity_gate.json` 生成方式**：`verification_suite/assemble_integrity_gate.py` **纯机械计算**，取 `rt-data-post` 与 `rt-opt-post` 两份独立红队报告中 `integrity_gate_component_pass is True` 且 `overall_rating ∈ {sound, sound_with_caveats}` 的**严格逻辑与**（主控绝不手工把 False 改 True），并记录两份原始红队 JSON 的 SHA-256 以便篡改检测。当前输出 `passed = true`（两份均为 `sound_with_caveats`、组件通过均为 `true`）。
- **官方预登记记分牌最终状态**：`scorecard.json` 中 `complete = true`、`composite_geometric_mean = 11.0915`、`axes_at_least_10x_count = 4`、`theory_gate.passed = true`、`integrity_gate.passed = true`、**`composite_10x_pass = true`**（`verify_claims.py` 退出码 0）。同时 §4.2 已明确公开：该复合结论依赖预登记的 `r4` 不对称分母与饱和 8 门窗口，对称口径下 `G≈6.55–7.57x`，窗口 `r2/r3` 远不足 10x；**真正的科研跃迁主要由非平凡的机器认证 CNOT 拓扑定理群、零假阳性 N=256 精确等价证明（+ 任意宽度精确 Clifford 共轭）、40–130x 的原生精确搜索提速、34–38x 语料规模与硬件原生基基线反转实证支撑**。

---

## 9. 诚实撤回、证伪与不作主张清单（防伪总表）

1. **严禁复活的历史撤回定理**：QMA-hardness（证明三处致命缺陷）、`T-7` 一般长度阶梯（被 `T-9-C2` 证伪）、`T-10`/`T-10′`（173 处界违例反例撤回）、非空 AG 生成器一般性声明（采样 bug 撤回）、一般深度相变假说（数据平坦证伪）、旧 `Theorem 5/6/8/2d` 高概率集中与 Haar 界（证明无效撤回）。旧文件已删除，完整记录见 `docs/theory/THEOREM_REGISTRY.md` 末尾防伪节。
2. **被本轮实证否定或收窄的旧叙事**：
   - “位置盲 `Operator` 或只看 `dag.qubits` 就能判定跨工具等价”——错，必须按 `ip`/`fp` 或 `(reg, index)` 标签对齐；pytket 隐式排列不处理必错。
   - “`AerSimulator(initial_statevector=...)` 在多探针下能检测线置换”——错（0.17.2 静默忽略参数只测真空）。凡历史标注 `aer_statevector_*probes_*`（旧代码生成）的行一律降级为真空检查，不得引用为多探针核验。
   - “PhaseTopo 前处理在通用电路 / 原生 ecr/cz holdout 上大幅省门”——不成立（主集整体 −1.065% 不显著、holdout 对称 ITT 持平；`qaoa_er` −14.5% 负收益；原 `raw_*.jsonl` 218 行还是未计算空占位）。只在重参数 Pauli-Z 长阶梯族有显著正效应，且部分参数切片在 holdout 未复现同幅度。
   - “`hybrid_opt` 非 BQ 管线或 `H_bqskit_topo` 已全面超越最强基线组合”——不成立（`H_full_orchestra_no_bq` 对 `min(L3,tzapO3,FPO)` oracle 为 `4/91/1` CI 含 0；`H_bqskit_topo` 只在最小 8 电路非超时子集 `11/10/0` 胜出且 ITT 被 12.5% 超时抹平）。我们显著超越的是**单跑 `Qiskit L3`（20/76/0）与单跑 `pytket FPO`（CI 显著）**以及理想 CX 基上 `tzap` 的分层结论。
   - “4,800 固定挖掘规则按总数 42x 扩展就等价于 42x 泛化能力”——不成立（2.10% 触发率、24.8% 窗口覆盖、与 e44 同作用域对称比 `471/149=3.16x`）；参数化规则把窗口触发覆盖翻倍到 50.4% 是真实进步，但窗口平均省门增益温和且仍略低于 `tzap O3` 混合集均值。
   - “单向幺下三角群 Cayley 直径符合 `4n−4`”、“一般 n 反转 CNOT 数 `= n²−1`”、“`R_7` 最少 CNOT `≤41` 或 `≥41` 区间中任何未证端点”——均未证明或已被证伪/作废（`R_7` 严格区间为 `[39,48]`，作废标签记录已隔离严禁引用）。
   - “`TR` 割秩下界是紧下界 / 强于 KMS 反转下界”——不成立（比 KMS `⌊n²/2⌋+n` 弱，n≤4 路径/星只有单位阵取等）。
3. **测试与工程质量现状（本轮实测）**：
   - 全量测试：`.venv/Scripts/python.exe -m pytest tests/ -q` 退出码 **0**（`142` 项通过，含 Rust 引擎精确搜索与参数规则、N=256/纯 Clifford/零容差弃权等价回归、KAK `unitary` 分解与选择器守卫回归、CLI `benchmark` 端到端回归等）。
   - 形式化验证一键套件：`formal/verifiers/verify_all.py` 退出码 **0**（约 236s），证书 `all_passed: true` 且全部哈希匹配。
   - 预登记记分牌：`verification_suite/verify_claims.py` 退出码 **0**（`scorecard.json` `composite_10x_pass: true`），敏感性脚本 `scorecard_sensitivity.py` 与门装配脚本 `assemble_integrity_gate.py` 退出码 0。
   - 统一 CLI：`optimize`、`benchmark`、`verify-equiv`、`search-window` 真实 QASM 端到端运行退出码符合设计（非等价 `verify-equiv` 返回 2），无孤儿 worker / BQ server 残留。

## 10. 后续开放问题（仅作科研方向记录，不写论文）

1. **原生基导向的拓扑 MURM / 混合搜索**：既然 `tzap` 在 `ecr`/`cz` 原生基下输 `orig` 而 `FPO` 更强，探索把 MURM 式酉指纹替换与 `ecr`/`cz` KAK 原生代价直接耦合的局部/块级搜索，而非先压 `{cx,h,rz}` 逻辑门数再路由。
2. **有界时间精确拓扑块综合调度**：`H_bqskit_topo` 在小电路上的结构性互补（最小切片非超时样本对 oracle 11/10/0）被 `max_layer=None` 的 QSearch 超时毁掉 ITT。下一步用严格 `max_layer`（3–5）+ 非均匀块预算 + 批量硬超时并行（遵守物理核数）扩大有效覆盖并测干净等墙钟对决（在独占机器低负载窗口执行 Arm B）。
3. **精确可复现的确认性族假设**：PhaseTopo 在重参数 Pauli-Z 阶梯上的 `+9%` 需要预先指定块参数分布（阶梯长度、Z 权重分布、耦合重叠密度）在新的大样本确认集上预登记测试，并用“块证明 + 路由后同种子严格不劣保留（retention）”门控封装，从构造上杜绝 QAOA 式布局扰动负收益。
4. **一般 n 的 CNOT size 直径紧下界**：探索 LNN 上比 KMS `⌊n²/2⌋+n` 更强、且随 n 闭合到 `n²−1` 或真实紧公式的一般下界技术；`R_7 ∈ [39,48]` 的闭合需要可扩展的 SMT/对称性破缺编码或更强 PDB 体系（`s(R_7)` 若为 48 则支持 `n²−1` 在 n≤7 成立，若为 `<48` 则直接给出新一般上界构造方向——两者都有高科学价值）。
5. **语料多样性**：降低 MQT 宽度×种子网格占比，增加独立非参数算法族、真实硬件标定加权拓扑与非 Clifford 随机结构电路，检验基线结论在外部分布上的稳健性。
