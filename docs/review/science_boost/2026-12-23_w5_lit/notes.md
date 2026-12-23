# 第 32 轮 W5 文献：增量核对（最接近文献的 DOI 与口径）

**日期**：2026-12-23 · 只读检索（WebSearch，2 次查询；1 次超时后改关键词成功）

## 1. 补上第 31 轮留白的 DOI

| 文献 | 本轮核对结果 |
|---|---|
| S. Felsner, K. Reuter, *The Linear Extension Diameter of a Poset*, SIAM J. Discrete Math. **12**(3):360–373, 1999 | **DOI 10.1137/S0895480197326139**（BibSonomy BibTeX；zbMATH 0934.06007 确认卷期页）。第 31 轮 NEXT_ACTIONS 要求「引用前补 DOI」——已可引用。注意：该文给的是**线性扩展直径**的下界/特例（generalized crown、Boolean lattice 等）与 comparability invariant，**不是**对「指定模式聚拢」的闭式；我们的 `min(k,L−k)` 仍是「聚拢目标 + 对 saving 的预测力」的特例，不可写成该文已覆盖。 |
| R. Iten, R. Moyard, T. Metger, D. Sutter, S. Woerner, *Exact and practical pattern matching for quantum circuit optimization*, ACM Trans. Quantum Comput. **3**(1), 2022 | **DOI 10.1145/3498325**（QuICT 文档参考文献；原文结论不变：成对换向用于 DAG/模板匹配；**只用成对交换规则仍列为未解决问题**）。 |

## 2. 对第 31 轮「最接近文献」清单的影响

- 不变：Symphony（Yang et al., arXiv:2608.11579）报的是 **two-qubit circuit depth**（Table 5 图注），
  与我们的**门数节省**口径不同、分母不同，只能写「方向一致、口径不同」。
- 本轮新增实测与文献的边界：E132 的语义移动集差在 v19 越样本面板上 **8.79% 行 saving 增大**、
  **全部落在 `cnot_dihedral`**（仅含 X/S/CNOT，无参数旋转 ⇒ 差来自 `cx` 同控/同靶配对与
  `h`/`rz` 类零角或相位交换在 v19 `cnot_dihedral` 族的生成器里也出现），说明「谓词过保守」是
  **可量化到面板级**的，而非个别窗口。
- 检索限制：未做新的系统性 arXiv 全量扫描（时间与配额）；未获取 Hong 公开实现（仍为自实现 stand-in）；
  Felsner–Reuter 论文正文未读（仅书目与摘要级核对，标注为待读）。
