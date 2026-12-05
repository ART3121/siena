NOP
#PRNAME jet_tagger_link
#NUBITS 13
#NUIOIN 1
#NUIOOU 1
@main @__Lwh1 LOD 0
SET main_j
@__Lwh2 INN 0
TOM 0
LOD main_j
ADD 1
SET main_j
LES 15
JIZ __Lwh2
@__Lwh2end LOD 0
SET main_j
@__Lwh3 CAD 0
OUT 0
LOD main_j
ADD 1
SET main_j
LES 4
JIZ __Lwh3
@__Lwh3end JMP __Lwh1
@__Lwh1end @fim JMP fim
#LKSYNC 0
