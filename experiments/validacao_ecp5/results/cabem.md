Saída de `cabem.py`. Cópias que cabem pela conta dos recursos de uma cópia roteada (results/ecp5.json) contra a capacidade que o nextpnr-ecp5 relata; entre parênteses, o recurso que acaba primeiro.

| circuito | LFE5U-25F | LFE5U-45F | LFE5U-85F |
|---|---|---|---|
| NPU, 1 MAC, sem compressão | 3 (DP16KD) | 6 (DP16KD) | 13 (DP16KD) |
| NPU, 1 MAC, pesos em Rice, serial | 5 (DP16KD) | 9 (DP16KD) | 18 (DP16KD) |
| NPU, 1 MAC, pesos em Rice, CH = 8 | 5 (DP16KD) | 9 (DP16KD) | 18 (DP16KD) |
| SAPHO com a CNN em C± | 2 (DP16KD) | 4 (DP16KD) | 8 (DP16KD) |

Prova no LFE5U-85F: as cópias da conta, ligadas em cadeia num topo só, roteadas pelo nextpnr-ecp5 (semente 1, relógio pedido de 100 MHz).

| circuito | cópias | LUT4 | FF | DP16KD | multiplicadores | Fmax (MHz) |
|---|---|---|---|---|---|---|
| NPU, 1 MAC, sem compressão | 13 | 10750 de 83640 | 3198 de 83640 | 208 de 208 | 26 de 156 | 35.2 |
| NPU, 1 MAC, pesos em Rice, serial | 18 | 15475 de 83640 | 6102 de 83640 | 198 de 208 | 36 de 156 | 43.9 |
| NPU, 1 MAC, pesos em Rice, CH = 8 | 18 | 24241 de 83640 | 6534 de 83640 | 198 de 208 | 36 de 156 | 43.5 |
| SAPHO com a CNN em C± | 8 | 36669 de 83640 | 3408 de 83640 | 200 de 208 | 32 de 156 | 18.4 |
