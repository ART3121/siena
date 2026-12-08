# O HITS alimentando o SAPHO com a NPU da tile_cnn

Escrito por experiments/hits_online/hits_online.py. Um circuito só, num relógio só (um ciclo por
cruzamento, 40 MHz): o HITS gera as amostras de um canal, o gatilho (máximo local acima do limiar)
põe a janela de 7 amostras numa fila, o SAPHO a tira pelo link 1 e entrega à NPU no link 0, e a
amplitude sai na porta 0. Tudo em simulação; a área e a frequência deste circuito no Quartus estão
em hits_quartus.md.

Ocupação em 1/65536 dos cruzamentos cheios (a máscara tem 2340 de 3564). Erro da amplitude em
contagens do ADC, contra a energia do acerto do HITS, só nas janelas com acerto no centro.

| rodada | pulso | MACs | ocupação | órbitas | acertos | janelas oferecidas | aceitas | perdidas | saídas | erros bit a bit | ciclos por janela | CNN: média / desvio | amostra central: média / desvio | ajuste à forma: média / desvio |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| occ0.05_m16 | fenics | 16 | 33 | 150 | 173 | 98 | 98 | 0 | 98 | 0 | 1432 | -2.1 / 8.9 | 1.3 / 4.1 | 0.8 / 3.7 |
| occ1_m16 | fenics | 16 | 655 | 30 | 705 | 408 | 83 | 325 | 74 | 0 | 1432 | -2.4 / 7.7 | 0.8 / 4.3 | 0.7 / 4.3 |
| occ10_m16 | fenics | 16 | 6554 | 10 | 2395 | 1112 | 33 | 1079 | 24 | 0 | 1432 | -7.5 / 10.4 | 4.6 / 8.6 | 3.1 / 9.8 |
| occ0.05_m1 | fenics | 1 | 33 | 40 | 42 | 23 | 15 | 8 | 6 | 0 | 21202 | -2.2 / 6.7 | 1.4 / 4.2 | 1.2 / 3.5 |
| occ0.05_m16_crrc | crrc | 16 | 33 | 150 | 173 | 110 | 110 | 0 | 110 | 0 | 1432 | -6.0 / 9.5 | 0.4 / 4.1 | 0.3 / 3.1 |

As três colunas de erro são sobre todas as janelas oferecidas, aceitas ou não: nas perdidas a
CNN foi calculada pelo modelo de referência, que nas processadas deu os mesmos bits do hardware.

## Quantas janelas por segundo cabem

Ciclos por janela previstos pela latência da série (siena/npu_fixed.py) mais os ciclos do link
medidos na simulação de 16 MACs. Na forma em série a tile_cnn aceita no máximo 16 MACs: o número
tem que dividir os 16 filtros da segunda conv1D.

A última coluna é a ocupação em que a taxa média de acertos iguala a capacidade. Os acertos
chegam ao acaso e a fila é finita, então a perda começa antes dela; e só os acertos acima do
limiar disparam o gatilho.

| MACs | ciclos por janela | janelas por segundo a 40 MHz | fração dos cruzamentos | ocupação de saturação |
|---|---|---|---|---|
| 1 | 21202 | 1887 | 1 em 21202 | 5 / 65536 (0.007%) |
| 2 | 10658 | 3753 | 1 em 10658 | 9 / 65536 (0.014%) |
| 4 | 5386 | 7427 | 1 em 5386 | 19 / 65536 (0.028%) |
| 8 | 2750 | 14545 | 1 em 2750 | 36 / 65536 (0.055%) |
| 16 | 1432 | 27933 | 1 em 1432 | 70 / 65536 (0.106%) |
