# A rede em C± no SAPHO

Escrito por experiments/demo_sapho.py. Cada processador roda a rede inteira em C±, compilado pelo
YANC do bundle da AURORA, e é simulado com o testbench de build/sapho_NOME/, que confere as
saídas contra o modelo de referência e conta os ciclos. A latência vai do ciclo em que o
programa pede a primeira entrada ao ciclo em que entrega a última saída. Os vetores de canto
vêm depois dos jatos e servem para a saturação acontecer; o tempo deles sai à parte.

| processador | forma | palavra | instruções | palavras de dados | latência (ciclos) | um jato a cada | ciclos por produto | latência nos cantos | erros |
|---|---|---|---|---|---|---|---|---|---|
| jet_tagger_laco | laco | 32 | 180 | 4548 | 66644 | 66652 | 15.7 | 66652 a 66656 | 0 |
| jet_tagger_dirac | dirac | 32 | 12880 | 4551 | 15564 | 15572 | 3.7 | 15572 a 15576 | 0 |
| jet_tagger_laco_b27 | laco | 27 | 180 | 4548 | 66644 | 66652 | 15.7 | 66652 a 66656 | 0 |
| jet_tagger_dirac_b27 | dirac | 27 | 12880 | 4551 | 15564 | 15572 | 3.7 | 15572 a 15576 | 0 |
