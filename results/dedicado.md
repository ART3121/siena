# O circuito dedicado e o botão de multiplicadores

Escrito por experiments/demo_dedicado.py. Cada linha é um acelerador escrito por
siena/dataflow_handshake.py (em camadas) ou siena/npu_fixed.py (em série) e conferido bit a bit
no Icarus com 30 jatos. Tempos em ciclos.
A coluna NPU é a mesma rede na NPU de um MAC (as entradas, uma por ciclo, mais a conta).

## Em camadas

| rede | botão | multiplicadores por camada | latência prevista | latência medida | um jato a cada | NPU | erros |
|---|---|---|---|---|---|---|---|
| jet_linear | 1 | 1 | 83 | 83 | 84 | 100 | 0 |
| jet_linear | 2 | 1x2 | 43 | 43 | 44 | 100 | 0 |
| jet_linear | 3 | 1x3 | 33 | 33 | 34 | 100 | 0 |
| jet_linear | 5 | 5 | 19 | 19 | 20 | 100 | 0 |
| jet_linear | 20 | 5x4 | 7 | 7 | 8 | 100 | 0 |
| jet_linear | 80 | 5x16 | 4 | 4 | 5 | 100 | 0 |
| jet_mlp_b | 3 | 1 + 1 + 1 | 1113 | 1113 | 516 | 1132 | 0 |
| jet_mlp_b | 8 | 4 + 1x3 + 1 | 393 | 393 | 180 | 1132 | 0 |
| jet_mlp_b | 16 | 8 + 2x3 + 1x2 | 201 | 201 | 92 | 1132 | 0 |
| jet_mlp_b | 53 | 11x2 + 2x11 + 1x8 | 67 | 67 | 28 | 1132 | 0 |
| jet_mlp_b | 200 | 11x8 + 16x4 + 5x8 | 25 | 25 | 12 | 1132 | 0 |
| jet_mlp_b | 1104 | 32x16 + 16x32 + 5x16 | 12 | 12 | 5 | 1132 | 0 |
| jet_tagger | 4 | 1 + 1 + 1 + 1 | 4268 | 4268 | 2052 | 4288 | 0 |
| jet_tagger | 8 | 2 + 3 + 2 + 1 | 1900 | 1900 | 708 | 4288 | 0 |
| jet_tagger | 16 | 4 + 3x2 + 4 + 1x2 | 956 | 956 | 356 | 4288 | 0 |
| jet_tagger | 32 | 8 + 1x13 + 8 + 1x3 | 483 | 483 | 164 | 4288 | 0 |
| jet_tagger | 64 | 16 + 2x13 + 16 + 1x6 | 250 | 250 | 84 | 4288 | 0 |
| jet_tagger | 133 | 32 + 4x13 + 32 + 1x16 | 126 | 126 | 44 | 4288 | 0 |
| jet_tagger | 266 | 64 + 8x13 + 32x2 + 1x32 | 69 | 69 | 24 | 4288 | 0 |
| jet_tagger | 532 | 64x2 + 16x13 + 32x4 + 5x11 | 41 | 41 | 14 | 4288 | 0 |
| jet_tagger | 1064 | 64x4 + 32x13 + 32x8 + 5x16 | 27 | 27 | 9 | 4288 | 0 |
| jet_tagger | 2128 | 64x8 + 32x22 + 32x16 + 5x32 | 20 | 20 | 7 | 4288 | 0 |
| jet_tagger | 4256 | 64x16 + 32x64 + 32x32 + 5x32 | 16 | 16 | 5 | 4288 | 0 |
| jet_podada | 4 | 1 + 1 + 1 + 1 | 4268 | 4268 | 2052 | 4288 | 0 |
| jet_podada | 133 | 32 + 4x13 + 32 + 1x16 | 126 | 126 | 44 | 4288 | 0 |
| jet_norm_lote | 4 | 1 + 1 + 1 + 1 | 4268 | 4268 | 2052 | 4288 | 0 |
| jet_norm_lote | 20 | 6 + 8 + 4 + 1x2 | 780 | 780 | 260 | 4288 | 0 |
| jet_norm_lote | 133 | 32 + 4x13 + 32 + 1x16 | 126 | 126 | 44 | 4288 | 0 |
| jet_norm_lote | 700 | 22x8 + 32x8 + 16x11 + 5x16 | 34 | 34 | 12 | 4288 | 0 |
| jet_larga | 6 | 1 + 1 + 1 + 1 + 1 + 1 | 42118 | 42118 | 10004 | 42140 | 0 |
| jet_larga | 32 | 3 + 4x2 + 7 + 6 + 6 + 1x2 | 6962 | 6962 | 1704 | 42140 | 0 |
| jet_larga | 128 | 6x2 + 10x3 + 10x3 + 25 + 25 + 1x6 | 1719 | 1719 | 404 | 42140 | 0 |
| jet_larga | 505 | 50 + 25x5 + 100 + 100 + 100 + 5x6 | 447 | 447 | 104 | 42140 | 0 |
| jet_larga | 2000 | 100x2 + 100x5 + 100x4 + 100x4 + 100x4 + 5x20 | 126 | 126 | 29 | 42140 | 0 |

## Em série

A latência conta da primeira entrada ao fim, com as entradas uma por ciclo.

| rede | MACs | pula pesos nulos | latência prevista | latência medida | erros |
|---|---|---|---|---|---|
| jet_linear | 1 | não | 100 | 100 | 0 |
| jet_mlp_b | 1 | não | 1132 | 1132 | 0 |
| jet_tagger | 1 | não | 4288 | 4288 | 0 |
| jet_tagger | 2 | não | 2176 | 2176 | 0 |
| jet_tagger | 4 | não | 1120 | 1120 | 0 |
| jet_tagger | 8 | não | 576 | 576 | 0 |
| jet_tagger | 16 | não | 320 | 320 | 0 |
| jet_tagger | 32 | não | 192 | 192 | 0 |
| jet_tagger | 64 | não | 176 | 176 | 0 |
| jet_tagger | 1 | sim | 4261 | 4261 | 0 |
| jet_podada | 1 | não | 4288 | 4288 | 0 |
| jet_podada | 1 | sim | 200 | 200 | 0 |
| jet_larga | 1 | não | 42140 | 42140 | 0 |
| jet_larga | 8 | não | 5548 | 5548 | 0 |
| jet_conv | 1 | não | 6608 | 6608 | 0 |
| jet_conv | 8 | não | 894 | 894 | 0 |
| tile_cnn | 1 | não | 21147 | 21147 | 0 |
| tile_cnn | 2 | não | 10603 | 10603 | 0 |
| tile_cnn | 4 | não | 5331 | 5331 | 0 |
| tile_cnn | 8 | não | 2695 | 2695 | 0 |
| tile_cnn | 16 | não | 1377 | 1377 | 0 |
