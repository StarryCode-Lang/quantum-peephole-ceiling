# 工作区清理（2026-11-28）

**结论**：仓库里几乎没有“垃圾”——1.2 GB 的 `data/` 全是清单或 receipt 绑定的证据。
这次删掉的是**可再生缓存、一次性验证环境和已判定死亡的隔离区**，共约 **757 MB**，
并把“什么算垃圾”固化成脚本，防止再次堆积。

---

## 1 删了什么

| 对象 | 规模 | 为什么可删 |
|---|---:|---|
| `.workbuddy/venv_test/` | **753.8 MB** / 25,178 文件 | 2026-11-28 验证新锁时建的一次性 venv，已用 `uv venv` 复现过结果，非证据 |
| `.workbuddy/quarantine/2026-11-24/` | 182.5 KB / 21 文件 | 见 §2：旧机器遗留文档 + 已被 `.workbuddy/memory/` 接管的 `.workbuddy-ai` 备份 |
| `.workbuddy/registry_new.json`、`registry_refreshed.json` | 3.0 MB | D15 修复过程中的中间产物，正式 registry 已入库 |
| `.workbuddy/lock_test*.txt`、`req_uv.txt` | 344 KB | 试锁草稿，最终配方是 `requirements-lock.in` |
| `.workbuddy/audit_report.json`、`pytest_final*.log` | 28 KB | 一次性审计/测试输出 |
| `.pytest_cache/`、`scripts/__pycache__/` | 可再生 | 构建缓存 |

`git status` 全程 clean：这些路径都在 `.gitignore` 内，删除不影响任何提交内容。

## 2 隔离区删除台账（21 文件，182.5 KB）

删除前逐文件记录哈希，便于日后核对“删的到底是什么”。

| # | 文件 | 字节 | SHA-256（前 16） |
|---:|---|---:|---|
| 1 | `legacy-2026-06-17/Q-research_写论文前完整待办清单.md` | 31,443 | `23dacef3d7160ab4` |
| 2 | `legacy-2026-06-17/Q-research_独立审查报告.md` | 24,350 | `8c02a047ff7e7389` |
| 3 | `workbuddy-ai-backup/memory/2026-10-15.md` | 3,652 | `7f0181f0d5044330` |
| 4 | `workbuddy-ai-backup/memory/2026-10-16.md` | 4,131 | `506ea2acc55b2ef9` |
| 5 | `workbuddy-ai-backup/memory/2026-10-17.md` | 3,832 | `723576f6fc9f7007` |
| 6 | `workbuddy-ai-backup/memory/2026-10-18.md` | 3,279 | `0b853b0c4ccfd088` |
| 7 | `workbuddy-ai-backup/memory/2026-10-19.md` | 2,494 | `0e41c3a0e4626924` |
| 8 | `workbuddy-ai-backup/memory/2026-10-20.md` | 3,056 | `5b080e0375dbfb5c` |
| 9 | `workbuddy-ai-backup/memory/2026-10-21.md` | 2,508 | `68b72451e465ba96` |
| 10 | `workbuddy-ai-backup/memory/2026-10-22.md` | 6,417 | `b4d4daef5b19fd9e` |
| 11 | `workbuddy-ai-backup/memory/2026-10-23.md` | 2,567 | `91be1ee580bbbfba` |
| 12 | `workbuddy-ai-backup/memory/2026-10-24.md` | 2,440 | `fb007f7551f01309` |
| 13 | `workbuddy-ai-backup/memory/2026-10-25.md` | 2,488 | `3b3618f7d0fb5549` |
| 14 | `workbuddy-ai-backup/memory/2026-10-26.md` | 2,747 | `73af82f6755d0ff4` |
| 15 | `workbuddy-ai-backup/memory/2026-10-27.md` | 2,778 | `ec8e27ffd4cc1a15` |
| 16 | `workbuddy-ai-backup/memory/2026-10-29.md` | 1,948 | `55e0fb2c8ec71009` |
| 17 | `workbuddy-ai-backup/memory/2026-10-31.md` | 1,493 | `cc39c866a263b428` |
| 18 | `workbuddy-ai-backup/memory/2026-11-04.md` | 942 | `d7f69a80d1f9c0a1` |
| 19 | `workbuddy-ai-backup/memory/2026-11-11.md` | 1,407 | `462d79ecd8c34c40` |
| 20 | `workbuddy-ai-backup/memory/2026-11-13.md` | 2,276 | `271e6652cd370346` |
| 21 | `workbuddy-ai-backup/memory/automations/408cca6d-1d5d-49b9-ba62-3bcca62f0653/memory.md` | 80,660 | `d8747691e6aa158d` |

补充说明：

- `workbuddy-ai-backup/memory/*.md` 与 `.workbuddy/memory/` 中的正式副本**逐字节相同**
  （抽查 `2026-11-13.md`、自动化运行日志，哈希一致）；唯一差异是 `2026-10-15.md`——
  正式副本已在合并时脱敏（删掉从凭据管理器取 token 的操作细节），备份保留了原文。
  删除备份因此同时是一次**安全清理**。
- `legacy-2026-06-17/` 两份文档已于 2026-11-24 判定死亡：引用 `D://` 旧机器路径与 6 个
  已不存在的文件，全仓库零入链（见 `docs/review/2026-11-24_legacy_disposition.md`）。
  它们的哈希留在上表，正文不再保留。

## 3 没删什么，以及为什么

| 对象 | 体量 | 删了会怎样 |
|---|---:|---|
| `data/v14`、`v16` 的 `certificates.jsonl` | 660 MB | 证书重放的原始输入，v14/v16 verifier 直接依赖；不是缓存 |
| `data/v11` | 328 MB / 34,556 文件 | `prepaper_release_manifest_2026-11-28.json` 逐条绑定 |
| `data/v10`、`v13` | 93 MB + 63 MB | v10 由清单绑定（218 条）+ receipt；v13 由 receipt/verifier 绑定 |
| `data/v9` | 11.9 MB | L1 非规范重跑证据，`evidence_integration_map.md` 引用；pooling 禁令的物证 |
| `data/v2_fixed…v8` | 24 MB | 37 个 canonical 数据集中的主体，`reproduce_all --verify` 的校验对象 |
| `docs/review/science_boost/2026-10-*` | 84 MB | 26 轮的原始 CSV 与推理链，当前结论的证据本体 |
| `docs/review/wave1/4/5/6` | 24 文件 | 手稿正文与附录直接引用（Glass's Delta、Phase-2b、wave-6 对账） |
| `release/prepaper_*capsule_inner_manifest.json` | 19 MB | 两次投稿胶囊的内层清单，`docs/references/README.md` 引用 |

**未绑定 ≠ 可删**：`data/` 里有 39.1 MB 文件不在 manifest 里，但它们是 receipt 覆盖的
中间产物（证书、原始面板、规则库副本）。删掉不会让 `reproduce_all` 立刻变红，
却会让对应版本的 verifier 失去输入——这正是本项目最不能接受的“静默降级”。

一个已知缺口（不是这次清理造成的）：`2026-11-02_panel_price_recheck/MANIFEST.json`
仍列出 `price_curve.csv`（373 MB），但该文件因超过 GitHub 100 MB 限制而只在本地产出过，
当前不存在。审计会把它列入“manifest 承诺但缺失”，保持可见；不补造文件、不改清单。

## 4 零引用脚本：保留

全仓库有 5 个脚本没有任何文本引用：

```
experiments/comprehensive_analysis.py
experiments/e10_phase1_vs_phase2/run_real_variance.py
experiments/e11_real_circuit_benchmark/run_supplemental.py
experiments/e43_quartz_rule_import.py
scripts/verify_v13_release.py
```

它们不是垃圾：分别产出 E10 方差补充、E11 增补副本、v13 Quartz 规则库，
以及 v13 的 fail-closed 结构性校验。**零引用只说明没人按文件名引用它**，
删掉等于抹掉产出冻结数据的那一步。

## 5 把判定固化成脚本

新增 `scripts/audit_workspace_hygiene.py`：

```bash
python scripts/audit_workspace_hygiene.py           # 人读报告
python scripts/audit_workspace_hygiene.py --json    # 机器报告
python scripts/audit_workspace_hygiene.py --check   # 有垃圾则 exit 1
python scripts/audit_workspace_hygiene.py --prune   # 只删垃圾
```

判定边界写死在代码里：

- **算垃圾**：`__pycache__`、`.pytest_cache`、`.mypy_cache`、`.ruff_cache`、
  `*.egg-info`、`*.pyc/*.pyo/*.tmp/*.bak/*.orig/*.rej`、`.workbuddy/venv*`、
  超过 30 天保留期的 `.workbuddy/quarantine/*`；
- **一律拒绝**：`--prune` 对 `data/`、`release/`、`docs/manuscript/` 下的路径直接跳过，
  即使它长得像垃圾；
- **只报告不删**：未绑定但 ≥1 MB 的数据文件、≥1 MB 的重复内容、零引用脚本、
  以及“MANIFEST.json 承诺了但磁盘上没有”的证据文件。

回归测试 `tests/test_workspace_hygiene.py` 三条：缓存/草稿/一次性 venv 必须被识别；
`data/`、`release/`、`docs/manuscript/` 下的同类文件必须**不**被识别；`--prune`
只删垃圾、保留证据。

## 6 前后对比

| 指标 | 清理前 | 清理后 |
|---|---:|---:|
| gitignored 总量 | 1,590.3 MB / 55,267 文件 | **832.8 MB / 30,053 文件** |
| `.workbuddy/` | 776 MB | **224 KB** |
| 工作树证据文件 | 36,891（`data/`） | 不变 |
| 卫生审计 junk | — | **0 路径 / 0.0 MB** |

省下的 757 MB 全部来自一次性环境与草稿；`data/`、`release/`、`docs/manuscript/`
**零改动**，`reproduce_all --verify`、链校验、冻结字节审计均保持原状态。
