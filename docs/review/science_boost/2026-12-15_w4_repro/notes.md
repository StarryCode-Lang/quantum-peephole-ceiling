# 第 31 轮 W4：`T-10''` 证据封存到 `data/v20/`（复现与交付）

**日期**：2026-12-15（第 31 轮，W4 `w4-repro`）。
**任务**：carry-over **NA-1** —— 把第 30 轮的 `T-10'` 前提审计证据做 `data/vNN` 封存 +
独立 verifier + 重跑字节一致，使其从 **P0** 晋升 **P1**。
**只写**：`data/v20/`（新版本路径）、`docs/review/science_boost/2026-12-15_w4_repro/`。
**未触碰**：`data/` 下任何既有文件、`src/`、`release/`、`docs/manuscript/`、
`docs/review/science_boost/2026-12-07_w1_theory/`（第 30 轮快照原样保留）。
**CPU**：全程 **1 个 worker 进程**（驱动为单进程顺序执行，无 `ProcessPoolExecutor`）。

---

## 0. 结论

**7 条判据全部 PASS。** 晋升范围限定为：**全量枚举层 + `L ≤ 4` 认证层 + 543 条构造/适用域层**。
**`L = 5` 认证层（第 30 轮 160 条违例中的 142 条）本轮未在 v20 重认证，仍为 P0。**

复现等级：仅达 **③ 从原始输入重跑算法**（本机同环境）。
**④ 异机执行、⑤ 独立团队复现均未达成**（外部阻塞仍在 owner 手里）。

---

## 1. 封存产物

| 路径 | 内容 |
|---|---|
| `data/v20/e123_t10prime_premise_audit/` | 三件套 + 其余原始行 + `MANIFEST.json` + `driver_v20.py` + `verifier_v20.py` + `logs/` |
| `data/v20/e123_t10prime_premise_audit_repro_b/` | 第二次运行（**独立输出目录**），只含产物与 `logs/` |

三件套（判据 1 的比对对象）= `protocol.json`（预注册）/ `premise_audit.csv`（原始行）/
`summary.json`（确定性聚合）。

### 两次运行的 sha256 对照表

| 文件 | run A | run B | 相同 |
|---|---|---|---|
| `protocol.json` | `48d03746de460bc0adde7786472d0c3c5199c29a621dfb047124adecb6a8afaa` | 同左 | ✅ |
| `premise_audit.csv` | `7bfda096352e24fc2ba3e29d1591dce8dcbe155f6a35e81d5e4097e358061af7` | 同左 | ✅ |
| `summary.json` | `0856061d5c4b8b3249c2b618a889ed553382bff92f4f08a5f8b8a9e82c15c42a` | 同左 | ✅ |
| `premise_enumeration.csv` | `fd2d6cb4dbfd34a799987dba9a1e0a6399599688f65021b2ffef4caa2cfd25d5` | 同左 | ✅ |
| `negative_probe.csv` | `36d6f15e5b592b45778b12ee8f6621eb215170f0552cfae1a2658d68253a6a13` | 同左 | ✅ |
| `applicability_domain.csv` | `41089389cd4a0b2fa1e4fc78cfc4f494bcb6013d6895f0378345669b83240ed7` | 同左 | ✅ |
| `construction_check.csv` | `8a26de9410313360e949b3197ec2ed92b167debe592fef40f465e4efc37e176c` | 同左 | ✅ |
| `certify_selection.json` | `7459443dc03787b550e48515bd4565d095d11459ffc9c1ad40d3f3f8ea687fb1` | 同左 | ✅ |

**8/8 逐字节相同**（`checks.json`）。墙钟时间**只写在 `logs/`**，未进入任何 artefact。

---

## 2. 判据逐条

| # | 判据 | 结果 | 证据 |
|---|---|---|---|
| 1 | 三件套两次运行 sha256 完全相同 | **PASS** | 上表；`checks.json` |
| 2 | 独立 verifier exit 0 | **PASS** | `verifier_run_a.log` exit 0；`verifier_run_b.log` exit 0 |
| 3 | 被破坏的输入必须触发失败 | **PASS** | `verifier_corrupt.log` **exit 1** |
| 4 | 每个驱动用独立输出目录 | **PASS** | run A / run B 各自目录；verifier 只读不写被测目录 |
| 5 | `MANIFEST.json` 生成跳过目录 | **PASS** | 驱动用 `path.is_file()`；verifier 复算文件集合与哈希 |
| 6 | 补齐 `isolated` / `states_seen` / `expanded` / `pruned` / `exactness_status` | **PASS** | `premise_audit.csv` 与 `negative_probe.csv` 表头；verifier 逐行非空检查 |
| 7 | `time_budget_seconds` 不破坏确定性 | **PASS** | 驱动 `TIME_BUDGET_SECONDS = None`，只保留 `state_budget=200_000`；`protocol.json` 登记为 `null`；verifier 强制检查 |

### 破坏输入测试（判据 3 的具体做法）

为了让失败**只能**由独立重算发现（而不是被哈希挡下），测试在副本目录里
① 把 `premise_audit.csv` 第 0 行的 `oracle_matrix_contiguous` 加 1，
② **同时重算并回写 `MANIFEST.json` 里该文件的 sha256**。
verifier 仍以 **exit 1** 失败，报错
`I0000: oracle_matrix_contiguous 3 != 2` —— 即它用自己的 numpy 酉矩阵 + 层序前沿
置换搜索重算出了 2。

---

## 3. 独立 verifier 的独立性

`data/v20/e123_t10prime_premise_audit/verifier_v20.py`：

* **不 import** `driver_v20.py`、**不 import** `scripts/e110_gap_sum_probe.py`；
* **完全不碰** `src.optimisation.certified_landscape`（不用 `iter_legal_actions`、
  `_exchange_actions`，也不用 `_commutes`）；
* 门酉矩阵用 **纯 numpy**（`np.kron` 嵌入 + `cx` 置换矩阵）自建，**不用 qiskit `Operator`**；
* 交换可达性用**层序前沿集合**（level-set）重算，不用被测驱动的 deque BFS。

它独立重算并比对：全部 8,826 行枚举（19 列）、81 个认证实例的选取与顺序、
每个实例的 `oracle_matrix_reachable` / `oracle_matrix_contiguous` /
`oracle_matrix_min_swaps` / `h_prime`、`summary.json` 的全部聚合计数、
`MANIFEST.json` 的文件集合与哈希。

**明确不重算**（仅做内部一致性检查）：`premise_engine`、`status_*`、`depth_*`、
`states_seen`、`expanded`、`pruned`、`isolated`、`root_*`、`exactness_status`
—— 这些只能由冻结引擎产出。这是 verifier 的**已知边界**，不是遗漏。

---

## 4. v20 证据内容（与第 30 轮口径一致）

| 层 | v20 结果 |
|---|---|
| 枚举（全量，210 规则） | 8,826 放置 · `premise_ok` 4,669 · 引擎/矩阵不一致 **0** · 假设成立且外侧被挡 **1,635**（200/210 规则）· `BOTH_BLOCKED` 454 / `SHORTER_SIDE_BLOCKED` 59 / `LONGER_SIDE_BLOCKED` 1,122 · 解析预测违例 513（171 规则） |
| 引擎认证（`L ≤ 4` 全集，81 实例） | **`PREMISE_OK_BOUND_VIOLATED` 18**（全部 L=4、全部 `BOTH_BLOCKED`、全部 `isolated`、全部 `depth = ∞`）· `HOLDS` 63 · `TRUNCATED` 0 · oracle/引擎可达性 **81/81 一致** |
| 负对照 | **81/81 `CONTROL_BOUND_RESTORED`**（换成全新辅助位 `h` 后 `depth ≤ H'` 全部恢复） |
| 适用域 | 543/543 落在强条件 S 下 |
| `T-10''-C` 构造 | 543/543 交换数恰为 `Σ g_k·min(k,L−k)`，全部合法、连续、门序保持，独立 BFS 最少交换数 543/543 相等 |

**与第 30 轮的一致性**：枚举层全部数字与 `2026-12-07_w1_theory/summary.json` 逐项相同；
`L=4` 违例数 18 与第 30 轮登记的「L=4 18」相同；
`construction_check.csv` 与 HEAD `f861d8f75` 版本**逐行完全相同**（543/543
`strong_condition_ok = 1`）—— 引用规则已遵守，未引用 `ac7166e02` 那一版。

---

## 5. 复现等级（不得混称）

| 等级 | 本轮状态 |
|---|---|
| ① 哈希核对 | ✅ 达成（`MANIFEST.json` + 两次运行对照） |
| ② 从结果表重聚合 | ✅ 达成（verifier 从 CSV 重算 `summary.json` 全部计数） |
| ③ **从原始输入重跑算法** | ✅ **达成**（驱动从冻结规则库 + 两份 instances.csv 全量重跑，两次字节一致） |
| ④ 异机执行 | ❌ **未达成**（外部阻塞） |
| ⑤ 独立团队复现 | ❌ **未达成**（外部阻塞） |

本轮最多只能声称 **③**。

---

## 6. 欠缺项（如实登记）

1. **`L = 5` 认证层未在 v20 重认证**。第 30 轮 160 条违例中 142 条在 L=5，
   本轮因单 worker CPU 预算只封存了 `L ≤ 4` 全集（81 实例）。L=5 仍为 P0。
2. **④ 异机 / ⑤ 独立团队** 未达成。
3. verifier 不重算冻结引擎列（见 §3），因此 `premise_engine` 与 `status_*`
   仍依赖被测驱动；这是判据 2 的实现边界。
4. 第 30 轮遗留的 `TRUNCATED` 19 条（全部 L=5）不在 v20 覆盖范围内，
   它们**只低估**违例数，不影响结论方向。
5. 已知保守性（沿用第 30 轮 W6b）：引擎 `_commutes` 对 `rz` 是 angle-blind 的，
   引擎可达集是语义可达集的真子集；本轮「不可闭合」结论由**矩阵 oracle**给出。

---

## 7. 可执行复核命令

```bash
cd C:/Users/Saturn/Desktop/Q-research

# 1) 重跑封存驱动（两次必须写不同目录）
.venv/Scripts/python.exe -u data/v20/e123_t10prime_premise_audit/driver_v20.py \
  --out data/v20/e123_t10prime_premise_audit
.venv/Scripts/python.exe -u data/v20/e123_t10prime_premise_audit/driver_v20.py \
  --out data/v20/e123_t10prime_premise_audit_repro_b

# 2) 独立 verifier（期望 exit 0）
.venv/Scripts/python.exe -u data/v20/e123_t10prime_premise_audit/verifier_v20.py \
  --dir data/v20/e123_t10prime_premise_audit

# 3) 字节一致 + verifier + 破坏输入测试（重写 checks.json 与三个 log）
.venv/Scripts/python.exe -u docs/review/science_boost/2026-12-15_w4_repro/run_checks.py
```

### 本轮实际退出码

| 命令 | 退出码 |
|---|---|
| `driver_v20.py --out .../e123_t10prime_premise_audit`（run A） | **0**（`logs/run_a.log`：`EXIT_A=0`，自检 15/15） |
| `driver_v20.py --out .../e123_t10prime_premise_audit_repro_b`（run B） | **0**（`logs/run_b.log`：`EXIT_B=0`，自检 15/15） |
| `verifier_v20.py --dir <run A>` | **0** |
| `verifier_v20.py --dir <run B>` | **0** |
| `verifier_v20.py --dir <_corrupt_input>` | **1**（负对照，预期非零） |

### 输入哈希（写入 `summary.json.inputs`）

| 输入 | sha256 |
|---|---|
| `data/v13/e43_quartz_rule_import/generation_a/rule_library.json` | `fe9876de0d9b75afc458bbdcf806bdc797da0369ac5cd595cb4bf7a0232f3295` |
| `docs/review/science_boost/2026-12-01_w1_theory/instances.csv` | `324b629a0c5fb791de6076851894ca526a56889d719dfed040c5f5328b8d28ae` |
| `docs/review/science_boost/2026-12-03_w1_theory/instances.csv` | `a4df0d7cc23cbb4fe4d6b414912de7417841f0ae339e117d1de6f651aab24a3b` |
| `scripts/e110_gap_sum_probe.py` | `b894152755888ce9ce49853fd8e95e68aa251533a3ff4c1fc945d6cd191f2829` |

---

## 8. 版本关系

`data/v20/e123_t10prime_premise_audit/` **supersedes**（在 `L ≤ 4` 认证层与封存层上）
第 30 轮的 `docs/review/science_boost/2026-12-07_w1_theory/` 与
`scripts/e123_t10prime_premise_audit.py`。旧快照**原样保留、未被原地重跑**。
修正了第 30 轮登记的三项缺陷：W6b A3（共享输出目录 → 每次运行独立目录）、
`MANIFEST` 对目录调 `sha256_file` 的 `PermissionError`、
`time_budget_seconds=60.0` 破坏声明的确定性。
