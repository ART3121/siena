Saída de `mede_ecp5.py`: LFE5U-85F-6BG381, Yosys `synth_ecp5` e nextpnr-ecp5 (posicionamento e roteamento), relógio pedido de 100 MHz. Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/bin/clang++ 21.1.8); "nextpnr-ecp5" -- Next Generation Place and Route (Version nextpnr-0.11.1-147-g4a262a28).

Recursos depois do roteamento (iguais em todas as sementes, conferido pelo script). Frequência máxima nas 5 sementes: mediana, e mínimo a máximo.
Tempo por inferência = latência / frequência mediana.

| circuito | LUT4 | FF | DP16KD (18 Kbit) | multiplicadores 18x18 | RAM distribuída (16x4) | Fmax mediana (MHz) | Fmax mín. a máx. | latência (ciclos) | tempo por inferência (ms) |
|---|---|---|---|---|---|---|---|---|---|
| NPU, 1 MAC, sem compressão | 826 | 246 | 16 | 2 | 0 | 43.7 | 42.0 a 44.5 | 21147 | 0.48 |
| NPU, 1 MAC, pesos em Rice, serial | 855 | 339 | 11 | 2 | 0 | 50.9 | 50.4 a 51.4 | 268899 | 5.29 |
| NPU, 1 MAC, pesos em Rice, CH = 8 | 1326 | 363 | 11 | 2 | 0 | 50.8 | 49.3 a 51.6 | 86529 | 1.70 |
| SAPHO com a CNN em C± | 4480 | 426 | 25 | 4 | 35 | 20.0 | 19.7 a 20.5 | 432695 | 21.68 |

LUT4 é o `TRELLIS_COMB` do nextpnr: as LUT4 usadas como lógica ou como somador (cada slice tem duas). RAM distribuída conta as `TRELLIS_DPR16X4` do Yosys, memórias de 16 x 4 bits feitas de slices. Os blocos DP16KD têm 18 Kbit e não se convertem em M10K.
