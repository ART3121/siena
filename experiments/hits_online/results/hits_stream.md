# O HITS ligado direto ao circuito de fluxo de uma rede

Escrito por experiments/hits_online/hits_stream.py. Sem processador e sem gatilho: o HITS dá uma
amostra por cruzamento a 40 MHz, cross_sample a leva ao relógio rápido (K vezes 40 MHz) e o circuito
do modo stream do siena dá uma amplitude por amostra. Tudo em simulação; nenhum relógio foi medido,
e o circuito de fluxo nunca passou por posicionamento e roteamento.

Erro da amplitude em contagens do ADC, contra a energia do acerto do HITS cujo pico é a amostra
central da janela (zero quando não há). "Com acerto": só as janelas com acerto no centro. "Todos":
todos os cruzamentos, como o artigo da CNN conta (janelas de passo 1). As redes de
experiments/redes_pequenas têm pesos aleatórios: nelas valem o ritmo, a latência e o bit a bit,
e as colunas de erro não medem nada.

| rodada | rede | pulso | relógio (MHz) | K | multiplicadores | ocupação | cruzamentos | saídas | erros bit a bit | intervalo das saídas | latência (prevista) | com acerto: rede | amostra central | ajuste à forma | todos, RMS: rede / central / ajuste |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| occ0.05_k5 | tile_cnn | fenics | 200 | 5 | 4311 | 33 | 356400 | 356385 | 0 | 5 | 67 (67) | -1.9 / 8.5 | 0.3 / 4.3 | 0.3 / 3.8 | 1.8 / 4.1 / 3.6 |
| occ1_k5 | tile_cnn | fenics | 200 | 5 | 4311 | 655 | 71280 | 71265 | 0 | 5 | 67 (67) | -3.0 / 7.4 | 0.0 / 4.9 | 0.1 / 5.1 | 1.9 / 4.6 / 4.9 |
| occ10_k5 | tile_cnn | fenics | 200 | 5 | 4311 | 6554 | 35640 | 35625 | 0 | 5 | 67 (67) | -7.5 / 9.2 | 2.5 / 11.4 | 2.0 / 13.8 | 4.7 / 9.8 / 11.8 |
| occ1_k8 | tile_cnn | fenics | 320 | 8 | 2640 | 655 | 35640 | 35629 | 0 | 8 | 77 (77) | -3.4 / 7.5 | -0.1 / 5.1 | 0.1 / 5.5 | 1.9 / 4.5 / 4.7 |
| mlp_occ1_k5 | tile_mlp | fenics | 200 | 5 | 40 | 655 | 71280 | 71269 | 0 | 5 | 49 (49) | -29.3 / 29.8 | 0.0 / 4.9 | 0.1 / 5.1 | 4.8 / 4.6 / 4.9 |
| mlp_occ1_k10 | tile_mlp | fenics | 400 | 10 | 21 | 655 | 71280 | 71273 | 0 | 10 | 66 (66) | -29.3 / 29.8 | 0.0 / 4.9 | 0.1 / 5.1 | 4.8 / 4.6 / 4.9 |
| cnn_same_occ1_k5 | tile_cnn_same | fenics | 200 | 5 | 114 | 655 | 71280 | 71272 | 0 | 5 | 35 (35) | -29.1 / 29.5 | 0.0 / 4.9 | 0.1 / 5.1 | 6.2 / 4.6 / 4.9 |
| cnn_same_occ1_k10 | tile_cnn_same | fenics | 400 | 10 | 57 | 655 | 71280 | 71275 | 0 | 10 | 45 (45) | -29.1 / 29.5 | 0.0 / 4.9 | 0.1 / 5.1 | 6.2 / 4.6 / 4.9 |
| cnn_valid_occ1_k5 | tile_cnn_valid | fenics | 200 | 5 | 46 | 655 | 71280 | 71272 | 0 | 5 | 33 (33) | -35.5 / 42.3 | 0.0 / 4.9 | 0.1 / 5.1 | 8.7 / 4.6 / 4.9 |
| cnn_valid_occ1_k10 | tile_cnn_valid | fenics | 400 | 10 | 23 | 655 | 71280 | 71275 | 0 | 10 | 43 (43) | -35.5 / 42.3 | 0.0 / 4.9 | 0.1 / 5.1 | 8.7 / 4.6 / 4.9 |

Média / desvio nas colunas "com acerto". A ocupação é em 1/65536 dos cruzamentos cheios
(a máscara do HITS tem 2340 de 3564). Os multiplicadores são a conta do planejador de
siena/dataflow_stream.py, com os produtos que caem no preenchimento.
