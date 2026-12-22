# Calibração da estimativa de ALMs (alm.py) contra o Quartus

| circuito | estimativa | Quartus | razão | origem da medida |
|---|---|---|---|---|
| tile_cnn, 1 multiplicador | 331 | 234 | 1,41 | ramo origin/quartus-npu; 255 com 21 ALMs de pinos virtuais |
| jet_tagger, 1 multiplicador | 183 | 144 | 1,27 | ramo origin/quartus-area |
| tile_cnn, 4 multiplicadores | 963 | 690 | 1,40 | ramo origin/quartus-area, gerador da época, um pouco diferente do atual |

A estimativa erra para mais nos três casos. Três pontos, todos da NPU atual: a razão para as NPUs novas não foi medida.
