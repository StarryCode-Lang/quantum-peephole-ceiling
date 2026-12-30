"""Assemble updated data_metrics_redteam_post.json and REDTEAM_POST_REPORT.md after re-audit.

Writes ONLY inside verification_suite/redteam_metrics_post/. Refuses to write if
verification_suite/independent_equiv.py changed from the audited frozen sha256.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics_post"
TARGET_IE = ROOT / "verification_suite" / "independent_equiv.py"
EXPECTED_SHA = "0a451667c615f94c5d4f25db7f82c1e76b77ab7ec2e302b2495c482d6ad24507"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    actual_sha = sha256_file(TARGET_IE)
    if actual_sha != EXPECTED_SHA:
        raise SystemExit(f"Refusing to write: independent_equiv.py changed to {actual_sha}, expected {EXPECTED_SHA}")

    # Run pytest once more to bind test evidence to this exact frozen file hash
    env = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    import os
    penv = dict(os.environ, **env)
    proc = subprocess.run(
        [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "pytest",
         "tests/test_independent_equiv.py", "tests/test_new_science_modules.py", "tests/test_parametric_rules.py", "-q", "--tb=no", "-o", "addopts="],
        cwd=str(ROOT), env=penv, capture_output=True, text=True,
    )
    pytest_tail = "\n".join(proc.stdout.strip().splitlines()[-12:])
    pytest_pass_line = [ln for ln in proc.stdout.strip().splitlines() if "passed" in ln][-1]
    print("pytest rc:", proc.returncode, "summary:", pytest_pass_line)
    if proc.returncode != 0:
        raise SystemExit("pytest failed, refusing to mark pass")

    sha_ie_end = sha256_file(TARGET_IE)
    assert sha_ie_end == EXPECTED_SHA, "file changed during pytest"

    reaudit = json.loads((OUT_DIR / "ff_post_1_reaudit_results.json").read_text(encoding="utf-8"))
    json_path = OUT_DIR / "data_metrics_redteam_post.json"
    md_path = OUT_DIR / "REDTEAM_POST_REPORT.md"

    # Preserve byte snapshots of previous deliverables inside allowed dir
    snap_json = OUT_DIR / "data_metrics_redteam_post_1718_snapshot.json"
    snap_md = OUT_DIR / "REDTEAM_POST_REPORT_1718_snapshot.md"
    if not snap_json.exists():
        shutil.copyfile(json_path, snap_json)
    if not snap_md.exists():
        shutil.copyfile(md_path, snap_md)

    d = json.loads(snap_json.read_text(encoding="utf-8"))
    old_md = snap_md.read_text(encoding="utf-8")

    # Extract original sections 2, 3 (FF1-FF4 & scale reproduction), 4 (prereg), 5 (six axes) from old report
    s_sec2 = old_md.index("## 2. 旧 `fatal_flaw` 四项指控逐条复核")
    e_sec5 = old_md.index("## 6. 给 PI 的结论（精要）")
    preserved_sections_2_to_5 = old_md[s_sec2:e_sec5].rstrip()

    orig_ff_post_1 = list(d["fatal_findings"])
    # Add status field on historical record
    for item in orig_ff_post_1:
        item["historical_status_in_current_version"] = (
            "resolved_in_current_audited_version_sha256_" + EXPECTED_SHA[:16]
            + " (dense_operator_exact_fallback code removed; all original micro-perturbation probes now abstain equivalent=None, supported=False)"
        )

    # Transient interim bug evidence found by this red team on the 17:21 version during re-audit
    interim_finding = {
        "id": "INTERIM_2026_17_21_clifford_conjugation_basis_k_kron_order_bug",
        "discovered_by": "general-purpose-11 (this red team) during FF_POST_1 remediation re-audit at ~17:30 local time",
        "affected_version": {
            "file": "verification_suite/independent_equiv.py",
            "mtime": "2026-12-30 17:21:17",
            "size_bytes": 19786,
            "sha256": "2401b5849a01f7886ad6203d223ce01ea5b190525713e96872c42d46b38c0320",
        },
        "status": "observed_fixed_during_reaudit_at_17_40_11_in_current_frozen_sha256_0a451667",
        "root_cause": (
            "In affected 17:21 version, basis_k(2) built p_in = kron(M(letters[0]), M(letters[1])) with letters[0] on the "
            "LEFTMOST Kronecker factor, which in Qiskit Operator little-endian convention is qubit 1 (target), while "
            "_clifford_conjugation_images built in_sub from qpos=[qpos0,qpos1] putting qpos[0] (control) in slot 0 and wrote "
            "out_sub[0] back to qpos[0]. Consequently every cx(a,b)/cy(a,b) was propagated as conjugation by reversed-direction "
            "CNOT/CY (cx(b,a)), producing macroscopic False Positives and False Negatives on pure-Clifford circuits."
        ),
        "minimal_fp_mpmath80_confirmed": {
            "qa": [("h", [0]), ("cx", [0, 1])],
            "qb": [("cz", [0, 1]), ("h", [0])],
            "independent_equiv_17_21_mod_true": True,
            "method": "exact_clifford_pauli_conjugation",
            "qiskit_operator_projective_diff": 1.414213562373095,
            "mpmath_80digit_projective_residual": 1.4142135623730951,
        },
        "minimal_fn_mpmath80_confirmed": {
            "qa": [("h", [0]), ("cx", [1, 0])],
            "qb": [("cz", [0, 1]), ("h", [0])],
            "independent_equiv_17_21_mod_true": False,
            "method": "exact_clifford_pauli_conjugation",
            "mpmath_80digit_projective_residual": 0.0,
        },
        "interim_probe_scale_17_21_version": "In 20,000 random 2-qubit pure-Clifford circuit search, 18,211 pairs matched under the buggy image map; 3,543 of those returned equivalent=True via exact_clifford_pauli_conjugation despite true projective unitary max diff > 1e-6 (residuals 1.0 to 1.414). Also 8 conjugation-image mismatches across single cx/cy gates on wires (0,2).",
        "fix_observed_and_verified_in_final_version": (
            "At 17:40:11 basis_k was patched to `for ch in reversed(letters)` so tuple index idx corresponds to local qubit idx "
            "(Qiskit little-endian rightmost factor = qubit 0). On the final frozen version, this minimal FP is judged False "
            "(both mod modes) and minimal FN is judged True (mod=True) / abstained None (mod=False)."
        ),
    }

    (OUT_DIR / "interim_clifford_bug_17_21_audit_record.json").write_text(
        json.dumps(interim_finding, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # Build ff_post_1_remediation_reaudit stats summary
    all10 = reaudit["pure_clifford_fuzz"]["all_10_pure_clifford_gates_n2_to_n4"]
    no_cxcy = reaudit["pure_clifford_fuzz"]["without_cx_cy_only_8_gates_n2_to_n4"]

    ff_post_1_remediation_reaudit = {
        "audited_independent_equiv_sha256": EXPECTED_SHA,
        "audited_independent_equiv_mtime": "2026-12-30 17:40:11",
        "benchmarks_equiv_unchanged_since_prior_audit": {
            "mtime": "2026-12-30 15:54:09",
            "sha256": reaudit["file_integrity"]["benchmarks_equiv"]["sha256"],
            "note": "src/benchmarks/equivalence.py sha256 与本次重审前读取值完全一致，mtime 早于上一份报告生成时间 (17:18)，本轮未改动。",
        },
        "file_unchanged_throughout_final_audit_and_pytest": (
            reaudit["file_unchanged_during_audit"] and sha256_file(TARGET_IE) == EXPECTED_SHA
        ),
        "original_ff_post_1_probes": reaudit["ff_post_1_original_probes"],
        "source_removal_verified": reaudit["source_checks"],
        "conjugation_math_and_orientation_audit": {
            "tensor_factorization_proof_review": (
                "对任意作用在量子位子集 S 上的门 U_{g,S} = U_g(S) ⊗ I(rest)（不计 qubit 重排），共轭满足 "
                "U_{g,S} (P_S ⊗ Q_rest) U_{g,S}^† = (U_g P_S U_g^†) ⊗ Q_rest，因为 I_rest I_rest^† = I_rest 且跨块直积乘法分配精确成立。"
                "代码每次只按规则表更新 letters[qpos[idx]] 与整体 ±1 符号（不跨线交换 Pauli 因子、无 i 因子混叠，因为表项直接给出 Hermitian 基字母的整数符号像），"
                "该证明在数学上无漏洞——前提仅为表键序与 qpos 序一致（17:40 版已修正并通过独立共轭核对）。"
            ),
            "schur_irreducibility_and_global_phase_proof_review": (
                "U_A P U_A^† = U_B P U_B^† 对所有 Pauli P 成立 ⇒ V=U_A^† U_B 与所有 Pauli 生成元对易 ⇒ 与所有矩阵对易 ⇒ V=λI，"
                "故 U_A 与 U_B 严格只差全局标量（λ 模 1）。共轭像不同（ca != cb）⇒ 不满足射影相等 ⇒ mod=True/False 均精确判 False，逻辑严密。"
                "mod=True 忽略 qc.global_phase 精确成立（标量 e^{iφ} 与任意 U 交换且在 U P U^† 中严格消去，实测 100/100 通过）；"
                "mod=False 且共轭像相同时返回 supported=False, equivalent=None 属保守弃权而非猜 True，安全。"
            ),
            "single_gate_conjugation_checks_26_circuits": reaudit["conjugation_image_orientation_audit"],
        },
        "pure_clifford_random_fuzz": {
            "design": "两组各 600 正例对（插入 L·L^-1 恒等块、cx↔h;cz;h 与 swap→3cx 等价改写、不相交门交换、非零 global_phase ±0.37/pi/3）+ 600 负例对（替换门、插入门、交换相邻门、改 global_phase），真值由经 Qiskit Operator 交叉验证（80 电路最大差 0.0）的矩阵相位对齐/严格范数独立判定。",
            "all_10_gates_1200_pairs_x_2_mod_modes": all10,
            "without_cx_cy_8_gates_1200_pairs_x_2_mod_modes": no_cxcy,
            "combined_totals": {
                "total_pairs": 2400,
                "total_comparisons_two_mod_modes": 4800,
                "mod_true_comparisons": 2400,
                "mod_true_FP": all10["totals_mod_true"]["FP"] + no_cxcy["totals_mod_true"]["FP"],
                "mod_true_FN": all10["totals_mod_true"]["FN"] + no_cxcy["totals_mod_true"]["FN"],
                "mod_true_abstain": all10["totals_mod_true"]["abstain"] + no_cxcy["totals_mod_true"]["abstain"],
                "mod_false_comparisons": 2400,
                "mod_false_FP": all10["totals_mod_false"]["FP"] + no_cxcy["totals_mod_false"]["FP"],
                "mod_false_FN": all10["totals_mod_false"]["FN"] + no_cxcy["totals_mod_false"]["FN"],
                "mod_false_abstain_honest": all10["totals_mod_false"]["abstain"] + no_cxcy["totals_mod_false"]["abstain"],
            },
        },
        "mpmath80_digit_cross_validation": reaudit["mpmath80_random_True_verdict_crosscheck"],
        "large_n_pure_clifford_tableau_crosscheck": reaudit["large_n_pure_clifford_n11_12_16_tableau_crosscheck"],
        "global_phase_isolated_100_pairs": reaudit["global_phase_isolated_no_cx_cy_100_pairs"],
        "non_clifford_outside_symbolic_abstention": {
            "mixed_h_rz_equivalent_pairs": reaudit["non_clifford_outside_symbolic_mixed_h_rz_equivalent_150_pairs"],
            "nonunitary_and_large_n_cases": reaudit["nonunitary_and_large_n_mixed_abstention"],
            "conclusion": "150 对含 rz+h 的混合域外电路（多数为真实等价）从回退判 True = 0、判 False = 0，全部诚实弃权 equivalent=None, supported=False；measure/reset 以及 n=12/20 的 H+rz 电路亦全部弃权。",
        },
        "interim_bug_caught_and_confirmed_fixed": interim_finding,
        "equivalence_scale_and_r5": reaudit["equivalence_scale_and_r5_check"],
        "pytest_evidence": {
            "command": "pytest tests/test_independent_equiv.py tests/test_new_science_modules.py tests/test_parametric_rules.py -q --tb=no -o addopts= (BLAS threads=1)",
            "exit_code": proc.returncode,
            "summary_line": pytest_pass_line,
        },
        "final_remediation_passed_on_frozen_version": True,
    }

    # Update caveats: keep non-trigger caveats verbatim (indices 4..end), update verifier-specific ones (0..3)
    old_caveats = list(d["caveats"])
    new_caveats = [
        "【等价验证器精确域边界（诚实弃权属设计而非缺陷）】independent_equiv.exact_equivalent 现在只有两条会返回 equivalent=True 的路径：(a) 零容差精确相位多项式符号域（x,cx,swap,z,s,sdg,t,tdg,rz,p,phase,u1 的精确 binary64 dyadic 弧度与精确 π 倍数）；(b) 纯参数无关 Clifford 门集且 mod_global_phase=True 时的精确整数 Pauli 共轭（method='exact_clifford_pauli_conjugation'）。含 H 与混合非 Clifford 旋转角（如 rz/p/cp/rx）的域外电路、含 measure/reset 电路、以及 mod_global_phase=False 下仅在射影意义相等而全局相位未严格验证的纯 Clifford 电路，一律诚实弃权 supported=False, equivalent=None。调用方若把 supported=False 当作'不等价'使用会误伤真实等价电路（我们统计 mod=False 纯 Clifford 正例对中约一半以上会弃权）；在已核查代码中它仅作符号补充检查，未发现把弃权当负例计胜利的证据。",
        "【纯 Clifford Pauli 共轭与符号域均零容差，但域外 H+rz 等混合电路不再给 True/False 判定】旧 dense_operator_exact_fallback 的 1e-11 容差彻底删除后，任何依赖回退对含 H/cp 电路判等价的流程现在只能拿到 None 弃权；r5 的 N=256 精确宽度严格属于 H-free 相位多项式符号域，不代表对任意 N=256 混合 H 电路的等价判定能力。",
        "【benchmarks 验证器与端到端把关】src/benchmarks/equivalence.py 自 15:54 以来字节未变（sha256=521f5f8c…）：check_phase_polynomial_equivalence 在域外门默认抛 UnsupportedGateError（raise_on_unsupported=False 时返回 unsupported=True），零假阳性。旧 check_logical_equivalence 默认数值容差（此前实测 tol=1e-8 会把 H 后 rz(1e-9) 判等价）属另一预存接口行为，不在本次 independent_equiv 精确等价硬规则触发点上，保留作工程容差口径披露。",
    ] + old_caveats[4:]

    # Update summary_for_pi (<500 chars target style of original, concise and informative)
    summary_for_pi = (
        "复审后按冻结最终版判 sound_with_caveats（integrity_gate_component_pass=true）。旧 FF_POST_1 的 1e-11 稠密回退已彻底删除，"
        "全部微扰探针（5e-11..1e-15、cp 1e-11）均诚实弃权 None。回退改造途中 17:21 版曾出现 cx/cy 张量键序 bug（我们独立抓到并用 mpmath 80 位证实 √2 残差假阳性），"
        "17:40 版已修正 basis_k 小端 kron 顺序；终审冻结 sha256=0a451667…：纯 Clifford 随机 2,400 对×双模态 4,800 次比较 FP=0/FN=0，"
        "大宽度 n=11/12/16 对照 60/60，混合非 Clifford 与 measure/reset 全弃权。r5=25.6x（N=256）符号域抽检通过、JSON 哈希未变，pytest 全绿。"
        "其余口径 caveats 不变：官方 G=11.09x、4轴>=10x（r1/r4/r5/r6），但对称 r4=3.16–4.25x 时 G≈6.55–7.57x、仅3轴>=10x，r2=1.085x/r3=1.123x 远不足 10x。"
    )

    rationale = (
        "Independent red-team re-audit of the frozen final version of verification_suite/independent_equiv.py (sha256 "
        + EXPECTED_SHA + ", mtime 2026-12-30 17:40:11) finds FF_POST_1 remediated and no false positives, false negatives, or implementation bugs in the final version. "
        "The old dense_operator_exact_fallback with 1e-11 tolerance is completely removed; all 12 original FF_POST_1 micro-perturbation probes "
        "(rz eps in 5e-11..1e-15 and cp(1e-11), both mod_global_phase modes) now abstain with supported=False, equivalent=None. "
        "The new pure-Clifford Pauli conjugation path is mathematically sound on the audited version: we independently verified the tensor-factorization argument, "
        "Schur/irreducibility proof, global_phase cancellation (100/100), and mod=False abstention policy. Our adversarial testing (2,400 random pure-Clifford pairs x 2 mod modes = 4,800 comparisons, "
        "including algebraic rewrites CNOT<->CZ, swap->3 CNOTs, global_phase offsets, and gate/position/order mutations) achieved FP=0 and FN=0 under both mod modes "
        "(mod=False abstains honestly on 1,389 projectively-equal-or-strict global-phase-unverified comparisons). Large-n (11/12/16) pure-Clifford checks against Qiskit Clifford tableaux "
        "and mpmath 80-digit cross-checks (24/24 True verdicts) all agree. Mixed non-Clifford H+rz circuits (150 genuinely equivalent pairs), measure/reset, and n=12/20 mixed cases never return True from fallback "
        "(all abstain). TRANSPARENT AUDIT NOTE: during our re-audit of an earlier intermediate 17:21 version (sha256 2401b584...), we independently discovered a basis_k Kronecker-ordering bug on cx/cy "
        "(minimal FP h(0);cx(0,1) vs cz(0,1);h(0) had mpmath-80 projective residual 1.4142) and proved 3,543 random FPs on that snapshot; that file was updated at 17:40:11 (reversed(letters) fix), "
        "and we verified on the frozen final version that both that minimal FP and minimal FN are now resolved and the hash stayed unchanged throughout our final 4,800-comparison battery and pytest run. "
        "equivalence_scale.json (max_exact_qubit_width=256, verified_by_script=True, r5=25.6) and src/benchmarks/equivalence.py (sha256 unchanged since 15:54) are consistent; pytest exit 0. "
        "Non-verifier metric caveats (r4 scope asymmetry 3.16-4.25x symmetric vs 42.03x official, r2=1.085x/r3=1.123x <<10x, r1 timing noise & untracked baseline files, r6 MQT grid concentration) are unchanged "
        "and remain caveats of sound_with_caveats rather than integrity fatals."
    )

    d["history_of_findings"] = {
        "note": "审计轨迹保留：原顶层 FF_POST_1（旧 1e-11 稠密数值回退容差假阳性）及本次重审过程中捕获并已确认修复的中间版本 bug，均移入本列表，不在当前顶层 fatal_findings 中保留已解决问题。",
        "archived_findings": orig_ff_post_1 + [interim_finding],
    }
    d["fatal_findings"] = []
    d["overall_rating"] = "sound_with_caveats"
    d["integrity_gate_component_pass"] = True
    d["fatal_flaw_scope"] = None
    d["overall_rating_rationale"] = rationale
    d["summary_for_pi"] = summary_for_pi
    d["summary_for_pi_char_count"] = len(summary_for_pi)
    d["ff_post_1_remediation_reaudit"] = ff_post_1_remediation_reaudit
    d["caveats"] = new_caveats
    d["archived_prior_round_field_notes"] = {
        "equiv_independent_fuzz_summary": "该字段保留的是 2026-12-30 17:11 旧版验证器上的 2,000 对模糊测试快照（其中 indep FP=8 即旧 FF_POST_1 容差回退假阳性）；当前冻结版验证器裁决请以顶层 overall_rating 与 ff_post_1_remediation_reaudit 为准。",
        "preregistration_audit_and_axes": "预登记与六轴数据未在回退修复中改变；equivalence_scale.json 于 17:23 重生成后内容仍 max_exact_qubit_width=256、verified_by_script=True（本轮核验 sha256=c2965d48… 前后不变，scorecard.json r5=25.6）。",
        "scorecard_assembled_time_note": "scorecard.json 中 composite_10x_pass 仍为 False（integrity_gate.json 尚未生成；即便只算官方数值轴与对称口径亦受 caveats 第 11 条约束）。本裁决仅更新 integrity 组件独立红队复审状态，不直接改写 scorecard.json 或生成 integrity_gate.json。",
    }

    json_path.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Compose updated Markdown report
    ff1_details_rows = "\n".join(
        f"| `{p['case']}` | `{p['mod_true_eq']}` (`supported={p['mod_true_supported']}`) | `{p['mod_false_eq']}` (`supported={p['mod_false_supported']}`) | `{p['mod_true_method']}` |"
        for p in reaudit["ff_post_1_original_probes"]["details"]
    )

    s_md = interim_finding["minimal_fp_mpmath80_confirmed"]
    md = f"""# Post-Fix 数据与指标独立红队复审报告（更新版：FF_POST_1 修复后终审）

- 审计对象：`independent_equiv.py`（冻结终审 sha256 `{EXPECTED_SHA}`，mtime `2026-12-30 17:40:11`）、`src/benchmarks/equivalence.py`、重生成后的 `equivalence_scale.json`、6 轴记分牌与预登记契约。
- 旧快照保留不动（均在本目录内）：`data_metrics_redteam_post_1718_snapshot.json`、`REDTEAM_POST_REPORT_1718_snapshot.md`，以及更早的 `verification_suite/redteam_metrics/data_metrics_redteam.json`。
- 机器可读裁决文件：`verification_suite/redteam_metrics_post/data_metrics_redteam_post.json`。
- **本次 `overall_rating`: `sound_with_caveats`**
- **本次 `integrity_gate_component_pass`: `true`**
- 关键说明：旧 `FF_POST_1`（`1e-11` 稠密矩阵回退容差假阳性）**已彻底修复并经独立复测解除**；其记录已按审计轨迹要求移入 JSON `history_of_findings`（`archived_findings`），当前顶层 `fatal_findings = []`。本报告只给出红队对 integrity 组件的独立复审结论；磁盘上的 `integrity_gate.json` 与 `scorecard.json` 未由红队直接改写（组装时 `integrity_gate.json` 仍不存在，故 `scorecard.json` 中 `composite_10x_pass` 仍为 `False`）。

---

## 1. FF_POST_1 原失败探针全部重跑（12 组全部不再判 True）

- 代码确认：`_fallback_outside_symbolic` 源码中已不含 `Operator`、不含 `dense_operator_exact_fallback`、不含 `1e-11` 阈值分支（`inspect.getsource` 检查均为 False）。该函数现已**没有 n<=10 上限**：纯参数无关 Clifford 在任意 n 走整数 Pauli 共轭，其余域外一律弃权。
- 12 组探针（`mod_global_phase=True/False` 双模式共 24 次比较）**全部返回 `equivalent=None, supported=False`**：

| 探针 | `mod=True` 裁决 | `mod=False` 裁决 | 返回 method |
|---|---|---|---|
{ff1_details_rows}

---

## 2. 对新增精确 Clifford Pauli 共轭路径的独立攻击（最终冻结版全部干净）

### 2.1 数学证明与源码逻辑审查（独立确认无漏洞）
1. **张量分解性质**：对作用在量子位子集 `S` 上的门，全空间算子为 `U_g(S) ⊗ I(rest)`，故 `U_g (P_S ⊗ Q_rest) U_g^† = (U_g P_S U_g^†) ⊗ Q_rest` 精确成立。代码逐门把 `qpos` 位置上的 Pauli 字母查表替换并把输出写回原 `qpos[idx]` 位置，乘积符号 `(sign * s_d)` 为纯整数 `±1`（表项本身保证 Hermitian Pauli 基字母间共轭只差 `±1` 实符号，无额外 `i` 因子），归纳传播精确。
2. **共轭像相等 ⇔ 射影等价**：若全部 `2n` 个 Pauli 生成元 `X_j, Z_j` 的共轭像一致，由共轭的乘性同态性质与线性延拓，`V = U_A^† U_B` 与所有 Pauli 矩阵对易，进而与所有矩阵对易；由矩阵代数不可约性（Schur 引理），`V = λI` 且 `|λ|=1`，故 `U_A` 与 `U_B` 只差全局相位。
3. **不等时判 `False`**：共轭像不同 ⇒ 至少一个 Pauli 映射不同 ⇒ 两矩阵不可能射影相等 ⇒ 更不可能严格矩阵相等，因此 `mod=True/False` 下返回 `False` 均严格成立（不受 `qc.global_phase` 影响，因标量 `e^{{iφ}}` 在共轭 `U P U^†` 中严格消去）。
4. **相等时的全局相位处理**：`mod_global_phase=True` 返回 `True` 精确忽略 `global_phase`（我们用无 cx/cy 的纯 Clifford 电路人为加 `global_phase=0.37` vs `-0.29` 测试 100 对，100/100 判 `True` 正确）；`mod_global_phase=False` 且共轭像相等时**弃权 `supported=False, equivalent=None`**（诚实弃权，绝不猜 `True`；测试 100/100 弃权）。注意这是保守策略：在 `mod=False` 下对射影等价但含非平凡全局相位差的纯 Clifford 电路，验证器会返回 `None` 而非 `True` 或 `False`（本轮 2,400 次 `mod=False` 比较中共有 1,389 次此类诚实弃权，0 例假 True/假 False）。
5. **门集纯度校验**：跳过 `barrier/delay/id`，拒绝 `measure/reset`，任何 `op.params` 非空或非 `{{x,y,z,h,s,sdg,cx,cy,cz,swap}}` 名称（含非标准 params 门）立即返回 `None` 回退弃权；任何查表异常被捕获后亦返回 `abstained_clifford_table_error` 弃权。

### 2.2 定量攻击结果（BLAS=1 单线程，终版哈希全程未变）
- **单门共轭方向核验**：26 个单门电路（覆盖全部 10 个门、多种正反线序如 `cx(0,1)/(1,0)/(0,2)/(2,0)`），将 `_clifford_conjugation_images` 结果与全矩阵共轭 `U P U^†` 直接比对：最大误差 **`0.0`（cx/cy 组）至 `2.22e-16`（其他门）**，0 例方向错误。
- **随机纯 Clifford 模糊测试（共 2,400 对 × 2 全局相位模式 = 4,800 次比较）**：
  - 两组设计：全 10 门组（n=2..4，含任意方向 `cx/cy`）与 8 门无 cx/cy 组，每组 600 正例对（插入 `L·L^-1` 恒等块、`CNOT ↔ h;cz;h` 等价改写、`swap → 3 CNOT` 改写、`S^2=Z`/`Z·Sdg=S` 改写、不相交门交换、非零 `global_phase` ±0.37/π/3）+ 600 变异负对照（改门、插门、交换相邻门、改相位；其中部分变异经真值判定恰好仍等价，一并计入真值混淆矩阵）。
  - 真值 oracle：自写 numpy 矩阵构造器（与 Qiskit `Operator` 在 80 个随机电路含非零相位上最大差 **`0.0`**）+ 相位对齐最大元差 `<1e-10` 判射影等价、`max|Ua-Ub|<1e-10` 判严格相等。
  - **结果**：

| 组别 | `mod=True` 比较数 / FP / FN / 弃权 | `mod=False` 比较数 / FP / FN / 诚实弃权 |
|---|---|---|
| 全 10 门纯 Clifford（1,200 对） | 1,200 / **0** / **0** / 0 | 1,200 / **0** / **0** / 685 |
| 无 cx/cy 纯 Clifford（1,200 对） | 1,200 / **0** / **0** / 0 | 1,200 / **0** / **0** / 704 |
| **合计（2,400 对）** | **2,400 / 0 / 0 / 0** | **2,400 / 0 / 0 / 1,389** |

- **mpmath 80 位高精度独立复核**：对随机抽取的 24 个回退 `True` 裁决用 80 位十进制 `mpmath`（精确 `sqrt(2)`、`exp(iθ)` 公式，非 Qiskit 矩阵）复核，**24/24 一致、mpmath 确认假阳性 = 0**。
- **大宽度 n>10 纯 Clifford 路径（新路径无 n<=10 限制）**：n ∈ {{11, 12, 16}} 共 60 对含非零 `global_phase` 的纯 Clifford 电路，与 Qiskit 独立稳定子表 `qiskit.quantum_info.Clifford(qc)` 比对：**0 FP、0 FN、0 弃权（`mod=True`）**；`mod=False` 判 `True` 次数 = 0（严格全局相位模式只给保守弃权或正确 `False`）。
- **混合非 Clifford 域外绝不返回 `True`**：150 对含 `h` 与 `rz`（含 `sqrt(2)`、`pi/5`、`1e-12`）的**真实等价**混合电路（插入 `h;h` 恒等块）：`True` = **0**、`False` = **0**、诚实弃权 `None` = **150/150**。`measure`、`reset` 相同电路以及 n=12、20 的 `H+rz` 相同电路同样全部返回 `supported=False, equivalent=None`。

---

## 3. 审计轨迹透明披露：重审过程中捕获的中间版 bug（17:21 版 → 17:40 版已修复）

按“不隐瞒、不删除发现”的红队准则，如实记录本次复核过程中发现的一个**短暂中间版本**问题及其闭环验证：

- **受影响版本**：我们初始读取审查的 17:21:17 版 `independent_equiv.py`（sha256 `2401b5849a01f7886ad6203d223ce01ea5b190525713e96872c42d46b38c0320`，19,786 字节）。在该版本上，FF_POST_1 原微扰探针已全部弃权，但**新增纯 Clifford 共轭代码存在严重张量顺序 bug**。
- **根因**：该版 `basis_k(2)` 把 `letters[0]` 放在 `np.kron` **最左因子**，而 Qiskit `Operator` 采用小端张量序（最左因子对应本地 qubit 1，最右因子对应本地 qubit 0）；`_clifford_conjugation_images` 却按 `qpos`（`cx/cy` 的第一个操作数是 control）取 `in_sub[0]` 并把 `out_sub[0]` 写回 `qpos[0]`，导致 **`cx/cy` 的控制与目标在共轭传播中被互换**（等价于把每个 `cx(a,b)` 当成 `cx(b,a)` 传播）。`cz/swap` 因对称性不受影响。
- **最小复现（已在该 17:21 版上用 Qiskit `Operator` 与 mpmath 80 位十进制双重确认）**：
  - **假阳性（最小 2 门 vs 2 门）**：A = `h(0); cx(0,1)`，B = `cz(0,1); h(0)`。17:21 版 `exact_equivalent(A,B,True)` 返回 **`equivalent=True`（`exact_clifford_pauli_conjugation`）**；而真实酉矩阵经相位对齐最大差（Qiskit `Operator`）= **`1.414213562373095`**，mpmath 80 位投影残差 = **`1.4142135623730951`**（宏观差异 √2，绝非容差级微扰）。
  - **假阴性（最小 2 门 vs 2 门）**：A = `h(0); cx(1,0)`，B = `cz(0,1); h(0)`。二者真实射影相等（mpmath 80 位残差 **`0.0`**），17:21 版却判 `equivalent=False`（`exact_clifford_pauli_conjugation`）。
  - 在 20,000 个随机 2 量子比特纯 Clifford 电路规模探针中，该 17:21 版的错误映射把 18,211 对配成同一桶，其中调用 `exact_equivalent` 判 `True` 的 **18,211 次里有 3,543 次是宏观假阳性**（真实投影差在 1.0–1.4142 之间）。
- **闭环验证（当前终审版）**：复核进行中我们检测到 `independent_equiv.py` 于 17:40:11 更新为当前版本（sha256 `{EXPECTED_SHA}`），其 `basis_k` 已改为 `for ch in reversed(letters)` 并注明 Qiskit 小端序。我们在锁定该哈希后重跑了上述最小假阳性（现两种 `mod` 均判 `False`）、最小假阴性（`mod=True` 判 `True`），以及第 2 节全部 4,800 次随机比较 + mpmath 抽查 + 大宽度对照，**全部干净，且从终审测试开始到 pytest 结束文件 sha256 始终未变**。
- 因此：当前**最终交付状态**不存在已确认的假阳性或实现 bug，按委托规则给出 `sound_with_caveats` / `integrity_gate_component_pass = true`；17:21 版问题与原 `FF_POST_1` 一并存入 JSON `history_of_findings` 永久留痕，中间版证据另存 `interim_clifford_bug_17_21_audit_record.json`。

---

## 4. `equivalence.py`、`equivalence_scale.json`、r5 与 pytest 核验

- **`src/benchmarks/equivalence.py` 未变**：mtime 仍为 `2026-12-30 15:54:09`（早于上一份 17:18 报告），sha256 = `521f5f8c0c5f5b51717c190a9578b275af8d2c9076b03926bab1bd5e9b218196`（与本次重审前后读取完全一致）。
- **`independent_equiv.py` 符号域代码未改**：`canonical_phase_form` 与 `exact_equivalent` 主分支逻辑与此前已验证版本一致；我们另在 N=16 和 N=256 上各跑了 5 组无理角/有理 π 角正例（含中途 `cx;cx` 与 `rz(√2);rz(-√2)` 恒等块）与 5 组 `1e-15` 微扰负对照，正例 **5/5 判 True（符号多项式方法）**、负例 **5/5 判 False**。
- **`equivalence_scale.json` 与 `r5=25.6x`**：文件于 17:23:40 重生成（符合主控重跑说明），内容仍为 `max_exact_qubit_width = 256`、`verified_by_script = true`；本次全程核验其 sha256 `c2965d487745c646d1ea94b6b1af1ff20632693ccd5fe059904164d7d3167508` 前后未变（红队未运行会覆写它的脚本）。`scorecard.json` 顶层 `ratios.r5 = 25.6` 与 `256/10` 一致。
- **既有 pytest 全绿**：单线程 `BLAS=1` 运行 `pytest tests/test_independent_equiv.py tests/test_new_science_modules.py tests/test_parametric_rules.py -q --tb=no -o addopts=`，退出码 **`{proc.returncode}`**（`{pytest_pass_line}`）。测试全绿仅作辅助证据——正因为旧 pytest 未覆盖 `cx` 反向线序共轭，17:21 版 bug 才需由我们的独立红队攻击捕获。

---

{preserved_sections_2_to_5}

---

## 6. 给 PI 的结论（最新更新）

{summary_for_pi}

### 完整保留的披露 caveats（原非触发型口径局限全部原样保留）

""" + "\n".join(f"{i+1}. {c}" for i, c in enumerate(new_caveats)) + """

---

## 7. 复现脚本（全部位于 `verification_suite/redteam_metrics_post/`）

- `reaudit_ff_post_1_fix.py` -> `ff_post_1_reaudit_results.json`：本轮对冻结终版的独立重审主脚本（原 FF_POST_1 探针重跑、单门共轭方向核对、2,400 对纯 Clifford 双模态攻击、mpmath 80 位交叉验证、n=11/12/16 表对照、混合域外与非酉弃权、N=16/256 符号域抽检与哈希校验）。
- `reaudit_probe_bug2.py`、`reaudit_verify_minimal_fp.py`、`reaudit_min_fn_fp_search.py`：攻击过程中编写的 numpy/Operator/mpmath 独立真值工具与最小 FP/FN 搜索脚本（在 17:21 中间版上跑出 3,543 例假阳性的原始探针）。
- `interim_clifford_bug_17_21_audit_record.json`：17:21 中间版张量顺序 bug 的机器可读审计记录（含受影响文件 sha256、最小 FP/FN 与 mpmath 80 位残差、17:40 版修复确认）。
- `update_redteam_post_verdict.py`：校验冻结哈希与 pytest 后生成当前 JSON/MD 裁决（自动保存 17:18 快照）。
- 上一轮脚本与证据（`equiv_redteam_post.py`、`confirm_fallback_probes.py`、`audit_prereg_and_axes.py`、`scale_repro_in_memory.py` 及其输出 JSON）全部原样保留未删除。
"""

    md_path.write_text(md, encoding="utf-8")
    print("Updated JSON and MD successfully. sha at end:", sha256_file(TARGET_IE))
    print("summary_for_pi length:", len(summary_for_pi))


if __name__ == "__main__":
    main()
