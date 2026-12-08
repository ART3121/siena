# HITS alimentando a tile_cnn, em simulação

Dois arranjos para a reconstrução online de um canal: o
[HITS](https://github.com/nipscernlab/hits) gera as amostras do ADC, uma por
cruzamento, e a `tile_cnn` (`networks/tile_cnn`) estima a amplitude. Tudo
roda em simulação; nada passou por Quartus ou Vivado, e nenhum relógio foi
medido.

| Script | Caminho dos dados | O que mostra |
|---|---|---|
| `hits_online.py` | HITS, gatilho (máximo local acima do limiar), fila de janelas, SAPHO (link 1, só repassa), NPU em série no link 0 | o tempo morto: uma janela a cada 1432 ciclos com 16 MACs, o teto da forma em série para esta rede |
| `hits_stream.py` | HITS a 40 MHz, `sample_scale`, `cross_sample`, circuito do modo `stream` do siena a K vezes 40 MHz | uma amplitude por cruzamento, sem perda, com latência fixa |

Os dois conferem cada saída, bit a bit, contra o modelo de referência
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
- Fechar o relógio do circuito de fluxo (Vivado ou Quartus) e escrever as
  restrições de tempo de `cross_sample`.
- Escolher a placa: pela conta do planejador, o circuito de fluxo da
  `tile_cnn` precisa de 21.120 multiplicadores a 40 MHz, 4311 a 200 MHz e
  2640 a 320 MHz.
