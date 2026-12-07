# Síntese para Cyclone V com o Yosys

Escrito por experiments/sintetiza.py. Contagem de células depois de synth_intel_alm (família
cyclonev), sem pinos. É estimativa de síntese: não há posicionamento, roteamento nem
frequência máxima, e o Quartus pode contar diferente. LUTs inclui as células de soma.
MLAB é contado em células de 32 palavras de 1 bit (a regra do Yosys para memória em LUT).

## NPU, uma por conjunto de redes

| conjunto | blocos gerados | memória de pesos | LUTs | registros | multiplicadores | M10K | MLAB |
|---|---|---|---|---|---|---|---|
| só a linear | nenhum | 128 | 226 | 129 | 1 | 1 | 48 |
| só a pequena | ReLU | 2048 | 290 | 110 | 1 | 5 | 12 |
| só o jet tagger | ReLU | 8192 | 345 | 130 | 1 | 18 | 14 |
| só a de normalização em lote | ReLU | 8192 | 356 | 128 | 1 | 14 | 14 |
| só a larga | ReLU | 65536 | 382 | 140 | 1 | 99 | 16 |
| só a conv1D | ReLU, conv1D | 4096 | 370 | 179 | 1 | 8 | 30 |
| linear e pequena | ReLU | 2048 | 297 | 111 | 1 | 5 | 12 |
| jet tagger, inteiro e podado | ReLU | 8192 | 345 | 130 | 1 | 18 | 14 |
| jet tagger e pequena | ReLU | 8192 | 345 | 130 | 1 | 18 | 14 |
| conv1D e jet tagger | ReLU, conv1D | 8192 | 410 | 193 | 1 | 18 | 30 |
| as seis densas | ReLU, deslocador variável | 65536 | 575 | 156 | 1 | 131 | 22 |
| as sete | ReLU, conv1D, deslocador variável | 65536 | 632 | 216 | 1 | 131 | 36 |
| jet tagger e pequena | ReLU, 2 MACs | 4096 | 599 | 176 | 2 | 20 | 14 |
| jet tagger e pequena | ReLU, 4 MACs | 2048 | 1076 | 323 | 4 | 20 | 66 |
| jet tagger e pequena | ReLU, 8 MACs | 1024 | 2070 | 568 | 8 | 24 | 118 |
| jet tagger e pequena | ReLU, 16 MACs | 512 | 4049 | 1061 | 16 | 32 | 222 |
| conv1D e jet tagger | ReLU, conv1D, 8 MACs | 1024 | 2178 | 632 | 8 | 24 | 134 |
| as sete | ReLU, conv1D, deslocador variável, 8 MACs | 8192 | 3204 | 651 | 8 | 136 | 140 |
| jet tagger, inteiro e podado | ReLU, pula nulos | 8192 | 330 | 142 | 1 | 25 | 14 |
| só o jet tagger podado | ReLU | 8192 | 345 | 130 | 1 | 18 | 14 |
| só o jet tagger podado | ReLU, pula nulos | 256 | 325 | 137 | 1 | 3 | 14 |
| as seis densas | ReLU, deslocador variável, pula nulos | 65536 | 590 | 167 | 1 | 195 | 22 |

## Circuito dedicado em série (a rede fixa em memória)

| circuito | MACs | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |
|---|---|---|---|---|---|---|---|
| jet_linear, 1 MACs | 1 | 100 | 227 | 125 | 1 | 1 | 10 |
| jet_mlp_b, 1 MACs | 1 | 1132 | 285 | 110 | 1 | 5 | 0 |
| jet_tagger, 1 MACs | 1 | 4288 | 340 | 125 | 1 | 18 | 0 |
| jet_tagger, 2 MACs | 2 | 2176 | 586 | 170 | 2 | 20 | 0 |
| jet_tagger, 4 MACs | 4 | 1120 | 1063 | 316 | 4 | 17 | 52 |
| jet_tagger, 8 MACs | 8 | 576 | 2044 | 561 | 8 | 21 | 104 |
| jet_tagger, 16 MACs | 16 | 320 | 4005 | 1053 | 16 | 28 | 208 |
| jet_tagger, 32 MACs | 32 | 192 | 7969 | 3119 | 32 | 13 | 416 |
| jet_tagger, 64 MACs | 64 | 176 | 16254 | 5732 | 64 | 26 | 832 |
| jet_tagger, 1 MACs, pula nulos | 1 | 4261 | 325 | 135 | 1 | 25 | 0 |
| jet_podada, 1 MACs | 1 | 4288 | 340 | 125 | 1 | 18 | 0 |
| jet_podada, 1 MACs, pula nulos | 1 | 200 | 320 | 130 | 1 | 3 | 0 |
| jet_larga, 1 MACs | 1 | 42140 | 371 | 137 | 1 | 99 | 0 |
| jet_larga, 8 MACs | 8 | 5548 | 1706 | 480 | 8 | 102 | 80 |
| jet_conv, 1 MACs | 1 | 6608 | 368 | 161 | 1 | 8 | 0 |
| jet_conv, 8 MACs | 8 | 894 | 1940 | 804 | 8 | 5 | 96 |
| tile_cnn, 1 MACs | 1 | 21147 | 651 | 217 | 1 | 35 | 0 |
| tile_cnn, 2 MACs | 2 | 10603 | 943 | 272 | 2 | 37 | 0 |
| tile_cnn, 4 MACs | 4 | 5331 | 1574 | 394 | 4 | 41 | 0 |
| tile_cnn, 8 MACs | 8 | 2695 | 2757 | 647 | 8 | 50 | 0 |
| tile_cnn, 16 MACs | 16 | 1377 | 5370 | 1161 | 16 | 67 | 0 |

## Circuito dedicado em camadas, por botão

| circuito | multiplicadores por camada | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |
|---|---|---|---|---|---|---|---|
| jet_linear, botão 1 | 1 | 83 | 296 | 265 | 1 | 1 | 0 |
| jet_linear, botão 5 | 5 | 19 | 808 | 338 | 5 | 2 | 0 |
| jet_mlp_b, botão 3 | 1 + 1 + 1 | 1113 | 1107 | 1364 | 3 | 4 | 0 |
| jet_mlp_b, botão 8 | 4 + 1x3 + 1 | 393 | 1482 | 1562 | 8 | 4 | 0 |
| jet_mlp_b, botão 16 | 8 + 2x3 + 1x2 | 201 | 1995 | 1776 | 16 | 6 | 0 |
| jet_mlp_b, botão 53 | 11x2 + 2x11 + 1x8 | 67 | 3548 | 2119 | 52 | 16 | 0 |
| jet_tagger, botão 4 | 1 + 1 + 1 + 1 | 4268 | 2598 | 3721 | 4 | 11 | 0 |
| jet_tagger, botão 8 | 2 + 3 + 2 + 1 | 1900 | 3236 | 3993 | 8 | 10 | 0 |
| jet_tagger, botão 16 | 4 + 3x2 + 4 + 1x2 | 956 | 3869 | 4185 | 16 | 12 | 0 |
| jet_tagger, botão 32 | 8 + 1x13 + 8 + 1x3 | 483 | 5291 | 4774 | 32 | 13 | 0 |
| jet_tagger, botão 64 | 16 + 2x13 + 16 + 1x6 | 250 | 8359 | 5572 | 64 | 25 | 0 |
| jet_tagger, botão 133 | 32 + 4x13 + 32 + 1x16 | 126 | 14959 | 6753 | 132 | 40 | 0 |
| jet_tagger, botão 266 | 64 + 8x13 + 32x2 + 1x32 | 69 | 23245 | 7816 | 264 | 79 | 0 |
| jet_tagger, botão 532 | 64x2 + 16x13 + 32x4 + 5x11 | 41 | 37605 | 14220 | 519 | 0 | 0 |
| jet_podada, botão 4 | 1 + 1 + 1 + 1 | 4268 | 2433 | 3457 | 4 | 10 | 0 |
| jet_podada, botão 133 | 32 + 4x13 + 32 + 1x16 | 126 | 14042 | 6278 | 132 | 4 | 0 |

## Circuito do alkaid (todo em paralelo, registro a cada 5 somadores)

| rede | multiplicadores pedidos | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |
|---|---|---|---|---|---|---|---|
| jet_mlp_b | 0 | 11 | 38771 | 16270 | 0 | 0 | 0 |
| jet_tagger | 0 | 14 | 137707 | 54368 | 0 | 0 | 0 |

## A rede em C± em um processador SAPHO (programa e pesos em memória)

| processador | palavra (bits) | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |
|---|---|---|---|---|---|---|---|
| jet_tagger_laco | 32 | 66644 | 837 | 123 | 3 | 19 | 32 |
| jet_tagger_dirac | 32 | 15564 | 867 | 130 | 3 | 60 | 32 |
| jet_tagger_laco_b27 | 27 | 66644 | 582 | 104 | 1 | 16 | 27 |
| jet_tagger_dirac_b27 | 27 | 15564 | 645 | 111 | 1 | 57 | 27 |

## Um processador SAPHO com a NPU da rede no link (o processador, o adaptador e a rede em série)

| circuito | palavra (bits) | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |
|---|---|---|---|---|---|---|---|
| jet_tagger_link, só o processador | 13 |  | 177 | 134 | 0 | 0 | 0 |
| jet_tagger_link com a NPU de jet_tagger, 1 MAC | 13 | 4413 | 530 | 280 | 1 | 18 | 13 |
| jet_tagger_link com a NPU de jet_tagger, 16 MACs | 13 | 473 | 4086 | 1115 | 16 | 28 | 208 |
| jet_tagger_link com a NPU de jet_tagger, 64 MACs | 13 | 329 | 15752 | 5170 | 64 | 26 | 832 |
| jet_tagger_link_semlaco, só o processador | 13 |  | 69 | 52 | 0 | 0 | 0 |
| jet_tagger_link_semlaco com a NPU de jet_tagger, 64 MACs | 13 | 238 | 15649 | 5088 | 64 | 26 | 832 |
| tile_cnn_link, só o processador | 18 |  | 189 | 153 | 0 | 0 | 0 |
| tile_cnn_link com a NPU de tile_cnn, 1 MAC | 18 | 21200 | 817 | 391 | 1 | 35 | 0 |
| tile_cnn_link com a NPU de tile_cnn, 16 MACs | 18 | 1430 | 5317 | 1065 | 16 | 67 | 0 |
