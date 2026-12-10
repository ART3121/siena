# A NPU em relógio próprio

Ideia registrada em 2026-12-05, para depois. Nada daqui foi implementado nem
testado. O que é medido, estimado ou deduzido está marcado.

## A ideia

Hoje o processador SAPHO e a NPU rodam no mesmo relógio, e
`hardware/modules/sapho/link_sapho.v` supõe isso. Se um dos dois fecha numa frequência
menor, o outro fica preso a ela. A ideia é cada bloco no relógio que ele
aguenta, com o cruzamento entre os dois relógios feito no adaptador. Para o
programa nada muda: ele chama `cade` e a resposta aparece, só que antes.

## Por que pode valer

Frequências já medidas no Quartus (Cyclone V da DE10-Nano, relógio pedido de
10 ns e não atendido, uma semente; `results/quartus.md`):

| Circuito | Fmax |
|---|---|
| SAPHO fazendo a CNN sozinho, em ponto flutuante | 37,3 MHz |
| NPU da CNN, 1 MAC | 73,0 MHz |
| NPU da CNN, 16 MACs | 53,5 MHz |

Estimativa do tempo por inferência do SAPHO com a NPU no link, na CNN,
supondo o processador a 37,3 MHz e a NPU na frequência dela. É conta sobre
os ciclos de `results/sapho_npu.md` (entrega e devolução no relógio do
processador, a rede no da NPU), sem os ciclos do sincronismo. Não é medida.

| NPU | Um relógio só, a 37,3 MHz | Dois relógios | Ganho |
|---|---|---|---|
| 1 MAC (21.200 ciclos, 21.140 na rede) | 568 µs | cerca de 291 µs | 2 vezes |
| 16 MACs (1.430 ciclos, 1.370 na rede) | 38,3 µs | cerca de 27 µs | 1,4 vez |

O ganho é a razão entre as duas frequências, aplicada à parte da rede. Para
comparar, passar de 1 para 16 MACs dá 15 vezes em ciclos.

Além da velocidade:

- O programa deixa de mexer na frequência da rede. No SAPHO o processador é
  gerado a partir do programa, então cada programa dá um processador com
  outra frequência máxima. Com dois relógios a NPU fecha a dela uma vez.
  Deduzido de como o SAPHO funciona; não há dois programas medidos aqui
  para mostrar a variação.
- Vale nos dois sentidos. A NPU fica mais lenta quando cresce (73,0 para
  53,5 MHz de 1 para 16 MACs, medido), e uma NPU grande pode ser o bloco
  lento. Os dois relógios então protegem o processador.
- A NPU vira um bloco independente, com a fronteira tratada, o que serve
  aos outros dois usos previstos: o fluxo direto sem processador e o
  periférico de outro processador.

## Antes de fazer

Medir a frequência do conjunto no Quartus. O SAPHO do conjunto não é o dos
37,3 MHz: é um processador inteiro, de 13 a 18 bits, sem multiplicador, com
menos de 200 LUTs no Yosys. A frequência dele não foi medida. Deduzo que
seja parecida com a da NPU ou maior, e nesse caso um relógio só resolve e o
ganho é zero. Os dois relógios passam a valer quando o processador fizer
mais do que repassar a janela e ficar lento por isso.

## Como fazer

O link do YANC 9.1 já cruza relógios. É um aperto de mão por dois bits de
nível, e a nota `docs/design/toma-and-cade.md` do YANC, seção 8, descreve o
caso de dois relógios entre dois processadores.

- **Lado do processador.** O programa usa as formas comuns, `toma` e `cade`,
  no lugar de `toma_sync` e `cade_sync`. Com elas o processador passa os
  bits que chegam (`valeu`, `taqui`) por dois registros no relógio dele e
  guarda a palavra oferecida num registro (`toma_dado`), carregado quando T
  inverte. Testado aqui com um relógio só: o conjunto do jet tagger com um
  MAC passa, com 4445 ciclos no lugar de 4413 (10,5 ciclos por palavra
  entregue no lugar de 8,6).
- **Lado do adaptador.** O adaptador roda no relógio da NPU e ganha os
  mesmos dois registros de sincronismo nos bits que vêm do processador,
  `toma` e `cade`. A palavra que volta já fica parada enquanto está
  oferecida (`lido` não muda até o processador pegar). Deduzido da leitura
  do adaptador; falta o teste.
- **Reset.** Os dois lados têm que sair do reset juntos, cada um com a
  liberação sincronizada no seu relógio. Um reset de um lado só deixa T e C
  fora de passo (seção 8.3 da nota do YANC).
- **Os relógios.** Um PLL com duas saídas, a partir do oscilador da placa.
  As duas frequências não precisam de relação entre si.

O que não usar:

- **Fila de dois relógios.** Não é preciso: cruzam poucas palavras para
  muito trabalho (na CNN, 7 na ida e 1 na volta para 1.370 ciclos de conta
  com 16 MACs). Seria o circuito certo se cruzasse uma palavra por ciclo.
- **Relógios em múltiplo inteiro.** Dispensaria os registros de
  sincronismo, mas obriga a razão a ser exata, e um dos lados teria que
  rodar abaixo do que aguenta. Com 37,3 e 53,5 MHz a razão natural é 1,43.

## Como testar

Em simulação:

- `tb/link_sapho_tb.v` com dois relógios sem relação entre si nos modelos
  do processador e da rede, com a NPU mais rápida e também mais lenta que o
  processador.
- Um conjunto (`gera_sapho_npu.py`) com dois relógios, as saídas conferidas
  bit a bit e o tempo contado em nanossegundos, não em ciclos.

O que a simulação não mostra, e a nota do YANC diz o mesmo do link entre
dois processadores: o simulador não tem metaestabilidade, então o teste
prova que os registros de sincronismo não quebram o protocolo, não que o
cruzamento é seguro. Isso fica com o Quartus e a placa:

- as restrições de tempo da fronteira: caminho falso (ou `set_max_delay`)
  na entrada do primeiro registro de sincronismo de cada bit, e um
  `set_max_delay` nas palavras que cruzam. A nota do YANC lista as do lado
  do processador e diz que as linhas do `.sdc` ainda não foram escritas.
- o teste na placa, que no YANC 9.1 também está em aberto para o link entre
  dois processadores.

## Custo

Um PLL com duas saídas, as restrições de tempo da fronteira, cerca de dois
ciclos a mais por palavra em cada lado (a estimativa da nota do YANC), e
uma parte da verificação que só a placa fecha.
