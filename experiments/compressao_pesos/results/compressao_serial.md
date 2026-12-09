Saída de `compressao.py --serial`. Memória de pesos: palavras x bits (no fluxo comprimido, 2 palavras de folga no fim). M10K pela conta, com blocos de 512, 1024, 2048, 4096 e 8192 palavras (512 x 20, 1K x 10, 2K x 5, 4K x 2, 8K x 1; o Quartus montou a memória de 16384 x 20 em 8K x 1). Yosys: `siena measure`, Cyclone V. Latência: ciclos do testbench do siena, da entrada à saída.

| rede | versão | memória de pesos | M10K pela conta (512 / 1K / 2K / 4K / 8K) | teste | latência (ciclos) | LUTs | registradores | M10K | MLAB |
|---|---|---|---|---|---|---|---|---|---|
| tile_cnn | plana | 10944 x 20 = 218880 bits | 22 / 22 / 24 / 30 / 40 | PASS | 21147 | 685 | 220 | 25 | 0 |
| tile_cnn | rice | 7144 x 20 = 142880 bits | 14 / 14 / 16 / 20 / 20 | PASS | 268899 | 721 | 317 | 17 | 0 |
| tile_cnn_camada20 | plana | 10944 x 20 = 218880 bits | 22 / 22 / 24 / 30 / 40 | PASS | 21147 | 744 | 223 | 25 | 0 |
| tile_cnn_camada20 | rice | 8725 x 20 = 174500 bits | 18 / 18 / 20 / 30 / 40 | PASS | 321603 | 800 | 326 | 21 | 0 |
