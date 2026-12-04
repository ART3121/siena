"""Exporta uma rede Keras (arquitetura .json e pesos .h5) para a descrição da rede.

Uso:  python3 modelo/exporta_keras.py MODELO.json PESOS.h5 SAIDA.json

Precisa de h5py e numpy, e não do Keras: lê os dois arquivos direto. Sem
instalar nada no sistema:

    uv run --no-project --python 3.12 --with h5py --with numpy \
        python modelo/exporta_keras.py ...

(o h5py não tem pacote pronto para o Python 3.15 do sistema)

Camadas aceitas: Dense, Activation (vira a ativação da densa anterior),
BatchNormalization (dobrada nos pesos e no viés da densa anterior) e Dropout
(não existe na inferência). A descrição guarda os pesos em ponto flutuante,
como o treino os deixou: a passagem para ponto fixo é outra etapa.

Formato da saída (provisório, o contrato ainda não foi escrito):
  {"origem": ..., "entradas": N,
   "camadas": [{"nome", "tipo": "densa", "entradas", "saidas", "ativacao",
                "pesos": [saidas][entradas], "vies": [saidas]}]}
"""
import json
import sys

import h5py
import numpy as np


def acha_pesos(h5, nome):
    """os conjuntos da camada `nome` (kernel, bias, gamma, ...), onde quer que o Keras os tenha posto"""
    achados = {}

    def visita(caminho, obj):
        if isinstance(obj, h5py.Dataset) and ("/" + caminho + "/").find("/" + nome + "/") >= 0:
            achados[caminho.rsplit("/", 1)[-1].split(":")[0]] = obj[()].astype(np.float64)

    h5.visititems(visita)
    return achados


def main():
    arq_modelo, arq_pesos, arq_saida = sys.argv[1:4]
    modelo = json.load(open(arq_modelo))
    origem = arq_modelo.rsplit("/", 1)[-1] + " com " + arq_pesos.rsplit("/", 1)[-1]
    rede = {"origem": origem, "entradas": None, "camadas": []}
    dobradas = 0

    with h5py.File(arq_pesos, "r") as h5:
        for camada in modelo["config"]["layers"]:
            tipo, conf = camada["class_name"], camada["config"]
            if tipo == "InputLayer":
                rede["entradas"] = conf["batch_input_shape"][1]
            elif tipo == "Dense":
                p = acha_pesos(h5, conf["name"])
                # o Keras guarda o kernel como [entradas][saidas]
                assert p["kernel"].shape[1] == conf["units"] == p["bias"].shape[0]
                rede["camadas"].append({
                    "nome": conf["name"],
                    "tipo": "densa",
                    "entradas": int(p["kernel"].shape[0]),
                    "saidas": int(p["kernel"].shape[1]),
                    "ativacao": conf["activation"],
                    "W": p["kernel"].T,
                    "b": p["bias"],
                })
            elif tipo == "Activation":
                rede["camadas"][-1]["ativacao"] = conf["activation"]
            elif tipo == "BatchNormalization":
                # y = gamma * (z - média) / raiz(variância + epsilon) + beta, com z = W x + b
                anterior = rede["camadas"][-1]
                assert anterior["ativacao"] == "linear", "normalização depois da ativação não é dobrável"
                p = acha_pesos(h5, conf["name"])
                escala = p["gamma"] / np.sqrt(p["moving_variance"] + conf["epsilon"])
                anterior["W"] = anterior["W"] * escala[:, None]
                anterior["b"] = (anterior["b"] - p["moving_mean"]) * escala + p["beta"]
                dobradas += 1
            elif tipo == "Dropout":
                pass
            else:
                sys.exit("camada não suportada: " + tipo)

    for c in rede["camadas"]:
        c["pesos"] = c.pop("W").tolist()
        c["vies"] = c.pop("b").tolist()
    json.dump(rede, open(arq_saida, "w"))

    total = 0
    for c in rede["camadas"]:
        pesos = [abs(w) for linha in c["pesos"] for w in linha]
        n = len(pesos) + len(c["vies"])
        total += n
        print("%-16s %3d -> %-3d %-8s %5d parâmetros, %4.1f%% de pesos nulos, |peso| máximo %.3f"
              % (c["nome"], c["entradas"], c["saidas"], c["ativacao"], n,
                 100.0 * sum(1 for w in pesos if w == 0) / len(pesos), max(pesos)))
    print("total: %d parâmetros, %d multiplicações por inferência%s"
          % (total, sum(c["entradas"] * c["saidas"] for c in rede["camadas"]),
             ", %d normalizações em lote dobradas" % dobradas if dobradas else ""))


if __name__ == "__main__":
    main()
