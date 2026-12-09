#!/bin/bash
# Gera, testa e mede no Yosys as NPUs do repositório e as duas tile_cnn com escala por camada desta
# pasta; testa (sem medir) as três redes dataflow. Uma linha por configuração.
#
#   experiments/area_npu/testa.sh RODADA [RAIZ]
#
# RAIZ é a cópia do repositório cujo siena roda (padrão: esta). Para a rodada "antes", uma cópia no
# commit anterior às otimizações:  git worktree add /tmp/siena_antes 9a48b40
# Saída em build/area_npu/RODADA/ da RAIZ. Precisa do OSS CAD Suite (Icarus, Verilator, Yosys).
set -u
RODADA=$1
EXP=$(cd "$(dirname "$0")" && pwd)
RAIZ=$(cd "${2:-$EXP/../..}" && pwd)
OUT=$RAIZ/build/area_npu/$RODADA
cd "$RAIZ"
printf '[target]\narchitecture = "npu"\nmacs = 1\n' > networks/tile_cnn/area_m1.toml
trap 'rm -f networks/tile_cnn/area_m1.toml' EXIT

roda() {   # config, e "mede" para passar também no Yosys
    local c=$1 n
    n=$(echo "$c" | sed 's#.*/\([^/]*\)/\([^/]*\)\.toml#\1_\2#')
    python3 -m siena generate --out "$OUT/$n" "$c" > /dev/null 2>&1
    local t m=""
    t=$(python3 -m siena test --out "$OUT/$n" "$c" 2>&1 | grep -E "^test|rror|FAIL" | head -1 | sed 's/^test *//')
    [ "${2:-}" = mede ] && m=$(python3 -m siena measure --out "$OUT/$n" "$c" 2>&1 | grep -E "^measure|rror" | head -1 | sed 's/^measure *//')
    echo "| $n | $t | $m |"
}

echo "| configuração | teste | Yosys |"
echo "|---|---|---|"
for c in networks/tile_cnn/area_m1.toml networks/tile_cnn/siena.toml networks/jet_conv/siena.toml \
         networks/jet_larga/siena.toml networks/jet_mlp_b/siena.toml networks/jet_norm_lote/siena.toml \
         networks/jet_podada/siena.toml networks/jet_tagger/family.toml networks/jet_tagger/sapho_npu.toml \
         "$EXP/redes/tile_cnn_camada20/siena.toml" "$EXP/redes/tile_cnn_camada18/siena.toml"; do
    roda "$c" mede
done
for c in networks/jet_linear/siena.toml networks/jet_tagger/siena.toml networks/tile_cnn/stream.toml; do
    roda "$c"
done
