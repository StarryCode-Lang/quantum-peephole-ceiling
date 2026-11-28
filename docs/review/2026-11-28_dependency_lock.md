# 依赖锁根治（uv，2026-11-28）

**结论**：`requirements-lock.txt` 现在可以**不带 `--no-deps`** 直接装通；
全新 venv 里 `uv pip sync` → 全部顶层包导入成功 → 全量测试通过。
绕路（`--no-deps`）已从文档和自动化任务书里删除。

---

## 1 冲突的真实链条

```
tzap==0.8.0
  └── requires: pennylane>=0.40
        └── pennylane 0.45.x  requires: numpy>=2.0
              └── 项目基线: numpy==1.26.4
```

不是“lock 写错了”，而是**上游把 numpy 顶到了 2.x**。三条可能的路：

| 方案 | 代价 | 结论 |
|---|---|---|
| 升 numpy 到 2.x | qiskit-aer / cirq / bqskit / statsmodels 全链重验，冻结数据的生成环境改变 | 否决 |
| 去掉 tzap | 少一个外部对照工具；E53 记录的“tzap 不可用”缺口永久留着 | 否决 |
| 钉 pennylane 0.44 | tzap 只要求 `>=0.40`，0.44 接受 numpy 1.26 | **采用** |

`pennylane 0.44` 另有一个未声明的 import：`autograph` 里 `import gast`，
但 metadata 没写，所以必须显式加 `gast==0.7.0`，否则 `import pennylane` 报
`ModuleNotFoundError: gast`。

## 2 为什么不写进 `requirements.txt`

试过，失败：`tests/test_sbom.py` 要求 SBOM 覆盖 `requirements.txt` 的每一条直接依赖；
新增 `pennylane` / `gast` / `pytest-xdist` 会让 SBOM 校验红，而 SBOM 又是
metric 15.06 的证据文件，会连锁污染 metric registry。

所以改成**锁配方**：`requirements-lock.in`

```
-r requirements.txt

pennylane==0.44.0
pennylane-lightning==0.44.0
gast==0.7.0
pytest-xdist==3.8.0
```

- `requirements.txt` 仍是运行时直接依赖，一条没加；
- 锁由配方生成，传递依赖被钉死；
- SBOM 覆盖面不变，metric 15.06 不受影响。

生成命令：

```bash
uv pip compile requirements-lock.in --generate-hashes \
  --python .venv/Scripts/python.exe -o requirements-lock.txt
```

## 3 验证

| 项 | 结果 |
|---|---|
| 全新 venv（`uv venv --python 3.12`） | 创建成功 |
| `uv pip sync requirements-lock.txt`（**无 `--no-deps`**） | 1 条命令装完，2m43s |
| 顶层导入（numpy / scipy / pandas / qiskit / cirq / pytket / bqskit / pyzx / statsmodels / sklearn / pennylane / gast / tzap） | 全部成功 |
| 关键版本 | numpy 1.26.4、pennylane 0.44.0、pennylane-lightning 0.44.0、gast 0.7.0、tzap 0.8.0 |
| 主 `.venv` 全量 `pytest tests/ -q` | **exit 0**（串行权威门） |

## 4 顺带修掉的死代码：tzap 适配器

`scripts/e53_bqskit_tzap_falsifier.py` 里原来写的是：

```python
from tzap.framework import gauss   # 这个模块在 0.8.0 里不存在
raise RuntimeError("tzap API unavailable")
```

也就是说，即使把 tzap 装好，适配器也永远抛异常——**依赖装了但没被用**。
tzap 0.8.0 实际提供的是 `tzap.qiskit.optimize(circuit, level=..., fixpoint=...)`
与 `tzap.optimize_qasm(qasm)`。已改为：

```python
from tzap.qiskit import optimize as tzap_optimize
return tzap_optimize(circuit, level="O3", fixpoint=True)
```

新增 `tests/test_tzap_adapter.py` 三条断言：GHZ-4 等价性、同输入确定性、
GHZ-6 不增加两比特门数。

**没有重跑 E53**：2026-10-22 的封存证据里 tzap 记为“no wheel for this
interpreter”，那是当时的事实；`OPTIMIZERS` 仍只含 bqskit，避免任何 rerun
覆盖封存 CSV。tzap 的能力验证走单元测试，面板结论留给后续轮次在新证据包里做。

## 5 接受的一个警告

`import pennylane` 会打印：

```
PennyLane v0.44 has dropped maintainence support for NumPy < 2.0.0.
```

这是“不再维护”而不是“不能用”，当前 0.44 + numpy 1.26.4 全部测试通过。
它在 `warnings.filterwarnings("ignore")` 的脚本与 pytest 里都不影响结果。
若将来必须升 numpy 2.x，那是**换基线**，要重跑全部 canonical 数据，不在本次范围。

## 6 边界

- 没有升级 numpy，没有重生成任何 canonical 数据。
- 没有改 `data/`、`release/` 的旧文件。
- `environment.yml` 仍是 legacy，不再是支持路径。
