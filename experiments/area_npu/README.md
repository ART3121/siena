# Área da NPU: memória exata e escala por camada

Duas otimizações de área na NPU em série, feitas para a comparação com o
SAPHO que roda a mesma CNN (`networks/tile_cnn`): recursos de cada um no
mesmo FPGA e erro da saída da NPU contra a do SAPHO. A base é o commit
`9a48b40`. As mudanças estão no gerador (`siena/`) e nos módulos
(`hardware/modules/`); esta pasta guarda os métodos, as redes de teste e
os resultados.

Tudo aqui foi medido em simulação (Icarus e Verilator, bit a bit contra
`siena/reference.py`) e na síntese do Yosys (`siena measure`, Cyclone V).
Os números de Quartus do ponto de partida são os do ramo `quartus-area`
(`results/quartus.md` e `results/quartus_por_bloco.md`), medidos antes
destas mudanças. A memória exata passou pelo Quartus depois, no ramo
`quartus-npu`, e não virou bloco de memória (seção `block_depth`).

| Arquivo | O que é |
|---|---|
| `testa.sh` | gera, testa e mede no Yosys as NPUs do repositório e as duas redes de `redes/`; testa as três redes dataflow |
| `estima_escalas.py` | erro da tile_cnn contra o float para palavras de 10 a 20 bits, com escala única, por camada e por neurônio, e os M10K de cada largura |
| `redes/tile_cnn_camada20`, `redes/tile_cnn_camada18` | a tile_cnn com escala por camada, pesos de 20 e de 18 bits |
| `results/rodada_antes.md`, `results/rodada_depois.md` | a saída de `testa.sh` no commit `9a48b40` e com as duas otimizações |
| `results/erro_por_largura.md` | a saída de `estima_escalas.py` |

## Ponto de partida

No Quartus (Cyclone V 5CSEBA6U23I7, ramo `quartus-area`):

| circuito | ALMs | registradores | DSP | M10K | bits de memória | latência (ciclos) |
|---|---|---|---|---|---|---|
| NPU, 1 MAC (`tile_cnn_serie_m1`) | 234 | 203 | 1 | 43 | 343744 | 21147 |
| SAPHO com a CNN em C± (`sapho_cnn_sapho`) | 2521 | 2560 | 3 | 50 | 382292 | 432695 |

Na NPU, a memória de pesos (`ram:u_weights`) é 16384 x 20 bits, 327680
bits em 40 M10K: 95% dos bits e 40 dos 43 blocos. A tile_cnn tem 10944
pesos; a memória tinha o tamanho arredondado para a potência de 2 de
cima, e um terço dela ficava vazio.

## Otimização 1: memória de pesos do tamanho exato

`siena/npu_compiler.py` (`dimensiona`): `WMAX` passa a ser o número de
palavras que a maior rede usa, sem arredondar; `siena/npu_writer.py`
calcula a largura do endereço com o teto do log2 (`endereco`). O conteúdo
da memória não muda, e o erro também não.

As memórias de viés e de comandos continuam em potência de 2. Numa rodada
intermediária, com as três memórias no tamanho exato, o Yosys montou as
duas pequenas em lógica: jet_norm_lote foi de 3592 para 3802 LUTs e de 941
para 1468 registradores, jet_tagger_sapho_npu de 4086 para 4284 LUTs e de
1115 para 1690 registradores, sem ganho de M10K que compensasse.

Com a memória de pesos exata, a tile_cnn de 1 MAC ganha 34 LUTs no Yosys.
Arredondar a profundidade para múltiplos de 512 (11264 palavras) deu as
mesmas 685 LUTs e 25 M10K.

### block_depth: a configuração dos blocos no Quartus

O Quartus montou a memória de 16384 x 20 com blocos de 8K x 1 (2 fatias
de profundidade x 20 de largura, com um mux 2:1 de 9,6 ALMs na saída): 40
M10K onde 32 bastavam. Com 10944 palavras, a mesma escolha ainda precisa
de 2 fatias de 8K, e daria os mesmos 40 blocos.

A opção nova `block_depth` (em `[target]`, só com a rede fixa em memória)
passa ao Quartus o atributo `max_depth` na memória de pesos
(`hardware/modules/common/ram.v`, parâmetro `MAX_DEPTH`): a configuração de
bloco mais funda que ele pode usar. Valores: 0 (livre, o padrão), 512,
1024, 2048, 4096. O valor do atributo tem de ser literal, então `ram.v` tem
um ramo de `generate` por valor. O Yosys ignora o atributo.

Blocos de uma memória 10944 x 20 em cada limite, pela conta das
configurações do M10K (não medido):

| block_depth | configuração | M10K | mux na saída |
|---|---|---|---|
| 0 | a que o Quartus escolher; 8K x 1 daria | 40 | 2:1 |
| 4096 | 4K x 2 | 30 | 3:1 |
| 2048 | 2K x 5 | 24 | 6:1 |
| 1024 | 1K x 10 | 22 | 11:1 |
| 512 | 512 x 20 | 22 | 22:1 |

### Medido no Quartus: a escrita por faixa e a forma dos blocos

No PC do laboratório (Quartus Prime Lite 25.1, ramo `quartus-npu`,
2026-12-12), a memória de pesos de 10944 x 20 não foi reconhecida como
memória: saiu em lógica, 3500 ALMs e nenhum M10K, e a NPU deu 3730 ALMs,
mais que o SAPHO. Com `block_depth` 1024 deu o mesmo, porque o `max_depth`
só age numa memória que o Quartus reconheceu. Com a profundidade trocada à
mão por 16384, a memória foi reconhecida, mas o Quartus não leu o
`pesos.hex` (aviso crítico 127002) e a zerou; o mesmo aviso saía para
`comandos.hex` em todas as compilações dessa rodada. Com o arquivo
renomeado para `pesos.mem`, ele o tomou por MIF e parou com erro: entregou
o arquivo cru ao bloco de memória, que só lê MIF ou Intel HEX.

A causa era a escrita. O `ram.v` escrevia a memória com arquivo faixa por
faixa, e isso levou o Quartus a um caminho de inferência que não converte
o `$readmemh`. Nada escreve uma memória com arquivo (a porta de carga da
rede fixa vai a zero, e o decodificador Rice liga `we` em zero), então o
`ram.v` passou a fazê-la uma ROM pura. Feita à mão a mesma mudança nas
cópias do laboratório, o Quartus reconheceu a ROM com 16384 e com 10944
palavras, sem nenhum 127002, e leu os pesos: as 10929 palavras diferentes
de zero estão no `.mif` que ele gera. A NPU de 1 MAC com a ROM de 10944
palavras, no fit:

| | ALMs | registradores | DSP | M10K | bits de memória | Fmax (MHz) |
|---|---|---|---|---|---|---|
| ROM pura, 10944 palavras (cópia à mão) | 230 | 207 | 1 | 33 | 240128 | 74,6 |
| escrita por faixa, 10944 palavras (`main` em `112ffa8`) | 3730 | 208 | 1 | 3 | 16064 | 77,9 |
| gerador anterior, 16384 palavras (`quartus-area`) | 234 | 203 | 1 | 43 | 343744 | 70,3 |

Os 33 M10K são 30 dos pesos, 2 dos vieses e 1 das ativações. Os vieses
agora são uma ROM de 256 x 47 em 2 M10K; pelo caminho da lógica, o Quartus
descartava as colunas constantes e os deixava em 256 x 26, 1 M10K.

Nos pesos, o Quartus escolheu blocos fundos: 20 de 8192 x 1 para as
primeiras 8192 palavras e 20 de 1 bit para as 2752 restantes, 30 M10K
onde 22 bastam. Por isso o gerador agora divide a memória de pesos em
bancos de profundidade em potência de 2, o último arredondado para cima, e
o endereço escolhe o banco (`siena/npu_writer.py`, `bancos`): cada banco
preenche os seus blocos. `block_depth` passou a ser a profundidade de cada
banco; com 0, o gerador escolhe a que gasta menos M10K e, entre essas, a
de menos bancos. Para 10944 x 20, pela conta das configurações do M10K:

| block_depth | bancos | M10K | mux na saída |
|---|---|---|---|
| 0 (escolhe 2048) | 5 x 2048 + 1024 | 22 | 6:1 |
| 4096 | 3 x 4096 | 30 | 3:1 |
| 2048 | 5 x 2048 + 1024 | 22 | 6:1 |
| 1024 | 11 x 1024 | 22 | 11:1 |
| 512 | 21 x 512 + 256 | 22 | 22:1 |

No Yosys, a tile_cnn de 1 MAC com a ROM pura e os bancos passa no teste
com a mesma latência e dá 611 LUTs, 213 registradores e 25 M10K (antes,
685 LUTs, 220 registradores e 25 M10K). Os bancos ainda não passaram pelo
Quartus.

`experiments/quartus.py` agora anota os arquivos que o Quartus não leu
(`nao_lidos`, no .json) e avisa embaixo da tabela.

## Otimização 2: escala por camada

`tools/quantiza_janelas.py --palavra P` dá aos pesos P bits em todas as
camadas, e a cada camada a sua fração: P menos os bits inteiros do maior
peso dela. Antes, a fração era 14 em todas, e a palavra de 20 bits vinha
da camada de pesos maiores (`dense_1`, 6 bits inteiros); nas outras, os
bits de cima ficavam sempre iguais ao sinal. `dense`, com 65% dos pesos,
precisa de 2 bits inteiros.

| P | fração por camada (conv1d, conv1d_1, dense, dense_1, dense_2) |
|---|---|
| 20 | 18, 16, 18, 14, 17 |
| 18 | 16, 14, 16, 12, 15 |

Com frações diferentes, cada camada desloca o acumulador por um valor
diferente, e a NPU gera o deslocador variável. Ele cobria de 0 a 63 (6
bits no comando). Agora o deslocamento é `SHIFT_MIN` mais um campo de `SB`
bits no comando, só a faixa que as camadas usam (`siena/npu_compiler.py`,
`hardware/modules/common/requant.v`): de 14 a 18 com P = 20, 3 bits. Uma
rede com o mesmo deslocamento em todas as camadas fica como antes, sem
deslocador.

O `rede_fixa.json` da `networks/tile_cnn` não mudou (a quantização com
FW = 14 e FA = 6 sai idêntica), e o HITS continua usando o mesmo.

## Escala por neurônio: descartada

A fração por neurônio de saída (por filtro, na conv1D) foi estimada com
`estima_escalas.py`, sem gerar hardware. Com 10944 palavras, os blocos só
caem quando a palavra chega a 15 bits (18 M10K) ou a 10 bits (11 M10K);
de 16 a 20 bits são 22. Com 15 bits, só a escala por neurônio fica perto
do erro de hoje: 0,484 de média e 1,277 de máximo, contra 0,198 e 0,613.
Com 16 bits empata com hoje (0,198 / 0,628), mas nos mesmos 22 blocos.

A compressão sem perda dos pesos (`experiments/compressao_pesos`) chega
a 14 blocos com o erro de hoje, ou a 18 com o da escala por camada de 20
bits, sem mudar nenhum peso. Por isso a escala por neurônio não foi
implementada.

## Resultados

Saída completa de `testa.sh` em `results/rodada_antes.md` (commit
`9a48b40`) e `results/rodada_depois.md`. Todas as configurações passam no
teste, bit a bit, antes e depois, com a mesma latência. Yosys (LUTs /
registradores / M10K), só onde algo mudou:

| configuração | MACs | antes | depois |
|---|---|---|---|
| tile_cnn | 1 | 651 / 217 / 35 | 685 / 220 / 25 |
| tile_cnn | 16 | 5370 / 1161 / 67 | 5695 / 1163 / 59 |
| jet_larga | 8 | 1706 / 480 / 102 | 2297 / 490 / 61 |
| jet_tagger, carregável com jet_mlp_b | 1 | 345 / 130 / 18 | 446 / 138 / 11 |
| tile_cnn, escala por camada, 20 bits | 1 | 778 / 222 / 35 | 744 / 223 / 25 |
| tile_cnn, escala por camada, 18 bits | 1 | 691 / 214 / 39 | 606 / 213 / 30 |

jet_conv, jet_mlp_b, jet_norm_lote, jet_podada e jet_tagger sobre o SAPHO
dão os mesmos números antes e depois.

Desde a reorganização de `hardware/modules/` por arquitetura, o siena passa
os módulos ao Yosys em ordem de nome de arquivo, e não mais de pasta. O
circuito é o mesmo, arquivo por arquivo, e os testes, a latência, os
registradores e os blocos de memória não mudam, mas o Yosys conta alguns
LUTs a mais ou a menos com a ordem: tile_cnn com 16 MACs 5705 (5695 na
tabela), jet_norm_lote 3588 (3592), jet_tagger carregável 447 (446), escala
por camada 746 (744) e 620 (619). As outras configurações dão os mesmos
números. As três redes dataflow passam no
teste. "Antes", nas duas linhas de escala por camada, é o gerador antigo
(memória em potência de 2, deslocador de 0 a 63) com a quantização nova.

No Yosys, a memória exata troca blocos por lógica: menos M10K e mais LUTs
(até 35% na jet_larga). Bloco de memória é o recurso mais escasso do
Cyclone V do DE10-Nano (553 M10K contra 41910 ALMs).

Erro contra o float, em contagens do ADC (média / máximo), da saída de
`tools/quantiza_janelas.py`:

| quantização | 20 mil pulsos sintéticos | 20 janelas de ruído |
|---|---|---|
| FW = 14 em todas as camadas (a de hoje), 20 bits | 0,198 / 0,613 | 0,022 / 0,084 |
| por camada, 20 bits | 0,085 / 0,519 | 0,021 / 0,084 |
| por camada, 18 bits | 0,215 / 0,644 | 0,021 / 0,047 |

Na comparação da saída da NPU com a do SAPHO (2000 pulsos e 20 janelas de
ruído, simulados em Verilator), o SAPHO ficou a no máximo 0,0005 do float:
o erro contra o SAPHO é o da tabela.

Com 18 bits, o Yosys gasta mais blocos que com 20 (30 contra 25). Pela
conta das configurações do M10K, as duas larguras dão o mesmo número de
blocos com 10944 palavras: 18 bits reduz os bits de memória em 10%, mas
não os blocos. A largura recomendada é 20 bits. Com a memória de pesos em
bancos (seção `block_depth`), o Yosys dá 25 M10K às duas: 674 LUTs com 20
bits e 655 com 18.

## Possibilidade: pesos em lógica

Guardada para o futuro, a pedido do usuário (2026-12-12): deixar o
usuário escolher se a memória de pesos vai para blocos de memória (M10K)
ou para lógica (ALMs). Não implementado.

A rodada com a escrita por faixa (seção `block_depth`) mediu sem querer a
NPU de 1 MAC com os pesos em lógica, com o conteúdo certo: o Quartus
montou a tabela dos pesos em ALMs a partir do `$readmemh`. Na FPGA da
DE10-Nano (41910 ALMs e 553 M10K, o total que o Quartus informa para a
5CSEBA6U23I7):

| | ALMs | % dos ALMs | M10K | % dos M10K | Fmax (MHz) |
|---|---|---|---|---|---|
| NPU, pesos em lógica | 3730 | 8,9% | 3 | 0,5% | 77,9 |
| SAPHO com a CNN em C± | 2521 | 6,0% | 50 | 9,0% | 32,9 |
| NPU, pesos em bancos de ROM | 255 | 0,6% | 25 | 4,5% | 70,1 |

Com os pesos em lógica, a NPU gasta mais ALMs que o SAPHO e menos M10K:
qual dos dois é menor depende do peso dado a cada recurso. Em bancos de
ROM ela é menor em todas as colunas.

Contra a lógica, para a `tile_cnn`:

- os M10K só servem para memória e ficam parados se ninguém os usa; os
  ALMs servem a qualquer circuito do sistema (leitura do TileCal, SAPHO,
  outra NPU);
- não escala: em lógica um ALM guarda uns 64 bits, um M10K guarda 10240.
  Os 218880 bits da `tile_cnn` levaram 3500 ALMs; uma rede 10 vezes maior
  levaria uns 35 mil, quase a FPGA inteira (conta, não medida);
- a área passa a depender dos valores dos pesos, porque a síntese
  simplifica a tabela (zeros e padrões repetidos saem de graça): a mesma
  rede retreinada daria outra área (dedução, não medido com outros pesos).
  Em M10K a área depende só de quantos pesos há;
- não serve à NPU carregável, que escreve os pesos pela porta de carga.

A favor da lógica:

- a Fmax: 77,9 MHz contra 70,1 dos bancos, com uma semente só em cada;
- redes muito pequenas (abaixo);
- quando os M10K estão ocupados por outro circuito.

### O caso que motiva a opção: redes muito pequenas, como a do LAr

O motivo principal para guardar a opção é o das redes muito pequenas. O
exemplo à vista é uma rede do calorímetro de argônio líquido (LAr) do
ATLAS com uns 200 pesos em 5 camadas. O número foi informado de passagem
e não está confirmado, e o modelo ainda não está disponível.

Com 200 pesos de 16 a 20 bits, a memória inteira tem de 3200 a 4000 bits:
em lógica, de 50 a 63 ALMs pela conta de 64 bits por ALM. Num M10K, os
mesmos pesos ocupam um bloco inteiro de 10240 bits, com mais da metade
vazia. Numa rede desse tamanho a lógica deixa de ser o desperdício que é
na `tile_cnn`: lá os pesos levaram 3500 ALMs, aqui levariam poucas
dezenas, e o bloco fica livre para outro circuito.

O argumento cresce se a mesma rede for replicada muitas vezes na mesma
FPGA, como pede um detector com muitos canais lidos por FPGA: cada cópia
com os pesos num M10K gastaria um bloco inteiro, e os blocos acabariam
antes dos ALMs (dedução, não medido). Nesse caso a escolha entre lógica e
M10K, ou uma memória de pesos compartilhada entre as cópias, decide
quantos canais cabem.

Não sabemos o que o Quartus escolhe sozinho para uma ROM de 200 palavras:
a de comandos, de 8 palavras, ele já põe em lógica ("inappropriate RAM
size"), e uma de 200 pode ir para M10K ou para MLAB. A chave tornaria a
escolha explícita em vez de deixá-la ao Quartus. Para medir, falta a rede.

### Como seria

Uma chave em `[target]`, só com a rede fixa em memória, que põe na ROM de
pesos o atributo de síntese que pede lógica (no Quartus,
`romstyle = "logic"`; no Yosys, a conferir). Com isso a escolha deixa de
depender de um acidente da descrição, como foi a escrita por faixa.

## O que falta medir

No Quartus, a tile_cnn de 1 MAC, depois que ele ler os arquivos de pesos:

- quantização de hoje, com os bancos de `block_depth` 0 e 512;
- escala por camada, 20 e 18 bits.

O que decidir com isso: se os bancos dão no Quartus os 22 M10K da conta,
quanto custa o mux, e se a escala por camada entra no lugar da
quantização de hoje.

## Como reproduzir

Da raiz, com o OSS CAD Suite:

```sh
git worktree add /tmp/siena_antes 9a48b40
experiments/area_npu/testa.sh antes /tmp/siena_antes > experiments/area_npu/results/rodada_antes.md
experiments/area_npu/testa.sh depois > experiments/area_npu/results/rodada_depois.md
python3 experiments/area_npu/estima_escalas.py > experiments/area_npu/results/erro_por_largura.md
```

As redes de `redes/` saem de:

```sh
python3 tools/quantiza_janelas.py networks/tile_cnn --palavra 20 --saida experiments/area_npu/redes/tile_cnn_camada20
python3 tools/quantiza_janelas.py networks/tile_cnn --palavra 18 --saida experiments/area_npu/redes/tile_cnn_camada18
```
