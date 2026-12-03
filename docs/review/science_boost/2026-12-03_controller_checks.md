# 第 29 轮主控独立复核记录（2026-12-03）

主控**不读子代理的推理过程**，只读落盘产物；以下 7 项是主控自己跑或自己算的复核，
不依赖任何子代理的 summary。每项都给了可重跑的命令。

| # | 检查 | 命令 / 数据 | 结果 |
|---|---|---|---|
| 1 | 冻结字节（开工） | `python scripts/audit_frozen_bytes.py --manifest release/release_manifest_2026-11-28.json` | 37/37 MATCH，`ok=true` |
| 2 | 发布链 | `python scripts/verify_release_chain_with_dispositions.py` | 35,042 MATCH + 1 KNOWN_DRIFT_ACCEPTED → PASS_WITH_ACCEPTED_DRIFT |
| 3 | 冻结字节（加 `data/v19` 后） | 同上 | 仍 37/37 MATCH（v19 是新增路径，不进旧清单） |
| 4 | 包内 verify 路径 | `python -m src.cli verify --root .` | audit PASS + chain PASS（W4 的下沉改动没有改变输出） |
| 5 | E117 门指标独立复算 | 自己 join `predictions.json` × `measurements.csv` | n=37,352 / exact 0.979921 / MAE 0.022382 / over 0 / expanded 760,652 |
| 6 | E117 逐 cell | 同上按 `cell` 聚合 | 最差 `cnot_dihedral::n6_s3` **0.8598**（756 行）；族：cnot 0.9645 / iqp 0.9996 / theorem7 1.0 |
| 7 | `T-10'` 的作用域 | 对 `2026-12-01_w1_theory/instances.csv` 重算 `1+Σ g_k·min(k,L-k)` | `depth > H'` **0** 行 / `==` 121 行 / `<` **6** 行（1 行 `EXACT_ESCAPE` 硬反例） |
| 8 | 非函数性 | 对 `2026-12-03_w1_theory/refutation_check.csv` 按 `(L, gaps)` 聚合 | `(4,1;2;1)` → depth ∈ **{4,5,6,7}**；`(4,1;1;1)` → {3,4,5} |
| 9 | v19 验证器 | `python scripts/verify_v19_oos_prediction.py` | exit 0（6/6 哈希、预注册 sha、逐项复算、无墙钟） |
| 10 | 相关测试 | `pytest tests/test_qreach_reproduce.py tests/test_qreach_cli.py tests/test_e105_span_transfer.py -q` | 13/13 通过 |

## 由此产生的裁决

- **G-T4-3-OOS 判 PASS**（按预注册的 pooled 判据），但在账本与报告里显式写
  "逐 cell 最低 0.8598、两族结构上必然精确"——预注册不能看到数据后改阈值，
  口径的窄处必须写在结论旁边。
- **G-T4-5(wheel) 判 PASS（降级）**，不按 W4 自评的 PARTIAL：预注册原文允许
  "如实记 `--no-deps` 降级"；四条子句逐条达成。裁决理由与本条限制都写进报告 §3/§6。
- **G-T4-4 判 PARTIAL**，即使 n=416、exact_status 1.0：`depth_equality` 0.833 与
  负对照 0.933 都没过，且新族集合避开了已知反例（D26）。
- **`T-10'` 的等式断言撤回**，只留上界；`C25` → `STALE`，`C27` 取代。
  这是本轮唯一改变科学判断的结论。

## 主控未做的事（写清楚，不留白）

- 没有重跑 E117（16.5 min）做字节级二次复现；v19 的重复性缺口已进 `NEXT_ACTIONS` CO-5。
- 没有做 bootstrap 区间（E117 无 CI）——同样进 CO-3。
- 没有动 `data/v18`、`release/`、`docs/manuscript/` 的任何既有文件（`git diff fed3a1cfe HEAD -- data release docs/manuscript` 只显示 `data/v19/` 的新增）。
