tile_cnn: 10944 pesos; bits inteiros do maior peso de cada camada: [2, 4, 2, 6, 3]
  conv1d      160 pesos; neurônios por bits inteiros: 1: 27, 2: 5
  conv1d_1   1536 pesos; neurônios por bits inteiros: 1: 6, 2: 7, 3: 2, 4: 1
  dense      7168 pesos; neurônios por bits inteiros: 1: 58, 2: 6
  dense_1    2048 pesos; neurônios por bits inteiros: 1: 2, 2: 3, 3: 7, 4: 6, 5: 13, 6: 1
  dense_2      32 pesos; neurônios por bits inteiros: 3: 1

| P | M10K | única | por camada | por neurônio |
|---|---|---|---|---|
| 10 | 11 | 367.513 / 764.871 | 205.175 / 423.246 | 3.783 / 9.834 |
| 11 | 18 | 326.902 / 679.567 | 48.879 / 96.640 | 5.506 / 12.021 |
| 12 | 18 | 209.552 / 432.718 | 28.804 / 58.907 | 1.007 / 5.707 |
| 13 | 18 | 51.299 / 103.140 | 1.166 / 3.947 | 0.812 / 2.327 |
| 14 | 18 | 28.786 / 59.063 | 6.269 / 13.804 | 0.797 / 2.366 |
| 15 | 18 | 1.084 / 3.944 | 4.621 / 9.813 | 0.484 / 1.277 |
| 16 | 22 | 6.587 / 14.113 | 0.424 / 1.559 | 0.198 / 0.628 |
| 17 | 22 | 4.430 / 9.512 | 0.245 / 0.749 | 0.061 / 0.519 |
| 18 | 22 | 0.510 / 1.842 | 0.215 / 0.644 | 0.129 / 0.566 |
| 19 | 22 | 0.194 / 0.796 | 0.205 / 0.624 | 0.087 / 0.535 |
| 20 | 22 | 0.198 / 0.613 | 0.085 / 0.519 | 0.061 / 0.484 |

erro: média / máximo de |fixo - float| na saída, em contagens do ADC, nos 20000 pulsos
