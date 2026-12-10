# A NPU e o SAPHO num Lattice ECP5, com posicionamento e roteamento

As medidas de área do SIENA até aqui são do Yosys para Cyclone V, sem posicionamento, roteamento nem
frequência; o Quartus só roda no PC do laboratório, e o nextpnr para Cyclone V (nextpnr-mistral) é
experimental. Este experimento refaz a comparação numa segunda família, o Lattice ECP5, com o fluxo aberto
mais maduro que existe (Yosys `synth_ecp5` e nextpnr-ecp5, cujos atrasos vêm da base do Project Trellis,
levantada da ferramenta da Lattice). A pergunta é se as proporções medidas no Cyclone V se repetem: a NPU
contra o SAPHO, e o efeito da compressão dos pesos.

## Como foi medido

`mede_ecp5.py` sintetiza cada circuito com `synth_ecp5` e roda o nextpnr-ecp5 no LFE5U-85F,
encapsulamento CABGA381, grau de velocidade 6 (o mais lento), com relógio pedido de 100 MHz e cinco
sementes de posicionamento. Sem arquivo de pinos: o nextpnr escolhe os pinos (42 na NPU, 68 no SAPHO, de
205). Os circuitos são os mesmos já medidos no Cyclone V:

- NPU de 1 MAC sem compressão, com memória exata (`build/compressao_pesos/serial/tile_cnn_plana`);
- a mesma NPU com os pesos em Rice, decodificador serial e janela de 8 bits (`experiments/compressao_pesos`);
- o SAPHO que roda a CNN em C±, o processador que `experiments/sapho_vs_npu/compara.py` compila e confere.

Todas as NPUs passaram no `siena test` bit a bit antes da medida (o script confere no manifesto). As
latências são as da simulação; a do SAPHO é a de `compara.py`. Ferramentas: OSS CAD Suite de 2026-12-09
(Yosys 0.71+220, nextpnr-0.11.1-147-g4a262a28), baixado em `local/ferramentas/`, fora do git.

## Resultados

`results/ecp5.md`, cinco sementes; os recursos não variam entre sementes (o script confere):

| circuito | LUT4 | FF | DP16KD (18 Kbit) | multiplicadores 18x18 | RAM distribuída (16x4) | Fmax mediana (MHz) | Fmax mín. a máx. | latência (ciclos) | tempo por inferência (ms) |
|---|---|---|---|---|---|---|---|---|---|
| NPU, 1 MAC, sem compressão | 826 | 246 | 16 | 2 | 0 | 43.7 | 42.0 a 44.5 | 21147 | 0.48 |
| NPU, 1 MAC, pesos em Rice, serial | 855 | 339 | 11 | 2 | 0 | 50.9 | 50.4 a 51.4 | 268899 | 5.29 |
| NPU, 1 MAC, pesos em Rice, CH = 8 | 1326 | 363 | 11 | 2 | 0 | 50.8 | 49.3 a 51.6 | 86529 | 1.70 |
| SAPHO com a CNN em C± | 4480 | 426 | 25 | 4 | 35 | 20.0 | 19.7 a 20.5 | 432695 | 21.68 |

A NPU usa 2 multiplicadores 18x18 porque o peso tem 20 bits; no Cyclone V o mesmo produto cabe num
multiplicador 27x27.

## As proporções contra o Cyclone V

| razão | Cyclone V | ECP5 |
|---|---|---|
| lógica, NPU sem compressão / SAPHO | 685 / 3106 LUTs = 22% (Yosys) | 826 / 4480 LUT4 = 18% |
| lógica, NPU com Rice serial / SAPHO | 721 / 3106 = 23% (Yosys) | 855 / 4480 = 19% |
| blocos de RAM, NPU sem compressão / SAPHO | 25 / 49 M10K = 51% (Yosys) | 16 / 25 DP16KD = 64% |
| blocos de RAM, NPU com Rice / SAPHO | 17 / 49 = 35% (Yosys) | 11 / 25 = 44% |
| blocos de RAM que o Rice tira da NPU | 25 para 17, 32% (Yosys) | 16 para 11, 31% |
| frequência, NPU sem compressão / SAPHO | 70,3 / 32,9 MHz = 2,1 (Quartus, laboratório) | 43,7 / 20,0 = 2,2 |

As conclusões do Cyclone V se repetem: a NPU fica com cerca de um quinto da lógica do SAPHO, o Rice tira
perto de um terço dos blocos de RAM da NPU, e a NPU roda a pouco mais do dobro da frequência do SAPHO. A
fração de blocos da NPU é maior no ECP5 porque o bloco é maior (18 Kbit contra 10 Kbit): o SAPHO, com
memórias de 32 bits, aproveita melhor o bloco largo. As frequências absolutas não se comparam entre as
famílias (ECP5 de grau 6 contra Cyclone V do DE10-Nano no Quartus).

## A compressão não baixou a frequência

Com o Rice a NPU subiu de 43,7 para 50,9 MHz. O caminho crítico da NPU sem compressão (semente 1) sai da
memória de pesos: a leitura do DP16KD (5,6 ns), o multiplexador entre os blocos da memória de pesos, os dois multiplicadores
e a soma no acumulador, 23,8 ns no total. Com o Rice, o peso sai de um registrador do decodificador, e o
caminho crítico passa a começar na memória de ativações. Inferência, não medida: um registrador na saída da
memória de pesos da NPU sem compressão deve dar o mesmo ganho de frequência sem compressão nenhuma, ao
custo de uns 20 registradores e um ciclo a mais por camada no gerador de endereços.

## Quantas cópias cabem

`cabem.py` divide a capacidade de cada ECP5, como o nextpnr-ecp5 a relata, pelo que uma cópia roteada usa,
recurso a recurso (`results/cabem.md`). Nos quatro circuitos e nos três tamanhos o limite são os blocos
DP16KD:

| circuito | LFE5U-25F | LFE5U-45F | LFE5U-85F |
|---|---|---|---|
| NPU, 1 MAC, sem compressão | 3 | 6 | 13 |
| NPU, 1 MAC, pesos em Rice, serial | 5 | 9 | 18 |
| NPU, 1 MAC, pesos em Rice, CH = 8 | 5 | 9 | 18 |
| SAPHO com a CNN em C± | 2 | 4 | 8 |

No 85F a conta foi provada pelo roteamento: um topo com as cópias ligadas em cadeia (a saída de uma é a
entrada da seguinte, para o Yosys não fundir cópias iguais), semente 1:

| circuito | cópias | LUT4 | FF | DP16KD | multiplicadores | Fmax (MHz) |
|---|---|---|---|---|---|---|
| NPU, 1 MAC, sem compressão | 13 | 10750 de 83640 | 3198 de 83640 | 208 de 208 | 26 de 156 | 35.2 |
| NPU, 1 MAC, pesos em Rice, serial | 18 | 15475 de 83640 | 6102 de 83640 | 198 de 208 | 36 de 156 | 43.9 |
| NPU, 1 MAC, pesos em Rice, CH = 8 | 18 | 24241 de 83640 | 6534 de 83640 | 198 de 208 | 36 de 156 | 43.5 |
| SAPHO com a CNN em C± | 8 | 36669 de 83640 | 3408 de 83640 | 200 de 208 | 32 de 156 | 18.4 |

As quatro rotearam. Com o chip cheio a frequência cai de 8% (SAPHO) a 19% (NPU sem compressão) em
relação à mediana de uma cópia só; a causa provável, não conferida no caminho crítico, é a distância entre
os blocos de RAM espalhados pelo chip. A 19ª NPU comprimida e o 9º SAPHO já passam de 208 blocos. Com 18
NPUs comprimidas a lógica fica em 19% do chip: sobram LUTs, e o que limita é só a memória.

## O que não cobre

- Os DP16KD não se convertem em M10K: o número de blocos do DE10-Nano continua sendo o do Yosys até a
  medida no Quartus.
- A frequência é a do nextpnr-ecp5, não a do Diamond, a ferramenta da Lattice; a comparação entre os
  circuitos usa a mesma ferramenta e o mesmo dispositivo.
- Sem restrição de pinos, os caminhos de entrada e saída não entram na conta de forma realista; os caminhos
  críticos conferidos (as duas NPUs sem compressão e com Rice serial, semente 1) são internos.
- Nada foi carregado numa placa ECP5.

## Como refazer

Da raiz do projeto, com o OSS CAD Suite extraído em `local/ferramentas/oss-cad-suite` e os circuitos
gerados por `experiments/sapho_vs_npu/compara.py` e `experiments/compressao_pesos/compressao.py --serial`
e `--ch 8`:

    python3 experiments/validacao_ecp5/mede_ecp5.py [--sementes N]
    python3 experiments/validacao_ecp5/cabem.py [--sem-rotear]
