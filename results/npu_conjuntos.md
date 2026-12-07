# Uma NPU por conjunto de redes

Escrito por experiments/demo_npu.py. Os módulos são os mesmos em todas as linhas; o topo de cada
NPU e os parâmetros são os que siena/npu_compiler.py escreveu para o conjunto. Simulação no Icarus, saídas
conferidas bit a bit contra o modelo de referência, 20 jatos por rede.

## O que foi gerado

| conjunto | MACs | pula nulos | XB | WB | AB | AMAX | WMAX | BMAX | LMAX | comando | ReLU | conv1D | deslocador |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| só a linear | 1 | não | 10 | 14 | 29 | 16 | 128 | 8 | 2 | 9 bits | não gerada | não gerada | fixo em 10 |
| só a pequena | 1 | não | 11 | 13 | 30 | 32 | 2048 | 64 | 4 | 12 bits | gerada | não gerada | fixo em 10 |
| só o jet tagger | 1 | não | 13 | 16 | 36 | 64 | 8192 | 256 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| só a de normalização em lote | 1 | não | 11 | 15 | 33 | 64 | 8192 | 256 | 4 | 14 bits | gerada | não gerada | fixo em 12 |
| só a larga | 1 | não | 10 | 12 | 30 | 128 | 65536 | 512 | 8 | 16 bits | gerada | não gerada | fixo em 10 |
| só a conv1D | 1 | não | 12 | 12 | 32 | 128 | 4096 | 64 | 4 | 30 bits | gerada | gerada | fixo em 10 |
| linear e pequena | 1 | não | 11 | 14 | 31 | 32 | 2048 | 64 | 4 | 12 bits | gerada | não gerada | fixo em 10 |
| jet tagger, inteiro e podado | 1 | não | 13 | 16 | 36 | 64 | 8192 | 256 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| jet tagger e pequena | 1 | não | 13 | 16 | 36 | 64 | 8192 | 256 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| conv1D e jet tagger | 1 | não | 13 | 16 | 37 | 128 | 8192 | 256 | 4 | 30 bits | gerada | gerada | fixo em 10 |
| as seis densas | 1 | não | 13 | 16 | 37 | 128 | 65536 | 512 | 8 | 22 bits | gerada | não gerada | variável |
| as sete | 1 | não | 13 | 16 | 37 | 128 | 65536 | 512 | 8 | 36 bits | gerada | gerada | variável |
| jet tagger e pequena | 2 | não | 13 | 16 | 36 | 64 | 4096 | 128 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| jet tagger e pequena | 4 | não | 13 | 16 | 36 | 64 | 2048 | 64 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| jet tagger e pequena | 8 | não | 13 | 16 | 36 | 64 | 1024 | 32 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| jet tagger e pequena | 16 | não | 13 | 16 | 36 | 64 | 512 | 16 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| conv1D e jet tagger | 8 | não | 13 | 16 | 37 | 128 | 1024 | 32 | 4 | 30 bits | gerada | gerada | fixo em 10 |
| as sete | 8 | não | 13 | 16 | 37 | 128 | 8192 | 128 | 8 | 36 bits | gerada | gerada | variável |
| jet tagger, inteiro e podado | 1 | sim | 13 | 16 | 36 | 64 | 8192 | 256 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| só o jet tagger podado | 1 | não | 13 | 16 | 36 | 64 | 8192 | 256 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| só o jet tagger podado | 1 | sim | 13 | 16 | 36 | 64 | 256 | 256 | 4 | 14 bits | gerada | não gerada | fixo em 10 |
| as seis densas | 1 | sim | 13 | 16 | 37 | 128 | 65536 | 512 | 8 | 22 bits | gerada | não gerada | variável |

## O que rodou

| conjunto | MACs | pula nulos | rede | forma | palavras carregadas | produtos | ciclos por jato | jatos | erros |
|---|---|---|---|---|---|---|---|---|---|
| só a linear | 1 | não | jet_linear | 16 -> 5 | 86 | 80 | 100 | 20 | 0 |
| só a pequena | 1 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1160 | 1104 | 1132 | 20 | 0 |
| só o jet tagger | 1 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| só a de normalização em lote | 1 | não | jet_norm_lote | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| só a larga | 1 | não | jet_larga | 16 -> 100 -> 100 -> 100 -> 100 -> 100 -> 5 | 42611 | 42100 | 42140 | 20 | 0 |
| só a conv1D | 1 | não | jet_conv | 48 -> conv 14x8 -> conv 12x8 -> 32 -> 5 | 3554 | 6544 | 6608 | 20 | 0 |
| linear e pequena | 1 | não | jet_linear | 16 -> 5 | 86 | 80 | 100 | 20 | 0 |
| linear e pequena | 1 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1160 | 1104 | 1132 | 20 | 0 |
| jet tagger, inteiro e podado | 1 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| jet tagger, inteiro e podado | 1 | não | jet_podada | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| jet tagger e pequena | 1 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| jet tagger e pequena | 1 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1160 | 1104 | 1132 | 20 | 0 |
| conv1D e jet tagger | 1 | não | jet_conv | 48 -> conv 14x8 -> conv 12x8 -> 32 -> 5 | 3554 | 6544 | 6608 | 20 | 0 |
| conv1D e jet tagger | 1 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4394 | 4256 | 4288 | 20 | 0 |
| as seis densas | 1 | não | jet_linear | 16 -> 5 | 86 | 80 | 100 | 20 | 0 |
| as seis densas | 1 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1160 | 1104 | 1132 | 20 | 0 |
| as seis densas | 1 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| as seis densas | 1 | não | jet_podada | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| as seis densas | 1 | não | jet_norm_lote | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| as seis densas | 1 | não | jet_larga | 16 -> 100 -> 100 -> 100 -> 100 -> 100 -> 5 | 42611 | 42100 | 42140 | 20 | 0 |
| as sete | 1 | não | jet_linear | 16 -> 5 | 87 | 80 | 100 | 20 | 0 |
| as sete | 1 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1161 | 1104 | 1132 | 20 | 0 |
| as sete | 1 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4394 | 4256 | 4288 | 20 | 0 |
| as sete | 1 | não | jet_podada | 16 -> 64 -> 32 -> 32 -> 5 | 4394 | 4256 | 4288 | 20 | 0 |
| as sete | 1 | não | jet_norm_lote | 16 -> 64 -> 32 -> 32 -> 5 | 4394 | 4256 | 4288 | 20 | 0 |
| as sete | 1 | não | jet_larga | 16 -> 100 -> 100 -> 100 -> 100 -> 100 -> 5 | 42612 | 42100 | 42140 | 20 | 0 |
| as sete | 1 | não | jet_conv | 48 -> conv 14x8 -> conv 12x8 -> 32 -> 5 | 3554 | 6544 | 6608 | 20 | 0 |
| jet tagger e pequena | 2 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4426 | 4256 | 2176 | 20 | 0 |
| jet tagger e pequena | 2 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1177 | 1104 | 588 | 20 | 0 |
| jet tagger e pequena | 4 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4492 | 4256 | 1120 | 20 | 0 |
| jet tagger e pequena | 4 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1211 | 1104 | 316 | 20 | 0 |
| jet tagger e pequena | 8 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4492 | 4256 | 576 | 20 | 0 |
| jet tagger e pequena | 8 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1211 | 1104 | 172 | 20 | 0 |
| jet tagger e pequena | 16 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4756 | 4256 | 320 | 20 | 0 |
| jet tagger e pequena | 16 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1347 | 1104 | 108 | 20 | 0 |
| conv1D e jet tagger | 8 | não | jet_conv | 48 -> conv 14x8 -> conv 12x8 -> 32 -> 5 | 3653 | 6544 | 894 | 20 | 0 |
| conv1D e jet tagger | 8 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4493 | 4256 | 576 | 20 | 0 |
| as sete | 8 | não | jet_linear | 16 -> 5 | 138 | 80 | 36 | 20 | 0 |
| as sete | 8 | não | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1212 | 1104 | 172 | 20 | 0 |
| as sete | 8 | não | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4493 | 4256 | 576 | 20 | 0 |
| as sete | 8 | não | jet_podada | 16 -> 64 -> 32 -> 32 -> 5 | 4493 | 4256 | 576 | 20 | 0 |
| as sete | 8 | não | jet_norm_lote | 16 -> 64 -> 32 -> 32 -> 5 | 4493 | 4256 | 576 | 20 | 0 |
| as sete | 8 | não | jet_larga | 16 -> 100 -> 100 -> 100 -> 100 -> 100 -> 5 | 44599 | 42100 | 5548 | 20 | 0 |
| as sete | 8 | não | jet_conv | 48 -> conv 14x8 -> conv 12x8 -> 32 -> 5 | 3653 | 6544 | 894 | 20 | 0 |
| jet tagger, inteiro e podado | 1 | sim | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4362 | 4256 | 4261 | 20 | 0 |
| jet tagger, inteiro e podado | 1 | sim | jet_podada | 16 -> 64 -> 32 -> 32 -> 5 | 301 | 4256 | 200 | 20 | 0 |
| só o jet tagger podado | 1 | não | jet_podada | 16 -> 64 -> 32 -> 32 -> 5 | 4393 | 4256 | 4288 | 20 | 0 |
| só o jet tagger podado | 1 | sim | jet_podada | 16 -> 64 -> 32 -> 32 -> 5 | 301 | 4256 | 200 | 20 | 0 |
| as seis densas | 1 | sim | jet_linear | 16 -> 5 | 86 | 80 | 101 | 20 | 0 |
| as seis densas | 1 | sim | jet_mlp_b | 16 -> 32 -> 16 -> 5 | 1160 | 1104 | 1135 | 20 | 0 |
| as seis densas | 1 | sim | jet_tagger | 16 -> 64 -> 32 -> 32 -> 5 | 4362 | 4256 | 4261 | 20 | 0 |
| as seis densas | 1 | sim | jet_podada | 16 -> 64 -> 32 -> 32 -> 5 | 301 | 4256 | 200 | 20 | 0 |
| as seis densas | 1 | sim | jet_norm_lote | 16 -> 64 -> 32 -> 32 -> 5 | 4358 | 4256 | 4257 | 20 | 0 |
| as seis densas | 1 | sim | jet_larga | 16 -> 100 -> 100 -> 100 -> 100 -> 100 -> 5 | 42521 | 42100 | 42056 | 20 | 0 |
