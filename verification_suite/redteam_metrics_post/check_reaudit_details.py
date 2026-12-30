import json, hashlib

d = json.load(open("verification_suite/redteam_metrics_post/ff_post_1_reaudit_results.json", encoding="utf-8"))
print("sha frozen check:", d["target_file_frozen_matches_expected_sha256"], "unchanged during audit:", d["file_unchanged_during_audit"])
print("benchmarks sha256:", d["file_integrity"]["benchmarks_equiv"]["sha256"])
for k in ["large_n_pure_clifford_n11_12_16_tableau_crosscheck", "global_phase_isolated_no_cx_cy_100_pairs", "mpmath80_random_True_verdict_crosscheck"]:
    print(k, json.dumps(d[k], ensure_ascii=False))
print("nonunitary:", json.dumps(d["nonunitary_and_large_n_mixed_abstention"], ensure_ascii=False))
for m in d["minimal_examples_mpmath80_and_qiskit_verified"]:
    print(m["label"], m["qa_ops"], "vs", m["qb_ops"], "modT eq=", m["mod_true"]["equivalent"], "modF eq=", m["mod_false"]["equivalent"], m["mod_false"]["supported"], "mp_res=", m["mpmath_80digit_projective_residual"])

raw = open("verification_suite/independent_equiv.py", "rb").read().decode("utf-8")
old = raw.replace(
    "        # Qiskit Operator uses little-endian basis: qubit 0 is LSB (rightmost tensor factor).\n"
    "        # Tuple index idx corresponds to local qubit position idx, so kron order must reverse(letters).\n",
    "",
).replace("for ch in reversed(letters)]", "for ch in letters]")
recon_sha = hashlib.sha256(old.encode("utf-8")).hexdigest()
print("reconstructed 17:21 sha256:", recon_sha)
print("matches recorded 2401b584:", recon_sha == "2401b5849a01f7886ad6203d223ce01ea5b190525713e96872c42d46b38c0320")

# Also count positive pairs confirmed via exact_clifford_pauli_conjugation method
for label, fr in d["pure_clifford_fuzz"].items():
    print(label)
    for k, st in fr["stats"].items():
        print("  ", k, "True:", st["verdict_True"], "False:", st["verdict_False"], "abstain:", st["abstain"], "FP:", st["FP"], "FN:", st["FN"], "methods:", st["method_counts"])
