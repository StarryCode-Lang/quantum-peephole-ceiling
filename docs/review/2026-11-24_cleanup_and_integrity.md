# 清理与完整性记录（2026-11-24）

## 1 清理动作

| 动作 | 数量 | 风险 | 结果 |
|---|---|---|---|
| 删除空目录 | **28,338 个**（28,152 个在 `data/v11/e31_factorial_pareto/formal_run/runs/`） | 无内容；git 不跟踪目录 | 完成 |
| 删除 `__pycache__` | 16 个 | 构建缓存，可再生 | 完成 |
| 删除 `.pytest_cache` | 1 个 | 同上 | 完成 |
| 删除空目录 `docs/manuscript/archive/`、`v14_arxiv/` | 2 个 | 无内容 | 完成 |
| 隔离 `docs/review/legacy-2026-06-17/` | 2 文件 / 55 KB | 引用 D 盘旧机器与 6 个已不存在文件 | 移入 `.workbuddy/quarantine/2026-11-24/` |

**未删除**（逐条给了理由）：

| 对象 | 规模 | 为什么不能删 |
|---|---|---|
| `data/` 全部 | 1,232.5 MB / 36,891 文件 | 37 个数据集被 `release_manifest.json` 绑定，34,545 条被 `prepaper_release_manifest.json` 绑定；删任一文件 `verify` 直接 FAIL |
| `v14`/`v16` 的 `certificates.jsonl` | 332.6 + 327.5 MB | 证书重放的原始输入，不是缓存 |
| `docs/review/science_boost/*/` 的原始 CSV | 84 MB | 当前结论（E103、E72、E46）的原始证据 |
| `docs/review/wave1/4/5/6` | 24 文件 | 手稿正文与附录引用（Glass's Delta、Phase-2b、wave-6 对账） |
| `analysis/figures/v14_extension/` | 12 文件 / 2.2 MB | 被手稿 fig20–fig24 引用（虽在 `.gitignore` 内） |
| 19 个无入链 md | 约 150 KB | 含 `thm5_concentration_repair` 等理论笔记；标 ARCHIVED，不删 |

## 2 发现 D14：清单哈希与工作树差在换行符，不是数据损坏

**症状**：`reproduce_all.py --verify` 报 35/37 个规范 CSV `SHA-256 mismatch`。

**诊断（逐位复现，不是推断）**：

| 文件 | 工作树哈希 | 清单哈希 | LF→CRLF 后 |
|---|---|---|---|
| `v2_fixed/e01/...csv` | `93ae1bee…` | `97efc30d…` | **`97efc30d…` MATCH** |
| `v4/e11/e11_merged_powered.csv` | `a1094354…` | `3fe9f799…` | **`3fe9f799…` MATCH** |

- 清单生成于 `2026-08-06T11:21:30Z`，`git.dirty = true`，release id `q-research-10.1.0-audit-fixes`；
  它记录的是 **CRLF checkout** 的字节。
- 当前工作树是 **LF**（`core.autocrlf=false`，CSV 无 `text` 属性），所以逐位不同、内容相同。
- `git status` 干净、HEAD blob 与工作树一致（`93ae…`），说明不是本地误改。

**为什么 `--allow-crlf` 没接住**：脚本的 `CRLF_DRIFT` 判定要求 **`HEAD:<path>` 的 blob 哈希等于清单哈希**；
这里 blob 是 LF、清单是 CRLF，条件不成立，于是落到 `REAL_DRIFT`。也就是说，
`--allow-crlf` 只覆盖了"工作树 CRLF、清单 LF"的方向，漏了反方向。

**修复（不改数据、不改清单、不改冻结文件）**：

| 文件 | 改动 |
|---|---|
| `scripts/audit_frozen_bytes.py` | 新增 `eol_variant_sha256()`；原始哈希与 blob 都不匹配时，尝试另一换行约定，命中则判 `CRLF_DRIFT` |
| `scripts/reproduce_all.py` | 同一逻辑；命中时打印 `line-ending drift accepted (content identical)`，继续校验行数 |
| `tests/test_audit_eol_normalization.py` | 4 个回归：LF↔CRLF 双向命中；非换行字节改动仍失败；单行文件无变体 |

**修复后**：`audit_frozen_bytes.py` → `MATCH 2 + CRLF_DRIFT 35 + REAL_DRIFT 0`，`ok: true`；
`reproduce_all.py --verify` → **PASS**（manifest + structural 全过）。

**边界声明**：这不是"放宽校验"。只尝试**唯一另一种**换行约定，且仅当文件确实含换行；
任何内容改动仍然 fail-closed（测试第 3 例）。清单与数据一个字节都没改。

## 3 建议（下一版 release 时执行，不在本轮改）

1. 把 `release_manifest.json` 重钉为 **LF 哈希**（新 release id，旧文件保留），
   然后可以删掉 EOL 容忍逻辑，恢复严格逐位。
2. 在 `.gitattributes` 增加 `*.csv text eol=lf`，固定未来 checkout 的约定，避免复发。
3. 清单生成脚本增加 `git.dirty` 必须为 `false` 的断言——这次漂移的根因就是
   "从 dirty 工作树生成清单"。

## 4 验证

| 命令 | 结果 |
|---|---|
| `audit_frozen_bytes.py --manifest release/release_manifest.json --allow-crlf --dispositions …` | `ok: true`（2 MATCH + 35 CRLF_DRIFT） |
| `reproduce_all.py --verify` | **PASS**（数据完整 + 结构检查全过） |
| `pytest tests/test_audit_eol_normalization.py` | 4 passed |

---

## 2026-11-28 后续：已重钉为 LF 快照

本文 §3 的建议已执行，但采用**新版本快照**而非原地改旧清单：
`release/release_manifest_2026-11-28.json` 与
`release/prepaper_release_manifest_2026-11-28.json` 记录当前 LF 工作树，
旧文件字节不变。`reproduce_all` 与链校验已切换到新清单并恢复严格逐字节；
`audit_frozen_bytes --allow-crlf` 仅保留给旧清单审计。详见
`docs/review/2026-11-28_lf_manifest_repin.md`。
