# 运行时间审计（2026-11-28）

**范围**：平台单次运行上限、项目内写死的时间约束、432 个 Python 文件的静态扫描、
`e103` 全流程 profile、`pytest` 全量基准。
**结论先说**：`e103` 同条件 **84.8s → 31.6s（2.68x）**，四个输出 CSV 逐字节相同；
`pytest` **472s → 215s（2.19x）**。**接近但没到 1/3**，剩余瓶颈见 §6。

---

## 1 平台上限：文档承认存在，但没有数字

`Automation-Guide` 原文：

> 任务仅在设定的时间规则触发时执行，受任务频率、**最大执行时长**与系统并发控制限制。

- 全文没有给出秒数/分钟数；`automation_update` 的工具 schema 也没有 timeout 字段。
- 本机 `~/.workbuddy/app/app-config.json` 只有 `locale` 与 `disableAgentTeams`，无时长配置。
- 本地任务在本机客户端执行，**关机/退出客户端会中断**；云端任务不能访问本机文件，
  所以本项目只能走本地。

**处置**：无法给出确定上限。按 **单轮 ≤2 小时 + 每 30 分钟 checkpoint** 设计；
超时不是失败，下轮从 `.workbuddy/state/checkpoint.json` 续跑。

## 2 方法

| 手段 | 覆盖 |
|---|---|
| AST 扫描 | 432 个 `.py`（scripts 140 / experiments 85 / analysis / src / tests），找循环内 `read_csv`/`json.load`/`deepcopy`/`sleep`/`subprocess` |
| cProfile | `e103_span_law_exact.py` 全流程（351M 次调用） |
| 分阶段计时 | load / Part A-B / Part C / Part D / Part F |
| 同条件 A/B | 原版 vs 去重版 vs 6 workers，连续跑，避免热节流偏差 |
| pytest | 串行 vs `-n 4` vs `-n 8 --dist loadfile` |

## 3 实测结果

| 对象 | 原 | 新 | 倍数 | 正确性 |
|---|---|---|---|---|
| `e103` 全流程（同条件） | 84.8 s | **31.6 s**（6 workers） | **2.68x** | 4 个 CSV 逐字节相同 |
| `e103` 仅去重、串行 | 84.8 s | 56.5 s | 1.50x | 同上 |
| `pytest tests/ -q` | 472 s | **215 s**（`-n 8 --dist loadfile`） | **2.19x** | 同一组 metric-ledger 失败 |
| `e46` 2 源 / 4 workers | — | 15.1 s | 已并行 | 面板完整 |

> 热节流会让同一脚本在 26–39 s 之间波动；上表是**连续背靠背**测得，比率可信，绝对值仅作参考。

### e103 阶段占比（cProfile，总 180 s 含 profiler 开销）

| 阶段 | cumulative | 占比 |
|---|---|---|
| Part C `lookahead_depth` | 144.5 s | 80% |
| └ `iter_legal_actions` | 101.9 s | 57% |
| └ `exposable_pairs_complete` | 59.2 s | 33% |
| Part D | 13.4 s | 7% |
| Part A/B | 9.6 s | 5% |

## 4 热点与机制

1. **Part C 是唯一大头**。每个窗口对 `budget=2` 的中性前缀做 BFS；
   `neutral_actions` 会把**全部合法动作**（Quartz 1,474 条 + pair + exchange）生成一遍再筛
   `cost_delta == 0`。
2. **60.8% 的 level-2 节点是重复状态**（200 个窗口实测 2,293 节点 / 1,393 重复）。
   不同交换顺序到达同一状态，旧代码会重复展开。按 `state_hash` 去重后，串行即 1.50x。
3. `exposable_pairs_complete` 每次重建 `commutes` 闭包；cProfile 下 3,860 万次 `commutes`。
4. `e46` 已经是按 source 的多进程（默认 8），不是瓶颈。
5. 静态扫描没有发现循环内 `read_csv`/`deepcopy` 之类的低级问题；文献扫描里的 `sleep`
   是 arXiv 限速，属于正确行为。

## 5 已实现的改动

| 文件 | 改动 |
|---|---|
| `scripts/e103_span_law_exact.py` | `lookahead_depth` 按 `state_hash` 去重；L0 的 span 直接传给 L1/L2，不重算 |
| 同上 | Part C 加 `ProcessPoolExecutor`，默认 `min(6, os.cpu_count())`；chunk = `len/(workers*16)` |
| 同上 | Part D 仅在 ≥256 个残差项时并行（当前 106 项，并行反而更慢，已实测） |
| 同上 | 新增 `--workers`，1 = 串行 |

**验证**：
- `window_ladder.csv`、`ladder_summary.csv`、`residual_attribution.csv`、`source_ladder.csv`
  与原版**逐字节相同**；
- 脚本自带 9/9 self-checks 通过；
- `tests/test_span_criterion_d13.py` 4 passed。

**pytest-xdist**：已装入 `.venv`（3.8.0），但**未写入 `requirements-lock.txt`**。
它是可选的加速工具，缺了就退回串行，不影响证据。

## 6 为什么没到 1/3

| 限制 | 量化 |
|---|---|
| 物理核数 | 4 核 / 8 线程（i7-11370H，16 GB）；6 workers 时 Part C 只有 1.79x |
| 串行段 | load 2.9 s + A/B 4.3 s + Part D 6.6 s + 启动 4 s ≈ 18 s，不可并行压缩 |
| 动作对象构造 | 每个候选都建 `LandscapeAction` 并算 `post.state_hash`（SHA-256）；1,028/1,474 条规则是等长（delta=0），不能简单跳过 |
| 测试套件 | 有少量长测试拖尾，`-n 8` 仍有 3m35 下限 |

**要真正到 3x，只有两条路**：
1. 给 `neutral_actions` 写一个**不构造证书元数据**的 lean generator（跳过 SHA-256 与 binding），
   预计再省 15–25%，但会碰证书语义，风险和收益不成比例；
2. 换 8 核以上机器，4→8 workers 即可越过 3x，**不需要改代码**。

## 7 对定时任务的建议

1. 周轮基线：`pytest tests/ -q` 作为**权威门**（串行，8 分钟）；
   轮内快速迭代用 `pytest -q -n 8 --dist loadfile`（3m35）。
2. 新实验：独立 source/window 用 `ProcessPoolExecutor`，`workers = 物理核数`，
   chunk ≈ `总数/(workers*16)`；**小于 256 项的循环不要并行**（实测 Part D 并行后总时间 26→34 s）。
3. 单轮 ≤2 h，30 分钟 checkpoint；平台上限未公开，不要把"没超时"当保证。
4. 已知失败：`tests/test_metric_audit_ledger.py` 与 `test_verify_metric_audit_ledger.py`
   的 metric-ledger 断言失败**已于同日修复**（D15，见
   `2026-11-28_metric_registry_refresh.md`）：9 条证据哈希过期，指针值与状态均未变。

## 8 D17：per-cell timeout 把进程启动算进计算预算

**症状**：全量 `pytest tests/ -q` 跑完后，
`tests/test_e31_pyzx_large_semantic_audit.py::test_pyzx_proves_selected_large_cells_and_rejects_mutants`
失败，状态是 `PARTIAL_ZX_PROOFS_INCLUDE_INCONCLUSIVE_OR_TIMEOUT`；
单独跑同一测试 40–48 s **必定通过**。

**根因**：`analysis/e31_pyzx_large_semantic_audit._bounded_proof` 用
`process.join(timeout_seconds)` 计时，而 Windows 的 `spawn` 要在子进程里重新
import `pyzx` / `qiskit` / 本模块。全量套件把机器压满时，光启动就可能吃掉
30 s 的证明预算，于是**可证的单元被记成 TIMEOUT**，metric 7.25 从 PASS 掉成 PARTIAL。

**修复**（不改判据、不放大预算）：

1. 子进程入口先 `ready.set()`，再开始解析与 ZX 化简；
2. 父进程先 `ready.wait(startup_grace_seconds=120)`，**之后**才用 `join(timeout_seconds)` 计计算时间；
3. 新增状态 `STARTUP_TIMEOUT`（120 s 还起不来 = 环境故障），与 `TIMEOUT`（算不完）分开；
4. 结果里回报 `startup_seconds`，让耗时归因可见。

**回归断言**（`tests/test_e31_pyzx_large_semantic_audit.py`）：

- 0.001 s 预算 → 必须 `TIMEOUT`，**不得**是 `STARTUP_TIMEOUT`，且 `startup_seconds > 0`；
- 60 s 预算下同一电路 → `PROVED_EQUAL` / `decision=True`；
- 原 9 单元 + 1 变体断言保持不变（PASS 全证、变体不被证明相等）。

这是一次**测试稳定性缺陷**，不是数据或结论变化：审计算法与判据一字未改，
只是把"机器忙"从"证明失败"里分离出去。
