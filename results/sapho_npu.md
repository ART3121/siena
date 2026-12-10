# O SAPHO com a NPU no link

Escrito por experiments/demo_sapho_npu.py. Em cada conjunto, um processador SAPHO lê a janela em
`in(0)`, entrega à NPU pelo link 0 (`toma_sync`), pega as saídas (`cade_sync`) e escreve em
`out(0)`; entre os dois fica hardware/modules/sapho/link_sapho.v. O testbench de build/sapho_NOME/
confere as saídas contra o modelo de referência e conta os ciclos. A latência vai do ciclo em
que o programa pede a primeira entrada ao ciclo em que entrega a última saída, e sai em três
trechos: a entrega (até a NPU receber a última entrada), a rede (daí ao fim da NPU) e a
devolução (daí à última saída). "NPU sem o processador" é a latência do circuito da rede com
as entradas chegando uma por ciclo. "SAPHO sozinho" são os ciclos do processador fazendo a
rede em C±, e a última coluna divide esses ciclos pela latência do conjunto. O processador
de nome _semlaco tem o programa sem laço: uma linha por palavra que cruza o link.

| rede | MACs | processador | palavra | instruções | palavras de dados | latência (ciclos) | entrega | rede | devolução | NPU sem o processador | SAPHO sozinho | vezes menos ciclos | erros |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| jet_tagger | 1 | jet_tagger_link | 13 | 21 | 5 | 4413 | 138 | 4272 | 3 | 4288 | 15564 a 66644 (results/sapho.md) | 3.5 a 15.1 | 0 |
| jet_tagger | 16 | jet_tagger_link | 13 | 21 | 5 | 473 | 138 | 304 | 31 | 320 | 15564 a 66644 (results/sapho.md) | 32.9 a 140.9 | 0 |
| jet_tagger | 64 | jet_tagger_link | 13 | 21 | 5 | 329 | 138 | 160 | 31 | 176 | 15564 a 66644 (results/sapho.md) | 47.3 a 202.6 | 0 |
| jet_tagger | 64 | jet_tagger_link_semlaco | 13 | 45 | 0 | 238 | 63 | 160 | 15 | 176 | 15564 a 66644 (results/sapho.md) | 65.4 a 280.0 | 0 |
| tile_cnn | 1 | tile_cnn_link | 18 | 14 | 4 | 21200 | 57 | 21140 | 3 | 21147 | 432677 (artigo do ENMC, em ponto flutuante) | 20.4 | 0 |
| tile_cnn | 16 | tile_cnn_link | 18 | 14 | 4 | 1430 | 57 | 1370 | 3 | 1377 | 432677 (artigo do ENMC, em ponto flutuante) | 302.6 | 0 |
