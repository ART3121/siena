# Área e frequência no Quartus

Escrito por experiments/quartus.py: quartus_map, quartus_fit e quartus_sta, com o topo sozinho e as
portas em pinos virtuais. Fmax é a menor entre os modelos lentos, com uma semente e o relógio
restrito ao período da coluna; o tempo por inferência é a latência dividida por essa Fmax.

| circuito | dispositivo | período pedido (ns) | latência (ciclos) | ALMs | registros | DSPs | M10K | bits de memória | Fmax (MHz) | tempo por inferência (µs) |
|---|---|---|---|---|---|---|---|---|---|---|
| sapho_cnn_sapho | 5CSEBA6U23I7 | 10 | 432695 | 2521 | 2560 | 3 | 50 | 382292 | 32.9 | 13163.8 |
| tile_cnn_serie_m1 | 5CSEBA6U23I7 | 10 | 21147 | 255 | 212 | 1 | 25 | 246528 | 70.1 | 301.8 |
