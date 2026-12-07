"""Compila redes em ponto fixo para a NPU (rtl/core/npu.v) e dimensiona a NPU para elas.

Uso, da raiz do projeto:

    python3 tools/compila_npu.py [--jatos N] [--mult NM] [--esparsa] [PASTA ...]

Sem pastas, as duas primeiras redes da demonstração. Cada PASTA tem um
rede_fixa.json (de quantiza_rede.py). Escreve em tb/vectors/:

  npu_param.vh     os parâmetros da NPU: os menores que servem a todas as
                   redes dadas, e os blocos que elas usam
  npu_roteiro.hex  o que tb/npu_tb.v faz, um registro por linha: para cada
                   rede, a carga (comandos, pesos, vieses) e, para cada jato
                   de teste (os N primeiros de cada rede; sem --jatos, todos),
                   as entradas e as saídas esperadas

O que o compilador decide olhando as redes:
  XB, WB, AB       a maior largura de ativação e de peso, e o acumulador que
                   cabe a maior soma
  AMAX             o maior número de ativações entre duas camadas
  PMAX, VMAX, LMAX o tamanho das memórias de pesos, de vieses e de comandos
  TEM_RELU         0 se nenhuma camada tem ReLU: o bloco não é gerado
  DESLOCA_FIXO     o deslocamento, se for o mesmo em todas as camadas: o
                   deslocador variável não é gerado; senão -1
  TEM_CONV         0 se nenhuma camada é conv1D: o bloco não é gerado
  TEM_PREENCHE     1 se alguma conv1D tem preenchimento nas pontas: o bloco
                   que lê zero fora da sequência
  TEM_VIES_POS     1 se alguma conv1D tem um viés por posição

E o que se pede:
  --mult NM        MACs em paralelo, potência de 2 (o botão de multiplicadores
                   da NPU). Cada MAC faz a soma de uma saída, e as saídas de
                   uma camada saem em grupos de NM. Numa conv1D, NM tem que
                   dividir o número de filtros.
  --esparsa        pula os pesos nulos: só com NM = 1 e sem conv1D

Toda camada satura em XB bits na NPU, e é com essa regra que o modelo de
referência calcula as saídas esperadas daqui.

Um comando por camada, em uma palavra, do bit 0 para cima:
  KB bits    entradas - 1          (KB = log2 de AMAX; na conv1D, a janela)
  KB bits    grupos - 1            (grupos de NM saídas)
  KB bits    posições - 1          (só com TEM_CONV = 1; a densa tem 1 posição)
  KB bits    passo da janela       (só com TEM_CONV = 1)
  KB bits    preenchimento         (só com TEM_PREENCHE = 1: ativações nulas
                                   antes da sequência)
  KB+1 bits  preenchimento mais as ativações lidas (só com TEM_PREENCHE = 1:
                                   onde a sequência acaba, contando do
                                   começo do preenchimento)
  1 bit      viés por posição      (só com TEM_VIES_POS = 1)
  SB bits    deslocamento          (só com DESLOCA_FIXO = -1)
  1 bit      ReLU                  (só com TEM_RELU = 1)
  1 bit      última camada

A memória de pesos tem NM faixas por palavra, e o endereço de carga de um
peso é palavra * NM + faixa. As palavras de todas as camadas ficam em
sequência, na ordem em que a NPU as consome, então o comando não leva
endereço: grupo por grupo, e dentro do grupo entrada por entrada, com o peso
da saída grupo * NM + m na faixa m (zero onde não há saída). Os pesos de uma
conv1D são gravados uma vez e usados em todas as posições. A memória de
vieses tem uma palavra por grupo, com as mesmas faixas; na conv1D com viés
por posição, os grupos de uma posição depois dos da outra.

O comando de uma NPU com preenchimento pode passar da largura da porta de
carga (AB bits): nesse caso a rede só entra fixa em memória, pelo
gera_dedicado.py, e compila() recusa.

Com --esparsa a memória de pesos só tem os pesos não nulos, saída por saída.
Cada palavra leva o peso (WB bits), o índice da ativação (KB bits) e um bit
que marca o último peso da saída. Uma saída sem peso nenhum leva uma palavra
de peso zero.

Com TEM_CONV = 1, a carga leva também o número de entradas da rede, que
deixa de ser o da primeira camada.

Um registro do roteiro tem 72 bits: operação [71:68], endereço [67:44],
dado [43:0] (complemento de dois).
"""
import argparse
import json
import math
import pathlib
import sys

from densa import ativacoes_lidas, camada

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from caminhos import RAIZ, PROJETO, RTL, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, NUCLEO_NPU, NUCLEO_DENSA, ADAPTADOR_LINK, rel, mostra  # noqa: E402,F401
DESTINO = VETORES
PADRAO = [REDES / "jet_tagger", REDES / "jet_mlp_b"]

SB = 6     # bits do campo de deslocamento
NOMES = ("XB", "WB", "AB", "AMAX", "PMAX", "VMAX", "LMAX", "SB", "TEM_RELU", "TEM_CONV", "DESLOCA_FIXO",
         "NM", "ESPARSA", "TEM_PREENCHE", "TEM_VIES_POS")     # os parâmetros de rtl/core/npu.v que o compilador escolhe

# operações do roteiro
CARGA_CMD, CARGA_PESO, CARGA_VIES, ENTRADA, ESPERADO, FIM_JATO, NOVA_REDE, CARGA_ENTRADAS = 1, 2, 3, 4, 5, 6, 7, 8


def pot2(n):
    """a menor potência de 2 que não fica abaixo de n (e nunca abaixo de 2)"""
    return max(2, 1 << math.ceil(math.log2(n)))


def registro(op, ender, dado):
    return "%018x" % ((op << 68) | (ender << 44) | (dado & ((1 << 44) - 1)))


def posicoes(c):
    return c.get("posicoes", 1)


def ativacoes_entrada(c):
    """quantas ativações a camada lê (sem contar o preenchimento)"""
    return ativacoes_lidas(c)


def vieses(c):
    """os vieses da camada: uma lista por posição se o viés é por posição, senão uma só"""
    return c["vies"] if c.get("vies_por_posicao") else [c["vies"]]


def campos_conv(npu, kb):
    """os bits dos campos da conv1D no comando: todos, os do preenchimento e o do viés por posição"""
    if not npu["TEM_CONV"]:
        return 0, 0, 0
    eb = 2 * kb + 1 if npu["TEM_PREENCHE"] else 0
    return 2 * kb + eb + npu["TEM_VIES_POS"], eb, npu["TEM_VIES_POS"]


def programa(camadas, nm, esparsa, kb, wb):
    """as faixas das memórias de pesos e de vieses de uma rede, na ordem dos endereços de carga"""
    pesos, vies = [], []
    for c in camadas:
        if esparsa:
            for linha in c["pesos"]:
                termos = [(k, w) for k, w in enumerate(linha) if w] or [(0, 0)]
                for n, (k, w) in enumerate(termos):
                    pesos.append((w & ((1 << wb) - 1)) | (k << wb) | (int(n == len(termos) - 1) << (wb + kb)))
            vies += c["vies"]
        else:
            grupos = -(-c["saidas"] // nm)
            for g in range(grupos):
                for k in range(c["entradas"]):
                    for m in range(nm):
                        pesos.append(c["pesos"][g * nm + m][k] if g * nm + m < c["saidas"] else 0)
            for lista in vieses(c):
                for g in range(grupos):
                    for m in range(nm):
                        vies.append(lista[g * nm + m] if g * nm + m < c["saidas"] else 0)
    return pesos, vies


def dimensiona(redes, mult=1, esparsa=False):
    """os parâmetros da NPU: o menor que serve a todas as redes"""
    todas = [c for r in redes for c in r["camadas"]]
    npu = {}
    npu["XB"] = max(max(c["bits_entrada"], c["bits_saida"]) for c in todas)
    npu["WB"] = max(c["bits_peso"] for c in todas)
    npu["TEM_RELU"] = int(any(c["relu"] for c in todas))
    npu["TEM_CONV"] = int(any(posicoes(c) > 1 for c in todas))
    npu["TEM_PREENCHE"] = int(any(c.get("preenche", 0) for c in todas))
    npu["TEM_VIES_POS"] = int(any(c.get("vies_por_posicao") for c in todas))
    npu["NM"] = nm = mult
    npu["ESPARSA"] = int(esparsa)
    assert nm == pot2(nm) or nm == 1, "o número de MACs da NPU tem que ser potência de 2"
    assert not esparsa or (nm == 1 and not npu["TEM_CONV"]), "--esparsa só com um MAC e sem conv1D"
    assert all(c["saidas"] % nm == 0 for c in todas if posicoes(c) > 1), \
        "o número de MACs tem que dividir os filtros de toda conv1D"
    npu["AMAX"] = max(pot2(max(max(ativacoes_entrada(c), posicoes(c) * c["saidas"]) for c in todas)), 2 * nm)
    kb = int(math.log2(npu["AMAX"]))
    assert all(ativacoes_entrada(c) + 2 * c.get("preenche", 0) <= 2 * npu["AMAX"] for c in todas), (
        "preenchimento grande demais para o índice da janela")
    npu["AB"] = npu["XB"] + npu["WB"] + kb + 1
    programas = [programa(r["camadas"], nm, esparsa, kb, npu["WB"]) for r in redes]
    npu["PMAX"] = pot2(max(len(p) // nm for p, _ in programas))
    npu["VMAX"] = pot2(max(len(v) // nm for _, v in programas))
    npu["LMAX"] = pot2(max(len(r["camadas"]) for r in redes))
    npu["SB"] = SB
    deslocamentos = sorted(set(c["desloca"] for c in todas))
    npu["DESLOCA_FIXO"] = deslocamentos[0] if len(deslocamentos) == 1 else -1
    assert max(deslocamentos) < (1 << SB)
    DB = SB if npu["DESLOCA_FIXO"] < 0 else 0
    OB = campos_conv(npu, kb)[0]
    npu["bits_comando"] = 2 * kb + OB + DB + npu["TEM_RELU"] + 1
    return npu, programas


def comandos(camadas, npu):
    """a palavra de comando de cada camada"""
    kb = int(math.log2(npu["AMAX"]))
    DB = SB if npu["DESLOCA_FIXO"] < 0 else 0
    OB, EB, UB = campos_conv(npu, kb)
    RB = npu["TEM_RELU"]
    cmds = []
    for l, c in enumerate(camadas):
        if l:
            assert ativacoes_entrada(c) <= posicoes(camadas[l - 1]) * camadas[l - 1]["saidas"]
        cmd = (c["entradas"] - 1) | ((-(-c["saidas"] // npu["NM"]) - 1) << kb)
        if OB:
            cmd |= ((posicoes(c) - 1) << (2 * kb)) | (c.get("passo", 0) << (3 * kb))
        if EB:
            pre = c.get("preenche", 0)
            cmd |= (pre << (4 * kb)) | ((pre + ativacoes_entrada(c)) << (5 * kb))
        if UB:
            cmd |= int(bool(c.get("vies_por_posicao"))) << (4 * kb + EB)
        if DB:
            cmd |= c["desloca"] << (2 * kb + OB)
        if RB:
            cmd |= int(c["relu"]) << (2 * kb + OB + DB)
        cmd |= int(l == len(camadas) - 1) << (2 * kb + OB + DB + RB)
        cmds.append(cmd)
    return cmds


def compila(pastas, jatos=None, mult=1, esparsa=False):
    """escreve npu_param.vh e npu_roteiro.hex; devolve os parâmetros da NPU e um resumo por rede"""
    pastas = [pathlib.Path(p) for p in pastas]
    redes = [json.load(open(p / "rede_fixa.json", encoding="utf-8")) for p in pastas]
    npu, programas = dimensiona(redes, mult, esparsa)
    XB, AB = npu["XB"], npu["AB"]
    assert AB <= 44, "o acumulador não cabe no campo de dado do roteiro"
    assert npu["bits_comando"] <= AB, (
        "o comando (%d bits) não cabe na porta de carga (%d): esta rede só entra fixa, pelo gera_dedicado.py"
        % (npu["bits_comando"], AB))

    roteiro, resumo = [], []
    for pasta, rede, (pesos, vies) in zip(pastas, redes, programas):
        camadas = rede["camadas"]
        roteiro.append(registro(NOVA_REDE, 0, 0))
        if npu["TEM_CONV"]:
            roteiro.append(registro(CARGA_ENTRADAS, 0, ativacoes_entrada(camadas[0]) - 1))
        roteiro += [registro(CARGA_CMD, l, cmd) for l, cmd in enumerate(comandos(camadas, npu))]
        roteiro += [registro(CARGA_PESO, n, w) for n, w in enumerate(pesos)]
        roteiro += [registro(CARGA_VIES, n, b) for n, b in enumerate(vies)]
        usados = rede["jatos"][:jatos]
        diferentes = 0
        for jato in usados:
            x = jato
            for c in camadas:
                x = camada(x, c, AB, XB)
            # o que a rede dá com as larguras próprias de cada camada
            ref = jato
            for c in camadas:
                ref = camada(ref, c)
            diferentes += x != ref
            roteiro += [registro(ENTRADA, k, v) for k, v in enumerate(jato)]
            roteiro += [registro(ESPERADO, j, v) for j, v in enumerate(x)]
            roteiro.append(registro(FIM_JATO, 0, 0))
        resumo.append({
            "nome": pasta.name,
            "forma": " -> ".join([str(ativacoes_entrada(camadas[0]))] + [
                str(c["saidas"]) if posicoes(c) == 1 else "conv %dx%d" % (posicoes(c), c["saidas"])
                for c in camadas]),
            "camadas": len(camadas), "pesos": len(pesos), "vieses": len(vies),
            "produtos": sum(posicoes(c) * c["entradas"] * c["saidas"] for c in camadas),
            "nao_nulos": sum(1 for c in camadas for linha in c["pesos"] for w in linha if w),
            "jatos": len(usados), "diferentes_da_rede_propria": diferentes,
        })
    roteiro.append(registro(NOVA_REDE, 1, 0))     # endereço 1: fim do roteiro

    DESTINO.mkdir(parents=True, exist_ok=True)
    (DESTINO / "npu_roteiro.hex").write_text("\n".join(roteiro) + "\n", encoding="utf-8")
    (DESTINO / "npu_param.vh").write_text(
        "// escrito por tools/compila_npu.py, para: %s\n" % ", ".join(p.name for p in pastas)
        + "".join("localparam %-12s = %d;\n" % (n, npu[n]) for n in NOMES)
        + "localparam %-12s = %d;\n" % ("NREG", len(roteiro)), encoding="utf-8")
    return npu, resumo


def main():
    args = argparse.ArgumentParser(description="compila redes para a NPU")
    args.add_argument("--jatos", type=int, help="jatos de teste por rede (padrão: todos)")
    args.add_argument("--mult", type=int, default=1, help="MACs em paralelo, potência de 2 (padrão: 1)")
    args.add_argument("--esparsa", action="store_true", help="pula os pesos nulos")
    args.add_argument("pastas", nargs="*", default=PADRAO)
    a = args.parse_args()
    npu, resumo = compila(a.pastas, a.jatos, a.mult, a.esparsa)

    print("NPU: ativações de %d bits, pesos de %d, acumulador de %d; até %d ativações entre camadas; "
          "memórias de %d palavras de pesos, %d de vieses, %d comandos de %d bits"
          % (npu["XB"], npu["WB"], npu["AB"], npu["AMAX"], npu["PMAX"], npu["VMAX"],
             npu["LMAX"], npu["bits_comando"]))
    print("     %d MACs; bloco de ReLU: %s; bloco de conv1D: %s; pula pesos nulos: %s; deslocador: %s"
          % (npu["NM"], "gerado" if npu["TEM_RELU"] else "não gerado",
             "gerado" if npu["TEM_CONV"] else "não gerado", "sim" if npu["ESPARSA"] else "não",
             "variável" if npu["DESLOCA_FIXO"] < 0 else "fixo em %d, sem campo no comando" % npu["DESLOCA_FIXO"]))
    for r in resumo:
        print("  %-14s %-34s %5d pesos na memória (%d produtos, %d não nulos), %3d vieses; %d jatos, "
              "%d diferentes da rede de larguras próprias"
              % (r["nome"], r["forma"], r["pesos"], r["produtos"], r["nao_nulos"], r["vieses"], r["jatos"],
                 r["diferentes_da_rede_propria"]))


if __name__ == "__main__":
    main()
