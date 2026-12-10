Saída de `mede_yosys.py`: Yosys `synth_intel_alm`, Cyclone V, o mesmo roteiro de `siena measure`.
Latência em ciclos entre uma saída e a seguinte.

| circuito | LUTs | registradores | multiplicadores | M10K | MLAB | latência (ciclos) |
|---|---|---|---|---|---|---|
| NPU, 1 MAC, memória exata | 685 | 220 | 1 | 25 | 0 | 21147 |
| NPU, 1 MAC, pesos comprimidos (serial) | 721 | 317 | 1 | 17 | 0 | 268899 |
| SAPHO com a CNN em C± | 3106 | 347 | 4 | 49 | 73 | 432695 |

A pilha de dados do SAPHO (64 x 32 bits) fica em MLAB no Yosys e em 2054 registradores no Quartus (ramo quartus-area): os registradores do SAPHO só se comparam no Quartus.
