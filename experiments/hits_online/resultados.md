# HITS → tile_cnn: resultados

Resultados das rodadas de `hits_online.py` (arranjo A) e `hits_stream.py`
(arranjo B), 2026-12-07/08. Tudo em simulação: Icarus no arranjo A,
Verilator no B. Nenhum dos dois arranjos foi sintetizado nem rodou em placa.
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
- as restrições de tempo da travessia não foram escritas.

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

A latência em ns supõe que o relógio feche. Ela vai de in_valid a out_valid e
não inclui a travessia, que soma cerca de 1 BC mais 3 ciclos rápidos [D].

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

## Fmax medidas (Quartus, pior canto, circuito isolado)

| circuito | dispositivo | Fmax | fonte |
|---|---|---|---|
| HITS, FENICS sem fase | 5CSEBA6U23I7 | 84.7 MHz | README do HITS |
| HITS + SAPHO, DE2-115 | Cyclone IV E | 54.9 MHz | HITS `projects/de2_115_sapho/README.md` |
| NPU tile_cnn série, 1 MAC | 5CSEBA6U23I7 | 73.0 MHz | `results/quartus.md` (raiz) |
| NPU tile_cnn série, 16 MACs | 5CSEBA6U23I7 | 53.5 MHz | `results/quartus.md` (raiz) |
| SAPHO, CNN em ponto flutuante | 5CSEBA6U23I7 | 37.3 MHz | `results/quartus.md` (raiz) |

## Não medido

- Fmax e área do circuito de fluxo em qualquer K. Pelo `docs/guide.md` (seção
  9), o Yosys ficou sem memória em 7 GB ao estimar a tile_cnn a 200 MHz, e o
  Vivado não foi rodado. Quartus não está instalado nesta máquina.
- A família alvo (Kintex UltraScale em `stream.toml`) veio de uma nota, sem a
  peça confirmada.
- A síntese do arranjo A completo (HITS + SAPHO + NPU juntos).
- O custo de `multiply = "lut"`.
- As condições de treino do artigo, ainda não conferidas no PDF.

## Reprodução

Da raiz, com o OSS CAD Suite, o YANC (arranjo A) e o HITS em
`local/vendor/hits`:

```sh
python3 experiments/hits_online/hits_online.py --ocupacao 655 --orbitas 30 --icarus
python3 experiments/hits_online/hits_stream.py --ocupacao 655 --orbitas 20 --relogio 200
```
