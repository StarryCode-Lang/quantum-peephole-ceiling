# E131 / Q-R31-1 — 语义交换 oracle 下的 DF-7 首逃逸深度精确性

目录：`docs/review/science_boost/2026-12-15_w2_main/`
预注册：`protocol.json`（sha256 `60f91897d80c9a1427fbb99405141bfcefcf8d3c4d54b063934774acb4dc17cd`），
预测 `prediction.json`（sha256 `3bec898a9e1a7b6559f6b9b9d0ce64a0c046fe926aa6391c9c0080b3df24c60b`），两者在测量启动前落盘并由驱动校验。

## 结论（已按主控复算修正）

**Q-R31-1 的答案是 (a)：DF-7 的「首逃逸深度逐条精确」必须收窄为「在冻结引擎的语法交换关系下精确」。**
**面板效应不为 0**：真实冻结面板上存在经冻结引擎独立复核的假阴性，且**不依赖 `rz(0)` 退化**。

### 真实面板上的确证实例（`fredkin_panel.csv`，独立重跑，与主控证书一致）

电路 `qasmbench::fredkin_n3`，start=0，`rule_scope=e44_core_v1`，state_budget=20000 / 30 s，两臂 `resource=COMPLETE`：

| width | horizon | listing | 冻结引擎 / 语法臂 | 语义臂 | 动作数 语法→语义 |
|---|---|---|---|---|---|
| 4 | 2 | `x(0) x(1) cx(2,1) cx(0,1)` | `EXACT_H_LOCAL_OPTIMUM`, best=4=baseline | `EXACT_H_LOCAL_OPTIMUM`, best=4 | 5 → 6 |
| 4 | 3 | 同上 | `EXACT_H_LOCAL_OPTIMUM`, best=4=baseline, depth=None | **`EXACT_ESCAPE`, best=3, depth=3** | 5 → 6 |
| 6 | 2 | `x(0) x(1) cx(2,1) cx(0,1) rz(0)[0.785398] rz(1)[-0.785398]` | `EXACT_H_LOCAL_OPTIMUM`, best=6=baseline | `EXACT_H_LOCAL_OPTIMUM`, best=6 | 8 → 9 |
| 6 | 3 | 同上 | `EXACT_H_LOCAL_OPTIMUM`, best=6=baseline, depth=None | **`EXACT_ESCAPE`, best=5, depth=3** | 8 → 9 |

语义见证（两行相同）：`exchange.semantic | exchange.semantic | quartz_v1:8_2:0bcc7685557f->d3e3bfbc4d7f:to_anchor`，
逐动作重放 `sem_witness_sound = 1`。唯一差异动作是 index 2 的 `cx(2,1)` ↔ `cx(0,1)`（**同靶异控**）。
`own_syn_actions` 与冻结引擎 `legal_actions(...)` 逐条相等，`syn_matches_engine_depth = 1`。
冻结 E107 行与语法臂一致（`EXACT_H_LOCAL_OPTIMUM`, `measured_saving=0`）⇒ **已发表的 measured_saving 低估了语义可达的节省（4→3、6→5）**。

### 计数与分母

- 冻结面板全窗口普查（`affected_windows.csv`，源 `window_effect.csv` 的 17,893 个唯一窗口）：
  **2264 个受影响窗口 = 12.653%，覆盖 16 条电路**（54 条面板电路中 16 条含语义独有相邻对）。
- 受影响窗口的分层测量（每条电路至多 3 个 affected 窗口，均匀抽取，结果盲）：
  **48 窗口 / 16 电路 / 96 行**，两臂均 `EXACT_*`（D2=96）。
  `depth_sem < depth_syn` 0 条；语法假阴性 **1 条**；语义假阳性 **0 条**；`syn_only_pairs = 0`；见证重放失败 0。
- 首轮 8 电路均衡抽样（`per_instance.csv`，每电路 5–12 个窗口，无单电路偏倚）：
  80 窗口 / 160 行，深度差异 0 条。**该样本只覆盖 3 条含 affected 窗口的电路，`fredkin_n3` 不在其中**——
  这是首轮「面板效应 = 0」结论的抽样盲区，已由全普查 + fredkin 定向重跑修正。
- 最小反例族（`minimal_family.csv`）：1 条语法假阴性（`B1_rz0_filler_155_2`，horizon 3，`rz(θ=0.0)` 退化）。
- 「假阳性恒 0」在两臂都成立：语义臂 0 条假阳性，全部逃逸见证逐动作重放通过 `_action_semantically_equivalent`。

### 子类拆分（`subclass_summary.json` / `subclass_pairs.csv`，2264 个受影响窗口）

| 子类 | 语义独有相邻对（state_hash 改变） | 含该子类的窗口 |
|---|---|---|
| `cx_diff_control_same_target`（同靶异控） | **1388** | 730 |
| `cx_same_control_diff_target`（同控异靶） | **878** | 793 |
| `rotation_identity_degenerate`（`rx/ry/rz` 角度 0.0 或 None） | 780 | 753 |
| `cx_identical` / `cz_identical`（相同门） | **0** | 0 |

**修正先前过强表述**：先前写的「`cx(a,b)` vs `cx(a,b)` 一类可证明零影响」只对**完全相同**的相邻门成立
（交换后 listing 逐字节相同，被 `post.state_hash == state.state_hash` 判据丢弃，普查中计数为 0）。
`cx|cx` 的主体是**同控异靶 / 同靶异控**（合计 2266 对），它们**不是**零影响，`fredkin_n3` 正是同靶异控。
先前「只有 `rz(0.0)` 退化才致命」的说法**不完整**：真实面板里 `rz(0.0)`/无角度旋转确实出现（780 对），
但决定性的反例来自 `cx|cx` 家族。

### 动作计数自检（证明不是空结果）

`action_count_selfcheck.csv`：在 6 个**受影响**窗口上，`own_syn_actions` 与冻结引擎 `legal_actions(...)`
计数**逐条相等**（`syn_matches_engine = 1`），而 `own_sem_actions` 每个窗口都**严格更多**（`delta ≥ 1`）。
第一版自检取字母序前 4 条电路的 `start=0` 窗口，恰好都不含语义独有相邻对（`delta=0`），已改为在受影响窗口上做。

## 结构性发现

1. 门字母表普查（`pair_census_summary.json`，78 门 / 6084 有序对）：**894** 个有序对语义可交换但语法拒绝，
   **0** 个语法接受但语义不可交换（`syn_only_UNSOUND = 0`）⇒ 语法 ⊂ 语义，`depth_sem ≤ depth_syn` 是定理。
2. 面板 160 行中 88 行 `depth_syn = 1`（根节点已有降本动作，超集臂必然同为 1，定理，已按 S4 单列）；
   可能变化的只有 72 行。这解释了效应稀少但**非零**。

## 稳健性自检（全部保留）

- S1 语法 ⊂ 语义：字母表与面板双通过，`syn_only_pairs = 0`。
- S2 语义见证重放失败 0。
- S3 自建 BFS 与冻结引擎 `search_landscape_horizons_compact` 的 escape_depth **160/160 全匹配**（首轮面板），
  fredkin 4 行 `syn_matches_engine_depth = 1`。
- S4 depth-1 捷径行单列（首轮 88 行）。
- **S5 retromorphic 检查（W5-lit 建议，RetroQ arXiv:2610.11195 动机）**：`retromorphic_check.csv` /
  `retromorphic_summary.json`。24 个受影响窗口 / 6 条电路（`num_qubits ≤ 6`），语义交换深度 ≤ 2：
  **R1 往返 93/93 成功**（沿语义交换路径前进后重放逆动作，listing 精确回到记录的祖先 hash）；
  **R2 全局酉 93/93 通过，0 违例**（用冻结引擎自己的 `state_unitary` 复核，而 oracle 建在 qiskit `Operator` 上，
  属两套独立实现的交叉验证）⇒ **语义 oracle 自身假阳性 = 0**。
  这与 RetroQ 报告的失效模式相反：交换逻辑写错会静默产出错电路，过保守只会少发现机会；
  我们的 oracle 属后者，且已被 R1/R2 排除前者。

## 与先前工作的方向区分（W5-lit）

- Iten et al. arXiv:1909.05270 把「成对交换 vs 精确酉交换」明确列为未解决问题（"multiplying gates to check
  commutation relations is computationally expensive and we leave it for future work"）——本实验正是该缺口的量化。
- **方向相反**：先前工作讲的是「谓词太弱」（漏掉可交换对会损失优化），我们测的是「谓词过保守」
  （`_commutes` 拒绝语义可交换对，使**已认证的首逃逸深度系统性偏高**）。related work 必须分开写。
- Wang & Cong arXiv:2612.06602 的 PCDC 是**块级**判据（ρ=0 才是成对），**我们的结论不得外推到块级交换**；
  该文对相邻块交换次数既无计数也无界。
- Yang et al. arXiv:2608.11579（Symphony）报告保守交换判定使两比特深度平均损失 3.2 个百分点
  （−60.3% vs −63.5%）。**口径不可比**（W5-lit 已核 Table 5 图注逐字："Only improvements in two-qubit
  circuit depth are shown"，基线为 trivially ordered emission stream）：Symphony 侧**完全没有**「保守交换谓词
  损失了多少门数」的数字，门数指标只出现在 §5.5.1 的自适应两比特发射阈值消融里且报的是**退化**
  （ρ=0 深度退化 112.5%、门数退化 6.8%；ρ=1 门数牺牲 8.8%；化学类 ρ=0.5 门数 +9.7%），不是交换谓词带来的节省。
  因此本实验只能表述为：**Symphony 量化的是深度损失 3.2pp（HamLib 全套平均），我们量化的是门数节省
  （affected 窗口上 4→3、6→5）**；两者**既不同口径也不同分母**，方向一致，**不构成矛盾**，
  但**不得**写成「我们比 Symphony 的损失更大」。
  本实验信号在性质上更尖锐：fredkin_n3 w4/w6 h3 上保守判定把一个 depth=3 的逃逸整个抹掉
  （`measured_saving` 0 vs 1），即从「无逃逸」变成「有逃逸」，而非连续量上的小幅损失。

## 复现命令

```bash
cd C:/Users/Saturn/Desktop/Q-research
D=docs/review/science_boost/2026-12-15_w2_main
.venv/Scripts/python.exe $D/w2_semantic_exchange.py --stage minimal
.venv/Scripts/python.exe $D/w2_semantic_exchange.py --stage panel --workers 2
.venv/Scripts/python.exe $D/pair_census.py
.venv/Scripts/python.exe $D/w2_affected.py --workers 2 --per-circuit 3 --cap 120
.venv/Scripts/python.exe $D/finalise.py
.venv/Scripts/python.exe $D/finalise_affected.py
.venv/Scripts/python.exe $D/verify_changed.py
.venv/Scripts/python.exe $D/subclass_census.py
.venv/Scripts/python.exe $D/finalise_correction.py
```

## 失败项 / 局限（未覆盖）

- 受影响窗口的分层测量只跑了 48/2264 个窗口（每电路至多 3 个）；全量 2264 窗口的两臂 BFS 未跑。
- 未采样 E117 硬度族（`cnot_dihedral` / `iqp` / `theorem7`）。
- 只跑 `rule_scope = e44_core_v1`；horizon 仅 {2,3}，未跑 ≥ 4。
- 未重算冻结引擎的 `barrier_height` 与 greedy-trace 证书；两臂只对比 `escape_depth` / `best_cost`。
- 语义 oracle 复用引擎的 Quartz 规则匹配与 pair 规则（两臂逐字节相同），唯一操纵变量是相邻交换关系；
  语义交换本身由 qiskit `Operator` 独立判定，不调用引擎的 `_unitary_gate_matrix`。
- `angle=None` 的旋转门按引擎口径（`gate.angle or 0.0`）视为恒等门；该情形在真实面板中确实出现。

## 陷阱规避记录

- 接受判据不涉及模式门相对次序；语义见证逐动作用引擎的 `_action_semantically_equivalent` 复核。
- 只写本目录；`MANIFEST.json` 用 `path.is_file()` 跳过 `__pycache__`；`summary.json` 不含墙钟。
- 分母未收窄：D1/D2 均按「两臂均 EXACT_*」计，截断行单列。
- 抽样按电路分层（每电路至多 K 个 affected 窗口），并报告覆盖电路数。
