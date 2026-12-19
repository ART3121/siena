"""Exporta uma rede PyTorch para rede.json, a descrição da rede em ponto flutuante.

Uso:  python tools/exporta_pytorch.py MODELO.py:NOME [PESOS.pt] ENTRADA SAIDA.json

  MODELO.py:NOME  o arquivo Python que define a rede e o que construir nele:
                  uma classe ou função, chamada sem argumentos (MinhaRede),
                  uma chamada (MinhaRede(7)) ou uma variável que já é o modelo
  PESOS.pt        o state_dict, de torch.save(modelo.state_dict(), "PESOS.pt");
                  sem ele valem os pesos que NOME traz
  ENTRADA         a forma de uma amostra, sem o lote: 7 para um vetor de 7
                  números, 2x32 para uma sequência de 2 canais e 32 posições
                  (canais primeiro, como o Conv1d recebe)

Precisa de torch e numpy: o ambiente em que a rede foi treinada já serve. Executa
MODELO.py (só use arquivo seu; o treino tem de estar dentro de
`if __name__ == "__main__":`). O trabalho é de siena/torch_export.py, onde estão
as operações aceitas, a ordem das ativações e a conferência contra o modelo;
`siena prepare --model MODELO.py:NOME --weights PESOS.pt` faz esta etapa e a
passagem para ponto fixo de uma vez, e põe os dados na ordem da rede sozinho.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # o pacote siena
from siena import keras_export, torch_export  # noqa: E402
from siena.prepare import parse_shape  # noqa: E402
from siena.paths import SienaError  # noqa: E402


def main():
    args = sys.argv[1:]
    if len(args) not in (3, 4):
        sys.exit(__doc__)
    alvo, pesos, entrada, saida = args if len(args) == 4 else (args[0], None, args[1], args[2])
    try:
        rede, dobradas, (diferenca, maior) = torch_export.read(alvo, pesos, parse_shape(entrada))
    except SienaError as e:
        sys.exit("exporta_pytorch: %s" % e)
    descricao, linhas = keras_export.to_json(rede)
    for linha in linhas:
        print(linha)
    pathlib.Path(saida).write_text(json.dumps(descricao), encoding="utf-8")
    print("total: %d multiplicações por inferência%s" % (keras_export.products(rede),
          ", %d normalizações em lote dobradas" % dobradas if dobradas else ""))
    print("conferido contra o modelo em %d entradas sorteadas: diferença de até %.1e em saídas de até %.3g"
          % (torch_export.CHECKS, diferenca, maior))
    if "ordem_entrada" in rede:
        print("ATENÇÃO: a entrada da rede exportada é a sequência posição por posição, e não o tensor de entrada "
              "achatado.\n         A amostra na ordem da descrição é x.reshape(-1)[ordem_entrada] (a chave está em "
              "%s);\n         siena prepare põe os dados nessa ordem, e o quantizador de tools/ não." % saida)
    if "ordem_saida" in rede:
        print("ATENÇÃO: a saída da rede exportada é posição por posição: y.reshape(-1)[ordem_saida].")


if __name__ == "__main__":
    main()
