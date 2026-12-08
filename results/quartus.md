# Área e frequência no Quartus

Escrito por experiments/quartus.py: quartus_map, quartus_fit e quartus_sta, com o topo sozinho e as
portas em pinos virtuais. Fmax é a menor entre os modelos lentos, com uma semente e o relógio
restrito ao período da coluna; o tempo por inferência é a latência dividida por essa Fmax.

| circuito | dispositivo | período pedido (ns) | latência (ciclos) | ALMs | registros | DSPs | M10K | bits de memória | Fmax (MHz) | tempo por inferência (µs) |
|---|---|---|---|---|---|---|---|---|---|---|
| tile_cnn_serie_m1 | 5CSEBA6U23I7 | 10 | 21147 | 234 | 203 | 1 | 43 | 343744 | 70.3 | 300.9 |
| tile_cnn_serie_m2 | 5CSEBA6U23I7 | 10 | 10603 | 467 | 322 | 2 | 42 | 328904 | 72.4 | 146.5 |
| tile_cnn_serie_m4 | 5CSEBA6U23I7 | 10 | 5331 | 685 | 502 | 4 | 44 | 324816 | 70.2 | 75.9 |
| tile_cnn_serie_m8 | 5CSEBA6U23I7 | 10 | 2695 | 1171 | 911 | 8 | 40 | 322776 | 63.2 | 42.6 |
| tile_cnn_serie_m16 | 5CSEBA6U23I7 | 10 | 1377 | 2279 | 1646 | 16 | 47 | 315616 | 53.4 | 25.8 |
| jet_tagger_serie_m1 | 5CSEBA6U23I7 | 10 | 4288 | 144 | 128 | 1 | 18 | 138112 | 78.8 | 54.4 |
| sapho_cnn_sapho | 5CSEBA6U23I7 | 10 | 432695 | 2521 | 2560 | 3 | 50 | 382292 | 32.9 | 13163.8 |
