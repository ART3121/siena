#!/bin/bash
# Gera, testa e mede no Yosys as redes de cria_redes.py, uma linha por configuração:
# a NPU de 1 MAC no Cyclone V e o modo stream a 200 e 400 MHz no Kintex UltraScale.
#
#   experiments/redes_pequenas/roda.sh
#
# Saída em build/redes_pequenas/. Precisa do OSS CAD Suite (Icarus ou Verilator, e Yosys).
set -u
EXP=$(cd "$(dirname "$0")" && pwd)
RAIZ=$(cd "$EXP/../.." && pwd)
cd "$RAIZ"
echo "| rede | configuração | gerado | teste | Yosys |"
echo "|---|---|---|---|---|"
for r in tile_mlp tile_cnn_same tile_cnn_valid; do
    for c in npu_m1 stream_200 stream_400; do
        saida=$(python3 -m siena run --out "build/redes_pequenas/${r}_$c" "$EXP/redes/$r/$c.toml" 2>&1)
        g=$(echo "$saida" | grep -E "^generated" | head -1 | sed 's/^generated *[^:]*: //')
        t=$(echo "$saida" | grep -E "^test|rror|FAIL" | head -1 | sed 's/^test *//')
        m=$(echo "$saida" | grep -E "^measure|rror" | head -1 | sed 's/^measure *//')
        echo "| $r | $c | $g | $t | $m |"
    done
done
