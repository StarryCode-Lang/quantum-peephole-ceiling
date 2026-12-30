import json, collections
d=json.load(open('verification_suite/redteam_optimizer_post/opt_integrity_redteam.json'))
for m in ('H_pzx_fpo','H_murm_topo_sched','H_full_orchestra_no_bq'):
    pd=d['seed_budget_audit']['pipelines_branch_detail'][m]
    print(m, pd['rows_with_any_present_routing_branch_lt5_seeds'], pd['rows_where_all_nonpolish_routing_branches_ran_full_5_seeds'], pd['n_rows_ok'])
recs=[json.loads(l) for l in open('runs/phaseopt/followup/holdout_raw.jsonl',encoding='utf-8') if l.strip()]
for b in ('eagle_ecr','heron_cz'):
    for m in ('tzap','tzap_PT'):
        rs=[r for r in recs if r['basis_name']==b and r['method']==m]
        tv=[r['task_id'] for r in rs if r['included_verified'] is True]
        c=collections.Counter(tv)
        full5=sum(1 for t,v in c.items() if v==5)
        print(b,m,'true_rows=',len(tv),'tasks_with_any_true=',len(c),'tasks_all5_true=',full5,'false_rows=',sum(r['included_verified'] is False for r in rs))
