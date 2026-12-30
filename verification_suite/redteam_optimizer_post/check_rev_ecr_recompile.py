import json, pickle, os
from qiskit import transpile
from qiskit.transpiler import CouplingMap
from qiskit_ibm_runtime.fake_provider import FakeBrisbane
fb=FakeBrisbane()
nodes=[0,1,2,3,4,5,6,7,14,15,18,19,20,21,22,23,33,38,39,40]
remap={p:i for i,p in enumerate(nodes)}
edges=[(remap[u],remap[v]) for u,v in fb.coupling_map.get_edges() if u in remap and v in remap]
cm=CouplingMap(edges)
targets=[
 ('H_bqskit_topo','mqt_0124_b16f4cf3'),
 ('H_bqskit_topo','mqt_0204_e1bf0847'),
 ('H_full_orchestra_plus_bq','mqt_0204_e1bf0847'),
 ('H_bqskit_topo','local_0078_e01404c8'),
 ('H_bqskit_topo','mqt_0125_4592269d'),
]
for m,cid in targets:
    p=f'runs/hybrid_opt/saved_circuits/{m}_{cid}_ibm20.pkl'
    d=pickle.load(open(p,'rb'))
    qc=d['circuit']
    # strict directed target recompile opt_level=0: decompose then map to basis with coupling map
    qc0=transpile(qc, basis_gates=['ecr','rz','sx','x'], optimization_level=0)
    # Use transpile with coupling_map at optimization_level=1 to fix directions
    for ol in (0,1):
        qd=transpile(qc, coupling_map=cm, basis_gates=['ecr','rz','sx','x'], optimization_level=ol)
        print(m, cid, 'ol=',ol, 'ecr_after_dir_fix=',qd.count_ops().get('ecr'), 'orig ecr=', qc.count_ops().get('ecr'))
