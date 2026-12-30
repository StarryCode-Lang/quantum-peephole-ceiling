import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import ECRGate
from qiskit.quantum_info import Operator
# ECR(a,b) vs ECR(b,a) conjugated by H on both
q=QuantumCircuit(2)
q.append(ECRGate(), [0,1])
u_ab=Operator(q).data
q2=QuantumCircuit(2)
q2.h(0); q2.h(1)
q2.append(ECRGate(), [1,0]) # ecr with control=1 target=0? q2 qubits indices [0,1] -> physical 1 is qubit index 1
u_ba_h=Operator(q2).data
q3=QuantumCircuit(2)
q3.h(0); q3.h(1)
# to make physical ecr(1->0) on wires (0,1): use ECRGate with qargs reversed
q4=QuantumCircuit(2)
q4.append(ECRGate(), [1,0])
u_ba=Operator(q4).data
q5=QuantumCircuit(2)
q5.h(0); q5.h(1)
q5.compose(q4, inplace=True)
# wrong: h before compose gets overwritten? compose appends. Let's do explicit:
qc=QuantumCircuit(2)
qc.append(ECRGate(), [1,0])
qc.h(0); qc.h(1)
u1=Operator(qc).data
qc2=QuantumCircuit(2)
qc2.h(0); qc2.h(1)
qc2.append(ECRGate(), [1,0]) # ecr between pos0 and pos1 with pos0 as target? ECRGate qargs order = (control,target) = [1,0] means phys qubit1 is control, pos0? qc2.append puts op arg0 on qubit 1, arg1 on qubit 0
u2=Operator(qc2).data
# overlap up to global phase
ov1=abs(np.trace(u2.conj().T @ u_ab))/4
print('ECR(pos1,pos0) after H on both vs ECR(pos0,pos1) trace overlap:', ov1)
