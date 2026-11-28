# 指标 registry 刷新（D15）与发布链 EOL 容忍（D16）

**日期**：2026-11-28
**范围**：`docs/review/metric_evidence_registry_2026-08-26.json` 及其三个派生文件；
`scripts/verify_release_chain_with_dispositions.py`。
`data/`、`release/`、`docs/manuscript/` 的既有文件零改动。

---

## D15：9 条证据引用钉了过期的审计哈希

**症状**：`pytest tests/test_metric_audit_ledger.py` 报
`registry stores a stale assessment: 3.12`，全量套件因此 3 条失败。

**根因**：`release/prepaper_retrospective_binding_audit.json` 在 2026-08-31 被三次审计
（`0774a12a7`、`2bfd265ee`、`4bf8baa7f`）追加绑定了更多指标，文件哈希从
`5539659406…` 变为 `16af00a857…`；registry 仍停在 2026-08-26 的版本。
受影响的 9 条引用：

`3.12`、`4.30`、`13.13`、`13.14`、`16.15`、`16.16`、`16.18`、`16.23`、`18.07`。

**关键判定**：这 9 条引用的 **JSON pointer 值全部仍等于期望字符串**
（例如 `3.12` 的 `/metric_dispositions/3.12`）。也就是说，证据内容没变，
只有“文件哈希”这一层过期。因此**没有任何状态需要升降级**。

**修法（外科式，不重建）**：
1. 只改这 9 个 `sha256` 字段，不碰其他任何键；
2. 保留 `created_utc = 2026-09-08T06:52:14.175994+00:00`，不伪造新创建时间；
3. 对比 `git show HEAD:` 与刷新后的文件：**diff 恰好 9 行**，全部是哈希；
4. 用刷新后的 registry 重建三个派生文件：
   - `metric_audit_ledger_2026-08-24.csv`
   - `metric_audit_summary_2026-08-24.json`
   - `metric_audit_resolution_2026-08-24.md`

**结果**：592 行；`PASS 190 / PARTIAL 343 / FAIL 18 / NA 31 / EXTERNAL 10`，
与 2026-10-26 的刷新完全一致。**没有一条指标被升级。**

**漂移登记**：4 个文件在 `release_drift_register.json` 中的条目已更新
`observed_sha256` / `observed_bytes` / `last_observed`，旧值进 `drift_history`
（`superseded_on: 2026-11-28`），并写明根因。已登记漂移数仍为 18。

---

## D16：链校验器把 122 个 EOL 差异报成未登记漂移

**症状**：`verify_release_chain_with_dispositions.py` 输出
`DRIFT_UNREGISTERED: 122`，verdict `FAIL`。

**根因**：manifest 在 CRLF checkout 上生成，当前工作树是 LF。
受影响的是 `data/v11/e32_telemetry/cells/*.json`（120 个）与
`data/v10/prepaper/audit/workspace_{directory,file}_inventory.csv`（2 个）。
以 `e32-01f24f79…json` 为例：工作树 `ecb02cde…`，LF→CRLF 后
`9d3ae20d…`，与 manifest 期望一致；`HEAD` blob 与工作树原始字节相同，
说明不是本地误改。

**修法**：与 `audit_frozen_bytes.py` 的 D14 修复同构：
- 新增 `eol_variant_sha256()`，只尝试**另一种**换行约定；
- 命中的条目标 `EOL_DRIFT`，不计入 `failures`；
- 报告新增 `eol_drift` 列表；note 写明“内容归一化后一致，不等于 manifest 正确”。

**结果**：

```
35,042 = 34,902 MATCH + 18 KNOWN_DRIFT_ACCEPTED + 122 EOL_DRIFT
verdict = PASS_WITH_ACCEPTED_DRIFT
```

任何非换行字节改动仍然 fail-closed。

---

## 附带修复：手稿的 4 处悬空引用

`manuscript.md` 有 4 处引用 `docs/manuscript/evidence_integration_map.md`，但该文件全仓库不存在。
本轮用冻结 manifest 与 receipt **生成**了这份地图（155 行）：

- L0：37 个 canonical 数据集 / 96,289 行，逐条列出 file、rows、schema、sha256；
- L1：v9 非 canonical 重跑证据及其处置；
- L2：v11 的 34,545 条绑定路径与 E31–E37 包；
- L3：v12–v16 全部 18 个 receipt 的 status 与哈希；v14/v15/v16 verdict；
- 主张边界：horizon/library 相对性、93/34/1 三层、E46 双分层、外部三门。

**只新增文件，未改手稿正文**。地图里的哈希全部从 manifest / receipt 现算，没有手写数字。

---

## 验证

| 项 | 结果 |
|---|---|
| `pytest tests/test_metric_audit_ledger.py tests/test_verify_metric_audit_ledger.py` | **10 passed** |
| `pytest tests/ -q`（全量，串行） | **exit 0**，8m06s |
| `reproduce_all.py --verify` | **PASS** |
| `verify_release_chain_with_dispositions.py` | `PASS_WITH_ACCEPTED_DRIFT`，0 未登记 |
| `audit_frozen_bytes.py --allow-crlf --dispositions …` | `ok: true`（2 MATCH + 35 CRLF_DRIFT） |
| registry 行数/状态 | 592 行，状态分布不变 |
| 冻结数据 | `data/`、`release/` 既有文件零改动 |

## 边界声明

- 这是一次**哈希刷新**，不是重新评估：没有指标从 PARTIAL 变 PASS，也没有从 PASS 降级。
- `EOL_DRIFT` 是内容等价的判定，不代表 manifest 已经正确；下次 release 重钉时
  应把 manifest 改成 LF 哈希，并加 `.gitattributes` 固定换行约定。
- 旧 registry 的 `created_utc` 保留；没有用当前时间冒充“新证据”。

---

## 2026-11-28 后续：D16 已由 LF 重钉根治

本文写作时链校验用 `EOL_DRIFT` 容忍 122 个差异。同日已发新清单快照
`release/prepaper_release_manifest_2026-11-28.json`，链校验切换后
**35,042 条全部 MATCH、0 漂移、verdict=PASS**；`EOL_DRIFT` 分支已移除。
旧清单与本文的 122 条记录保留为历史证据。详见
`docs/review/2026-11-28_lf_manifest_repin.md`。
