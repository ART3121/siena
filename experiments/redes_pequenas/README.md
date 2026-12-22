# Redes pequenas com pesos aleatórios

As redes que o campo usa para reconstruir a energia online, canal a canal, têm de dezenas a
poucas centenas de parâmetros e de 2 a 5 camadas. A tile_cnn tem 10944 pesos e 21120
multiplicações por janela. Sem acesso a uma rede pequena treinada para o TileCal, estas três têm
a forma dessas redes e pesos sorteados (semente fixa). Área, latência e o teste bit a bit dependem
da forma da rede e dos bits, quase nada dos valores dos pesos. A saída delas não é uma energia,
então nenhum erro de física sai daqui.

| rede | forma | camadas | pesos | parâmetros | multiplicações por janela |
|---|---|---|---|---|---|
| tile_mlp | MLP 9 → 10 → 6 → 4 → 3 → 1, ReLU, saída linear | 5 | 189 | 213 | 189 |
| tile_cnn_same | conv 1 → 4 (núcleo 5), conv 4 → 3 (núcleo 3), densa 27 → 1; preenchimento "same" | 3 | 83 | 91 | 531 |
| tile_cnn_valid | a mesma, sem preenchimento: densa 9 → 1 | 3 | 65 | 73 | 217 |
| tile_cnn (referência, networks/tile_cnn) | 2 conv e 3 densas, preenchimento "same" | 5 | 10944 | 11185 | 21120 |

Todas leem uma janela de 9 amostras. tile_mlp está no lugar de uma rede citada como "200 pesos, 5
camadas", de forma desconhecida. tile_cnn_same tem a forma da CNN do GSoC 2026 (91 parâmetros); o
preenchimento "same" é suposição. tile_cnn_valid é o que essa rede ganha se for treinada sem
preenchimento.

Quantização: a receita da tile_cnn (tools/quantiza_janelas.py com --palavra 16): entrada de 12
bits inteiros e 6 de fração, pesos de 16 bits com a fração de cada camada pelo maior peso dela,
bits inteiros de cada camada pela faixa medida em ruído e pulsos sintéticos.

A primeira camada da MLP é uma conv1D de uma posição, com o núcleo do tamanho da janela: é a
densa da MLP escrita como conv. Para isso, siena/dataflow_stream.py passou a abrir a janela para
qualquer conv1D na entrada (antes, só com mais de uma posição). As redes que já existiam geram os
mesmos arquivos.

## Como rodar

Da raiz do projeto:

    python3 experiments/redes_pequenas/cria_redes.py        # redes/NOME/: rede.json, rede_fixa.json, *.toml
    experiments/redes_pequenas/roda.sh                      # siena run nas 9 configurações
    python3 experiments/hits_online/hits_stream.py --rede experiments/redes_pequenas/redes/tile_mlp \
        --relogio 200 --ocupacao 655 --orbitas 20 --nome mlp_occ1_k5

## NPU de 1 MAC (Yosys, Cyclone V)

Teste com 100 vetores, PASS nas três.

| rede | latência (ciclos) | LUTs | registradores | multiplicadores | M10K | MLAB |
|---|---|---|---|---|---|---|
| tile_mlp | 218 | 395 | 122 | 1 | 4 | 0 |
| tile_cnn_same | 552 | 474 | 195 | 1 | 2 | 0 |
| tile_cnn_valid | 238 | 408 | 178 | 1 | 2 | 0 |
| tile_cnn, pesos de 20 bits (docs/guide.md) | 21147 | 685 | | 1 | 25 | |

A MLP usa 4 M10K com 189 pesos de 16 bits (3 kbit, um bloco). O resto vem das outras memórias
da NPU (comandos 12 x 8, vieses 41 x 32). Não verifiquei qual memória foi para qual bloco.

## Modo stream (Yosys, Kintex UltraScale)

Teste com 900 amostras seguidas, PASS nas seis: saída bit a bit igual ao modelo, uma a cada K
ciclos, latência igual à prevista.

| rede | relógio (MHz) | K | DSP48E2 | plano | LUTs | registradores | latência (ciclos) | latência (ns) |
|---|---|---|---|---|---|---|---|---|
| tile_mlp | 200 | 5 | 40 | 2x9 + 6x2 + 2x3 + 3x1 + 1x1 | 2808 | 4695 | 49 | 245 |
| tile_mlp | 400 | 10 | 21 | 1x9 + 6x1 + 1x3 + 2x1 + 1x1 | 2280 | 3519 | 66 | 165 |
| tile_cnn_same | 200 | 5 | 114 | 36x1 + 6x12 + 1x6 | 8180 | 11703 | 35 | 175 |
| tile_cnn_same | 400 | 10 | 57 | 18x1 + 9x4 + 1x3 | 5979 | 7189 | 45 | 112.5 |
| tile_cnn_valid | 200 | 5 | 46 | 20x1 + 2x12 + 1x2 | 3914 | 5363 | 33 | 165 |
| tile_cnn_valid | 400 | 10 | 23 | 10x1 + 3x4 + 1x1 | 2759 | 3301 | 43 | 107.5 |
| tile_cnn (só o planejador, sem síntese) | 200 | 5 | 4311 | 224x1 + 23x96 + 13x112 + 32x13 + 1x7 | | | 67 | 335 |
| tile_cnn (só o planejador, sem síntese) | 400 | 10 | 2156 | | | | 87 | 217.5 |

Nenhum destes circuitos passou por posicionamento e roteamento: não se sabe se fecham a 200 ou a
400 MHz. As LUTs são do Yosys, não do Vivado.

## Online com o HITS

experiments/hits_online/hits_stream.py ganhou --rede. As seis configurações do modo stream
rodaram ligadas ao HITS (pulso fenics, ocupação 655/65536, 20 órbitas, 71280 cruzamentos): 0 erro
bit a bit em todas as saídas (de 71269 a 71275), uma saída exatamente a cada K ciclos, latência
igual à prevista. Tabela em experiments/hits_online/results/hits_stream.md. As colunas de erro
de energia dessas rodadas não medem nada, porque os pesos são aleatórios.

## Contra o orçamento da TilePPr

O orçamento abaixo é dedução, a partir de números públicos da Fase II: o KU115 tem 5520 DSPs,
663360 LUTs e 1326720 registradores; o firmware preliminar usa 2304 DSPs e 309622 LUTs; cada FPGA
atende 77 canais; a PPr tem 325 ns para deserializar, reconstruir e calibrar. Daí: 41 DSPs e
4593 LUTs livres por canal, ou 20 DSPs e 2297 LUTs por canal e ganho se os dois ganhos forem
reconstruídos; cerca de 125 ns para a conta. Precisa ser confirmado com o grupo.

| rede, relógio | DSP por instância | LUTs por instância | latência | um ganho por canal (41 DSP, 4593 LUTs, 125 ns) | dois ganhos (20 DSP, 2297 LUTs, 125 ns) |
|---|---|---|---|---|---|
| tile_mlp, 400 MHz | 21 | 2280 | 165 ns | latência acima | latência acima, 1 DSP acima, LUTs no limite |
| tile_cnn_same, 400 MHz | 57 | 5979 | 112.5 ns | DSP e LUTs acima | DSP e LUTs acima |
| tile_cnn_valid, 400 MHz | 23 | 2759 | 107.5 ns | cabe | DSP e LUTs acima |
| tile_cnn, 400 MHz | 2156 | | 217.5 ns | não cabe | não cabe |

Isso supondo que o circuito feche a 400 MHz no KU115, o que não foi medido. Também não entra a
espera pelas amostras depois do pico: numa janela de 9 centrada no pico, são 4 amostras (100 ns)
antes de a janela fechar. Se os 325 ns contam a partir da última amostra ou do pico, é outra
pergunta para o grupo.

## O que os números dizem

1. Com centenas de parâmetros, o acelerador cai de duas ordens de grandeza. No modo stream a
   200 MHz, de 4311 multiplicadores (tile_cnn) para 40 a 114. Na NPU de 1 MAC, de 25 M10K e 21147
   ciclos para 2 a 4 M10K e 218 a 552 ciclos.
2. O preenchimento custa mais que o tamanho: tile_cnn_same e tile_cnn_valid têm quase os mesmos
   pesos (83 e 65), mas a primeira faz 531 multiplicações por janela e a segunda 217. A 200 MHz,
   são 114 contra 46 DSPs e 8180 contra 3914 LUTs.
3. Camadas custam latência: a MLP faz menos multiplicações que a CNN sem preenchimento (189
   contra 217) e usa menos DSPs, mas leva 49 ciclos contra 33, porque tem 5 camadas e não 3.
4. As LUTs e os registradores por DSP são altos: de 70 a 120 LUTs e de 100 a 170 registradores
   por multiplicador, mais a 400 MHz que a 200. Acumuladores de 36 a 40 bits, pesos de 16 bits e
   os registros do pipeline explicam parte disso (dedução, não medi a divisão). Uma rede treinada
   com menos bits reduziria essa parte.
