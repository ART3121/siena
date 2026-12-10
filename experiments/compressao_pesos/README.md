# Pesos comprimidos sem perda na NPU em série

A memória de pesos é quase toda a memória da NPU de 1 MAC que roda a
tile_cnn (`experiments/area_npu`): 10944 pesos de 20 bits. A maior parte
deles é pequena, e os bits de cima da palavra repetem o sinal. Aqui os
pesos ficam guardados comprimidos, com um código de Rice, e um
descompressor no hardware devolve cada peso, igual ao original, quando o
MAC pede. Nenhum peso muda, e o erro da rede também não; muda a memória, a
lógica e o tempo.

Tudo em simulação (Icarus, com o testbench do siena, bit a bit) e no Yosys.
Nada passou pelo Quartus.

A compressão começou aqui, fora do gerador, e hoje faz parte do siena: a
chave `compress_weights` do `siena.toml`, com `decode_bits` (`docs/guide.md`).

| Arquivo | O que é |
|---|---|
| `compressao.py` | gera com o siena a NPU de 1 MAC sem e com `compress_weights`, testa e mede |
| `siena/rice.py` | o código: escolhe k e QE, codifica, confere a volta, conta os ciclos |
| `hardware/modules/npu/compress_weights/weights_rice_serial.v` | descompressor de um bit por ciclo, num registrador de deslocamento (`decode_bits = 1`) |
| `hardware/modules/npu/compress_weights/weights_rice.v` | descompressor que lê CH bits por ciclo de uma janela de duas palavras (`decode_bits` = 2, 4 ou 8) |
| `results/compressao_*.md`, `.json` | a saída de cada rodada |

## O código

Cada peso w vira u = 2w (w >= 0) ou -2w - 1 (w < 0), um número sem sinal
que é pequeno quando |w| é pequeno. Com o parâmetro k da camada, q = u >> k:

- q < QE: q bits 1, um bit 0, e os k bits de baixo de u;
- q >= QE: QE bits 1 (o escape) e u inteiro, em 20 bits.

`compressao.py` escolhe o k de cada camada e o QE da rede pelo menor
tamanho, e confere em Python que o fluxo volta aos mesmos pesos. Cada
camada começa numa palavra de 20 bits; uma tabela pequena, em lógica, guarda
o k e a primeira palavra de cada camada.

## O hardware

A NPU lê os pesos de uma camada em ordem, e numa conv1D volta ao primeiro
a cada posição (`hardware/modules/npu/npu_agu.v`: o endereço só avança
de um ou volta ao início da camada). O descompressor faz o mesmo:
recomeça no início da camada (`restart`) quando a FSM começa uma camada ou
quando a conv1D volta, e entrega os pesos em sequência. Enquanto o próximo
peso não está pronto (`ok` baixo), a NPU espera: `compressao.py` troca o
`run` do gerador de endereços e das faixas de MAC por `run & ok`. O resto
da NPU não muda.

Na primeira versão (commit 74ca9ba), `compressao.py` gerava a NPU com o
siena e mudava a cópia gerada em `build/`. Hoje o gerador faz o mesmo:
`siena/npu_fixed.py` escreve o fluxo e a tabela, e `siena/npu_writer.py`
põe o descompressor no lugar da memória de pesos e liga o `run & ok`.

Dois descompressores, com as mesmas portas e o mesmo fluxo:

- `weights_rice_serial`: a palavra em uso é um registrador de
  deslocamento que dá o bit de cima e anda um bit por ciclo; a próxima
  palavra espera no registrador de saída da própria memória. Um peso leva
  tantos ciclos quanto os bits do seu código.
- `weights_rice`: uma janela de duas palavras, lida em qualquer posição; o
  prefixo sai um bit por ciclo e o resto CH bits por ciclo (`--ch`).

A latência que o siena prevê conta a espera. Por peso, o serial leva os
bits do código, e a janela leva q + 1 + ceil(k / CH), ou QE + ceil(WB / CH)
num escape. Cada vez que o descompressor recomeça uma camada, gasta mais 2
ciclos no serial e 3 na janela (`siena/rice.py`). A conta deu, ciclo a
ciclo, a latência medida na simulação das versões abaixo.

## Resultados

Todas as versões passam no teste do siena, bit a bit, nas 100 amostras da
tile_cnn (20 de ruído, 60 pulsos, 20 fora da faixa). Yosys, NPU inteira,
tile_cnn com 1 MAC e a quantização de hoje (`results/compressao_*.md`):

| versão | LUTs | registradores | M10K | latência (ciclos) |
|---|---|---|---|---|
| sem compressão | 685 | 220 | 25 | 21147 |
| serial | 721 | 317 | 17 | 268899 |
| janela, CH = 1 | 829 | 341 | 17 | 268916 |
| janela, CH = 2 | 862 | 341 | 17 | 165233 |
| janela, CH = 4 | 923 | 341 | 17 | 109806 |
| janela, CH = 8 | 985 | 341 | 17 | 86529 |

O SAPHO que roda a mesma rede leva 432695 ciclos entre saídas (Quartus,
ramo `quartus-area`).

As tabelas desta seção foram medidas com a primeira versão, a que mudava a
cópia gerada. O siena gera o mesmo circuito: o mesmo fluxo, a mesma tabela,
as mesmas ligações e a mesma latência. O Yosys, porém, dá 722 LUTs no serial
e 988 com CH = 8, 1 e 3 a mais, só pela ordem em que lê os arquivos: o siena
passa os módulos em ordem de nome de arquivo, e a primeira versão os passava
em outra ordem. A linha "janela, CH = 1" é só da primeira versão. No gerador,
`decode_bits = 1` é o serial, que leva os mesmos ciclos com menos LUTs.

Os pesos de hoje (FW = 14) ocupam 13,1 bits cada no fluxo: 7144 palavras de
20 bits, 142880 bits, 65% dos 218880 da memória sem compressão. QE = 9, e
k = 13, 9, 11, 12, 15 nas cinco camadas. Os da escala por camada de 20 bits
(`experiments/area_npu/redes/tile_cnn_camada20`, erro médio 0,085 contra
0,198) ocupam 15,9 bits: 8725 palavras, 174500 bits.

| rede | versão | LUTs | registradores | M10K | latência (ciclos) |
|---|---|---|---|---|---|
| escala por camada, 20 bits | sem compressão | 744 | 223 | 25 | 21147 |
| escala por camada, 20 bits | serial | 800 | 326 | 21 | 321603 |
| escala por camada, 20 bits | janela, CH = 4 | 992 | 350 | 21 | 122881 |

M10K da memória de pesos, pela conta das configurações de bloco (não
medido; o Quartus escolhe, veja `block_depth` em `docs/guide.md`):

| memória | blocos de 512 ou 1K palavras | blocos de 8K x 1 |
|---|---|---|
| sem compressão, 10944 x 20 | 22 | 40 |
| comprimida, pesos de hoje, 7144 x 20 | 14 | 20 |
| comprimida, escala por camada, 8725 x 20 | 18 | 40 |

O Quartus montou a memória sem compressão em 8K x 1. Com os pesos de hoje,
a memória comprimida cabe numa fatia de 8192 palavras, e a conta dá metade
dos blocos mesmo sem `block_depth`.

O que se lê disso:

- A compressão tira 8 dos 25 M10K no Yosys sem mudar nenhum peso, e o
  descompressor serial custa 36 LUTs e 97 registradores na NPU inteira.
  O gerador de endereços perde o contador de pesos, que deixa de ser usado,
  e a memória menor tem menos lógica de saída. Por isso o descompressor
  sozinho, que tem uns 105 LUTs, pesa menos na conta total.
- O preço é o tempo: o serial leva 12,7 vezes os ciclos da NPU sem
  compressão, ainda abaixo do SAPHO. A janela troca LUTs por ciclos, até
  86529 ciclos com CH = 8, por 264 LUTs a mais que o serial.
- A escala por camada e a compressão brigam: a fração maior dá mais bits
  por peso (15,9 contra 13,1). A combinação dá o erro menor, com 4 M10K a
  menos em vez de 8.

## Ao lado do SAPHO

Mesmo roteiro do Yosys, tile_cnn (`experiments/sapho_vs_npu/mede_yosys.py`,
saída em `experiments/sapho_vs_npu/results/yosys.md`):

| circuito | LUTs | registradores | multiplicadores | M10K | MLAB | latência (ciclos) |
|---|---|---|---|---|---|---|
| NPU, 1 MAC, memória exata | 685 | 220 | 1 | 25 | 0 | 21147 |
| NPU, 1 MAC, pesos comprimidos (serial) | 721 | 317 | 1 | 17 | 0 | 268899 |
| SAPHO com a CNN em C± | 3106 | 347 | 4 | 49 | 73 | 432695 |

A pilha de dados do SAPHO fica em MLAB no Yosys e em 2054 registradores no
Quartus: os registradores só se comparam no Quartus (2560 no SAPHO, 203 na
NPU de antes). O erro da NPU contra o SAPHO (0,198 de média e 0,518 de
máximo em 2000 pulsos, `experiments/sapho_vs_npu/results/compara.md`) não
muda com a compressão, que não toca nos pesos.

## O que não cobre

- Só a NPU de 1 MAC com a rede fixa em memória, sem `skip_zeros`. Com NM
  MACs, cada faixa lê o seu peso: seriam NM fluxos e NM descompressores.
- A latência não serve à reconstrução online a 40 MHz do HITS.
- A Fmax com o descompressor não foi medida.
- No gerador, a compressão vale só com `macs = 1`, sem `skip_zeros` e com
  a rede fixa em memória; com `host = "sapho"` também.

## Como rodar

Da raiz, com o OSS CAD Suite:

```sh
python3 experiments/compressao_pesos/compressao.py --serial
python3 experiments/compressao_pesos/compressao.py --ch 4
python3 experiments/compressao_pesos/compressao.py --rede networks/tile_cnn --ch 8
```

Sem `--rede`, roda a tile_cnn de hoje e a de escala por camada de 20 bits.
As NPUs ficam em `build/compressao_pesos/VARIANTE/`, e as tabelas em
`results/`.
