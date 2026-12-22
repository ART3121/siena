#!/bin/sh
# Compila o documento com LuaLaTeX e deixa o PDF em docs/limite_npu.pdf.
# Os arquivos auxiliares ficam em build/ (fora do git, ver .gitignore).
set -e
cd "$(dirname "$0")"
mkdir -p build
for passada in 1 2 3; do
	lualatex -interaction=nonstopmode -halt-on-error -output-directory=build main.tex > build/saida.txt 2>&1 || {
		tail -40 build/saida.txt
		exit 1
	}
	grep -q "Rerun to get" build/main.log || break
done
cp build/main.pdf ../limite_npu.pdf
grep -c "Overfull" build/main.log | sed 's/^/caixas estouradas: /'
echo "escrito docs/limite_npu.pdf"
