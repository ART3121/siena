# SAPHO contra a NPU: a mesma janela nos dois

Escrito por `experiments/sapho_vs_npu/compara.py`, 2026-12-08. Tudo em simulação: o SAPHO no Verilator,
a NPU pelo modelo de referência, que é o que o Verilog dá bit a bit. Marcas: [M] medido,
[D] deduzido de outros números.

## Configuração

- SAPHO: `cnn_sapho.cmm` do porte (ClethieB-cmd/sapho_cnn, 08b54af), compilado pelo cmmcomp (YANC) 9.1. Impressão digital do
  processador (sha256 sem `\r`, 16 dígitos): `4e05b40e2a0715f8` cnn_sapho.v, `8b6b1cfcbeed4d65` cnn_sapho_data.mif, `d4aa2eed56b53639` cnn_sapho_inst.mif.
- O processador já compilado que vem no porte não foi usado: com a biblioteca do YANC 9.1 ele dá
  1,28 na primeira janela do teste do porte, contra 1,14 do Keras [M]. Recompilado, bate com o
  gabarito do porte (`test_expected.txt`) nas 20 janelas, com diferença máxima de 1,4e-5 [M].
- NPU: `networks/tile_cnn/rede_fixa.json`, pesos com 14 bits de fração, ativações com 6, 18 bits.
  As mesmas janelas pelo Verilog da NPU de 1 MAC: PASS: 2040 samples, latency 21147 cycles, one every 21147 cycles (Icarus Verilog) [M].
- Float: `networks/tile_cnn/rede.json` em float64, com a normalização dobrada.
- Entrada: a janela da NPU, xq = amostra × 2^6 em 18 bits. O SAPHO recebe xq × 2^14 e divide
  por 2^20; o float recebe xq / 64. Os três veem o mesmo número.
- Saída: NPU / 2^6, SAPHO / 2^20, em contagens do ADC.

Ciclos do SAPHO por janela [M]: 432695 entre saídas; a primeira saída sai no ciclo 432697 depois do reset.
O artigo do ENMC dá 432.677.

## Diferença na saída

Em contagens do ADC: média com sinal, média do módulo, máximo do módulo e desvio [M]. Ficam de fora
as janelas em que o float dá |saída| >= 2048, que o porte não representa (ver abaixo).

| grupo | janelas | fora da faixa | comparação | média | média de \|d\| | máx \|d\| | desvio |
|---|---|---|---|---|---|---|---|
| ruido | 20 | 0 | SAPHO − NPU | -0.01596 | 0.02197 | 0.08295 | 0.02238 |
| ruido | 20 | 0 | SAPHO − float | 0.00000 | 0.00000 | 0.00001 | 0.00000 |
| ruido | 20 | 0 | NPU − float | 0.01597 | 0.02197 | 0.08295 | 0.02238 |
| pulsos | 2000 | 0 | SAPHO − NPU | 0.18888 | 0.19974 | 0.51831 | 0.14481 |
| pulsos | 2000 | 0 | SAPHO − float | -0.00000 | 0.00007 | 0.00053 | 0.00009 |
| pulsos | 2000 | 0 | NPU − float | -0.18889 | 0.19974 | 0.51845 | 0.14483 |
| fora | 20 | 1 | SAPHO − NPU | 1.24201 | 6.45091 | 36.68581 | 13.87321 |
| fora | 20 | 1 | SAPHO − float | -0.00000 | 0.00005 | 0.00047 | 0.00013 |
| fora | 20 | 1 | NPU − float | -1.24201 | 6.45086 | 36.68580 | 13.87315 |
| ruido+pulsos | 2020 | 0 | SAPHO − NPU | 0.18685 | 0.19798 | 0.51831 | 0.14553 |
| ruido+pulsos | 2020 | 0 | SAPHO − float | -0.00000 | 0.00007 | 0.00053 | 0.00009 |
| ruido+pulsos | 2020 | 0 | NPU − float | -0.18686 | 0.19798 | 0.51845 | 0.14555 |

## A diferença da NPU nos pulsos, pela amplitude

NPU − float por faixa da saída em float, em contagens [M]:

| saída | janelas | média | máx \|d\| |
|---|---|---|---|
| 0 a 100 | 194 | -0.011 | 0.257 |
| 100 a 300 | 383 | -0.044 | 0.245 |
| 300 a 600 | 608 | -0.161 | 0.425 |
| 600 a 2048 | 815 | -0.320 | 0.518 |

Ajuste linear de NPU − float contra a saída em float: -4.466e-04 × saída +0.0363, resíduo com desvio de 0.0701 [D].
A diferença cresce com a amplitude: nos pulsos, a rede em ponto fixo tem um ganho 0.045% menor que o
da rede em float.

De onde vem [M]: a rede em float64 com os pesos arredondados a 14 bits de fração, e todo o resto
em float, dá -4.378e-04 × saída +0.0291 contra a rede em float, com média de |d| de 0.1917 e máximo de 0.4242.
O erro de ganho é o do arredondamento dos pesos: para uma forma de pulso fixa, os erros dos pesos
somam num ganho fixo. O arredondamento das ativações acrescenta o espalhamento em volta da reta.

## Fora da faixa

- Float 6276.1: o SAPHO dá o inteiro 2147483647 (2048.0000), a NPU 2047.9844 [M].

O SAPHO satura a saída no maior inteiro de 32 bits, e a NPU na maior palavra de 18 bits;
os dois param perto de 2048 contagens.

No grupo fora a NPU satura ativações no meio da rede, por construção dos vetores, e a
diferença ali não mede a aritmética: mede a faixa de 18 bits.
