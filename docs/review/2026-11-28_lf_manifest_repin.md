# LF manifest re-pin（2026-11-28）

**问题**：两份 release manifest 是在 CRLF checkout 上生成的，仓库工作树是 LF。
结果 35/37 个 canonical CSV 与 122/35,042 条 chain 路径只差换行符；
`reproduce_all` 与链校验要么误报失败，要么依赖 EOL 容忍才能通过。

**为什么不原地改旧清单**：`release/release_manifest.json` 被
`release/v14_metric_dispositions.json` 以 SHA-256 `3ac2fd0e…` 钉住，历史审计也引用了它。
原地重钉会打断 v14 的证据链。因此采用**新版本快照，旧文件字节不动**。

---

## 新清单

| 文件 | 大小 | SHA-256 | 内容 |
|---|---:|---|---|
| `release/release_manifest_2026-11-28.json` | 13,963 B | `abdaf64d…` | 37 个 canonical 数据集；35 条重算（2 条本来就是 LF） |
| `release/prepaper_release_manifest_2026-11-28.json` | 9,654,796 B | `883e466b…` | 35,043 条路径；142 条重算（122 EOL + 18 已登记漂移 + 2 条 D17 源码修复，含 requirements）+ 1 条新增（`requirements-lock.in`） |

两份新文件都带：

```json
"repinned": "2026-11-28",
"line_ending": "lf",
"supersedes": "release/<old>.json"
```

**生成确定性**：不再写入 wall-clock 时间戳。同一工作树连续运行两次，
两个清单的 SHA-256 完全相同（已实测），否则“重跑得到同一个快照”这句话就是假的。

**数据字节零改动**：只重算 manifest 里的哈希；`data/` 下没有任何文件被写。
0 个 missing。

**重钉之后又改了两个 review-grade 源码文件**（D17，见运行时间审计）：
`analysis/e31_pyzx_large_semantic_audit.py` 与 `tests/test_e31_pyzx_large_semantic_audit.py`。
它们绑定在 prepaper 清单里，所以快照在同一天又生成了一次，把这两个哈希一并收进来——
冻结的 E31 单元 CSV 与 metric 7.25 的 PASS 判定都没有变。同一 `SNAPSHOT_DATE`
下重复生成是幂等的，最终哈希以上表为准。

## `.gitattributes`

```gitattributes
data/**/*.csv  text eol=lf
data/**/*.json text eol=lf
data/**/*.jsonl text eol=lf
data/**/*.txt  text eol=lf

data/v14/e45_full_development/certificates.jsonl filter=lfs diff=lfs merge=lfs -text
data/v16/e45_full_development/certificates.jsonl filter=lfs diff=lfs merge=lfs -text
```

LFS 两行放在最后，`-text` 覆盖前面的 text 规则。加完后 `git status` 没有数据文件变更，
说明索引里本来就是 LF；规则只固定未来 checkout 的行为。

## 校验器切换

| 脚本 | 改动 |
|---|---|
| `scripts/reproduce_all.py` | 默认清单 → `release_manifest_2026-11-28.json`；**删除** EOL 变体接受，恢复严格逐字节 |
| `scripts/verify_release_chain_with_dispositions.py` | 默认清单 → `prepaper_release_manifest_2026-11-28.json`；**删除** `EOL_DRIFT` 分支与列表；0 漂移时 verdict 为 `PASS` |
| `scripts/audit_frozen_bytes.py` | 保留 `--allow-crlf` 与 EOL 变体，**仅供旧清单**审计；新清单严格走 raw hash |
| `tests/test_release_manifest.py` | 读新 release 清单 |

## 验证

```
reproduce_all --verify                          PASS
audit_frozen_bytes --manifest release_manifest_2026-11-28.json
                                                MATCH 37 / 0 drift
verify_release_chain_with_dispositions.py       35,043 MATCH / 0 drift / verdict=PASS
generator run twice                             byte-identical manifests
```

严格模式（不带 `--allow-crlf`、不带 dispositions）也通过，说明快照是真的按
工作树字节算的，不是靠容忍分支糊过去的。

旧清单 `release/release_manifest.json` 与 `release/prepaper_release_manifest.json`
**字节未改**，仍是 2026-08-06 的历史快照；v14 处置文件继续指向它们。

## 边界

- 这是**元数据重钉**，不是数据重生成；canonical CSV 与 v11 JSON 的内容未变。
- 新清单把 18 条已登记漂移（文档/脚本/依赖文件的后续编辑）也一并快照为当前状态；
  旧清单仍保留它们当时的历史哈希，可追溯。
- 以后若再改依赖或数据，应重跑 `scripts/generate_lf_manifests.py` 生成新日期快照，
  不要原地改已发布的清单。
