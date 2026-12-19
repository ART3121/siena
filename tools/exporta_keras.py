"""Exporta uma rede Keras para rede.json, a descrição da rede em ponto flutuante.

Uso:  python tools/exporta_keras.py MODELO.json PESOS.h5 SAIDA.json
      python tools/exporta_keras.py MODELO.keras SAIDA.json

A primeira forma lê a arquitetura e os pesos em arquivos separados (Keras 2);
a segunda, o arquivo único do Keras 3. Precisa de h5py e numpy, e não do
Keras. O trabalho é de siena/keras_export.py, onde estão as camadas aceitas
e como a normalização em lote é dobrada; `siena prepare` faz esta etapa e a
passagem para ponto fixo de uma vez.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # o pacote siena
from siena import keras_export  # noqa: E402
from siena.paths import SienaError  # noqa: E402


def main():
    args = sys.argv[1:]
    if len(args) not in (2, 3):
        sys.exit(__doc__)
    try:
        modelo, pesos, origem = keras_export.open_model(args[0], args[1] if len(args) == 3 else None)
        rede, dobradas = keras_export.export(modelo, pesos, origem)
    except SienaError as e:
        sys.exit("exporta_keras: %s" % e)
    saida, linhas = keras_export.to_json(rede)
    for linha in linhas:
        print(linha)
    pathlib.Path(args[-1]).write_text(json.dumps(saida), encoding="utf-8")
    print("total: %d multiplicações por inferência%s" % (keras_export.products(rede),
          ", %d normalizações em lote dobradas" % dobradas if dobradas else ""))


if __name__ == "__main__":
    main()
