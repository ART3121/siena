# Área e frequência no Quartus

Escrito por modelo/quartus.py: quartus_map, quartus_fit e quartus_sta, com o topo sozinho e as
portas em pinos virtuais. Fmax é a menor entre os modelos lentos, com uma semente e o relógio
restrito ao período da coluna; o tempo por inferência é a latência dividida por essa Fmax.

| circuito | dispositivo | período pedido (ns) | latência (ciclos) | ALMs | registros | DSPs | M10K | bits de memória | Fmax (MHz) | tempo por inferência (µs) |
|---|---|---|---|---|---|---|---|---|---|---|
| tile_cnn_serie_m1 | 5CSEBA6U23I7 | 10 | 21147 | 241 | 206 | 1 | 43 | 343744 | 73.0 | 289.8 |
| tile_cnn_serie_m2 | 5CSEBA6U23I7 | 10 | 10603 | 473 | 313 | 2 | 42 | 328904 | 71.0 | 149.3 |
| tile_cnn_serie_m4 | 5CSEBA6U23I7 | 10 | 5331 | 690 | 510 | 4 | 44 | 324816 | 67.7 | 78.8 |
| tile_cnn_serie_m8 | 5CSEBA6U23I7 | 10 | 2695 | 1177 | 886 | 8 | 40 | 322776 | 64.5 | 41.8 |
| tile_cnn_serie_m16 | 5CSEBA6U23I7 | 10 | 1377 | 2281 | 1648 | 16 | 47 | 315616 | 53.5 | 25.7 |
| jet_tagger_serie_m1 | 5CSEBA6U23I7 | 10 | 4288 | 144 | 128 | 1 | 18 | 138112 | 78.8 | 54.4 |
| sapho_cnn_sapho | 5CSEBA6U23I7 | 10 | 432677 | 2385 | 2543 | 3 | 50 | 382292 | 37.3 | 11587.5 |
