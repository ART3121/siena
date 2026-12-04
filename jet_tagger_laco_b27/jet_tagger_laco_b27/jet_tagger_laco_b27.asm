NOP
#PRNAME jet_tagger_laco_b27
#NUBITS 27
#NUIOIN 1
#NUIOOU 1
#arrays w1 1 1024 "w1.txt"
#arrays b1 1 64 "b1.txt"
#arrays w2 1 2048 "w2.txt"
#arrays b2 1 32 "b2.txt"
#arrays w3 1 1024 "w3.txt"
#arrays b3 1 32 "b3.txt"
#arrays w4 1 160 "w4.txt"
#arrays b4 1 5 "b4.txt"
#array a0 1 16
#array a1 1 64
#array a2 1 32
#array a3 1 32
@main @__Lwh1 LOD 0
SET main_j
@__Lwh2 LOD main_j
P_INN 0
STI a0
LOD main_j
ADD 1
SET main_j
LES 15
JIZ __Lwh2
@__Lwh2end LOD 0
SET main_p
LOD 0
SET main_j
@__Lwh3 LOD main_j
LDI b1
SET main_acc
LOD 0
SET main_k
@__Lwh4 LOD main_p
LDI w1
P_LOD main_k
LDI a0
S_MLT
ADD main_acc
SET main_acc
LOD main_p
ADD 1
SET main_p
LOD main_k
ADD 1
SET main_k
LES 15
JIZ __Lwh4
@__Lwh4end LOD 10
SRS main_acc
PST
SET main_acc
LOD 4095
GRE main_acc
JIZ __Lif1else
LOD 4095
SET main_acc
@__Lif1else LOD main_j
P_LOD main_acc
STI a1
LOD main_j
ADD 1
SET main_j
LES 63
JIZ __Lwh3
@__Lwh3end LOD 0
SET main_p
LOD 0
SET main_j
@__Lwh5 LOD main_j
LDI b2
SET main_acc
LOD 0
SET main_k
@__Lwh6 LOD main_p
LDI w2
P_LOD main_k
LDI a1
S_MLT
ADD main_acc
SET main_acc
LOD main_p
ADD 1
SET main_p
LOD main_k
ADD 1
SET main_k
LES 63
JIZ __Lwh6
@__Lwh6end LOD 10
SRS main_acc
PST
SET main_acc
LOD 2047
GRE main_acc
JIZ __Lif2else
LOD 2047
SET main_acc
@__Lif2else LOD main_j
P_LOD main_acc
STI a2
LOD main_j
ADD 1
SET main_j
LES 31
JIZ __Lwh5
@__Lwh5end LOD 0
SET main_p
LOD 0
SET main_j
@__Lwh7 LOD main_j
LDI b3
SET main_acc
LOD 0
SET main_k
@__Lwh8 LOD main_p
LDI w3
P_LOD main_k
LDI a2
S_MLT
ADD main_acc
SET main_acc
LOD main_p
ADD 1
SET main_p
LOD main_k
ADD 1
SET main_k
LES 31
JIZ __Lwh8
@__Lwh8end LOD 10
SRS main_acc
PST
SET main_acc
LOD 2047
GRE main_acc
JIZ __Lif3else
LOD 2047
SET main_acc
@__Lif3else LOD main_j
P_LOD main_acc
STI a3
LOD main_j
ADD 1
SET main_j
LES 31
JIZ __Lwh7
@__Lwh7end LOD 0
SET main_p
LOD 0
SET main_j
@__Lwh9 LOD main_j
LDI b4
SET main_acc
LOD 0
SET main_k
@__Lwh10 LOD main_p
LDI w4
P_LOD main_k
LDI a3
S_MLT
ADD main_acc
SET main_acc
LOD main_p
ADD 1
SET main_p
LOD main_k
ADD 1
SET main_k
LES 31
JIZ __Lwh10
@__Lwh10end LOD 10
SRS main_acc
SET main_acc
LOD 1023
GRE main_acc
JIZ __Lif4else
LOD 1023
SET main_acc
@__Lif4else NEG_M 1024
LES main_acc
JIZ __Lif5else
NEG_M 1024
SET main_acc
@__Lif5else LOD main_acc
OUT 0
LOD main_j
ADD 1
SET main_j
LES 4
JIZ __Lwh9
@__Lwh9end JMP __Lwh1
@__Lwh1end @fim JMP fim
