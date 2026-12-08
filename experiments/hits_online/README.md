# HITS alimentando a tile_cnn

Dois arranjos para a reconstrução online de um canal: o
[HITS](https://github.com/nipscernlab/hits) gera as amostras do ADC, uma por
cruzamento, e a `tile_cnn` (`networks/tile_cnn`) estima a amplitude. As
rodadas são de simulação. A área e a frequência máxima vêm do Quartus, sem
placa: o primeiro arranjo inteiro, e o segundo em pedaços, porque inteiro
ele não cabe numa Cyclone V.

| Script | Caminho dos dados | O que mostra |
|---|---|---|
| `hits_online.py` | HITS, gatilho (máximo local acima do limiar), fila de janelas, SAPHO (link 1, só repassa), NPU em série no link 0 | o tempo morto: uma janela a cada 1432 ciclos com 16 MACs, o teto da forma em série para esta rede |
| `hits_stream.py` | HITS a 40 MHz, `sample_scale`, `cross_sample`, circuito do modo `stream` do siena a K vezes 40 MHz | uma amplitude por cruzamento, sem perda, com latência fixa |
| `hits_quartus.py` | os dois circuitos acima no Quartus: o de `hits_online.py` inteiro, o de `hits_stream.py` em pedaços (a frente, com os dois relógios e a travessia, e cada camada) | a área, a frequência máxima e os caminhos que limitam cada relógio |

Os dois primeiros conferem cada saída, bit a bit, contra o modelo de referência
(`siena/reference.py`) e comparam a amplitude com a energia verdadeira do
HITS, ao lado da amostra central e do ajuste à forma do pulso. Os resultados
ficam em `results/` desta pasta, uma linha por rodada.

Os resultados das rodadas, juntos e com o que não foi medido, estão em
`resultados.md`.

## Como rodar

Da raiz do repositório, com o OSS CAD Suite e um clone do HITS em
`local/vendor/hits` (ou em `SIENA_HITS`); `hits_online.py` precisa também do
YANC.

```sh
git clone https://github.com/nipscernlab/hits local/vendor/hits
python3 experiments/hits_online/hits_online.py --ocupacao 33 --orbitas 150 --icarus
python3 experiments/hits_online/hits_stream.py --ocupacao 655 --orbitas 20 --relogio 200
```

`--help` lista as opções (ocupação em 1/65536 dos cruzamentos cheios,
pedestal, limiar, pulso do HITS, MACs ou relógio). Cada rodada gera uma pasta
em `build/` (fora do git), com o `siena.json` de sempre, que simula sozinha.

`hits_quartus.py` precisa também do Quartus, com `QUARTUS_ROOTDIR` na pasta
`quartus` da instalação. O Prime Lite basta: as duas peças são Cyclone V. Sem
argumentos ele compila tudo (cerca de uma hora numa máquina de 4 núcleos e
12 GB); com nomes, só os itens pedidos, e os outros ficam na tabela como
estavam.

```sh
python3 experiments/hits_online/hits_quartus.py
python3 experiments/hits_online/hits_quartus.py online
python3 experiments/hits_online/hits_quartus.py frente camada5
```

## Módulos

| Arquivo | Usado por | O que faz |
|---|---|---|
| `rtl/win_select.v` | `hits_online.py` | tira o pedestal, guarda 7 amostras na escala da rede, dispara no máximo local acima do limiar |
| `rtl/win_fifo.v` | `hits_online.py` | fila de janelas; com ela cheia, a janela se perde |
| `rtl/win_link.v` | `hits_online.py` | entrega as 7 palavras da janela no link do SAPHO (`cade_sync`) |
| `rtl/sample_scale.v` | `hits_stream.py` | a amostra sem o pedestal, na escala da rede |
| `rtl/cross_sample.v` | `hits_stream.py` | leva uma palavra por cruzamento ao relógio K vezes mais rápido, com `in_valid` exatamente a cada K ciclos; os dois relógios têm de sair do mesmo PLL |

## O que falta

- Retreinar a rede com dados do HITS. Ela foi treinada com pulsos sintéticos
  de outra forma e com ruído menor, e nos pulsos FENICS erra mais que a
  amostra central sozinha nos cruzamentos com acerto.
- Fechar o relógio do circuito de fluxo. Na Cyclone V nenhum pedaço chega a
  200 MHz (`resultados.md`). O caminho que mais falta fechar vai da ROM dos
  pesos e do registro de entrada de cada faixa até o registro do produto:
  `mac_tree` não registra os operandos junto do multiplicador.
- Compilar o circuito de fluxo inteiro. A 200 MHz ele tem 4311 produtos, e a
  maior Cyclone V tem 342 blocos DSP. A peça da Altera que o comporta é uma
  Stratix 10 GX, que só o Quartus Prime Pro compila, com licença paga.
- Rodar em placa. O arranjo A cabe com folga na Cyclone V da DE10-Nano, onde
  o HITS já roda, e fecha os 40 MHz; falta o projeto com os pinos.
