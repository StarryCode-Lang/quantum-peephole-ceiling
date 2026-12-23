# 第 32 轮 W1：NB-4（TRUNCATED 违例 H'+1 复查）+ NB-2（`_commutes` 语义补丁 decision memo）

**日期**：2026-12-23 · 归属 W1 theory · carry-over NB-4 / NB-2（本轮不改 `src/`）

## A. NB-4 / E135：13 条 BOTH_BLOCKED 违例在 H'+1 的有限深度复查

**驱动**：`e135_truncated_hplus1.py`（复用 `2026-12-15_w1_theory/w1_engine_certify.py` 的同一构造与
`certify`），state_budget **1,000,000**，`time_budget_seconds=None`，horizons H' 与 H'+1，rule_scope `full`。

| 量 | 值 |
|---|---|
| 复查条数 | 13（第 31 轮 `truncated_recertification.csv` 中 `bound_violated=1` 的全部） |
| 构造 | 规则源字 + 单 filler 放于 gap_k；3 比特 / 6 门；H'=3（全部） |
| H' 处 | 13/13 `EXACT_H_LOCAL_OPTIMUM`（resource COMPLETE） |
| **H'+1 = 4 处** | **1/13 `EXACT_ESCAPE`、第一逃逸深度 = 4（> H'=3，仍违例）**：`I0546`（`quartz_v1:550_3:0cde614646cd->c7abd5d69969:to_anchor`，`rz(2)` filler） |
| | **12/13 `EXACT_H_LOCAL_OPTIMUM`**（至深度 4 无逃逸；COMPLETE；未证明「深度 = ∞」） |
| 截断 | 0/13（H'+1 全部 COMPLETE） |
| 违例数 | **13/13 仍为 depth > H' 的违例**（结论方向不变） |

**对第 31 轮口径的更正**：第 31 轮把 13 条（以及第 30 轮 160 条中的对应项）写作「`depth = ∞`」是**从
「H'（或 H'+2）内无逃逸」外推的，未做 H'+1 搜索**（`truncated_recertification.csv` 的 horizons 实际只有
H'−1 与 H'）。本轮实测：**至少 1/13 的首次逃逸是有限深度 4**；其余 12/13 只知「≥5」。账本中
`C28` 的「depth = ∞」措辞应改为「`depth > H'`（H'+1 复查：1 条 Finite depth 4；12 条 no escape ≤4）」。
违例计数（13/13）不变。

**复现**：
```bash
cd C:/Users/Saturn/Desktop/Q-research
.venv/Scripts/python.exe docs/review/science_boost/2026-12-23_w1_theory/e135_truncated_hplus1.py
```

## B. NB-2：`src/optimisation/certified_landscape.py::_commutes` 语义补丁决策备忘

**性质**：属「更换动作域」，按任务书需 ≥2 轮；**本轮不改 `src/`**，只出决策备忘与本轮实测损害。

1. **缺陷（第 31 轮已登记，本轮量化）**：`_commutes` 是语法分类器，**过保守**。缺失类别：
   ① `cx(a,b)` vs `cx(a,c)`（同控异靶）与 `cx(a,b)` vs `cx(c,b)`（同靶异控）；
   ② `rz(θ=0)` 恒等退化 vs 任意门；③ **仅相差全局相位的交换**（如 `x ↔ rz(±π)`）——
   本轮 D1 发现这一类在第 31 轮 W6b/W2 的口径里被漏掉，泄露量在 v19 面板最大：
   `cnot_dihedral` 8.79% 加权行（all increases）实测 savings 改变。
2. **实测损害（本轮 E132 / E134）**：
   - v19 OOS 面板（E132，960 窗 / 1,920 行加权）：语义真值下 **8.79% 行 measured saving 变大**
     （CI [7.01%, 10.71%]，全部增大 0 减小），均值 1.537 → 1.648（+7.25%）；冻结语法预测对语义真值
     exact 掉到 0.8937（CI [0.8736, 0.9118]）；**语义预测对语义真值仍 0.9798**。
   - v18 面板（E134，2,264 受影响窗全量）：84/4,528 行（1.855%）best 更低、83 行 depth 更低、反向 0。
3. **补丁方案（供第 33 轮评议）**：
   - 在 `certified_landscape._commutes` 增加语义分支：对共享比特的相邻门对用
     **缓存的矩阵/解析判据**（`semantic_oracle.semantic_commutes` 的等价实现，exact 或相差全局相位），
     保持返回 `(rule_id, mechanism)` 的既有契约；新增 `exchange.semantic_*` rule family 或复用现有
     分类键名以免破坏 proof map。
   - 需同步：`_iter_exchange_actions` 的 `proof_by_rule` 白名单；任何按 rule_id 统计 witness 的下游
     （E107 的 `witness_rules` / `witness_has_l3_template` 列）；测试。
   - **成本估算**：实现 + 测试 ~0.5 轮；重跑 E107 全量（35,786 行，历史 wall ~? 以 E107 记录为准，
     E117 全量 663.7 s @2 workers，E107 同量级 ≤30 min @4 workers）；重跑 E117/E112/E103 相关表并
     升 D 编号新版本（新路径 `data/v22/`、`data/v23/`）。**合计 1 轮实现 + 1 轮重跑与复核**（≥2 轮，符合）。
   - **风险**：语义交换集更大 ⇒ 搜索分支增加，E107/E117 预算 20,000 状态可能需要上调或出现截断；
     需预注册预算与截断处理；且语义判据须与项目 `semantically_equivalent` 的相位契约一致（本轮 D1）。
4. **建议**：第 33 轮实现补丁并先在 v18 小面板（2,264 受影响窗）与 v19 样本给出并排旧/新数字，
   第 34 轮全量重跑 E107/E117 并更新 C26/C29/C30 证据路径。**在此之前所有效应量数字继续带
   「引擎语法交换关系下」限定词**。

## C. 口径

- 本目录不写 `src/`，不写 `data/` 既有文件；E135 只写本目录。
- NB-4 的 13 条来自第 31 轮 W1 产物（只读）。
