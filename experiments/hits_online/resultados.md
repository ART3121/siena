# HITS → tile_cnn: resultados

Resultados das rodadas de `hits_online.py` (arranjo A) e `hits_stream.py`
(arranjo B), 2026-12-07/08, em simulação: Icarus no arranjo A, Verilator no
B. A área e a frequência máxima vêm do Quartus (`hits_quartus.py`,
2026-12-08), sem placa: nada rodou numa FPGA.
Base: SIENA `f2d83e7` (com o modo `stream`) mais esta pasta, fora do git;
HITS `3802881`. Dados completos em `results/*.json`.

Marcas: [M] medido, [D] deduzido de outros números ou do código, [A] do artigo.

## Configuração

HITS na configuração padrão: shaper FENICS, ruído gaussiano σ = 4 ADC,
pedestal 30, ADC de 12 bits, máscara de 2340/3564 cruzamentos cheios.
Ocupação em 1/65536 dos cruzamentos cheios: 33 (0.05%), 655 (1%), 6554 (10%).

Resposta do HITS medida nos acertos isolados, rodada a 0.05% [M]:

- o pico no ADC vem 10 BC depois do acerto, com amplitude 0.978 × E;
- a forma normalizada em [pico-3, pico+3] é
  `[0.003, -0.002, 0.390, 1, 0.478, 0.094, -0.004]`;
- a energia dos acertos tem mediana 25 e média 34 ADC; 42% estão abaixo de
  20 ADC e o máximo foi 246.

tile_cnn (`networks/tile_cnn/rede_fixa.json`): a entrada são 7 amostras sem
pedestal, × 2^6, em 18 bits; a saída tem 17 bits, em 2^-6 ADC.

| camada | forma | MACs |
|---|---|---|
| conv1d | k=5, 1→32, 7 posições, ReLU | 1120 |
| conv1d_1 | k=3, 32→16, 7 posições, ReLU | 10752 |
| dense | 112→64, ReLU | 7168 |
| dense_1 | 64→32, ReLU | 2048 |
| dense_2 | 32→1 | 32 |
| total | | 21120 |

Pela leitura de um subagente na página da MDPI, a rede foi treinada com o
Pulse Generator: pulso unipolar genérico, pedestal 30, amplitude exponencial
de média 100 e fase de ±5 ns [A]. Nem TileCal nem HITS. As tabelas ainda não
foram conferidas no PDF.

## Arranjo A: HITS → gatilho → fila → SAPHO → NPU em série

Um relógio só, 40 MHz:

- `win_select`: tira o pedestal, monta a janela de 7 e dispara no máximo local
  ≥ 20 ADC acima do pedestal;
- `win_fifo`: guarda 8 janelas; com a fila cheia, a janela se perde;
- `win_link`: entrega a janela no link 1 do SAPHO;
- SAPHO: `toma_sync(0, cade_sync(1))` × 7, depois `out(0, cade_sync(0))`;
- NPU: modo `sapho_npu`, no link 0.

| rodada | MACs | órbitas | BC | acertos | ≥ limiar | janelas | aceitas | perdidas | saídas | erros bit a bit | ciclos/janela |
|---|---|---|---|---|---|---|---|---|---|---|---|
| FENICS 0.05% | 16 | 150 | 534600 | 173 | 95 | 98 | 98 | 0 | 98 | 0 | 1432 |
| FENICS 1% | 16 | 30 | 106920 | 705 | 396 | 408 | 83 | 325 | 74 | 0 | 1432 |
| FENICS 10% | 16 | 10 | 35640 | 2395 | 1247 | 1112 | 33 | 1079 | 24 | 0 | 1432 |
| FENICS 0.05% | 1 | 40 | 142560 | 42 | 21 | 23 | 15 | 8 | 6 | 0 | 21202 |
| CR-RC 0.05% | 16 | 150 | 534600 | 173 | 101 | 110 | 110 | 0 | 110 | 0 | 1432 |

[M] Saídas < aceitas: são janelas ainda na fila ou na NPU quando a simulação
parou.

Os 1432 ciclos por janela [M] somam 1377 da latência da NPU, previstos por
`dedicated.latencia_serie`, e 55 do link do SAPHO [D]. Sem o SAPHO, o ganho
seria de 4%. Na forma em série, 16 MACs é o teto para esta rede, porque NM
tem de dividir os 16 filtros de conv1d_1.

| MACs | ciclos/janela | janelas/s a 40 MHz | ocupação de saturação |
|---|---|---|---|
| 1 | 21202 | 1887 | 0.007% |
| 2 | 10658 | 3753 | 0.014% |
| 4 | 5386 | 7427 | 0.028% |
| 8 | 2750 | 14545 | 0.055% |
| 16 | 1432 | 27933 | 0.106% |

[D] Ocupação de saturação é aquela em que a taxa média de acertos iguala a
capacidade. A perda começa antes dela, porque a chegada é aleatória e a fila
é finita.

Erro da amplitude, em ADC (média / desvio / RMS), sobre todas as janelas
oferecidas. Nas janelas perdidas a CNN foi calculada pelo modelo de
referência, que nas processadas reproduziu o hardware bit a bit.

| rodada | n | CNN | amostra central | ajuste à forma |
|---|---|---|---|---|
| FENICS 0.05%, 16 MACs | 97 | -2.1 / 8.9 / 9.1 | 1.3 / 4.1 / 4.3 | 0.8 / 3.7 / 3.7 |
| FENICS 1%, 16 MACs | 407 | -2.4 / 7.7 / 8.1 | 0.8 / 4.3 / 4.3 | 0.7 / 4.3 / 4.3 |
| FENICS 10%, 16 MACs | 1110 | -7.5 / 10.4 / 12.8 | 4.6 / 8.6 / 9.7 | 3.1 / 9.8 / 10.3 |
| FENICS 0.05%, 1 MAC | 22 | -2.2 / 6.7 / 7.0 | 1.4 / 4.2 / 4.4 | 1.2 / 3.5 / 3.7 |
| CR-RC 0.05%, 16 MACs | 109 | -6.0 / 9.5 / 11.2 | 0.4 / 4.1 / 4.2 | 0.3 / 3.1 / 3.2 |

## Arranjo B: HITS → circuito de fluxo (modo `stream`)

O HITS e `sample_scale` rodam a 40 MHz. `cross_sample` leva a amostra ao
relógio K × 40 MHz por toggle e 2 FF, com a palavra registrada.
`net_tile_cnn` (siena/dataflow_stream.py) faz a janela deslizante de 7 e dá uma saída a
cada K ciclos, sem ready e com latência fixa.

Restrições de `cross_sample`:

- os dois relógios têm de sair do mesmo PLL, com razão inteira K ≥ 3;
- K = 2 (80 MHz) exige outra travessia;
- a travessia não leva exceção de tempo: os dois relógios são declarados
  relacionados e ela é conferida como um caminho síncrono comum (medida na
  seção do Quartus).

Plano de `stream.plan` por K. Só K = 5 e K = 8 foram simulados; as outras
linhas saem só do planejador [D].

| relógio | K | NM×NP por camada | multiplicadores | latência (ciclos) | latência (ns) |
|---|---|---|---|---|---|
| 40 MHz | 1 | 224x5 + 112x96 + 64x112 + 32x64 + 1x32 | 21120 | 54 | 1350 |
| 80 MHz | 2 | 112x5 + 112x48 + 64x56 + 32x32 + 1x16 | 10560 | 55 | 688 |
| 120 MHz | 3 | 75x5 + 112x32 + 64x38 + 32x22 + 1x11 | 7106 | 59 | 492 |
| 160 MHz | 4 | 56x5 + 112x24 + 64x28 + 32x16 + 1x8 | 5280 | 61 | 381 |
| 200 MHz | 5 | 224x1 + 23x96 + 13x112 + 32x13 + 1x7 | 4311 | 67 | 335 |
| 320 MHz | 8 | 28x5 + 112x12 + 64x14 + 32x8 + 1x4 | 2640 | 77 | 241 |

A latência em ns supõe que o relógio feche; a 200 MHz, numa Cyclone V, ele
não fecha (seção do Quartus). Ela vai de in_valid a out_valid e não inclui a
travessia, que soma cerca de 1 BC mais 3 ciclos rápidos [D].

Verificação [M]:

| ocupação | K | BC | entradas | saídas | erros bit a bit | intervalo in/out | latência (prevista) |
|---|---|---|---|---|---|---|---|
| 0.05% | 5 | 356400 | 356399 | 356385 | 0 | 5 / 5 | 67 (67) |
| 1% | 5 | 71280 | 71279 | 71265 | 0 | 5 / 5 | 67 (67) |
| 10% | 5 | 35640 | 35639 | 35625 | 0 | 5 / 5 | 67 (67) |
| 1% | 8 | 35640 | 35639 | 35629 | 0 | 8 / 8 | 77 (77) |

- A entrada i é a amostra do BC i em todas as rodadas.
- Saídas a menos que entradas: são as amostras ainda no pipeline ao fim da
  simulação, ⌈latência/K⌉ = 14 com K = 5 e 10 com K = 8.
- Referência: `siena/reference.py`, via uma réplica numpy em int64, conferida
  contra o original em cerca de 300 janelas por rodada.

## Precisão da CNN (arranjo B)

A verdade é a energia do acerto cujo pico cai na amostra central da janela,
ou 0 quando não há acerto. Estimadores:

- CNN: a saída / 2^6;
- amostra central: dividida pela altura do pico medida;
- ajuste: mínimos quadrados à forma medida no próprio HITS.

Erro em ADC (média / desvio / RMS) nos cruzamentos com acerto no centro [M]:

| ocupação | K | n | CNN | amostra central | ajuste à forma |
|---|---|---|---|---|---|
| 0.05% | 5 | 120 | -1.9 / 8.5 / 8.7 | 0.3 / 4.3 / 4.4 | 0.3 / 3.8 / 3.8 |
| 1% | 5 | 482 | -3.0 / 7.4 / 8.0 | 0.0 / 4.9 / 4.9 | 0.1 / 5.1 / 5.1 |
| 10% | 5 | 2391 | -7.5 / 9.2 / 11.9 | 2.5 / 11.4 / 11.7 | 2.0 / 13.8 / 14.0 |
| 1% | 8 | 243 | -3.4 / 7.5 / 8.3 | -0.1 / 5.1 / 5.1 | 0.1 / 5.5 / 5.5 |

Todos os cruzamentos, com verdade 0 onde não há acerto, como o artigo conta
(janelas de passo 1) [M]:

| ocupação | K | n | CNN | amostra central | ajuste à forma |
|---|---|---|---|---|---|
| 0.05% | 5 | 356372 | 1.2 / 1.3 / 1.8 | 0.0 / 4.1 / 4.1 | -0.1 / 3.6 / 3.6 |
| 1% | 5 | 71252 | 1.2 / 1.5 / 1.9 | -0.3 / 4.6 / 4.6 | -0.3 / 4.9 / 4.9 |
| 10% | 5 | 35612 | 1.9 / 4.3 / 4.7 | -2.8 / 9.4 / 9.8 | -2.7 / 11.5 / 11.8 |
| 1% | 8 | 35616 | 1.2 / 1.5 / 1.9 | -0.3 / 4.5 / 4.5 | -0.3 / 4.7 / 4.7 |

Leitura das duas tabelas:

- Sobre todos os cruzamentos, a CNN fica abaixo das outras porque a maioria
  dos BC está vazia e nela a saída fica perto de +1 ADC em vez de seguir o
  ruído (σ = 4).
- Nos cruzamentos com acerto, a CNN fica atrás da amostra central até 1% de
  ocupação.
- A 10%, a CNN tem o menor desvio, mas um viés de -7.5.

Linha de base a 10% [M]:

- a média do ADC é 29.49, contra 29.96 a 0.05%, abaixo do pedestal fixo de 30;
- a forma medida nos acertos isolados é
  `[-0.148, -0.163, 0.304, 1, 0.383, -0.066, -0.161]`, e o pico vale 0.88 × E;
- os dois estimadores de referência usam essa forma.

Hipótese: o pulso tem área líquida negativa, e o empilhamento desloca a linha
de base [D]. Não foi investigada.

## No Quartus

`hits_quartus.py`, 2026-12-08, Quartus Prime Lite 25.1 no Windows. Cada
circuito é o topo sozinho, com as portas em pinos virtuais, por quartus_map,
quartus_fit e quartus_sta, com uma semente e `derive_clock_uncertainty`. A
Fmax é a Restricted Fmax, a menor entre os modelos lentos; as folgas são as
piores entre os quatro modelos, no período pedido. A área por bloco, os modos
dos blocos DSP, os caminhos que limitam cada relógio e os avisos estão em
`results/hits_quartus.md`.

### Arranjo A, inteiro

Na Cyclone V da DE10-Nano (5CSEBA6U23I7), onde o HITS já roda [M]:

| período pedido | ALMs | registros | blocos DSP | M10K | Fmax | folga de setup | folga de hold |
|---|---|---|---|---|---|---|---|
| 25 ns | 3979 de 41910 | 3424 | 19 de 112 | 58 de 553 | 50.3 MHz | +5.12 ns | +0.12 ns |
| 10 ns | 3982 de 41910 | 3416 | 19 de 112 | 58 de 553 | 54.2 MHz | -8.44 ns | +0.16 ns |

- Os 40 MHz fecham com 5.1 ns de folga. Com 10 ns pedidos o Quartus chega a
  54.2 MHz, que é o quanto o circuito dá nesta peça, com uma semente.
- Por bloco, a 25 ns: NPU 1964 ALMs, HITS 1666, SAPHO 136, gatilho, fila e
  links 109. Outros 103 são dos pinos virtuais.
- O caminho que limita é da NPU: da memória de ativações, pelo multiplicador,
  ao acumulador do MAC, 17.3 ns. A NPU sozinha dava 53.5 MHz (tabela de
  baixo).
- O aviso crítico 127002 do Quartus, na memória de comandos da NPU, não muda
  o circuito. Ele diz que não leu o `.hex` e que zerou a memória, mas só põe
  em bloco de RAM as 28 colunas de bits que valem zero no arquivo. As outras
  24 ficam em lógica, e os 192 bits delas saem iguais aos do arquivo.

### Arranjo B, em pedaços

A K = 5 o circuito de fluxo tem 4311 produtos, e a maior Cyclone V
(5CGTFD9E5F35C7, a do kit Cyclone V GT) tem 342 blocos DSP. Nenhuma família
do Quartus Prime Lite tem mais, então o circuito inteiro não passa por ele.
Foram compilados os pedaços que cabem: a frente, com os dois relógios e a
travessia, e cada camada atrás do registro que guarda a entrada dela. As
camadas 2, 3 e 4 vão com parte das faixas, iguais às da camada inteira, e
cada fatia passa antes pelo testbench do siena, bit a bit. clk_f pedido a
5 ns e clk40 a 25 ns [M]:

| pedaço | produtos | ALMs | registros | blocos DSP | Fmax (MHz) | folga de setup (ns) | folga de hold (ns) |
|---|---|---|---|---|---|---|---|
| frente: HITS, `sample_scale`, `cross_sample`, janela e camada 1 inteira | 224, e os 4 do HITS | 14492 | 17674 | 227 | clk40 83.3, clk_f 147.2 | +12.99, -1.79 | +0.17, +0.12 |
| camada 2 (`conv1d_1`), 6 de 23 faixas | 576 | 13648 | 37167 | 288 | 117.5 | -3.51 | +0.13 |
| camada 3 (`dense`), 5 de 13 faixas | 560 | 9045 | 24346 | 280 | 125.8 | -2.95 | +0.05 |
| camada 4 (`dense_1`), 20 de 32 faixas | 260 | 5928 | 12937 | 260 | 132.9 | -2.52 | +0.13 |
| camada 5 (`dense_2`), inteira | 7 | 582 | 1297 | 4 | 185.4 | -0.40 | +0.13 |

- Nenhum pedaço fecha os 200 MHz nesta peça, de grau de velocidade C7: o lado
  rápido vai de 117.5 MHz (camada 2) a 185.4 MHz (camada 5). O lado de
  40 MHz fecha com 13.0 ns de folga.
- O caminho que mais limita, nas camadas 1 a 4, vai da ROM dos pesos ao
  registro do produto: de 6.8 a 8.5 ns, para um período de 5 ns. `mac_tree`
  registra o produto, não os operandos, e eles chegam ao multiplicador
  vindos de registros de fora do bloco DSP.
- Logo atrás vem a escolha das entradas de cada faixa (`stream_sel`), em que
  o contador de ciclos e as entradas guardadas alimentam todas as faixas. Na
  camada 5, de uma faixa só, o que limita é a requantização, entre o
  acumulador e o registro de saída.
- A frequência de uma fatia é um teto para a da camada inteira, em que cada
  registro de entrada e de controle alimenta mais faixas [D].
- A travessia (`cross_sample`) foi conferida como caminho síncrono, com os
  dois relógios declarados relacionados e sem exceção de tempo: +1.74 ns de
  folga de setup, no prazo de um período rápido, e +0.21 ns de hold.
- Blocos DSP: dois produtos somados um ao outro vão para um bloco só
  (camadas 2, 3 e 5). Os 13x20 da camada 4 ocupam um bloco cada, e os da
  camada 1, que não têm par, também.

A conta do circuito inteiro: o nó de cada camada no pedaço compilado, vezes
as faixas da camada sobre as faixas compiladas [D].

| camada | produtos | ALMs | registros | blocos DSP |
|---|---|---|---|---|
| 1 | 224 | 10664 | 15877 | 224 |
| 2 | 2208 | 47389 | 127014 | 1104 |
| 3 | 1456 | 20721 | 59511 | 728 |
| 4 | 416 | 8588 | 19366 | 416 |
| 5 | 7 | 308 | 848 | 4 |
| soma | 4311 | 87671 | 222616 | 2476 |

### A placa

- Arranjo A: a DE10-Nano. O circuito usa 9% dos ALMs, 17% dos blocos DSP e
  10% dos M10K da 5CSEBA6U23I7 e fecha o relógio. Falta o projeto com os
  pinos e o PLL.
- Arranjo B: nenhuma Cyclone V. Os ALMs da conta caberiam na maior (87671 de
  113560), os blocos DSP não: são 2476, mais os 3 do HITS, contra 342. Da
  Altera, a Stratix 10 GX tem esses blocos: pela tabela da família, 2592 na
  GX 1100, 3145 na GX 1650 e 5760 na GX 2800, a do kit de desenvolvimento
  Stratix 10 GX.
- A Stratix 10 só compila no Quartus Prime Pro, com licença paga. Nada foi
  compilado para ela, e a frequência de uma Cyclone V não se transfere.

## Fmax medidas (Quartus, pior canto, circuito isolado)

| circuito | dispositivo | Fmax | fonte |
|---|---|---|---|
| HITS, FENICS sem fase | 5CSEBA6U23I7 | 84.7 MHz | README do HITS |
| HITS + SAPHO, DE2-115 | Cyclone IV E | 54.9 MHz | HITS `projects/de2_115_sapho/README.md` |
| NPU tile_cnn série, 1 MAC | 5CSEBA6U23I7 | 73.0 MHz | `results/quartus.md` (raiz) |
| NPU tile_cnn série, 16 MACs | 5CSEBA6U23I7 | 53.5 MHz | `results/quartus.md` (raiz) |
| SAPHO, CNN em ponto flutuante | 5CSEBA6U23I7 | 37.3 MHz | `results/quartus.md` (raiz) |
| Arranjo A inteiro, 16 MACs | 5CSEBA6U23I7 | 54.2 MHz | `results/hits_quartus.md` |
| Arranjo B a K = 5, lado de 40 MHz | 5CGTFD9E5F35C7 | 83.3 MHz | `results/hits_quartus.md` |
| Arranjo B a K = 5, lado rápido, em pedaços | 5CGTFD9E5F35C7 | 117.5 a 185.4 MHz | `results/hits_quartus.md` |

## Não medido

- O circuito de fluxo inteiro num só projeto, em qualquer K: não cabe numa
  Cyclone V, e a Stratix 10 pede o Quartus Prime Pro. A soma por camada é uma
  conta, e a frequência de uma fatia é um teto para a da camada inteira.
- A frequência numa Stratix 10. A de uma Cyclone V não se transfere.
- Os outros K no Quartus: só K = 5 foi compilado.
- A variação entre sementes do fitter: cada circuito foi compilado uma vez.
- O arranjo A na placa, com os pinos e o PLL.
- A área do circuito de fluxo pelo Yosys: pelo `docs/guide.md` (seção 9), ele
  ficou sem memória em 7 GB ao estimar a tile_cnn a 200 MHz.
- O custo de `multiply = "lut"`.
- As condições de treino do artigo, ainda não conferidas no PDF.

## Reprodução

Da raiz, com o OSS CAD Suite, o YANC (arranjo A) e o HITS em
`local/vendor/hits`:

```sh
python3 experiments/hits_online/hits_online.py --ocupacao 655 --orbitas 30 --icarus
python3 experiments/hits_online/hits_stream.py --ocupacao 655 --orbitas 20 --relogio 200
```

No Quartus, com `QUARTUS_ROOTDIR` na pasta `quartus` da instalação (o Prime
Lite basta). Os seis circuitos do padrão levaram 64 minutos numa máquina de
4 núcleos e 12 GB:

```sh
python3 experiments/hits_online/hits_quartus.py
python3 experiments/hits_online/hits_quartus.py online --periodo 10
```
