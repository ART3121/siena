# Os circuitos do experimento do HITS no Quartus

Escrito por experiments/hits_online/hits_quartus.py: quartus_map, quartus_fit e quartus_sta, com o
topo sozinho e as portas em pinos virtuais. A frequência é a Restricted Fmax do quartus_sta, a menor
entre os modelos lentos, com uma semente e cada relógio restrito ao período da coluna. As folgas são
as piores entre todos os modelos, no período pedido.

| circuito | o que é | peça | período pedido (ns) | ALMs | registros | blocos DSP | M10K | bits de memória | Fmax (MHz) | folga de setup (ns) | folga de hold (ns) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| online_m16 | arranjo A inteiro: HITS, gatilho, fila, SAPHO e NPU de 16 MACs | 5CSEBA6U23I7 | 25 | 3979 de 41910 | 3424 | 19 de 112 | 58 de 553 | 367540 | 50.3 | +5.12 | +0.12 |
| online_m16_10ns | arranjo A inteiro: HITS, gatilho, fila, SAPHO e NPU de 16 MACs | 5CSEBA6U23I7 | 10 | 3982 de 41910 | 3416 | 19 de 112 | 58 de 553 | 367540 | 54.2 | -8.44 | +0.16 |
| frente_k5 | frente do arranjo B: HITS e sample_scale a 40 MHz, cross_sample, janela e camada 1 inteira | 5CGTFD9E5F35C7 | clk40 25 / clk_f 5 | 14492 de 113560 | 17674 | 227 de 342 | 7 de 1220 | 51180 | clk40 83.3 / clk_f 147.2 | clk40 +12.99 / clk_f -1.79 | clk40 +0.17 / clk_f +0.12 |
| camada2_k5 | camada 2 do circuito de fluxo (conv1d_1), 6 de 23 faixas | 5CGTFD9E5F35C7 | 5 | 13648 de 113560 | 37167 | 288 de 342 | 0 de 1220 | 0 | 117.5 | -3.51 | +0.13 |
| camada3_k5 | camada 3 do circuito de fluxo (dense), 5 de 13 faixas | 5CGTFD9E5F35C7 | 5 | 9045 de 113560 | 24346 | 280 de 342 | 0 de 1220 | 0 | 125.8 | -2.95 | +0.05 |
| camada4_k5 | camada 4 do circuito de fluxo (dense_1), 20 de 32 faixas | 5CGTFD9E5F35C7 | 5 | 5928 de 113560 | 12937 | 260 de 342 | 0 de 1220 | 0 | 132.9 | -2.52 | +0.13 |
| camada5_k5 | camada 5 do circuito de fluxo (dense_2), inteira | 5CGTFD9E5F35C7 | 5 | 582 de 113560 | 1297 | 4 de 342 | 0 de 1220 | 0 | 185.4 | -0.40 | +0.13 |

## Por bloco do circuito

Os nós logo abaixo do topo, de Fitter Resource Utilization by Entity (ALMs needed). Os pinos
virtuais são os ALMs do próprio topo: cada porta virtual gasta um LUT, que não existe quando o
circuito está ligado a outro. A soma difere um pouco dos ALMs da tabela de cima, que são os do
resumo do fitter.

| circuito | nó | ALMs | registros | blocos DSP | M10K |
|---|---|---|---|---|---|
| online_m16 | hits:u_hits | 1666 | 1768 | 3 | 7 |
| online_m16 | link_sapho:u_link | 8 | 22 | 0 | 0 |
| online_m16 | net_tile_cnn:u_net | 1964 | 1384 | 16 | 47 |
| online_m16 | tile_cnn_online:u_sapho | 136 | 62 | 0 | 1 |
| online_m16 | win_fifo:u_fifo | 32 | 99 | 0 | 3 |
| online_m16 | win_link:u_win_link | 36 | 5 | 0 | 0 |
| online_m16 | win_select:u_select | 33 | 84 | 0 | 0 |
| online_m16 | pinos virtuais (o topo) | 103 | 0 | 0 | 0 |
| online_m16_10ns | hits:u_hits | 1667 | 1804 | 3 | 7 |
| online_m16_10ns | link_sapho:u_link | 8 | 22 | 0 | 0 |
| online_m16_10ns | net_tile_cnn:u_net | 1965 | 1340 | 16 | 47 |
| online_m16_10ns | tile_cnn_online:u_sapho | 130 | 62 | 0 | 1 |
| online_m16_10ns | win_fifo:u_fifo | 36 | 99 | 0 | 3 |
| online_m16_10ns | win_link:u_win_link | 35 | 5 | 0 | 0 |
| online_m16_10ns | win_select:u_select | 36 | 84 | 0 | 0 |
| online_m16_10ns | pinos virtuais (o topo) | 103 | 0 | 0 | 0 |
| frente_k5 | cross_sample:u_cross | 7 | 29 | 0 | 0 |
| frente_k5 | hits:u_hits | 1692 | 1768 | 3 | 7 |
| frente_k5 | net_tile_cnn:u_net | 10664 | 15877 | 224 | 0 |
| frente_k5 | sample_scale:u_scale | 6 | 0 | 0 | 0 |
| frente_k5 | pinos virtuais (o topo) | 2056 | 0 | 0 | 0 |
| camada2_k5 | stream_layer:u_layer1 | 12362 | 33134 | 288 | 0 |
| camada2_k5 | stream_window:u_window | 813 | 4033 | 0 | 0 |
| camada2_k5 | pinos virtuais (o topo) | 472 | 0 | 0 | 0 |
| camada3_k5 | stream_layer:u_layer1 | 7970 | 22889 | 280 | 0 |
| camada3_k5 | stream_window:u_window | 183 | 1457 | 0 | 0 |
| camada3_k5 | pinos virtuais (o topo) | 892 | 0 | 0 | 0 |
| camada4_k5 | stream_layer:u_layer1 | 5368 | 12104 | 260 | 0 |
| camada4_k5 | stream_window:u_window | 2 | 833 | 0 | 0 |
| camada4_k5 | pinos virtuais (o topo) | 558 | 0 | 0 | 0 |
| camada5_k5 | stream_layer:u_layer1 | 308 | 848 | 4 | 0 |
| camada5_k5 | stream_window:u_window | 39 | 449 | 0 | 0 |
| camada5_k5 | pinos virtuais (o topo) | 234 | 0 | 0 | 0 |

## Blocos DSP

Os modos são os de Fitter DSP Block Usage Summary. Um bloco da Cyclone V faz dois produtos de até
18x18 ou um de até 27x27. Dois produtos somados um ao outro vão para um bloco só (Sum of two
18x18); um produto sem par fica sozinho no bloco enquanto há blocos de sobra (Two Independent
18x18 com um produto só).

| circuito | produtos | blocos | modos dos blocos |
|---|---|---|---|
| online_m16 | 20 | 19 | 1 Two Independent 18x18, 18 Independent 27x27 |
| online_m16_10ns | 20 | 19 | 1 Two Independent 18x18, 18 Independent 27x27 |
| frente_k5 | 228 | 227 | 225 Two Independent 18x18, 2 Independent 27x27 |
| camada2_k5 | 576 | 288 | 288 Sum of two 18x18 |
| camada3_k5 | 560 | 280 | 280 Sum of two 18x18 |
| camada4_k5 | 260 | 260 | 260 Independent 27x27 |
| camada5_k5 | 7 | 4 | 1 Two Independent 18x18, 3 Sum of two 18x18 |

## O circuito de fluxo inteiro a K = 5, pela conta

Dedução, não medida. Cada linha é o nó da camada no pedaço compilado (stream_layer; na camada 1,
net_tile_cnn da frente, com a janela) vezes as faixas da camada sobre as faixas medidas. A
frequência é a do pedaço, um teto para a camada inteira. Nenhuma peça da família compilada tem
os blocos DSP da soma.

| camada | medido em | faixas medidas | faixas da camada | produtos da camada | ALMs | registros | blocos DSP | Fmax do pedaço (MHz) |
|---|---|---|---|---|---|---|---|---|
| 1 | frente_k5 | todas |  | 224 | 10664 | 15877 | 224 | 147.2 |
| 2 | camada2_k5 | 6 | 23 | 2208 | 47389 | 127014 | 1104 | 117.5 |
| 3 | camada3_k5 | 5 | 13 | 1456 | 20721 | 59511 | 728 | 125.8 |
| 4 | camada4_k5 | 20 | 32 | 416 | 8588 | 19366 | 416 | 132.9 |
| 5 | camada5_k5 | 1 | 1 | 7 | 308 | 848 | 4 | 185.4 |
| soma das camadas 1, 2, 3, 4, 5 | | | | 4311 | 87671 | 222616 | 2476 | 117.5 |

## O que limita cada relógio

Os tipos de caminho a até 1 ns da pior folga de setup de cada relógio de chegada, nos modelos
lentos, do pior para o melhor (no máximo 5 por relógio). O atraso é o dos dados no pior caminho
do tipo; registros de chegada são os que têm um caminho assim. Os nomes são os do quartus_sta,
com * no lugar dos índices: os dois últimos níveis da hierarquia. Um nome com ~ é de um registro
que o Quartus pôs dentro de um bloco DSP ou de uma memória em bloco.

| circuito | relógio | de | até | pior folga (ns) | atraso (ns) | registros de chegada |
|---|---|---|---|---|---|---|
| online_m16 | clk | `ram:u_ram\|ram_block*~PORT_B_WRITE_ENABLE_REG` | `mac:g_mac[*].u_mac\|acc[*]` | +5.12 | 17.32 | 237 |
| online_m16_10ns | clk | `ram:u_ram\|ram_block*~PORT_B_WRITE_ENABLE_REG` | `mac:g_mac[*].u_mac\|acc[*]` | -8.44 | 15.69 | 160 |
| frente_k5 | clk40 | `noise_gauss:gauss.noise_dist\|noise_out[*]` | `adc:clip\|out[*]` | +12.99 | 11.80 | 13 |
| frente_k5 | clk_f | `rom:g_wmem.u_weights\|data[*]` | `mac_tree:g_lane[*].u_mac\|tree[*]` | -1.79 | 6.80 | 3740 |
| frente_k5 | clk_f | `stream_seq:u_seq\|e[*]` | `stream_sel:u_sel\|x_lanes[*]` | -1.73 | 6.71 | 196 |
| frente_k5 | clk_f | `stream_sel:u_sel\|x_lanes[*]` | `mac_tree:g_lane[*].u_mac\|tree[*]` | -1.35 | 6.38 | 306 |
| frente_k5 | clk_f | `stream_sel:u_sel\|x_reg[*]` | `stream_sel:u_sel\|x_lanes[*]` | -1.10 | 5.78 | 7 |
| frente_k5 | clk_f | `stream_seq:u_seq\|e[*]` | `mac_tree:g_lane[*].u_mac\|Mult*~*` | -1.00 | 5.99 | 4 |
| camada2_k5 | clk | `rom:g_wmem.u_weights\|data[*]` | `mac_tree:g_lane[*].u_mac\|Add*~mac_pl[*][*]` | -3.51 | 8.53 | 912 |
| camada2_k5 | clk | `stream_seq:u_seq\|e[*]` | `stream_sel:u_sel\|x_lanes[*]` | -3.12 | 7.86 | 65 |
| camada2_k5 | clk | `stream_sel:u_sel\|x_lanes[*]` | `mac_tree:g_lane[*].u_mac\|Add*~mac_pl[*][*]` | -2.93 | 7.93 | 532 |
| camada3_k5 | clk | `rom:g_wmem.u_weights\|data[*]` | `mac_tree:g_lane[*].u_mac\|Add*~mac_pl[*][*]` | -2.95 | 7.98 | 5402 |
| camada3_k5 | clk | `stream_sel:u_sel\|x_reg[*]` | `stream_sel:u_sel\|x_lanes[*]` | -2.87 | 7.89 | 14 |
| camada3_k5 | clk | `stream_sel:u_sel\|x_reg[*]` | `mac_tree:g_lane[*].u_mac\|Add*~*` | -2.18 | 7.20 | 5 |
| camada4_k5 | clk | `rom:g_wmem.u_weights\|data[*]` | `mac_tree:g_lane[*].u_mac\|tree[*]` | -2.52 | 7.57 | 3300 |
| camada4_k5 | clk | `stream_seq:u_seq\|e[*]` | `stream_sel:u_sel\|x_lanes[*]` | -2.03 | 7.05 | 22 |
| camada4_k5 | clk | `mac_tree:g_lane[*].u_mac\|tree[*]` | `mac_tree:g_lane[*].u_mac\|tree[*]` | -1.79 | 6.11 | 5 |
| camada4_k5 | clk | `stream_sel:u_sel\|x_lanes[*]` | `mac_tree:g_lane[*].u_mac\|tree[*]` | -1.77 | 6.79 | 132 |
| camada4_k5 | clk | `stream_sel:u_sel\|x_reg[*]` | `stream_sel:u_sel\|x_lanes[*]` | -1.67 | 6.71 | 4 |
| camada5_k5 | clk | `mac_tree:g_lane[*].u_mac\|acc[*]` | `stream_out:u_out\|y[*]` | -0.40 | 5.17 | 16 |
| camada5_k5 | clk | `stream_seq:u_seq\|e[*]` | `rom:g_wmem.u_weights\|data[*]` | +0.40 | 4.71 | 3 |
| camada5_k5 | clk | `stream_seq:u_seq\|e[*]` | `stream_sel:u_sel\|x_lanes[*]` | +0.46 | 4.31 | 3 |
| camada5_k5 | clk | `stream_seq:u_seq\|e[*]` | `Add*~*\|ENA_DFF*` | +0.57 | 4.53 | 1 |

## A travessia entre os relógios

Os caminhos que saem de um relógio e chegam em outro. Os relógios são declarados relacionados e
não há exceção de tempo, então o quartus_sta confere a travessia como um caminho síncrono. O pior
caminho de cada análise entre os quatro modelos; a relação é o prazo que o caminho recebeu.

| circuito | de | para | análise | pior folga (ns) | relação (ns) | partida | chegada | modelo |
|---|---|---|---|---|---|---|---|---|
| frente_k5 | clk40 | clk_f | setup | +1.74 | 5 | `cross_sample:u_cross\|word[7]` | `cross_sample:u_cross\|x_dst[7]` | 7_H5_slow_1100mv_85c |
| frente_k5 | clk40 | clk_f | hold | +0.21 | 0 | `cross_sample:u_cross\|tick` | `cross_sample:u_cross\|sync[0]` | MIN_fast_1100mv_0c |

## A memória de comandos da NPU

O aviso crítico 127002 diz que o Quartus não leu o .hex da memória de comandos e a zerou. Ele
põe em bloco de RAM só as colunas de bits que valem zero em todas as palavras do arquivo, e é
essa parte que ele zera; as outras colunas ficam em lógica. Conferido num circuito à parte, que
lê a mesma memória em cada endereço com os dados em pinos: os bits em lógica são os que o
quartus_map informa como presos em VCC ou GND.

| circuito | arquivo | palavras x bits | colunas nulas no arquivo | colunas em RAM | bits em lógica | iguais ao arquivo | diferentes | sem valor fora das colunas nulas |
|---|---|---|---|---|---|---|---|---|
| online_m16 | net/comandos.hex | 8 x 52 | 28 | 28 | 192 | 192 | 0 | 0 |
| online_m16_10ns | net/comandos.hex | 8 x 52 | 28 | 28 | 192 | 192 | 0 | 0 |

## Avisos críticos do Quartus

| código | o que é | circuitos |
|---|---|---|
| 127002 | o Quartus não lê o .hex do $readmemh como arquivo de memória dele e zera a parte da memória de comandos da NPU que pôs em bloco de RAM. Sem efeito no conteúdo: ver a seção da memória de comandos | online_m16, online_m16_10ns |
| 127005 | o arquivo de memória tem menos palavras que a memória (a ROM de pesos de uma camada de fluxo tem E palavras; a memória de instruções do SAPHO, as do programa): o resto fica em zero e não é lido | online_m16, online_m16_10ns, frente_k5, camada2_k5, camada3_k5, camada4_k5, camada5_k5 |
| 169085 | os relógios não têm pino escolhido: não há placa | online_m16, online_m16_10ns, frente_k5, camada2_k5, camada3_k5, camada4_k5, camada5_k5 |
| 332148 | o período pedido não foi atingido: é a folga negativa da tabela | online_m16_10ns, frente_k5, camada2_k5, camada3_k5, camada4_k5, camada5_k5 |
