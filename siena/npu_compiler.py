"""The NPU compiler: sizes an NPU for a set of networks in fixed point and writes it.

The NPU is one set of MACs that runs every layer, one after the other,
driven by one command per layer; the activations stay in its memory between
layers. siena uses this module for architecture = "npu": with loadable =
true, compila() writes an NPU with a load port, sized for the network and
target.networks (its family), that runs any of them without a new
synthesis; npu_fixed.py and npu_sapho.py use its sizing (dimensiona) and its
commands for an NPU with one network fixed in memory.
compila(folders, samples, macs, skip_zeros, output) writes, into the output
folder (with siena.json, and a copy in modules/ of the modules
of hardware/modules/ the NPU uses):

  npu.v            the NPU top, with only the blocks the networks use
                   (npu_writer.py)
  npu_param.vh     the NPU parameters: the smallest that serve every network
                   given, and the blocks they use
  npu_script.hex   the testbench script, one record per line: for each
                   network, the load (commands, weights, biases) and, for
                   each test sample, the inputs and the expected outputs
  npu_tb.v         the testbench (templates/npu_tb.v.template)

What the compiler decides from the networks:
  XB, WB, AB       the widest activation and weight, and the accumulator that
                   holds the largest sum
  AMAX             the most activations between two layers
  WMAX, BMAX, LMAX the size of the weight, bias and command memories. WMAX is
                   the words the largest network uses; BMAX and LMAX are
                   rounded up to a power of 2
  HAS_RELU         0 if no layer has ReLU: the block is not generated
  SHIFT_MIN, SB    the smallest shift of the layers, and the bits of what a
                   layer adds to it (0 when every layer has the same shift):
                   the variable shifter covers only that range
  FIXED_SHIFT      the shift, if every layer has the same one: the variable
                   shifter is not generated; otherwise -1
  HAS_CONV         0 if no layer is conv1D: the block is not generated
  HAS_PAD          1 if some conv1D pads its ends: the block that reads zero
                   outside the sequence
  HAS_POS_BIAS     1 if some conv1D has one bias per position
  NCLIP, CLIPS     the ranges the layers limit their values to (relu6, hard
                   tanh, hard sigmoid), as a table: 0 and no block when no
                   layer limits (hardware/modules/npu/npu_act.v)
  LEAK             the largest shift of a leaky ReLU (slope 2**-k); 0 and no
                   block when no layer has one
  NCURVE, CURVES   the curves of the layers (sigmoid, tanh), each a table
                   (curves.py), one per function and FA: 0 and no table when
                   no layer has one

And what is asked:
  macs (NM)        MACs in parallel, a power of 2 (the NPU's multiplier
                   knob). Each MAC makes the sum of one output, and the
                   outputs of a layer leave in groups of NM. In a conv1D, NM
                   must divide the number of filters.
  skip_zeros       skips the zero weights: only with NM = 1 and no conv1D

Every layer saturates at XB bits in the NPU, and the reference model computes
the expected outputs here with that rule.

One command per layer, in one word, from bit 0 up:
  KB bits    inputs - 1            (KB = log2 of AMAX; in a conv1D, the window)
  KB bits    groups - 1            (groups of NM outputs)
  KB bits    positions - 1         (only with HAS_CONV = 1; a dense layer has 1)
  KB bits    window step           (only with HAS_CONV = 1)
  KB bits    padding               (only with HAS_PAD = 1: zero activations
                                   before the sequence)
  KB+1 bits  padding plus the activations read (only with HAS_PAD = 1: where
                                   the sequence ends, counting from the
                                   start of the padding)
  1 bit      per-position bias     (only with HAS_POS_BIAS = 1)
  SB bits    shift - SHIFT_MIN     (only with FIXED_SHIFT = -1)
  1 bit      ReLU                  (only with HAS_RELU = 1)
  CLB bits   clip range: 0 for none, i for CLIPS[i - 1] (only with NCLIP > 0;
                                   CLB = bits of NCLIP)
  LKB bits   leaky shift: 0 for none (only with LEAK > 0; LKB = bits of LEAK)
  CVB bits   curve: 0 for none, i for CURVES[i - 1] (only with NCURVE > 0;
                                   CVB = bits of NCURVE)
  1 bit      last layer

The weight memory has NM lanes per word, and the load address of a weight is
word * NM + lane. The words of every layer follow each other in the order the
NPU uses them, so a command carries no address: group by group, and in a
group input by input, with the weight of output group * NM + m in lane m
(zero where there is no output). The weights of a conv1D are stored once and
used at every position. The bias memory has one word per group, with the
same lanes; in a conv1D with per-position bias, the groups of one position
after those of the other.

The command of an NPU with padding may be wider than the load port (AB bits):
then the network only fits fixed in memory (npu_fixed.py), and compila()
refuses it.

With skip_zeros the weight memory holds only the nonzero weights, output by
output. Each word carries the weight (WB bits), the activation index (KB
bits) and a bit that marks the output's last weight. An output with no weight
at all takes one word of weight zero.

With HAS_CONV = 1, the load also carries the number of inputs of the network,
which is no longer that of the first layer.

A script record has 72 bits: operation [71:68], address [67:44], data [43:0]
(two's complement).
"""
import hashlib
import json
import math
import pathlib

from .reference import ativacoes_lidas, camada

from .paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, pasta_saida, fecha_projeto, SienaError, arquivos_do_projeto  # noqa: E402,F401
from . import npu_writer as escreve_npu
PADRAO = [REDES / "jet_tagger", REDES / "jet_mlp_b"]

NOMES = ("XB", "WB", "AB", "AMAX", "WMAX", "BMAX", "LMAX", "SB", "SHIFT_MIN", "HAS_RELU", "HAS_CONV", "FIXED_SHIFT",
         "NM", "SPARSE", "HAS_PAD", "HAS_POS_BIAS")     # os parâmetros da NPU que o compilador escolhe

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
    if not npu["HAS_CONV"]:
        return 0, 0, 0
    eb = 2 * kb + 1 if npu["HAS_PAD"] else 0
    return 2 * kb + eb + npu["HAS_POS_BIAS"], eb, npu["HAS_POS_BIAS"]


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


def macs_uteis(camadas, mult):
    """os MACs de uma NPU para um botão `mult`: potência de 2, no máximo a que cobre a maior camada,
    e que divida os filtros de toda conv1D"""
    nm = 1 << (max(1, mult).bit_length() - 1)
    nm = min(nm, pot2(max(c["saidas"] for c in camadas)))
    for c in camadas:
        if posicoes(c) > 1:
            while c["saidas"] % nm:
                nm //= 2
    return nm


def dimensiona(redes, mult=1, esparsa=False):
    """os parâmetros da NPU: o menor que serve a todas as redes"""
    todas = [c for r in redes for c in r["camadas"]]
    npu = {}
    npu["XB"] = max(max(c["bits_entrada"], c["bits_saida"]) for c in todas)
    npu["WB"] = max(c["bits_peso"] for c in todas)
    npu["HAS_RELU"] = int(any(c["relu"] for c in todas))
    npu["HAS_CONV"] = int(any(posicoes(c) > 1 for c in todas))
    npu["HAS_PAD"] = int(any(c.get("preenche", 0) for c in todas))
    npu["HAS_POS_BIAS"] = int(any(c.get("vies_por_posicao") for c in todas))
    npu["CLIPS"] = sorted({tuple(c["corta"]) for c in todas if c.get("corta")})
    npu["NCLIP"] = len(npu["CLIPS"])
    npu["LEAK"] = max(c.get("vaza", 0) for c in todas)
    curvas = {json.dumps(c["curva"], sort_keys=True): c["curva"] for c in todas if c.get("curva")}
    npu["CURVES"] = [curvas[k] for k in sorted(curvas)]
    npu["NCURVE"] = len(npu["CURVES"])
    npu["NM"] = nm = mult
    npu["SPARSE"] = int(esparsa)
    if nm != 1 and nm != pot2(nm):
        raise SienaError("the number of NPU MACs must be a power of 2, not %d" % nm)
    if esparsa and (nm != 1 or npu["HAS_CONV"]):
        raise SienaError("skip_zeros needs a single MAC and no conv1D layer")
    if any(c["saidas"] % nm for c in todas if posicoes(c) > 1):
        raise SienaError("the number of MACs (%d) must divide the filters of every conv1D layer" % nm)
    npu["AMAX"] = max(pot2(max(max(ativacoes_entrada(c), posicoes(c) * c["saidas"]) for c in todas)), 2 * nm)
    kb = int(math.log2(npu["AMAX"]))
    if any(ativacoes_entrada(c) + 2 * c.get("preenche", 0) > 2 * npu["AMAX"] for c in todas):
        raise SienaError("the conv1D padding is too large for the window index")
    npu["AB"] = npu["XB"] + npu["WB"] + kb + 1
    programas = [programa(r["camadas"], nm, esparsa, kb, npu["WB"]) for r in redes]
    # the weight memory holds exactly what the largest network uses: rounded up to a power of 2 it left
    # a third of it empty in tile_cnn (16384 words for 10944 weights; experiments/area_npu). The
    # bias and command memories are small and keep the power of 2: sized exactly, synthesis builds
    # some of them out of logic and registers, for a few bits saved
    npu["WMAX"] = max(2, max(len(p) // nm for p, _ in programas))
    npu["BMAX"] = pot2(max(len(v) // nm for _, v in programas))
    npu["LMAX"] = pot2(max(len(r["camadas"]) for r in redes))
    # the shift of a layer is SHIFT_MIN plus an SB-bit field of its command: the shifter is only as wide
    # as the range the networks use (against a 0-63 shifter, 73 to 86 LUTs less in tile_cnn with a scale
    # per layer, in Yosys; experiments/area_npu)
    deslocamentos = sorted(set(c["desloca"] for c in todas))
    npu["SHIFT_MIN"] = deslocamentos[0]
    npu["SB"] = (deslocamentos[-1] - deslocamentos[0]).bit_length()
    npu["FIXED_SHIFT"] = deslocamentos[0] if len(deslocamentos) == 1 else -1
    DB = npu["SB"]
    OB = campos_conv(npu, kb)[0]
    npu["bits_comando"] = 2 * kb + OB + DB + npu["HAS_RELU"] + npu["NCLIP"].bit_length() + npu["LEAK"].bit_length() \
        + npu["NCURVE"].bit_length() + 1
    return npu, programas


def comandos(camadas, npu):
    """a palavra de comando de cada camada"""
    kb = int(math.log2(npu["AMAX"]))
    DB = npu["SB"]
    OB, EB, UB = campos_conv(npu, kb)
    RB = npu["HAS_RELU"]
    CLB, LKB = npu.get("NCLIP", 0).bit_length(), npu.get("LEAK", 0).bit_length()
    CVB = npu.get("NCURVE", 0).bit_length()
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
            cmd |= (c["desloca"] - npu["SHIFT_MIN"]) << (2 * kb + OB)
        if RB:
            cmd |= int(c["relu"]) << (2 * kb + OB + DB)
        if CLB and c.get("corta"):
            cmd |= (npu["CLIPS"].index(tuple(c["corta"])) + 1) << (2 * kb + OB + DB + RB)
        if LKB:
            cmd |= c.get("vaza", 0) << (2 * kb + OB + DB + RB + CLB)
        if CVB and c.get("curva"):
            cmd |= (npu["CURVES"].index(c["curva"]) + 1) << (2 * kb + OB + DB + RB + CLB + LKB)
        cmd |= int(l == len(camadas) - 1) << (2 * kb + OB + DB + RB + CLB + LKB + CVB)
        cmds.append(cmd)
    return cmds


def nome_npu(pastas, mult, esparsa):
    """a pasta de uma NPU em build/: as redes, os MACs e se pula pesos nulos. Os nomes ficam em
    até 64 caracteres, o limite de um projeto AURORA (--aurora); passando disso, as redes viram a contagem e seis dígitos do hash dos nomes
    (a lista inteira fica no cabeçalho de npu_param.vh)"""
    redes = [pathlib.Path(p).name for p in pastas]
    fim = "_m%d%s" % (mult, "_esparsa" if esparsa else "")
    nome = "npu_%s%s" % ("_".join(redes), fim)
    if len(nome) > 64:
        nome = "npu_%dredes_%s%s" % (len(redes), hashlib.sha1(" ".join(redes).encode()).hexdigest()[:6], fim)
    return nome


def compila(pastas, jatos=None, mult=1, esparsa=False, saida=None):
    """escreve a NPU, o roteiro e o testbench; devolve os parâmetros da NPU, um resumo por rede e a pasta"""
    pastas = [pathlib.Path(p) for p in pastas]
    redes = [json.load(open(p / "rede_fixa.json", encoding="utf-8")) for p in pastas]
    npu, programas = dimensiona(redes, mult, esparsa)
    XB, AB = npu["XB"], npu["AB"]
    if AB > 44:
        raise SienaError("the %d-bit accumulator does not fit the data field of the testbench script" % AB)
    if npu["bits_comando"] > AB:
        raise SienaError("the layer command (%d bits) does not fit the %d-bit load port: these networks only "
                         "fit an NPU with the network fixed in memory (loadable = false)" % (npu["bits_comando"], AB))

    roteiro, resumo = [], []
    for pasta, rede, (pesos, vies) in zip(pastas, redes, programas):
        camadas = rede["camadas"]
        roteiro.append(registro(NOVA_REDE, 0, 0))
        if npu["HAS_CONV"]:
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

    destino = pasta_saida(saida, nome_npu(pastas, mult, esparsa))
    (destino / "npu.v").write_text(escreve_npu.npu_v(npu), encoding="utf-8")
    (destino / "npu_script.hex").write_text("\n".join(roteiro) + "\n", encoding="utf-8")
    (destino / "npu_param.vh").write_text(
        "// written by siena/npu_compiler.py for: %s\n" % ", ".join(p.name for p in pastas)
        + "".join("localparam %-12s = %d;\n" % (n, npu[n]) for n in NOMES)
        + "".join("localparam %-12s = %d;\n" % (n, npu[n]) for n in ("NCLIP", "LEAK", "NCURVE") if npu[n])
        + "localparam %-12s = %d;\n" % ("NREG", len(roteiro)), encoding="utf-8")
    tb = (MODELOS / "npu_tb.v.template").read_text(encoding="utf-8").replace("@DIR@", destino.name)
    (destino / "npu_tb.v").write_text(tb, encoding="utf-8")
    fecha_projeto(destino, ["npu.v"], "npu", "npu_tb.v")
    return npu, resumo, destino
