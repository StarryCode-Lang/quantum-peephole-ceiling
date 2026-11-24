# 遗留文档处置记录（2026-11-24）

## 被处置对象

`docs/review/legacy-2026-06-17/` 下两份**未被 git 跟踪**的文档：

| 文件 | 大小 | 日期 |
|---|---|---|
| `Q-research_写论文前完整待办清单.md` | 31 KB | 2026-06-17 |
| `Q-research_独立审查报告.md` | 24 KB | 2026-06-17 |

## 为什么判定为死文档

1. **路径指向旧机器**：两份文档的项目路径均为 `D:\Desktop\Q-research`，当前仓库在
   `C:/Users/Saturn/Desktop/Q-research`，且第 15 轮已迁到 C 盘。
2. **引用 6 个已不存在的文件**：`docs/PROJECT_COMPREHENSIVE_AUDIT.md`、
   `docs/OPTIMIZATION_SUMMARY.md`、`docs/CRITICAL_BUG_FIXES_LOG.md`、
   `docs/HIGH_CODE_FIXES_LOG.md`、`docs/06_manuscript/...`、`docs/01_theory/...`。
3. **状态早于认证时代**：文档写于 2026-06-17，早于 v12 认证搜索、E44 oracle、
   v14/v16 重钉与全部 26 轮 science-boost。其"8.5/10 投稿准备度"与当前
   `NOT_READY_FOR_PAPER` 判定直接冲突。
4. **零引用**：全仓库 grep 无任何文档引用这两份文件（按 basename 与路径两种方式检索）。

## 处置

- **未删除**，已移入 `.workbuddy/quarantine/2026-11-24/legacy-2026-06-17/`
  （`.workbuddy/` 在 `.gitignore` 内，不进入版本历史）。
- 确认无价值后可直接删除该隔离目录；本记录保留判定依据。
- **不进入** `docs/` 任何索引，避免后续轮次误读。

## 结论

这是本轮唯一被判定为"死"的文档。其余被怀疑为旧的文档（`wave1/4/5/6`、
`docs/analysis/archive/`、`science_boost/2026-10-*`）**均被正文或索引引用**，
删除会破坏引用链，因此保留并标为 ARCHIVED（见 `docs/DOCUMENT_MAP.md` §2）。
