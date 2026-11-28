# DOCUMENT MAP — 这个仓库里哪些文件现在还算数

**为什么有这份文件**：仓库有 1000+ 文档、16 个数据版本、26 轮扫描、162 个脚本。
没有单一入口时，自动化会重复读旧文件，人也会把已被推翻的结论当成当前结论。

**这份文件只回答一个问题**：*哪个文件现在还算数*。所有新增文档必须在此登记。

---

## 0 五分钟上手（按顺序读这 6 个）

| 顺序 | 文件 | 回答什么 |
|---|---|---|
| 1 | `docs/review/GOVERNANCE_AUDIT_2026-11-24.md` | 哪些规矩还算数，哪些已拆 |
| 2 | `docs/review/science_boost/STAGE_CONTRACT.md` | 八段级联怎么跑，"更好"怎么判 |
| 3 | `docs/review/science_boost/TIER_LEDGER.md` | 现在能撑到哪一档期刊 |
| 4 | `docs/review/science_boost/README.md` | 26 轮编年 + 当前主线一句话 |
| 5 | `docs/PROJECT_STATUS.md` | 哪些已关闭、哪些是外部门 |
| 6 | `release/v16_readiness_verdict.json` | 当前正式判定 |

---

## 1 LIVE（活文档：会持续改，改前先看 §5）

| 路径 | 作用 | 维护者 |
|---|---|---|
| `docs/DOCUMENT_MAP.md` | 本文件，唯一文档入口 | 每轮 |
| `docs/review/GOVERNANCE_AUDIT_2026-11-24.md` | 规矩判定表 | 治理变更时 |
| `docs/review/science_boost/STAGE_CONTRACT.md` | 八段级联契约 | 契约变更时 |
| `docs/review/science_boost/TIER_LEDGER.md` | 档位账本，每轮追加一行 | 每轮 |
| `docs/review/science_boost/README.md` | 轮次编年 + 当前主线 | 每轮 |
| `docs/PROJECT_STATUS.md` | 关闭项与外部门 | 每轮（增量） |
| `docs/theory/THEOREM_REGISTRY.md` | 定理 ID 唯一来源 | 新定理时 |
| `docs/review/claim_evidence_live.csv` | 活的主张-证据账本（status / grade / effect size / tier） | 每轮 |
| `data/DATA_CANONICAL.md` | 规范数据定义 | 冻结 |
| `docs/reproducibility.md` | 复现命令与口径规则 | 冻结 |
| `docs/EXPERIMENT_HISTORY.md` | 实验演化史 | 低频 |
| `docs/review/2026-11-28_dependency_lock.md` | uv 依赖锁配方与 `--no-deps` 的退出 | 依赖变更时 |
| `docs/review/2026-11-28_workspace_hygiene.md` | 清理判据、删除台账、卫生审计脚本 | 每次清理后 |
| `docs/review/2026-11-28_lf_manifest_repin.md` | LF 清单快照的产生与切换 | 清单重钉时 |
| `release/*_2026-11-28.json` | **当前权威清单快照**（LF 字节）；旧 `release_manifest.json`、`prepaper_release_manifest.json` 是 2026-08-06 历史快照 | 重钉时（新日期快照） |

## 2 ARCHIVED（归档：只在查历史时读，**不可删**——被正文或索引引用）

| 路径 | 内容 | 为什么保留 |
|---|---|---|
| `docs/review/wave1/`、`wave4/`、`wave5/`、`wave6/` | 2026-07～10 的评审波次（24 个文件） | 手稿正文脚注与附录引用（Glass's Delta、Phase-2b 全因子、wave-6 重跑对账） |
| `docs/analysis/archive/` | 早期模型诊断 | `docs/analysis/` 索引引用 |
| `docs/review/science_boost/2026-10-*` | 第 1–26 轮证据包与叙述 | 当前结论的原始 CSV 与推理链 |
| `docs/manuscript/archive/`、`v14_arxiv/` | 空目录 | **已于 2026-11-24 删除**（无内容） |
| `docs/review/legacy-2026-06-17/` | 2026-06 旧待办与独立审查 | **已隔离**，见 `docs/review/2026-11-24_legacy_disposition.md` |

## 3 EVIDENCE（证据：永不删、不改、不覆盖）

| 路径 | 绑定方式 | 规模 |
|---|---|---|
| `data/v2_fixed` … `data/v10` | `release/release_manifest_2026-11-28.json`（37 datasets，SHA-256） | 约 120 MB |
| `data/v11` | `release/prepaper_release_manifest_2026-11-28.json`（34,545 路径） | 328 MB / 34.5k 文件 |
| `data/v12` … `data/v16` | 各自 `receipt.json` + verifier | 约 780 MB |
| `release/*.json` | 哈希链 + verdict；当前清单为 `*_2026-11-28.json`，旧清单保留为历史快照 | 39.9 MB / 43 文件 |

**规则**：删除或改写其中任一文件 → `reproduce_all --verify` 失败 → 项目从 T3 直接掉到 T0。
大文件（`v14`/`v16` 的 `certificates.jsonl`，各 330 MB）是证书重放的原始输入，**不是缓存**。

## 4 DEAD（已死：已删或已隔离）

| 对象 | 数量/大小 | 为什么死 | 处置 |
|---|---|---|---|
| 空目录 | **28,338 个**（其中 28,152 个在 `data/v11/.../formal_run/runs/`） | 运行残留，无任何文件；git 不跟踪目录 | 已删（2026-11-24） |
| `__pycache__` / `.pytest_cache` | 16 个目录 | 构建缓存，可再生 | 已删 |
| `docs/manuscript/archive/`、`v14_arxiv/` | 2 个空目录 | 无内容 | 已删 |
| `.workbuddy/quarantine/2026-11-24/` | 21 文件 / 182.5 KB | 旧机器遗留文档 + 已被 `.workbuddy/memory/` 接管的备份 | **已删除（2026-11-28）**，哈希台账见 `docs/review/2026-11-28_workspace_hygiene.md` |

## 5 新增 / 淘汰规则

1. **登记**：新增文档必须在本文件 §1 或 §2 登记；未登记的下轮标 `UNREGISTERED`。
2. **替代**：被取代的文档不删，移入 §2 并写 `superseded_by: <path>`。
3. **证据不动**：`data/`、`release/`、`docs/manuscript/` 既有文件永不删改；新版本走新路径。
4. **删除前置检查**：全仓库 `grep -r <basename>` 必须为 0 引用，才能进 §4；有引用一律归档。
5. **卫生检查（每轮收尾）**：跑 `python scripts/audit_workspace_hygiene.py --check`。
   它只把可再生的缓存/草稿/一次性 venv 判为垃圾；`data/`、`release/`、`docs/manuscript/`
   下即使有同名文件也**拒绝删除**。清理后用 `--prune`，再跑一次 `--check` 必须为 0。
   未绑定但被 receipt/verifier 覆盖的数据文件属于证据，**不得**按“未引用”删除。
6. **自动清理**：空目录与缓存每轮清，不算破坏性操作。
7. **禁止**：以"清理"为名删证据包、删手稿引用、删定理登记。

## 6 数字快照（2026-11-24 清理后）

| 项 | 值 |
|---|---|
| `data/` | 1,232.5 MB / 36,891 文件 |
| `docs/` | 86.5 MB / 1,010 文件 |
| `release/` | 39.9 MB / 43 文件 |
| 跟踪文件总数 | 38,012 |
| `scripts/` 文件 / `tests/` 文件 | 144 / 106 |
| 空目录 | 0 |
| 构建缓存 | 0 |

> 完整性说明：2026-11-28 已把清单重钉为 **LF 快照**
> （`release/*_2026-11-28.json`）。旧清单是 2026-08-06 CRLF checkout 的产物，
> 字节不变、仍可审计，但不再是权威口径。`audit_frozen_bytes --allow-crlf`
> 只用于旧清单；新清单走严格 raw hash，`reproduce_all --verify` 与链校验均为
> 0 漂移 PASS。详见 `docs/review/2026-11-28_lf_manifest_repin.md`。
