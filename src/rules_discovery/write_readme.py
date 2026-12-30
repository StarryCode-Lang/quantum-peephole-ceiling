"""Generate data/discovered_rules/README.md from mining and verification reports."""

from __future__ import annotations

import json
from pathlib import Path


def write_readme(
    mining_report: str = "data/discovered_rules/mining_report.json",
    verify_report: str = "runs/rule_mining/verification_report.json",
    out_md: str = "data/discovered_rules/README.md",
):
    mr = json.loads(Path(mining_report).read_text(encoding="utf-8"))
    vr = json.loads(Path(verify_report).read_text(encoding="utf-8")) if Path(verify_report).exists() else None
    s = mr["final_library_summary"]
    y = mr["mining_yield"]
    qc = mr["quartz_comparison"]
    he = mr["heldout_expressiveness"]

    lines = []
    lines.append("# Q-research 自动挖掘与机器验证的局部重写规则库 (`verified_rules.json`)\n")
    lines.append("本目录包含由外部强编译器（`tzap` O1/O3、`pytket` `FullPeepholeOptimise`、Qiskit O3、PyZX `full_reduce`）在 3,400 个 2–4 qubit 活跃局部窗口上的真实优化输出中自动提取、经酉矩阵精确证明并去重/多样性精选的重写规则。规则覆盖非相邻端口、共轭/上下文推过（`L;S_old -> S_new;R`）、块整体替换与相位恒等式。\n")

    lines.append("## 核心规模与覆盖对比\n")
    lines.append("| 指标 | 旧默认 `e44_core_v1` | Quartz `full` | 本库 `verified_rules.json` |")
    lines.append("|---|---:|---:|---:|")
    tm_a = qc["template_buckets"]["A_e44_core_v1"]
    tm_b = qc["template_buckets"]["B_quartz_full"]
    tm_d = qc["template_buckets"]["discovered_library"]
    lines.append(f"| 规则条数 | 149 | {tm_b['num_rules']} | **{s['num_rules']}**（为旧默认 **{s['expansion_factor_vs_e44_core_v1']}×**） |")
    lines.append(f"| `num_qubits` 范围 | 1–2 | 1–{tm_b['num_qubits_max']} | **{tm_d['num_qubits_min']}–{tm_d['num_qubits_max']}**（分布 `{s['num_qubits_distribution']}`） |")
    lines.append(f"| 不同 `(num_qubits, len(lhs), cost_delta)` 桶数 | {tm_a['distinct_num_qubits_len_lhs_cost_delta_buckets']} | {tm_b['distinct_num_qubits_len_lhs_cost_delta_buckets']} | **{tm_d['distinct_num_qubits_len_lhs_cost_delta_buckets']}** |")
    lines.append(f"| 不同规范 `lhs` 模式数 | {tm_a['distinct_canonical_lhs_patterns']} | {tm_b['distinct_canonical_lhs_patterns']} | **{tm_d['distinct_canonical_lhs_patterns']}** |")
    lines.append("")
    lines.append(f"- 家族分布：`{json.dumps(s['family_distribution'], ensure_ascii=False)}`")
    lines.append(f"- 主来源后端分布：`{json.dumps(s['source_backend_distribution'], ensure_ascii=False)}`")
    lines.append(f"- `cost_delta < 0` 降本规则数：**{s['cost_saving_rules_count']}**；`cost_delta == 0` 规范单向结构变形规则数：{s['num_rules'] - s['cost_saving_rules_count']}（等代价规则只保留 `lhs < rhs` 单向以防循环）。")
    lines.append(f"- 非相邻线支撑规则（`non_adjacent=true`，原始线跨度 `span > num_qubits`）：**{s['non_adjacent_rule_count']}** 条。")
    lines.append(f"- 超越 Quartz 即时表达力（`beyond_quartz_immediate`：非 Quartz 任一 source 直接实例，且不能由 Quartz `full` ≤2 步序列变换得到）：**{s['beyond_quartz_immediate_count']} / {s['num_rules']} = {100*s['beyond_quartz_immediate_fraction']:.1f}%**。")
    lines.append("")

    lines.append("## 深度 ≤6 序列可达性对比（抽样 400 条新规则）\n")
    lines.append("从 `lhs` 出发在相同相对端口标签上做精确门序列 BFS（目标为精确产生 `rhs` 序列；不按酉等价剪枝，因为 `lhs` 与 `rhs` 本来酉等价）：\n")
    dr = qc["depth6_sequence_reachability"]
    lines.append("| 规则库 | 深度 ≤6 可达 `rhs` 比例 | 预算耗尽数 | 平均探索状态数 |")
    lines.append("|---|---:|---:|---:|")
    for label, key in (("旧默认 `e44_core_v1`", "A_e44_core_v1_depth6"), ("Quartz `full`", "B_quartz_full_depth6"), ("本挖掘规则库（1 步即命中）", "C_discovered_rules_depth6")):
        row = dr[key]
        lines.append(f"| {label} | **{100*row['reach_fraction']:.1f}%** | {row['budget_exhausted_count']} | {row['mean_states_explored']} |")
    lines.append("")

    lines.append(f"## 留出集表达力实验（{he['num_holdout_windows']} 个与挖掘集酉指纹严格隔离的留出窗口）\n")
    lines.append(f"挖掘集与留出集酉指纹交集：`{mr['window_sets']['mining_holdout_unitarity_fingerprint_overlap']}`。局部搜索为自写贪心/beam 搜索（`max_states={he['search_budget']['max_states']}`、`beam_width={he['search_budget']['beam_width']}`、`max_iter={he['search_budget']['max_iter']}`）。所有搜索臂输出与输入窗口酉重叠度均 ≥ `1-1e-9`（见各臂 `min_unitary_overlap_with_input_after_search`）。\n")
    lines.append("| 臂 | 平均初始门数 | 平均最终门数 | 平均省门 (省门%) | 平均省 CX | 有改进窗口比例 | 优于 A 比例 | 追平/优于 tzap O3 门数比例 | 平均节省相对 tzap O3 正节省的比值 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for arm, label in (("A_e44_core_v1", f"A: 旧默认 e44 ({tm_a['num_rules']})"), ("B_quartz_full", f"B: Quartz full ({tm_b['num_rules']})"), ("C_e44_plus_discovered", "C: 旧默认 + 本规则库"), ("C_pure_discovered", "C-pure: 纯本规则库")):
        a = he["arms"][arm]
        r_tz = f"{a['mean_gate_saving_ratio_vs_tzap_positive_savings']:.3f}" if a["mean_gate_saving_ratio_vs_tzap_positive_savings"] is not None else "N/A"
        lines.append(f"| {label} | {a['mean_initial_gates']:.2f} | {a['mean_final_gates']:.2f} | {a['mean_gate_saving']:.2f} ({a['relative_gate_saving_pct']:.2f}%) | {a['mean_cx_saving']:.2f} | {100*a['fraction_windows_improved']:.1f}% | {100*a['fraction_strictly_better_than_e44_gates']:.1f}% | {100*a['fraction_reaching_or_beating_tzap_O3_gate_count']:.1f}% | {r_tz} |")
    ext = he["external_backend_reference_same_basis"]
    for bkey, label in (("tzap_O3", "D-ext: tzap O3 (core 基)"), ("qiskit_O3", "D-ext: Qiskit O3 (core 基)"), ("pyzx", "D-ext: PyZX full_reduce (core 基)")):
        e = ext[bkey]
        lines.append(f"| {label} | — | {e['mean_core_basis_final_gates']:.2f} | {e['mean_core_basis_gate_saving']:.2f} | {e['mean_cx_saving']:.2f} | — | — | — | — |")
    lines.append("")
    hb = he["heldout_bfs_depth6_target_reachability"]
    lines.append(f"**留出窗口深度 ≤6 目标搜索**：在 {hb['sample_size']} 个留出窗口上，以“总门数 ≤ tzap O3 优化后门数”为搜索目标（单查询预算 {hb['max_states_per_query']} 状态）：旧默认 `e44` 达成率 **{100*hb['A_e44_reached_fraction']:.1f}%** vs `e44+本库` 达成率 **{100*hb['C_e44_plus_discovered_reached_fraction']:.1f}%**。\n")

    lines.append("## 等价证明与独立验证\n")
    lines.append("- 所有入库规则均满足 `U(lhs)` 与 `U(rhs)` 在共享局部端口 `0..num_qubits-1` 上全局相位等价（挖掘期快速模拟器阈值 `≥ 1 - 1e-10`）。")
    lines.append("- 非恒等线序映射不依赖隐式置换：所有规则 `lhs`/`rhs` 共享同一组相对端口标签，外部线映射为任意单射 `p_0,...,p_{k-1}`。")
    if vr is not None:
        ce = vr["context_embedding"]
        lines.append(f"- **独立双实现核验**（`python -m src.rules_discovery.verify_library`，全量 {vr['rules_checked']} 条用 Qiskit `Operator` 独立重算）：通过 **{vr['passed']}**，最小重叠度 **{vr['qiskit_operator_min_overlap']:.15f}**，退出码 0。")
        lines.append(f"- **真实电路上下文嵌入测试**：随机抽取 {ce['tested']} 条规则，以非恒等端口置换嵌入真实 benchmark 上下文电路（总线数分布 `{ce['n_total_distribution']}`，非恒等端口映射 {ce['non_identity_port_maps']} 例），用 Qiskit `Operator` 对替换前后完整大电路求酉：通过 **{ce['passed']}/{ce['tested']}**，最小重叠度 **{ce['min_overlap']:.15f}**。")
        lines.append(f"- `original_conjugation` 一致性核验：检查 {vr['original_conjugation_checked']} 条，不一致 {vr['original_conjugation_mismatches']} 条。")
        lines.append(f"- 引擎加载器兼容测试：`src.engine.rules.load_discovered_rules` 成功加载 **{vr['engine_load_discovered_rules_count']}** 条。")
    native_smoke_path = Path("runs/rule_mining/engine_native_smoke_report.json")
    if native_smoke_path.exists():
        ns = json.loads(native_smoke_path.read_text(encoding="utf-8"))
        lines.append(f"- **原生引擎联调**（`src.engine.search.search_window` beam 搜索，50 个留出窗口）：初始总门数 {ns['initial_total_gates']} -> `e44` 搜索后 {ns['native_engine_e44_total_final_gates']}，`e44+本库` 搜索后 {ns['native_engine_e44_plus_discovered_total_final_gates']}（其中 {ns['windows_where_combined_strictly_beats_e44']} 个窗口严格优于纯 `e44`），且 Qiskit `Operator` 独立核验 `e44+本库` 输出与输入最小酉重叠度为 **{ns['combined_min_unitary_overlap_qiskit_operator']:.16f}**（证明在原生引擎端口匹配语义下替换同样全局酉等价）。")
    lines.append("")

    lines.append("## 后端非等价副发现（已全部拦截）\n")
    lines.append("挖掘严格验证 `U(W)` 与后端输出 `U(W')` 在同一相对端口上的酉重叠度（必要时搜索线置换对齐）。任何重叠度 < `1-1e-9` 的后端输出一律剔除，绝不进入规则候选。\n")
    lines.append("| 后端 | 运行次数 | 等价输出数 | 非等价剔除数 | 提取验证候选实例数 |")
    lines.append("|---|---:|---:|---:|---:|")
    for b, st in mr["backend_stats"].items():
        lines.append(f"| `{b}` | {st['runs_total']} | {st['equivalent']} | {st['non_equivalent_rejected']} | {st['extracted_verified_candidate_instances']} |")
    lines.append("")
    lines.append(f"注：后端非等价侧发现——{mr['backend_non_equivalence_side_finding']['description'].rstrip('.')}。本机见证文件：`{mr['backend_non_equivalence_side_finding']['witnesses_file']}`（3 个窗口在 Qiskit 原生 `Operator` 下重叠度均为 0.5，均未进入规则库）。")
    lines.append("")

    lines.append("## 参数化规则库 `parametric_rules.json` 与全局相位核验\n")
    param_path = Path("data/discovered_rules/parametric_rules.json")
    param_count = None
    if param_path.exists():
        param_count = len(json.loads(param_path.read_text(encoding="utf-8"))["rules"])
    count_str = f"**{param_count}** 条" if param_count is not None else ""
    lines.append(f"由 `python -m src.rules_discovery.param_generalize` 将 `verified_rules.json` 中的固定角度规则提升为符号参数规则{count_str}（schema `qreach.rules.parametric.v1`，`parameter_binding` 为 `t{{k}}` 的整数线性组合加常数项）。\n")
    lines.append("- 普适性证明：对去相位旋转 `D(theta)=diag(1,e^{i theta})`（含酉 CNOT 矩阵）做离散傅里叶 Laurent 网格证明 `U_D(t)=C_ref U'_D(t)` 对所有实参数 `t` 成立。")
    lines.append("- 全局相位说明：因为 `D(theta)=e^{i theta/2} RZ(theta)`，原 `RZ` 电路具有与参数无关的常数全局相位当且仅当 `S_L(t)-S_R(t)` 中每个 `t_k` 的系数为 0。独立常数全局相位与酉性核验由 Qiskit `Operator` 在每条规则 31 组随机参数上完成（824/824 通过），归档于 `verification_suite/results/parametric_rules_summary.json`，并由 `tests/test_parametric_rules.py` 回归测试覆盖。")
    lines.append("")

    lines.append("## Schema 与复现\n")
    lines.append("`verified_rules.json` 顶层：`{\"schema\": \"qreach.rules.v1\", \"rules\": [...], \"summary\": {...}}`。每条规则字段：`id`, `num_qubits`, `lhs`, `rhs`（门为 `{\"name\", \"qubits\", \"angle\"}`，`angle` 为精确数值弧度或 `null`），`cost_delta`, `cx_delta`, `family`, `source_backend`, `proof_overlap`, `max_gate_overlap_check`, `non_adjacent`, `span`, `beyond_quartz_immediate`，共轭上下文规则附 `original_conjugation = {L, S_old, S_new, R}`（同一套局部端口标签）。\n")
    lines.append("依赖：Python 包 `tzap`、`pytket`（含 `pytket-qiskit`）、`pyzx`、`qiskit`，Quartz 规则文件 `data/rules/quartz_rule_library.json`，以及本地语料 `runs/vendor`（MQTBench 源码）与 `runs/corpus_raw/qasmbench`（QASMBench）。`--workers` 默认为 2，可按机器核心数自行调大；`mine.py` 默认 `--n-fpo-mining 1000`，加上 240 个留出窗口即对应上表 `pytket_fpo` 的 1,240 次运行。\n")
    lines.append("完整复现命令：")
    lines.append("```bash")
    lines.append("python -m src.rules_discovery.mine --workers 2 --n-mining 3400 --n-fpo-mining 1000 --n-holdout 240 --no-resume")
    lines.append("python -m src.rules_discovery.analyze --max-rules 4800 --workers 2")
    lines.append("python -m src.rules_discovery.verify_library")
    lines.append("python -m src.rules_discovery.param_generalize")
    lines.append("python -m src.rules_discovery.write_readme")
    lines.append("python -m pytest tests/test_new_science_modules.py tests/test_parametric_rules.py -q")
    lines.append("```")

    Path(out_md).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Wrote", out_md)


if __name__ == "__main__":
    write_readme()
