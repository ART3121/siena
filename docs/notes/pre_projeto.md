<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../identidade/siena-logo-fundo-escuro.svg">
    <img src="../identidade/siena-logo.svg" alt="SIENA: Synthesis of Inference Engines for Neural Acceleration" width="560">
  </picture>
</h1>

> Relatório do pré-projeto, como estava no README até 2026-12-07. Os números
> continuam valendo; os caminhos são os de antes da reorganização:
> `modelo/` virou `tools/` e `experiments/`, `gerado/` virou `build/` (um
> projeto AURORA por circuito), `redes/` virou `networks/`, `medidas/` virou
> `results/`, `rtl/` virou `hardware/modules/` (por nível: `core`, `mem`,
> `sys`) e `tb/` virou `hardware/tb/`, os moldes `*.modelo` viraram
> `siena/templates/*.template`, e no Verilog os nomes passaram para o inglês
> (`densa` virou `dense`, `macp` virou `mac_par`, `rede.v` virou `net.v`,
> `conjunto.v` virou `system.v`). A `npu.v` única, com os blocos opcionais em
> `generate`, foi dividida em módulos, e o topo de cada NPU passou a ser
> escrito pelo compilador só com os blocos usados. O README da raiz diz como
> rodar hoje.
>
> Os nomes também mudaram (2026-12-08): o SIENA passou a se organizar por
> arquitetura. O circuito dedicado em série virou a NPU com a rede fixa na
> memória (`architecture = "npu"`); o circuito dedicado em camadas virou o
> dataflow com entrada por handshake (`architecture = "dataflow"`); a NPU
> carregável do modo família virou a NPU com `loadable = true`; a NPU no link
> do SAPHO virou a NPU com `host = "sapho"`. A tabela completa está na seção 7
> do [guia](../guide.md#7-which-architecture-and-how-large).

Pré-projeto do gerador de aceleradores de redes, para decidir se o projeto
segue. Duas formas de pôr uma rede em Verilog, conferidas bit a bit contra
um modelo em Python com jatos reais:

- uma **NPU**: o mesmo hardware roda redes diferentes, carregadas pela porta
  de carga, sem nova síntese; o compilador a monta só com os blocos que as
  redes usam;
- um **circuito dedicado**, escrito pelo gerador para uma rede, com o número
  de multiplicadores que se pedir.

O ponto de partida da comparação é a mesma rede escrita em C± e rodando em
um processador SAPHO (seção "A rede em C± no SAPHO").

A CNN de referência do grupo (a de Cardinot e outros, que já roda em um
SAPHO) passa pelo gerador na forma em série, de 1 a 16 MACs (seção "A CNN de
referência").

A rede gerada também roda como periférico de um SAPHO: o processador
entrega a janela pelo link e pega as saídas, com um adaptador entre os dois
e sem mudança no YANC nem no processador (seção "O SAPHO com a NPU no
link").

A revisão de literatura está em `reports/`. Tudo aqui foi conferido em
simulação, e o tamanho vem de síntese com o Yosys (seção "Tamanho"). No
Quartus, com área e frequência máxima, só passaram a CNN de referência em
série, o porte dela para o SAPHO e um circuito do jet tagger (seção "A CNN
de referência"). Nada foi para a placa.

## Em outro computador

`git clone` traz tudo o que os geradores, as simulações e a síntese usam,
inclusive os circuitos já gerados (`gerado/`) e a saída do YANC de cada
processador. Ficam fora do repositório (`.gitignore`):

- `redes/*/dados/`, os conjuntos baixados (a origem está na tabela de "O que
  há"). Só fazem falta para treinar, quantizar ou analisar de novo
  (`quantiza_rede.py`, `treina_*.py`, `analisa_*.py`,
  `prepara_constituintes.py`).
- `vendor/yanc/`, só para consulta:
  `git clone https://github.com/nipscernlab/yanc vendor/yanc`.
- O que a AURORA refaz: `.aurora8/`, as ondas `.fst` e as cópias de `.mif` e
  de `pc_*_mem.txt` na raiz.

O `siena.spf` guarda o caminho absoluto da pasta do projeto. Em outra pasta,
`aurora sim` (AURORA 1.1.0) regrava esse caminho e o `srcdir` dos
`prog_log.txt` dos processadores, e a simulação roda. Quem clonar em outro
caminho deve ver esses arquivos alterados no git depois da primeira
simulação. Na janela da IDE não foi conferido.

## Como rodar

O projeto é um projeto AURORA (`siena.spf`). Da raiz:

```sh
python3 modelo/compila_npu.py    # compila as duas redes para a NPU (--mult 4: com 4 MACs; --esparsa: pula pesos nulos)
aurora sim tb/npu_tb.v           # a NPU com as duas redes; imprime PASSOU ou FALHOU
python3 modelo/demo_npu.py       # uma NPU por conjunto de redes; grava medidas/npu_conjuntos.md
python3 modelo/gera_dedicado.py redes/jet_tagger --mult 133  # o circuito dedicado, com 133 multiplicadores
aurora sim gerado/jet_tagger_m133/rede_tb.v                  # confere o circuito gerado
python3 modelo/exporta_keras.py redes/tile_cnn/modelo_cnn.keras redes/tile_cnn/rede.json   # a CNN de referência
python3 modelo/quantiza_janelas.py redes/tile_cnn            # a grade de bits e o rede_fixa.json dela
python3 modelo/gera_dedicado.py redes/tile_cnn --mult 4      # a CNN em série, com 4 MACs
aurora sim gerado/tile_cnn_serie_m4/rede_tb.v                # confere
python3 modelo/gera_dedicado.py redes/jet_podada --esparsa   # em série, pulando os pesos nulos
python3 modelo/demo_dedicado.py  # o botão em seis redes; grava medidas/dedicado.md
python3 modelo/gera_sapho.py redes/jet_tagger --forma dirac  # a rede em C±, num processador SAPHO
aurora sim gerado/sapho_jet_tagger_dirac/sapho_tb.v --fast   # confere as saídas e conta os ciclos
aurora sim -p jet_tagger_dirac   # o mesmo processador com o testbench do YANC; mostra as saídas
python3 modelo/demo_sapho.py     # os quatro SAPHOs do jet tagger; grava medidas/sapho.md
python3 modelo/gera_sapho_npu.py redes/jet_tagger --mult 16  # um SAPHO com a NPU da rede no link (16 MACs)
aurora sim gerado/sapho_jet_tagger_link_m16/sapho_npu_tb.v --fast   # confere as saídas e conta os ciclos
aurora sim -p jet_tagger_link    # só o processador; o testbench do YANC faz o papel da NPU
aurora sim tb/link_sapho_tb.v    # o adaptador do link sozinho
python3 modelo/demo_sapho_npu.py # os seis conjuntos de SAPHO com NPU; grava medidas/sapho_npu.md
python3 modelo/sintetiza.py      # síntese de todos para Cyclone V (Yosys); grava medidas/sintese.md
python3 modelo/quartus.py        # a CNN em série no Quartus: ALMs, DSPs e Fmax; grava medidas/quartus.md
uv run --no-project --python 3.12 --with matplotlib python modelo/grafico.py   # o gráfico; grava medidas/latencia_custo.png
python3 modelo/gera_vetores.py   # escreve os vetores do MAC e da camada dedicada
aurora sim tb/densa_tb.v         # a camada densa dedicada
aurora sim tb/mac_tb.v           # o MAC sozinho
aurora wave                      # abre a onda
aurora check --lint              # elaboração e lint
```

`compila_npu.py [--jatos N] PASTA ...` compila as redes das pastas dadas, e
`aurora sim tb/npu_tb.v` roda o que foi compilado por último. `demo_npu.py`
deixa compilado o último conjunto dele (as sete redes), então rode
`compila_npu.py` de novo para voltar às duas.

A AURORA põe no projeto todo testbench que simula, e ele vira o padrão.
Depois de simular um circuito gerado, `aurora remove gerado/.../rede_tb.v` o
tira, e `aurora sim tb/npu_tb.v` devolve o padrão (`demo_dedicado.py`,
`demo_sapho.py` e `demo_sapho_npu.py` já removem os seus).

Os sete processadores SAPHO estão no projeto (quatro com a rede em C± e
três que só usam o link), e a AURORA os compila de
novo a cada simulação e copia para a raiz as memórias de cada um
(`NOME_data.mif`, `NOME_inst.mif`, `pc_NOME_mem.txt`), que é de onde a
simulação do projeto roda. Por causa deles `aurora check --lint` mostra dois
avisos por processador, no Verilog que o YANC escreve (escala de tempo
herdada e arquivo sem quebra de linha no fim).

`gera_vetores.py 2` troca a camada testada pela de índice 2 (0 a 3; sem
número, a última), e `gera_vetores.py 2 4` ainda tira 4 bits da saída, para
o teste exercitar a saturação, e `gera_vetores.py 2 0 7` dá 7 MACs à
camada. O testbench lê os parâmetros da camada de
`tb/vetores/densa_param.vh`, então basta gerar e simular de novo.

No Windows o comando é `python`, e os scripts gravam e leem em UTF-8 (antes
gravavam na página de código do sistema, e os comentários com acento dos
arquivos gerados saíam diferentes). No terminal, `PYTHONIOENCODING=utf-8`
acerta os acentos do que os scripts imprimem. `sintetiza.py` pergunta a
pasta do bundle a `aurora tools`, e roda nos dois sistemas.

Os scripts que leem os dados ou o modelo do Keras precisam de numpy, pyarrow
ou h5py, e rodam pelo `uv` (o comando está no cabeçalho de cada um). A ordem,
quando a rede ou os bits mudam: `exporta_keras.py` (ou `treina_rede.py`),
`quantiza_rede.py`, e então `compila_npu.py` e `gera_vetores.py`.

## O que há

| Pasta | Conteúdo |
|---|---|
| `modelo/densa.py` | o modelo de referência: `mac`, `densa` e `camada` (densa ou conv1D), só com inteiros |
| `modelo/gera_vetores.py` | grava os vetores de teste: do MAC, sorteados, e da camada, com a rede em ponto fixo e jatos reais |
| `modelo/quantiza_rede.py` | passa uma rede para ponto fixo e grava o `rede_fixa.json` dela, com 100 jatos de teste; descobre nos dados se a rede espera entradas cruas ou normalizadas e a ordem das classes |
| `modelo/compila_npu.py` | dimensiona a NPU para um conjunto de redes e escreve o roteiro do teste: carga de cada rede, jatos e saídas esperadas |
| `modelo/gera_dedicado.py` | o gerador: planeja os multiplicadores por camada e escreve o circuito dedicado da rede, as memórias e o testbench |
| `modelo/demo_dedicado.py` | gera e simula o circuito dedicado de seis redes com vários números de multiplicadores e grava a tabela em `medidas/` |
| `gerado/` | os circuitos escritos pelo gerador, um por pasta |
| `tb/rede_tb.v.modelo`, `tb/rede_serie_tb.v.modelo` | os moldes do testbench dos circuitos gerados, em camadas e em série |
| `modelo/compara_alkaid.py` | descreve a rede ao alkaid, compara as saídas com o modelo de referência e gera o Verilog dele em `gerado/alkaid_NOME/` |
| `modelo/quartus.py` | compila circuitos de `gerado/` no Quartus (o de `QUARTUS_ROOTDIR`), com o topo sozinho e as portas em pinos virtuais, e grava ALMs, registros, DSPs, M10K e Fmax em `medidas/quartus.md`; os projetos ficam em `quartus/`, fora do git |
| `modelo/sintetiza.py` | sintetiza as NPUs, os circuitos dedicados, os do alkaid, os SAPHOs e os SAPHOs com NPU para Cyclone V com o Yosys do bundle da AURORA e grava a tabela em `medidas/` |
| `modelo/gera_sapho.py` | escreve a rede em C± para um processador SAPHO, em laço ou em notação de Dirac, com os pesos em arquivos, e o testbench que confere e conta os ciclos |
| `modelo/demo_sapho.py` | gera e simula os quatro SAPHOs do jet tagger e grava a tabela em `medidas/` |
| `modelo/grafico.py` | desenha `medidas/latencia_custo.png` (e `.svg`) com os números de `medidas/`: ciclos por jato do jet tagger contra multiplicadores e contra LUTs |
| `jet_tagger_laco/`, `jet_tagger_dirac/`, e os dois `_b27` | os processadores, onde a AURORA os põe: o `.cmm`, os pesos (`wL.txt`, `bL.txt`), `input_0.txt`, e na subpasta de mesmo nome o que o YANC gera |
| `tb/sapho_tb.v.modelo` | o molde do testbench dos processadores |
| `adaptadores/link_sapho.v` | o adaptador do link do SAPHO (`toma` e `cade`) para a interface da rede gerada |
| `adaptadores/dois_relogios.md` | nota de uma ideia para depois: a NPU em relógio próprio, com o cruzamento no adaptador |
| `tb/link_sapho_tb.v` | o adaptador sozinho, entre um modelo do processador e um da rede que atrapalham de propósito |
| `modelo/gera_sapho_npu.py` | escreve o programa em C± que usa a NPU pelo link, o conjunto (processador, adaptador e rede em série) e o testbench que confere e conta os ciclos |
| `modelo/demo_sapho_npu.py` | gera e simula os seis conjuntos de SAPHO com NPU e grava a tabela em `medidas/` |
| `jet_tagger_link/`, `jet_tagger_link_semlaco/`, `tile_cnn_link/` | os processadores que usam o link: o `.cmm`, `input_0.txt` e `cade_0.txt` (as saídas certas, para o testbench do YANC fazer o papel da NPU) |
| `tb/sapho_npu_tb.v.modelo` | o molde do testbench dos conjuntos |
| `modelo/demo_npu.py` | gera e simula uma NPU para cada conjunto de redes e grava a tabela em `medidas/` |
| `modelo/treina_rede.py` | treina uma rede densa com a forma dada, só com numpy |
| `modelo/prepara_constituintes.py` | prepara as entradas da rede conv1D a partir dos `.h5` de constituintes dos jatos |
| `modelo/treina_conv.py` | treina a rede conv1D, só com numpy |
| `redes/jet_conv/dados/` | 60 mil jatos do "HLS4ML LHC Jet dataset (30 particles)" (Zenodo, DOI 10.5281/zenodo.3601436, CC BY 4.0), os seis primeiros arquivos da parte de validação, 175 MB, e o `constituintes.npz` feito deles (11 MB): não vão para o repositório |
| `modelo/exporta_keras.py` | lê uma rede Keras (.json e .h5, ou o .keras do Keras 3) e grava a descrição da rede: densas e conv1D, com a normalização em lote dobrada na camada anterior ou na seguinte |
| `modelo/quantiza_janelas.py` | passa para ponto fixo uma rede de regressão sobre janelas de amostras (a CNN de referência), imprime a grade de erro contra o float e grava o `rede_fixa.json` com 100 vetores de teste |
| `redes/tile_cnn/` | a CNN de referência: `modelo_cnn.keras` (do repositório DiogoCardinot/RedeNeuralConvolucionalFPGA), `janelas.json` (as 20 janelas de teste do porte para o SAPHO), `rede.json` e `rede_fixa.json` |
| `redes/` | as sete redes de jatos, cada uma com `rede.json` e `rede_fixa.json` (tabela abaixo) |
| `medidas/` | gerado por `demo_npu.py`, `demo_dedicado.py`, `demo_sapho.py`, `demo_sapho_npu.py`, `sintetiza.py` e `quartus.py` |
| `redes/jet_tagger/dados/` | o conjunto `hls4ml_lhc_jets_hlf` do OpenML (id 42468, CC BY, DOI 10.5281/zenodo.3602260), 80 MB: não vai para o repositório |
| `modelo/analisa_dados.py` | acurácia em float, faixa de cada camada e acurácia em ponto fixo por número de bits |
| `modelo/analisa_bits.py` | bits de fração de pesos e de ativações em separado (grade) e uma busca camada por camada, que ainda não é estável |
| `rtl/mac.v` | o MAC: multiplica e acumula, um termo por ciclo |
| `rtl/macp.v` | o MAC de vários produtos por ciclo, da camada dedicada |
| `rtl/npu.v` | a NPU: comandos, pesos e vieses em memória, um MAC, ativações em memória de duas metades; ReLU, conv1D e deslocador variável só são gerados se as redes usam |
| `rtl/ram.v` | memória de uma porta de escrita e uma de leitura registrada, com faixas de escrita e conteúdo inicial opcional |
| `tb/npu_tb.v` | segue o roteiro de `compila_npu.py`: carrega uma rede, passa os jatos, carrega a seguinte no mesmo hardware |
| `rtl/rom.v` | memória só de leitura, de leitura registrada, carregada de um `.hex` |
| `rtl/densa.v` | a camada densa com `NM` MACs de `NP` produtos por ciclo: sequenciador, memória de pesos, MACs e pós-processamento |
| `tb/mac_tb.v` | 100 somas de 32 termos contra o modelo |
| `tb/densa_tb.v` | 100 jatos pela camada, contra o modelo |
| `tb/vetores/` | gerado |
| `vendor/yanc/` | o YANC, para consulta |
| `docs/identidade/` | a identidade visual: ícone, símbolo, logo e a folha de apresentação (`folha.pdf`); `gera.py` refaz tudo |

## As redes

Todas classificam jatos nas mesmas 5 classes. As seis primeiras recebem 16
grandezas do jato inteiro; acurácia em 100 mil jatos, em float e em ponto
fixo. `jet_conv` recebe as 16 partículas de maior momento do jato, com 3
grandezas cada (48 entradas), de outro conjunto de dados, menor.

| Pasta | Forma | Origem | Float | Fixo | O que exercita |
|---|---|---|---|---|---|
| `jet_tagger` | 16 -> 64 -> 32 -> 32 -> 5 | `KERAS_3layer`, exemplos do hls4ml | 72,7% | 72,5% | a referência |
| `jet_podada` | a mesma | os pesos `95pruned_retrained` do mesmo modelo | 69,8% | 69,3% | 80% a 99,8% de pesos nulos por camada |
| `jet_norm_lote` | a mesma | `KERAS_3layer_batch_norm`, hls4ml | 76,4% | 76,3% | normalização em lote dobrada; outro deslocamento (12) |
| `jet_larga` | 16 -> 5 camadas de 100 -> 5 | treinada aqui | 76,3% | 76,0% | 42.100 produtos, camadas de 100 |
| `jet_mlp_b` | 16 -> 32 -> 16 -> 5 | treinada aqui | 75,5% | 75,4% | rede menor |
| `jet_linear` | 16 -> 5 | treinada aqui | 67,4% | 67,2% | uma camada, sem ReLU |
| `jet_conv` | 16x3 -> conv1D 14x8 -> conv1D 12x8 -> 32 -> 5 | treinada aqui | 65,1% | 65,2% | conv1D (núcleo 3, 8 filtros) seguida de densas |

Os números de `jet_conv` são sobre os 60 mil jatos baixados, dos quais 48 mil
entraram no treino; nos 12 mil que ficaram fora, 64,3% em float. É uma rede
pequena treinada com poucos dados, para exercitar a conv1D, não para
competir em acurácia. Os dois modelos conv1D dos exemplos do hls4ml
(`KERAS_conv1d`, de 100 x 7, e `KERAS_conv1d_small`, de 10 x 4) não foram
usados: têm preenchimento nas pontas ("same"), que a NPU não faz, e não foi
conferido com que entradas foram treinados.

O `KERAS_dense_16x100x100x100x100x100x5` dos exemplos do hls4ml tem pesos
sem treino (20% de acurácia), por isso a larga foi treinada aqui com a mesma
forma. `jet_norm_lote` usa 12 bits de fração nos pesos e 6 nas ativações,
`jet_conv` 10 e 6, e as outras 10 e 4.

## Aritmética

É o contrato entre o modelo e o Verilog. Mudou aqui, muda nos dois.

- Entrada, peso e saída são inteiros com sinal, em complemento de dois, de
  `XB`, `WB` e `YB` bits.
- O acumulador tem `AB` bits e não satura. `AB` tem que caber a soma
  inteira: `XB + WB + log2(entradas)`, mais um bit do viés. O modelo acusa
  erro se a soma não couber.
- O viés está na escala do acumulador e é somado depois do último produto.
- O acumulador é deslocado `DESLOCA` bits para a direita, com sinal: os
  bits de baixo são cortados, o que arredonda para menos infinito.
- ReLU, quando a camada tem, vem depois do deslocamento.
- A saída satura em `YB` bits.
- A conv1D é a mesma conta repetida: os mesmos pesos sobre uma janela das
  ativações que anda um passo por posição. As ativações de uma sequência
  ficam posição por posição, com os canais juntos, então a janela é um
  trecho contíguo.
- O preenchimento nas pontas (`preenche`, o "same" do Keras) são ativações
  nulas antes e depois da sequência, e a janela anda sobre a sequência
  preenchida. O produto por zero entra na soma como qualquer outro.
- Com `vies_por_posicao`, a conv1D tem um viés para cada posição da janela,
  e não um só. É o que sobra de uma normalização em lote dobrada numa conv1D
  com preenchimento (seção "A CNN de referência").
- O corte do deslocamento vira arredondamento para o mais próximo se o viés
  levar meio bit a mais (`2^(DESLOCA - 1)`). Isso é escolha de quem
  quantiza, e não muda o circuito: `quantiza_janelas.py` faz,
  `quantiza_rede.py` não.

As larguras de cada camada estão em `rede_fixa.json`. No jet tagger vêm de
10 bits de fração nos pesos e 4 nas ativações (a grade de `analisa_bits.py`),
com a normalização das entradas dobrada na primeira camada, e os bits
inteiros medidos em 100 mil jatos.

## A NPU

A rede não está no circuito: está em três memórias (um comando por camada,
os pesos e os vieses), escritas pela porta de carga. `compila_npu.py` escolhe
os parâmetros da NPU como os menores que servem às redes dadas, e os blocos
que elas usam:

- larguras (`XB`, `WB`, `AB`) e tamanho das memórias (`AMAX`, `PMAX`, `VMAX`,
  `LMAX`);
- `TEM_RELU`: se nenhuma camada tem ReLU, o bloco não é gerado e o comando
  perde o bit;
- `DESLOCA_FIXO`: se todas as camadas deslocam o mesmo, o deslocador vira
  fio e o comando perde o campo de 6 bits;
- `NM`, que se pede (`--mult`): MACs em paralelo, potência de 2. É o botão
  de multiplicadores da NPU. As saídas saem em grupos de `NM`, e as memórias
  têm `NM` faixas por palavra;
- `ESPARSA`, que se pede (`--esparsa`): o bloco que pula os pesos nulos (só
  com um MAC e sem conv1D);
- `TEM_CONV`: se nenhuma camada é conv1D, o bloco não é gerado (contador de
  posições, início da janela, volta dos ponteiros de pesos e vieses a cada
  posição) e o comando perde os campos de posições e de passo;
- `TEM_PREENCHE`: se nenhuma conv1D tem preenchimento nas pontas, o bloco que
  lê zero fora da sequência não é gerado (dois comparadores e um subtrator
  no índice da janela) e o comando perde os dois campos dele;
- `TEM_VIES_POS`: se nenhuma conv1D tem viés por posição, o ponteiro de
  vieses volta sempre ao começo a cada posição e o comando perde o bit.

O `rtl/npu.v` é um só; os blocos opcionais estão em `generate`. O formato do
comando está no cabeçalho de `compila_npu.py`, e a interface e os tempos no
de `rtl/npu.v`.

`demo_npu.py` gera uma NPU para cada um de doze conjuntos (cada rede sozinha
e seis combinações), e mais dez com vários MACs ou pulando pesos nulos, e
simula todas. A tabela inteira fica em `medidas/npu_conjuntos.md`; cinco
linhas dela, com um MAC:

| Conjunto | XB | WB | AB | AMAX | PMAX | Comando | ReLU | conv1D | Deslocador |
|---|---|---|---|---|---|---|---|---|---|
| só `jet_linear` | 10 | 14 | 29 | 16 | 128 | 9 bits | não gerada | não gerada | fixo em 10 |
| `jet_tagger` e `jet_mlp_b` | 13 | 16 | 36 | 64 | 8192 | 14 bits | gerada | não gerada | fixo em 10 |
| só `jet_conv` | 12 | 12 | 32 | 128 | 4096 | 30 bits | gerada | gerada | fixo em 10 |
| as seis densas | 13 | 16 | 37 | 128 | 65536 | 22 bits | gerada | não gerada | variável |
| as sete | 13 | 16 | 37 | 128 | 65536 | 36 bits | gerada | gerada | variável |

| Rede | Carga | Produtos | Ciclos por jato |
|---|---|---|---|
| `jet_linear` | 86 palavras | 80 | 100 |
| `jet_mlp_b` | 1160 | 1104 | 1132 |
| `jet_tagger`, `jet_podada`, `jet_norm_lote` | 4393 | 4256 | 4288 |
| `jet_conv` | 3554 | 6544 | 6608 |
| `jet_larga` | 42611 | 42100 | 42140 |

Medido em simulação, 20 jatos por rede em cada conjunto, todas as saídas
iguais às do modelo. Os ciclos por jato de uma rede são os mesmos em
qualquer NPU que a comporte: as entradas, mais `posições * NE * NS + 4` por
camada. Entre uma rede e a outra só há um pulso de `rst`. Na NPU com conv1D
a carga tem uma palavra a mais, o número de entradas da rede.

`jet_conv` faz 6544 produtos com 3496 pesos na memória: os pesos de uma
conv1D são gravados uma vez e usados em todas as posições.

A rede treinada só tem conv1D de passo 1 no começo da rede. Uma rede de
pesos sorteados com passo 2 e uma conv1D como última camada também passou
(50 entradas, sozinha e junto de outras duas redes); ela não fica no
projeto.

Com mais MACs, na NPU de `jet_tagger` e `jet_mlp_b`:

| MACs | `jet_tagger` | `jet_mlp_b` |
|---|---|---|
| 1 | 4288 ciclos | 1132 |
| 2 | 2176 | 588 |
| 4 | 1120 | 316 |
| 8 | 576 | 172 |
| 16 | 320 | 108 |

Sem o bloco que pula os pesos nulos, a rede podada leva o mesmo tempo que a
inteira (4288 ciclos): a NPU multiplica os zeros. Com ele, leva 200, e a
carga cai de 4393 para 301 palavras.

Toda camada satura em `XB` bits na NPU, e não na largura própria de cada
camada como em `rede_fixa.json`. Nos 100 jatos de cada rede isso não mudou
nenhuma saída.

O que os parâmetros ainda não cobrem: pooling, e ativação que não seja a
ReLU. O lint (`aurora check --lint`) elabora a NPU com os parâmetros de
fábrica, sem a conv1D; os blocos da conv1D, do preenchimento e do viés por
posição só foram compilados pelo Icarus.

O comando de uma rede com preenchimento tem mais campos, e pode passar da
largura da porta de carga, que é a do acumulador. A CNN de referência tem um
comando de 52 bits para uma porta de 47: `compila_npu.py` a recusa, e ela só
entra com a rede fixa em memória (a forma em série do circuito dedicado).

A NPU carregável não passou pelo Quartus: não há Fmax dela. O tamanho pelo
Yosys está na seção "Tamanho", e o Quartus da forma em série, na seção "A
CNN de referência".

## O circuito dedicado e o botão de multiplicadores

`gera_dedicado.py PASTA --mult M` escreve o circuito de uma rede com `M`
multiplicadores, as memórias e um testbench com os jatos de teste e as
saídas do modelo de referência. Tem duas formas, e fica com a de menor
latência prevista para aquele `M` (`--forma` força uma delas). No jet tagger
isso dá a série até 64 multiplicadores e as camadas de 133 para cima; pelo
tamanho, a troca compensa um pouco antes, entre 32 e 64 (seção "Tamanho").

**Em série** (`gerado/NOME_serie_mM/`): as camadas uma depois da outra no
mesmo hardware. É a `rtl/npu.v` com os comandos, os pesos e os vieses fixos
em memória e sem porta de carga; as ativações ficam em memória. `M` MACs,
potência de 2, cada um na soma de uma saída: mais MACs que saídas na maior
camada não adiantam. Faz conv1D. Com `--esparsa`, pula os pesos nulos (só
com um MAC e sem conv1D).

**Em camadas** (`gerado/NOME_mM/`): uma `rtl/densa.v` por camada, ligadas por
dado, válido e pronto, com as ativações em registros. Só camadas densas. O
planejador reparte os multiplicadores entre as camadas para a menor
latência. Cada camada tem `NM` MACs (saídas em paralelo) de `NP` produtos
por ciclo (entradas em paralelo): `NM * NP` multiplicadores e
`teto(NE / NP) * teto(NS / NM) + 3` ciclos. O menor `M` é um por camada, e o
maior que adianta é o número de produtos da rede, quando cada camada leva um
ciclo de conta.

O jet tagger (`jet_tagger`, 4256 produtos), de `medidas/dedicado.md`:

| Forma | Botão | Multiplicadores por camada | Latência | Um jato a cada |
|---|---|---|---|---|
| série | 1 | | 4288 ciclos | 4288 |
| série | 2 | | 2176 | 2176 |
| série | 4 | | 1120 | 1120 |
| série | 8 | | 576 | 576 |
| série | 16 | | 320 | 320 |
| série | 32 | | 192 | 192 |
| série | 64 | | 176 | 176 |
| camadas | 4 | 1 + 1 + 1 + 1 | 4268 | 2052 |
| camadas | 16 | 4 + 3x2 + 4 + 1x2 | 956 | 356 |
| camadas | 64 | 16 + 2x13 + 16 + 1x6 | 250 | 84 |
| camadas | 133 | 32 + 4x13 + 32 + 1x16 | 126 | 44 |
| camadas | 532 | 64x2 + 16x13 + 32x4 + 5x11 | 41 | 14 |
| camadas | 2128 | 64x8 + 32x22 + 32x16 + 5x32 | 20 | 7 |
| camadas | 4256 | 64x16 + 32x64 + 32x32 + 5x32 | 16 | 5 |

`AxB` é A MACs de B produtos por ciclo. Na série a latência conta da
primeira entrada, que chega uma por ciclo; em camadas, da entrada aceita
inteira. Em camadas as camadas trabalham ao mesmo tempo em jatos diferentes,
por isso o intervalo entre jatos é menor que a latência.

Pulando os pesos nulos, em série com um MAC:

| Rede | Pesos não nulos | Sem pular | Pulando |
|---|---|---|---|
| `jet_podada` | 55 de 4256 | 4288 ciclos | 200 |
| `jet_tagger` | 4225 de 4256 | 4288 | 4261 |

A latência passa a seguir os pesos não nulos (mais 5 ciclos por camada, e
toda saída conta pelo menos um peso). Numa rede sem poda o ganho é nenhum, e
cada peso ocupa mais bits na memória, porque leva o índice da sua entrada.

`demo_dedicado.py` gerou e simulou 34 circuitos em camadas e 16 em série,
com 30 jatos cada: todas as saídas iguais às do modelo, e a latência medida
igual à prevista em todos. A camada sozinha (`densa_tb`) passou com várias
combinações de `NM` e `NP`, incluindo as que não dividem as saídas ou as
entradas.

O que não está feito: a conv1D em camadas, os pesos esparsos com mais de um
MAC ou em camadas, e o planejador para vazão em vez de latência. Com muitos
produtos por ciclo a soma deles é feita em um ciclo só, o que deve baixar a
frequência máxima; não foi medido. Os caminhos dos `.hex` em `rede.v` são
relativos à raiz do projeto, e precisam de ajuste para sintetizar de outra
pasta.

## Contra o alkaid

O alkaid (antigo da4ml, 0.8.2) gera Verilog puro, sem HLS, mas só o circuito
todo em paralelo: os produtos por constantes viram somadores, sem
multiplicador, um resultado por ciclo. `compara_alkaid.py` descreve a ele a
rede de `rede_fixa.json` com a nossa aritmética (corte e saturação nas
larguras de cada camada), e os 100 jatos de teste dão as mesmas saídas do
modelo de referência, bit a bit, no interpretador dele e no Verilog dele
rodado no Verilator.

| `jet_tagger` | Multiplicadores | Latência | Um jato a cada |
|---|---|---|---|
| NPU, ou dedicado em série | 1 | 4288 ciclos | 4288 |
| dedicado em série | 16 | 320 | 320 |
| dedicado em camadas | 133 | 126 | 44 |
| dedicado em camadas | 4256 | 16 | 5 |
| alkaid, registro a cada 5 somadores | 0 | 14 | 1 (pela documentação dele; não medido aqui) |

Os ciclos não são do mesmo relógio: cada circuito tem a sua frequência
máxima, que não foi medida em nenhum. O alkaid ocupa o extremo paralelo, e
abaixo dele não gera nada; o botão cobre de 1 multiplicador ao número de
produtos da rede, onde chega a 16 ciclos, perto dos 14 dele. O tamanho de
cada um, pela mesma síntese, está na seção seguinte. A estimativa do próprio
alkaid para o circuito dele é de 69.903 bits de somador e 54.545 de
registro.

## A rede em C± no SAPHO

O ponto de partida: o jet tagger inteiro em um programa C±, compilado pelo
YANC e rodando em um SAPHO. `gera_sapho.py` escreve o programa a partir do
`rede_fixa.json`, com a mesma conta do modelo de referência no `int` do
processador: soma dos produtos, viés, `>>>` (o deslocamento aritmético do
C±), `pset` (a ReLU) e a saturação em um `if`. Os pesos e os vieses entram
por arquivo, direto na memória de dados. As entradas chegam por `in(0)` e as
saídas saem por `out(0, ...)`.

A soma dos produtos foi escrita de duas formas. Em laço, uma camada é:

```c
p = 0;
for (j = 0; j < 64; j++)
{
    acc = b1[j];
    for (k = 0; k < 16; k++)
    {
        acc = acc + w1[p] * a0[k];
        p++;
    }
    acc = pset(acc >>> 10);
    if (acc > 4095) acc = 4095;
    a1[j] = acc;
}
```

Na notação de Dirac do C±, o produto da matriz pelo vetor é uma linha, e o
YANC 9.1 a desenrola em instruções, sem laço:

```c
a1 # |W1|a0⟩;
for (j = 0; j < 64; j++)
{
    acc = pset((a1[j] + b1[j]) >>> 10);
    if (acc > 4095) acc = 4095;
    a1[j] = acc;
}
```

Medido em simulação (`demo_sapho.py`, tabela em `medidas/sapho.md`), com as
saídas iguais bit a bit às do modelo nos 100 jatos:

| Forma | Instruções | Palavras de dados | Latência | Ciclos por produto |
|---|---|---|---|---|
| laço | 180 | 4548 | 66644 ciclos | 15,7 |
| Dirac | 12880 | 4551 | 15564 | 3,7 |

A latência vai do ciclo em que o programa pede a primeira entrada ao ciclo
em que entrega a última saída. O laço interno tem 15 instruções por produto
(lido no `.asm`: dois índices para carregar, somar e guardar, e o teste do
laço) e a forma desenrolada tem 3 (`P_LOD_V`, `MLT_V`, `S_ADD`). Em troca o
programa desenrolado cresce com a rede: 12880 instruções para 4256 pesos.

O mesmo jet tagger no circuito em série com um MAC leva 4288 ciclos: 15,5
vezes menos que o laço e 3,6 vezes menos que a forma desenrolada. A
comparação é em ciclos. A frequência de cada um não foi medida (falta o
Quartus), então a razão em tempo pode ser outra.

Sobre a largura da palavra: o `int` do SAPHO tem até 32 bits e a soma dá a
volta em silêncio. O gerador calcula, para cada neurônio, o maior valor que
a soma com o viés pode ter para qualquer entrada dentro da faixa, e para se
ele não couber. No jet tagger o pior caso pede 27 bits, então a conta é
exata com 32 e também com `#NUBITS 27` (`--bits 27`), que é a menor palavra
que o gerador aceita para esta rede. As duas larguras passam no teste com os
mesmos ciclos, e a de 27 bits troca o multiplicador de 32 bits por um que
cabe em um bloco DSP (tabela na seção "Tamanho").

Nenhum dos 100 jatos satura uma ativação, então só com eles o `if` da
saturação nunca seria tomado. O testbench passa depois dos jatos quatro
vetores de canto (todas as entradas no máximo, todas no mínimo, e com o sinal
dos pesos dos dois primeiros neurônios), em que 19 ativações saturam. Três
erros postos de propósito no programa foram pegos: `>>` no lugar de `>>>`
(pelos jatos), e a falta da saturação de cima e da de baixo (só pelos vetores
de canto).

O que vale saber sobre as ferramentas:

- O YANC do bundle da AURORA 1.1.0 é o 9.1. O manual em `vendor/yanc/docs`
  já descreve a versão seguinte (lista entre chaves, `+=`, notação de Dirac
  compilada em laço), que o 9.1 não aceita. O gerador segue o manual da tag
  v9.1. No YANC seguinte a forma de Dirac deve dar outro número de ciclos: o
  manual fala em 2,7 vezes mais lento por elemento que a desenrolada, em um
  filtro RLS. Não medi aqui.
- O SAPHO não tem instrução de produto interno. A unidade de vetores com MAC
  de `vendor/yanc/docs/design/array-unit.md` é um projeto parado desde
  2026-10-26: no `main` só há a nota e os scripts do estudo do MAC.
- O gerador só faz camadas densas. Os pesos nulos não são pulados em
  nenhuma das duas formas, então `jet_podada` custaria os mesmos ciclos.

## A CNN de referência

É a rede de Cardinot, Peralva, Libotte e Andrade Filho (Applied Sciences
16(13):6414, 2026), que estima a amplitude de um pulso a partir de 7
amostras do ADC: Conv1D de 32 filtros e núcleo 5, normalização em lote,
Conv1D de 16 filtros e núcleo 3, normalização em lote, e densas de 112 para
64, 32 e 1. As duas convoluções têm preenchimento "same" e a normalização vem
depois da ReLU. O grupo a portou para um SAPHO em C± com ponto flutuante
(XXIX ENMC), e o artigo dá 432.677 ciclos por inferência. O modelo treinado
(`redes/tile_cnn/modelo_cnn.keras`) vem do repositório
DiogoCardinot/RedeNeuralConvolucionalFPGA.

O que ela pediu a mais do projeto:

- **Exportador.** `exporta_keras.py` passou a ler o arquivo `.keras` do Keras
  3 e as camadas Conv1D, Reshape e Flatten.
- **Normalização em lote depois da ReLU.** Não dá para dobrar na camada
  anterior, então é dobrada na seguinte: cada peso é multiplicado pela escala
  do canal que lê, e o viés ganha a soma dos pesos vezes o desvio. A segunda
  normalização entra assim na primeira densa. A primeira entra na segunda
  conv1D, que tem preenchimento: nas duas pontas a janela tem menos termos, e
  o viés fica um por posição (7 x 16 em vez de 16). A rede sai com 11.089
  parâmetros, os 11.281 do artigo menos os 192 das duas normalizações, e sem
  as 336 multiplicações delas.
- **Preenchimento.** A NPU ganhou o bloco que lê zero fora da sequência e o
  viés por posição (seções "Aritmética" e "A NPU").

A rede dobrada foi conferida em float contra a conta do porte para o SAPHO,
feita com os pesos em texto do porte e sem dobrar nada: em 421 janelas, a
maior diferença é de 4,2e-4 em saídas de até 8084. Essa conferência foi
feita à parte e não está no repositório. O Keras não foi rodado: o
TensorFlow do computador em que isto foi feito não carrega.

### Bits

`quantiza_janelas.py` mede o erro da rede em ponto fixo contra o float para
cada par de bits de fração (pesos e ativações). Média e máximo de
|fixo - float| na saída, em contagens do ADC, em 20 mil pulsos sintéticos:

| Fração dos pesos | Ativações com 4 | com 6 | com 8 |
|---|---|---|---|
| 12 | 0,55 e 2,68 | 0,51 e 1,84 | 0,51 e 1,81 |
| 14 | 0,28 e 2,99 | **0,20 e 0,61** | 0,19 e 0,46 |
| 16 | 0,22 e 2,99 | 0,10 e 0,53 | 0,09 e 0,23 |

Ficou 14 e 6: ativações de 18 bits, pesos de 20 e acumulador de 47 na forma
em série. Nas 20 janelas de ruído o erro é de 0,02 em média e 0,08 no
máximo. Com 12 e 6 os pesos caem para 18 bits e o produto cabe em um
multiplicador de 18 x 18, com o erro médio em 0,5 contagem.

O arredondamento dobrado no viés fez diferença aqui. Sem ele, com 12 e 4, o
erro médio era de 3,5 contagens: o corte erra sempre para o mesmo lado, e a
densa do meio tem pesos de até 17,6 que ampliam o erro. Com ele, 0,55.

O que é provisório nesses números, porque não há dados com pulsos no
repositório:

- os pulsos são sintéticos: amplitude de 0 a 1023 vezes uma forma de pulso
  aproximada, escrita de memória, mais ruído com o desvio das 20 janelas de
  verdade (1,5 contagem);
- a entrada foi suposta um inteiro com sinal de 12 bits, de -2048 a 2047
  contagens, que é a faixa que o porte para o SAPHO aceita;
- os bits inteiros de cada camada vêm da faixa medida nesses pulsos.

Com os dados de treino da rede, basta trocar `redes/tile_cnn/janelas.json` e
rodar de novo. Nada disso muda a conferência do hardware, que é contra o
modelo em ponto fixo e não contra o float.

### No hardware

Em série, com a rede fixa em memória, conferida bit a bit com 100 vetores:
as 20 janelas de ruído, 60 pulsos sintéticos e 20 vetores fora da faixa (os
dois cantos e amostras sorteadas na faixa inteira), em que 101 ativações
saturam em 18 dos 20.

| Circuito | MACs | Ciclos por inferência | Vezes menos que o SAPHO |
|---|---|---|---|
| SAPHO em C±, do artigo do ENMC | | 432.677 | |
| série | 1 | 21.147 | 20 |
| série | 2 | 10.603 | 41 |
| série | 4 | 5.331 | 81 |
| série | 8 | 2.695 | 161 |
| série | 16 | 1.377 | 314 |

A latência medida é igual à prevista nos cinco. Os 21.147 ciclos são as 7
entradas, os 21.120 produtos e 4 ciclos por camada. Dos produtos, 1.216 são
por zero, no preenchimento; sem eles sobram os 19.904 do artigo.

A comparação com o SAPHO é em ciclos, e os dois não fazem a mesma conta: o
programa em C± usa o ponto flutuante do processador, e o circuito, ponto
fixo. O número do SAPHO é o do artigo e não foi medido de novo aqui. A
comparação em tempo e em área está mais abaixo, em "No Quartus".

Dois erros postos de propósito no comando gravado foram pegos pelo teste: a
segunda conv1D sem o bit do viés por posição, e a primeira sem o fim da
sequência (lendo o que estava na memória no lugar do zero).

### Em LUTs

Pelo Yosys, para Cyclone V. É estimativa de síntese (seção "Tamanho"); o
resultado do Quartus vem logo abaixo:

| MACs | Ciclos por inferência | LUTs | Registros | Multiplicadores | M10K |
|---|---|---|---|---|---|
| 1 | 21.147 | 645 | 217 | 1 | 35 |
| 2 | 10.603 | 942 | 272 | 2 | 37 |
| 4 | 5.331 | 1575 | 394 | 4 | 41 |
| 8 | 2.695 | 2759 | 647 | 8 | 50 |
| 16 | 1.377 | 5380 | 1161 | 16 | 67 |

De 1 para 16 MACs são 15,4 vezes menos ciclos por 8,3 vezes as LUTs. Cada
MAC a mais custa perto de 315 LUTs, contra 245 no jet tagger em série.
Deduzo que é a palavra mais larga (ativações de 18 bits em vez de 13);
não medi por partes.

O produto é de 18 x 20 bits, e o Yosys gasta um multiplicador de 27 x 27
por MAC (conferido com 1 e com 16; no jet tagger são de 18 x 18). Com 12
bits de fração nos pesos o produto caberia em 18 x 18 (seção "Bits"), o
que não foi sintetizado.

Com um MAC a CNN tem 1,8 vez as LUTs do jet tagger em série (645 contra
357) e 35 blocos de memória contra 18.

### No Quartus

`quartus.py` compila cada circuito no Quartus Prime Lite 25.1 para a
Cyclone V da DE10-Nano (5CSEBA6U23I7), com o topo sozinho, as portas em
pinos virtuais e o relógio pedido em 10 ns. Fmax é a menor entre os
modelos lentos (a de -40 °C), com uma semente:

| MACs | Ciclos | ALMs | Registros | DSPs | M10K | Fmax (MHz) | Tempo por inferência (µs) |
|---|---|---|---|---|---|---|---|
| 1 | 21.147 | 241 | 206 | 1 | 43 | 73,0 | 289,8 |
| 2 | 10.603 | 473 | 313 | 2 | 42 | 71,0 | 149,3 |
| 4 | 5.331 | 690 | 510 | 4 | 44 | 67,7 | 78,8 |
| 8 | 2.695 | 1177 | 886 | 8 | 40 | 64,5 | 41,8 |
| 16 | 1.377 | 2281 | 1648 | 16 | 47 | 53,5 | 25,7 |

O tempo é a latência dividida pela Fmax: de 3,5 mil a 39 mil inferências
por segundo. De 1 para 16 MACs o tempo cai 11,3 vezes por 9,5 vezes os
ALMs: menos que as 15,4 vezes dos ciclos, porque a frequência cai de 73
para 53,5 MHz. Com 16 MACs o circuito ocupa 5% dos ALMs, 14% dos blocos
DSP e 8% dos M10K da peça (41.910, 112 e 553, pelo relatório do Quartus).
Cada multiplicador é um bloco DSP em modo 27 x 27.

O relógio de 10 ns não foi atendido em nenhum dos cinco, então a Fmax é o
que o Quartus conseguiu tentando chegar a 100 MHz. O caminho mais lento,
pelo analisador de tempo:

- com 1 MAC: da memória de pesos ao acumulador, passando pelo
  multiplicador (3,7 ns dentro do bloco DSP) e pelo somador de 47 bits, em
  um ciclo só;
- com 16 MACs: da memória de ativações ao acumulador, passando pela
  escolha da faixa (16 para 1), pelo zero do preenchimento, pelo
  multiplicador e pelo somador.

Um registro entre a leitura e o produto, ou entre o produto e a soma, deve
subir a frequência ao custo de ciclos; é dedução do caminho, não foi
feito.

Contra o Yosys, os ALMs do Quartus ficam entre 0,37 e 0,50 das LUTs
contadas lá (0,40 no jet tagger em série com 1 MAC, que deu 144 ALMs, 128
registros, 1 DSP, 18 M10K e 78,8 MHz). Um ALM tem duas LUTs, então a
ordem de grandeza é a esperada. Os blocos de memória são mais no Quartus
(43 contra 35 com 1 MAC) e os registros também com muitos MACs (1648
contra 1161 com 16); não investiguei por quê.

O que estes números não são:

- Não há simulação do circuito depois da síntese nem teste em placa. A
  conferência bit a bit é a do Verilog, no Icarus.
- Uma semente só, e um período pedido só. Não medi quanto a Fmax varia
  com a semente nem com a restrição.

#### Contra o SAPHO

O porte da CNN para o SAPHO (o processador `cnn_sapho` do repositório
`sapho_cnn`, já compilado pelo YANC, com a biblioteca do processador do
bundle da AURORA) passou pelo mesmo `quartus.py`: mesma peça, mesmo
relógio pedido, pinos virtuais, uma semente.

```
python3 modelo/quartus.py --latencia 432677 sapho:CAMINHO/sapho_cnn/cnn_sapho/cnn_sapho
```

| Circuito | Ciclos | ALMs | Registros | DSPs | M10K | Fmax (MHz) | Tempo por inferência | Vezes mais rápido | ALMs contra o SAPHO |
|---|---|---|---|---|---|---|---|---|---|
| SAPHO, CNN em C± | 432.677 | 2385 | 2543 | 3 | 50 | 37,3 | 11.587 µs | 1 | 1 |
| série, 1 MAC | 21.147 | 241 | 206 | 1 | 43 | 73,0 | 289,8 µs | 40 | 0,10 |
| série, 2 MACs | 10.603 | 473 | 313 | 2 | 42 | 71,0 | 149,3 µs | 78 | 0,20 |
| série, 4 MACs | 5.331 | 690 | 510 | 4 | 44 | 67,7 | 78,8 µs | 147 | 0,29 |
| série, 8 MACs | 2.695 | 1177 | 886 | 8 | 40 | 64,5 | 41,8 µs | 277 | 0,49 |
| série, 16 MACs | 1.377 | 2281 | 1648 | 16 | 47 | 53,5 | 25,7 µs | 451 | 0,96 |

Com um MAC o circuito gerado faz a inferência 40 vezes mais rápido em um
décimo dos ALMs. Com 16 MACs, 451 vezes mais rápido nos mesmos ALMs do
processador, com 16 blocos DSP no lugar de 3. O ganho em tempo é o dos
ciclos (20 a 314 vezes) vezes o da frequência (1,4 a 2 vezes).

O que pesa nessa comparação:

- Os 432.677 ciclos são os do artigo do ENMC. Não medi de novo, e supus
  que o processador compilado nesta pasta é o do artigo.
- O processador é o porte como está, sem enxugar. Dos 2385 ALMs, 1014 são
  a pilha de dados (64 palavras de 32 bits, que o Quartus faz em
  registros) e 574 o divisor em ponto flutuante. Sem a divisão no programa
  e com a pilha em bloco de memória, ele ficaria perto de 800 ALMs: é
  conta minha sobre o relatório por bloco, não um resultado. Mesmo assim
  seria 3 vezes o circuito com um MAC.
- O caminho mais lento do SAPHO vai da memória de dados à pilha, passando
  pelo somador em ponto flutuante. Os dois lados usam o relógio pedido de
  10 ns, que nenhum atende.
- As contas não são as mesmas: ponto flutuante de 32 bits no SAPHO, ponto
  fixo de 18 e 20 bits no circuito.

A análise do Quartus leva de 4 a 14 minutos por circuito. Pelo registro
dele, as memórias de pesos e de vieses, que na rede fixa nunca são
escritas, são primeiro montadas como tabela em lógica e só depois trocadas
por blocos de memória (`Inferred altsyncram ... Mux19_rtl_0`). O resultado
usa blocos, mas o caminho é lento.

O que falta para esta rede:

- **Mais de 16 MACs.** Na série os MACs têm que dividir os filtros de toda
  conv1D, e a segunda tem 16. A forma em camadas, que somaria as entradas em
  paralelo, não faz conv1D.
- **A NPU carregável.** O comando tem 52 bits e a porta de carga, 47.
- **Na placa.** Pinos de verdade, ou o circuito atrás de um adaptador.
- **Registro no caminho do MAC**, para subir a frequência.
- **Erro com pulsos de verdade**, e a comparação com o Keras rodando.

## O SAPHO com a NPU no link

A rede gerada também serve de periférico a um SAPHO. O
processador fica com o programa e passa a conta da rede para a NPU pelo
link do YANC 9.1 (`toma` e `cade`). O YANC e o processador são os do bundle
da AURORA, sem mudança; o que entra é `adaptadores/link_sapho.v`, entre os
pinos do link e a interface da rede (dado, válido e pronto).

O programa do jet tagger, escrito por `gera_sapho_npu.py`:

```c
#NUBITS 13
#NUIOIN 1
#NUIOOU 1

void main()
{
    int j;
    while (1)
    {
        for (j = 0; j < 16; j++) toma_sync(0, in(0));
        for (j = 0; j < 5; j++) out(0, cade_sync(0));
    }
}
```

São 21 instruções e 5 palavras de dados, contra 180 instruções e 4548
palavras do mesmo jet tagger em laço. A palavra do processador cai para 13
bits, os de uma ativação da NPU: a soma dos produtos, que pedia 27, agora é
feita do outro lado do link. A palavra cruza o link como está, em inteiro
de ponto fixo. Com `--bits` o processador fica com uma palavra maior, e o
adaptador usa os 13 bits de baixo do que chega e estende o sinal do que
volta.

O adaptador faz o papel do parceiro do link. Na entrada, a palavra que o
processador oferece vai direto à rede, sem registro, e o adaptador só diz
que pegou (`valeu`) quando a rede aceitou. Na saída, a rede solta as saídas
em grupos de `NM` e não espera ninguém; o adaptador guarda os grupos e
oferece as saídas uma por vez, na ordem. Enquanto houver saída guardada, a
rede não recebe entrada. Sozinho, no Yosys, ele tem de 5 a 37 LUTs e de 22
a 72 registros nos conjuntos da tabela abaixo.

O conjunto (`gerado/sapho_NOME_link_mM/conjunto.v`) tem por fora as portas
de um processador (`in`, `out`, `req_in`, `out_en`), e o testbench conta os
ciclos como o dos SAPHOs com a rede em C±: do ciclo em que o programa pede
a primeira entrada ao ciclo em que entrega a última saída. Medido em
simulação (`demo_sapho_npu.py`, tabela em `medidas/sapho_npu.md`), com as
saídas iguais bit a bit às do modelo de referência em 100 vetores de teste
e 2 de canto por conjunto:

| Rede | MACs | Programa | Latência (ciclos) | Entrega | Rede | Devolução | NPU sem o processador | SAPHO sozinho | Vezes menos ciclos |
|---|---|---|---|---|---|---|---|---|---|
| jet tagger | 1 | laço | 4413 | 138 | 4272 | 3 | 4288 | 15.564 a 66.644 | 3,5 a 15,1 |
| jet tagger | 16 | laço | 473 | 138 | 304 | 31 | 320 | 15.564 a 66.644 | 32,9 a 140,9 |
| jet tagger | 64 | laço | 329 | 138 | 160 | 31 | 176 | 15.564 a 66.644 | 47,3 a 202,6 |
| jet tagger | 64 | sem laço | 238 | 63 | 160 | 15 | 176 | 15.564 a 66.644 | 65,4 a 280,0 |
| CNN de referência | 1 | laço | 21.200 | 57 | 21.140 | 3 | 21.147 | 432.677 | 20,4 |
| CNN de referência | 16 | laço | 1430 | 57 | 1370 | 3 | 1377 | 432.677 | 302,6 |

A entrega vai até a NPU receber a última entrada, a rede daí ao fim da
NPU, e a devolução daí à última saída do processador. "NPU sem o
processador" é a latência do circuito com as entradas chegando uma por
ciclo. O SAPHO sozinho é o da seção "A rede em C± no SAPHO" (Dirac e laço);
na CNN são os ciclos do artigo do ENMC, em ponto flutuante, que não medi.

O que a tabela diz sobre o link:

- Cada palavra custa 8,6 ciclos com o programa em laço (138 para as 16
  entradas do jet tagger). Lido no `.asm`, a volta do laço tem sete
  instruções: `INN`, `TOM` e as cinco do contador. Com `--sem-laco` o
  programa tem uma linha por palavra, sobram `INN` e `TOM`, e cada palavra
  custa 3,9 ciclos (63 para as 16), com 45 instruções no lugar de 21.
- Com um MAC o link quase não aparece: 125 ciclos a mais que a NPU sem o
  processador em 4413 no jet tagger, e 53 em 21.200 na CNN. Com 64 MACs a
  rede leva 160 ciclos e o link, 169; sem laço, 78.
- Com um MAC a devolução custa 3 ciclos, porque as saídas da última camada
  saem mais devagar do que o processador as pega. Com 16 MACs ou mais as
  cinco saem juntas e o processador leva 31 ciclos para pegá-las.

O tamanho, no Yosys (`sintetiza.py sapho_npu`, tabela em
`medidas/sintese.md`), para o jet tagger:

| Circuito | Ciclos por jato | LUTs | Registros | Multiplicadores | M10K | MLAB |
|---|---|---|---|---|---|---|
| SAPHO sozinho, laço, 27 bits | 66.644 | 582 | 104 | 1 | 16 | 27 |
| SAPHO sozinho, Dirac, 27 bits | 15.564 | 645 | 111 | 1 | 57 | 27 |
| SAPHO com a NPU de 1 MAC | 4413 | 563 | 280 | 1 | 18 | 13 |
| SAPHO com a NPU de 16 MACs | 473 | 4106 | 1115 | 16 | 28 | 208 |
| SAPHO com a NPU de 64 MACs, sem laço | 238 | 15.660 | 5088 | 64 | 26 | 832 |

Com um MAC, o conjunto tem os LUTs do menor SAPHO sozinho (563 contra 582),
2,7 vezes os registros, e faz o jato em 15 vezes menos ciclos que ele.
Contra a forma de Dirac são 3,5 vezes menos ciclos, com menos LUTs e um
terço dos blocos de memória. Dos 563 LUTs, sintetizados em separado, 177
são do processador, 357 da NPU e 22 do adaptador (as partes não somam o
todo, porque a síntese do conjunto é outra). O processador encolhe porque o
programa não multiplica, não desloca e não guarda pesos: sem multiplicador
e sem bloco de memória. O do programa sem laço tem 69 LUTs e 52 registros.

Na CNN, o conjunto com um MAC tem 812 LUTs, 391 registros, 1 multiplicador
e 35 M10K, e com 16 MACs, 5322 LUTs, 1065 registros, 16 multiplicadores e
67 M10K. O porte da CNN para o SAPHO só foi medido no Quartus (2385 ALMs),
e o conjunto ainda não passou por lá, então não há comparação de área para
ela.

O adaptador também é conferido sozinho, em `tb/link_sapho_tb.v`, entre um
modelo do processador e um da rede: `x_pronto` cai ao acaso, os grupos de
saídas saem colados ou com intervalo, o último grupo vem pela metade com
lixo no resto, quem lê atrasa, e quem escreve oferece a janela seguinte
antes de as saídas terem sido pegas. São sete combinações de palavra,
ativação, MACs e saídas, com 200 vetores cada, e passam no Icarus e no
Verilator. Oito erros postos de propósito no adaptador foram pegos por
ele: sem a extensão de sinal, `valeu` sem esperar a rede, sem a guarda das
saídas, a posição no grupo ignorada, a oferta antes de o grupo estar
guardado, a contagem da última saída errada, os grupos guardados sem
voltar a zero e o grupo guardado no lugar errado. Dois deles (`valeu` sem
esperar a rede e a falta da guarda) passam nos conjuntos, porque o
programa gerado nunca manda uma palavra com a rede ocupada.

Fora da tabela, passaram também o jet tagger com 2 e com 4 MACs (2301 e
1245 ciclos), em que as cinco saídas vêm em mais de um grupo, e o programa
com as formas comuns do link (`toma` e `cade`, com os sincronizadores do
lado do processador): 4445 ciclos com um MAC, 10,5 por palavra entregue.
Com `--bits 32` o conjunto de um MAC passou com os mesmos ciclos da palavra
de 13, numa versão do adaptador com um registro a mais que a de agora.

O que pesa:

- É simulação. Falta o adaptador na placa.
- Sem frequência. O conjunto não passou pelo Quartus, e a entrada da rede
  é o barramento de saída do processador, sem registro: esse caminho pode
  ser o mais lento do conjunto. Não medi.
- O processador e a rede estão no mesmo relógio. A ideia de pôr a NPU em
  relógio próprio, com o cruzamento no adaptador, está registrada em
  `adaptadores/dois_relogios.md`; não foi feita.
- Uma janela por vez. O programa tem que pegar todas as saídas antes de
  mandar a janela seguinte; se mandar antes, os dois lados ficam esperando
  e nada avisa, como no próprio link.
- A rede é a dedicada, com os pesos fixos. Carregar outra rede pelo link
  não foi feito.
- O programa só repassa palavras. O que o processador faria com a predição
  (um limiar, a classe de maior saída) é C± comum e não está aqui.

## Tamanho

`sintetiza.py` passa cada circuito pelo Yosys do bundle da AURORA
(`synth_intel_alm`, família Cyclone V) e conta as células. É estimativa de
síntese: sem posicionamento, sem roteamento, sem frequência máxima, e o
Quartus pode contar diferente para o mesmo Verilog. A tabela inteira está em
`medidas/sintese.md` (`sintetiza.py npu serie` refaz só essas seções).

As seções `npu` e `serie` foram refeitas no Windows depois que a NPU ganhou
o preenchimento e o viés por posição. Com o RTL de antes, o Yosys do
Windows dá os números que tinham saído no Linux, nos dois circuitos em
que conferi (`jet_conv` com 8 MACs e `jet_tagger` com 16, em série). Com
o RTL de agora, das 60 linhas que já existiam 51 saíram iguais e 9
mexeram entre 3 LUTs a menos e 9 a mais, com registros, multiplicadores e
memórias iguais em todas. Não é circuito a mais: em 8 conjuntos de NPU
conferidos antes do mapeamento em LUTs (7 sem conv1D e 1 com), as
células são as mesmas de antes, tipo por tipo, e entre eles está "as
seis densas", que depois do `abc9` sai com as 9 LUTs a mais. Em outros
2, com conv1D, sobram de 1 a 3 portas de diferença, para mais ou para
menos, que continuam lá com toda a lógica nova desfeita; deduzo que vêm
da ordem dos fios e não de lógica. As outras seções (camadas, alkaid e
SAPHO) não foram refeitas, e o gráfico não foi redesenhado (dois pontos
dele mudam em 1 LUT).

A NPU, com um MAC:

| NPU para | LUTs | Registros | Multiplicadores | M10K |
|---|---|---|---|---|
| só `jet_linear` | 235 | 129 | 1 | 1 |
| só `jet_mlp_b` | 304 | 110 | 1 | 5 |
| `jet_tagger` e `jet_mlp_b` | 362 | 130 | 1 | 18 |
| só `jet_conv` | 370 | 179 | 1 | 8 |
| `jet_conv` e `jet_tagger` | 410 | 193 | 1 | 18 |
| as seis densas | 603 | 156 | 1 | 131 |
| as sete | 643 | 216 | 1 | 131 |

A NPU sob medida fica menor: de 643 LUTs e 131 blocos de memória na que
roda as sete redes a 235 LUTs e 1 bloco na que só roda a linear. O bloco da
conv1D custa perto de 50 LUTs e 60 registros (`jet_tagger` com e sem
`jet_conv`). O que mais pesa é a memória de pesos, que segue a maior rede.

A NPU de `jet_tagger` e `jet_mlp_b` com mais MACs: 612 LUTs com 2, 1091 com
4, 2080 com 8 e 4061 com 16, perto de 250 LUTs por MAC.

O jet tagger nas duas formas do circuito dedicado, e no alkaid:

| Forma | Multiplicadores | Latência | LUTs | Registros | M10K |
|---|---|---|---|---|---|
| série | 1 | 4288 ciclos | 357 | 125 | 18 |
| série | 2 | 2176 | 605 | 170 | 20 |
| série | 4 | 1120 | 1078 | 316 | 17 |
| série | 8 | 576 | 2058 | 561 | 21 |
| série | 16 | 320 | 4025 | 1053 | 28 |
| série | 32 | 192 | 7997 | 3119 | 13 |
| série | 64 | 176 | 16249 | 5732 | 26 |
| camadas | 4 | 4268 | 2597 | 3721 | 11 |
| camadas | 8 | 1900 | 3236 | 3993 | 10 |
| camadas | 16 | 956 | 3869 | 4185 | 12 |
| camadas | 32 | 483 | 5276 | 4774 | 13 |
| camadas | 64 | 250 | 8356 | 5572 | 25 |
| camadas | 133 | 126 | 14959 | 6753 | 40 |
| camadas | 266 | 69 | 23250 | 7816 | 79 |
| camadas | 532 | 41 | 37440 | 14220 | 0 |
| alkaid | 0 | 14 | 137707 | 54368 | 0 |

O que a tabela diz:

- A série resolve a ponta de baixo. Com 4 multiplicadores tem 1078 LUTs e
  316 registros, contra 2597 e 3721 das camadas, e leva 1120 ciclos em vez
  de 4268. Com um MAC é do tamanho da NPU (357 LUTs contra 362), como era de
  esperar: é o mesmo hardware com a rede fixa.
- Até 32 multiplicadores a série ganha das camadas também na latência,
  porque todos os MACs trabalham na camada da vez, e nas camadas cada
  multiplicador fica preso à sua. Com 16, são 320 ciclos contra 956, com
  LUTs parecidas e um quarto dos registros.
- De 64 para cima ganham as camadas, que somam as entradas em paralelo: a
  série com 64 gasta 16249 LUTs para 176 ciclos, e as camadas com 133 gastam
  14959 para 126. A série não desce de perto de 176 nesta rede, porque cada
  MAC ainda percorre as entradas uma a uma.
- O botão cobre do um ao 532 com pontos sintetizados: a latência cai 105
  vezes (4288 para 41 ciclos) e as LUTs sobem 105 vezes (357 para 37440). Os
  pontos de 1064, 2128 e 4256 multiplicadores passam na simulação (27, 20 e
  16 ciclos) e não foram sintetizados aqui.
- O circuito do alkaid para esta rede, com estes pesos (16 bits, 10 de
  fração, sem poda), dá 137.707 LUTs para 14 ciclos. O alkaid é feito para
  redes muito quantizadas, e esta não foi treinada assim, então o número não
  é o melhor caso dele.
- Multiplicador de sobra some: onde o número de MACs não divide as saídas,
  os pesos que completam a palavra são nulos, e o Yosys tira o multiplicador
  (132 em vez de 133, 519 em vez de 532). Dedução da diferença entre o plano
  e a contagem.
- Com muitos produtos por ciclo as memórias de pesos ficam largas e rasas, e
  o Yosys as põe em LUTs e registros em vez de blocos (botão 532: nenhum
  M10K, 14220 registros).

Para situar: a Cyclone V da DE10-Nano (5CSEBA6U23I7) tem 41.910 ALMs (o
dobro disso em LUTs), 112 blocos DSP e 553 M10K, pelo relatório do Quartus.
Pela contagem do Yosys, o circuito do alkaid para esta rede não cabe nela,
e os pontos de
266 multiplicadores para cima passam do que ela tem de DSP.

O gráfico junta tudo o que foi medido no jet tagger (`grafico.py`):

![Ciclos por jato do jet tagger contra multiplicadores e contra LUTs](medidas/latencia_custo.png)

A reta cinza marca o custo vezes ciclos constante, a partir da série com um
MAC. Em LUTs vezes ciclos, a série até 32 MACs (de 0,8 a 1 vez a reta), as
camadas de 133 para cima (de 1 a 1,2) e o alkaid (1,3) ficam perto dela: o
botão não cria eficiência, ele escolhe o ponto. A série com 64 MACs fica 1,9
vez acima, as camadas com 4 multiplicadores 7 vezes e o SAPHO de 7 a 36.

O jet tagger no SAPHO, contra a série com um MAC:

| Circuito | Palavra | Latência | LUTs | Registros | Multiplicadores | M10K |
|---|---|---|---|---|---|---|
| SAPHO, laço | 32 bits | 66644 ciclos | 837 | 123 | 3 | 19 |
| SAPHO, Dirac | 32 | 15564 | 867 | 130 | 3 | 60 |
| SAPHO, laço | 27 | 66644 | 582 | 104 | 1 | 16 |
| SAPHO, Dirac | 27 | 15564 | 645 | 111 | 1 | 57 |
| série, 1 MAC | 16 de peso, 13 de ativação | 4288 | 357 | 125 | 1 | 18 |

O processador com a palavra de 32 bits tem 2,3 vezes as LUTs do circuito em
série e três blocos de multiplicação no lugar de um (o Yosys monta o produto
de 32 bits com dois blocos de 27x27 e um de 18x18). Com a palavra de 27 bits
fica em 1,6 vez as LUTs e um bloco. A forma desenrolada paga a velocidade em
memória de programa: 60 blocos M10K contra 19. Juntando com os ciclos, o
circuito em série faz a mesma conta com menos da metade das LUTs do SAPHO de
32 bits e 15,5 vezes menos ciclos que o laço. No outro extremo medido, o
botão em 532 leva 41 ciclos, 1625 vezes menos que o laço.

Para sintetizar o SAPHO foi preciso contornar uma coisa: o `processor.v` do
bundle pula o `$readmemb` das memórias quando a macro `YOSYS` existe, e com
as memórias vazias o Yosys apaga o processador inteiro (a contagem dava
zero). `sintetiza.py` usa uma cópia temporária sem essas duas guardas; o
bundle não é alterado.

Pulando os pesos nulos, em série com um MAC:

| Rede | Pula | Latência | LUTs | Registros | M10K |
|---|---|---|---|---|---|
| `jet_podada` | não | 4288 ciclos | 357 | 125 | 18 |
| `jet_podada` | sim | 200 | 328 | 130 | 3 |
| `jet_tagger` | não | 4288 | 357 | 125 | 18 |
| `jet_tagger` | sim | 4261 | 338 | 135 | 25 |

Na rede podada o bloco dá 21 vezes menos ciclos e 6 vezes menos memória. Na
rede sem poda não dá nada e a memória cresce, porque cada peso leva o
índice da sua entrada.

Duas coisas que a síntese mostrou e a simulação não mostrava, porque o
resultado estava certo:

- Uma primeira versão de `rtl/densa.v` gerava multiplicadores a mais (20
  onde o botão pedia 8), por contas de índice no circuito. A camada foi
  refeita sem essas contas.
- A NPU carregável com vários MACs gastava blocos de memória demais (128
  M10K com 16 MACs, contra 28 da mesma rede fixa): com as faixas na mesma
  memória, o Yosys precisa de blocos separados para dar um sinal de escrita
  a cada faixa, e escolhia um formato de bloco ruim. Em `rtl/ram.v` cada
  faixa passou a ser uma memória, e a conta caiu para 32.

## Interface da camada dedicada

Dado, válido e pronto nas duas pontas. A entrada inteira chega em paralelo
(`x`, com `NE * XB` bits) e é aceita no ciclo em que `valido_e` e `pronto_e`
estão em 1; a camada a guarda. A saída (`y`, `NS * YB` bits) vale enquanto
`valido_s` está em 1 e é entregue quando `pronto_s` também está. O circuito
gerado da rede inteira tem a mesma interface.

## Passos

1. Modelo de referência de uma camada densa. **Feito.**
2. MAC em Verilog, conferido contra o modelo. **Feito.**
3. Camada densa com 1 MAC: ROM de pesos, contador, viés, deslocamento e
   saturação. **Feito:** as quatro camadas do jet tagger passam com 100
   jatos cada, e também com a saída apertada para saturar.
4. NPU com blocos gerados conforme as redes (ReLU, conv1D, deslocador
   variável). **Feito:** doze conjuntos das sete redes passam, do de uma
   camada sem ReLU ao das sete, e mais dez com vários MACs ou pesos esparsos.
5. O botão de multiplicadores. **Feito:** na camada dedicada (`NM` MACs de
   `NP` produtos por ciclo, até a camada em um ciclo) e na NPU (`NM` MACs).
6. Circuito dedicado da rede inteira e o gerador que o escreve. **Feito:**
   em camadas (redes densas) e em série (com as ativações em memória).
7. Pular pesos nulos. **Feito** na NPU e na série, com um MAC.
8. Tamanho por síntese no Yosys. **Feito.** No Quartus (área e Fmax) só a
   CNN de referência em série e um circuito do jet tagger. Falta a
   comparação com o hls4ml, que precisa do Vitis HLS.
9. A mesma rede em um SAPHO, em C±, com os ciclos contados em simulação.
   **Feito:** em laço (66644 ciclos por jato) e em notação de Dirac (15564),
   com palavra de 32 e de 27 bits, contra 4288 do circuito em série com um
   MAC.
10. A CNN de referência do grupo. **Feito** na forma em série, de 1 a 16
    MACs: 21.147 ciclos por inferência com um MAC, contra 432.677 do porte
    para o SAPHO. Para isso entraram a Conv1D no exportador, a normalização
    em lote dobrada na camada seguinte, e o preenchimento e o viés por
    posição na NPU. Os bits são provisórios, medidos com pulsos sintéticos.
    No Quartus, para a Cyclone V da DE10-Nano: de 241 ALMs, 1 DSP e 73,0
    MHz (290 µs por inferência, 1 MAC) a 2281 ALMs, 16 DSPs e 53,5 MHz
    (26 µs, 16 MACs). O porte para o SAPHO, na mesma peça: 2385 ALMs, 37,3
    MHz e 11,6 ms. São de 40 a 451 vezes mais rápido.
11. A rede como periférico de um SAPHO, pelo link. **Feito em simulação:**
    o adaptador (`adaptadores/link_sapho.v`), o programa em C± e o conjunto,
    com o jet tagger em 4413 ciclos (1 MAC) a 238 (64 MACs, programa sem
    laço) e a CNN de referência em 21.200 (1 MAC) e 1430 (16 MACs), contra
    15.564 a 66.644 e 432.677 do SAPHO sozinho. Falta a placa.
12. O que ficou de fora: conv1D em camadas, pesos esparsos com vários MACs,
    planejador para vazão, registro entre o produto e a soma no MAC, conv1D
    e pesos esparsos no programa em C±, a CNN de referência na NPU
    carregável, a carga de uma rede pelo link, e a NPU em relógio próprio
    (`adaptadores/dois_relogios.md`).
