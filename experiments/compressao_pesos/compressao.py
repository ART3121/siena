"""Pesos comprimidos sem perda na NPU em série: código de Rice, descomprimido no hardware.

Da raiz do repositório, com o OSS CAD Suite:

    python3 experiments/compressao_pesos/compressao.py [--rede PASTA ...] [--ch 4] [--sem-medir]

Para cada rede (padrão: networks/tile_cnn e a tile_cnn com escala por camada de 20 bits de
experiments/area_npu/redes/tile_cnn_camada20), em build/compressao_pesos/VARIANTE/ (ch4, serial...):

  1. gera a NPU de 1 MAC com o siena, como sempre (pasta NOME_plana), testa e mede no Yosys;
  2. comprime os pesos de pesos.hex: um código de Rice por camada (o k de menor tamanho), com escape
     para os pesos que fogem muito, cada camada começando numa palavra de 20 bits; confere que o
     fluxo volta, em Python, aos mesmos pesos;
  3. copia a pasta (NOME_rice), troca a memória de pesos do npu.v pelo descompressor
     (rtl/weights_rice.v), faz a NPU esperar quando o peso não está pronto, testa e mede.

O teste é o mesmo testbench do siena (net_tb.v): cada saída, bit a bit, contra a referência; os pesos
que chegam ao MAC são os mesmos, só demoram mais. Os resultados vão para results/compressao.md.

Os blocos M10K de cada memória são também contados pela configuração de bloco que gasta menos no
Cyclone V (conta, não medida: o Quartus escolhe a configuração, veja block_depth em docs/guide.md);
o Yosys não respeita block_depth.
"""
import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
EXP = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
from siena import flow  # noqa: E402

SAIDA = RAIZ / "build/compressao_pesos"
WW = 20                     # bits de uma palavra do fluxo (a largura de 512 x 20 do M10K)
REDES = [RAIZ / "networks/tile_cnn", RAIZ / "experiments/area_npu/redes/tile_cnn_camada20"]
MODOS = [(8192, 1), (4096, 2), (2048, 5), (1024, 10), (512, 20), (256, 40)]


def blocos(palavras, largura, fundo):
    """M10K de uma memória palavras x largura montada com blocos de `fundo` palavras (a configuração que o
    Quartus usa com block_depth = fundo, se ele escolher a mais funda permitida)"""
    w = dict(MODOS)[fundo]
    return -(-palavras // fundo) * -(-largura // w)


# ---------------------------------------------------------------- o código

def zigue(w):
    return 2 * w if w >= 0 else -2 * w - 1


def bits_peso(u, k, qe, wb):
    q = u >> k
    return q + 1 + k if q < qe else qe + wb


def codifica(camadas, wb, qe):
    """camadas: os pesos de cada camada, em ordem. Devolve as palavras do fluxo e, por camada, (k, palavra
    inicial)"""
    palavras, tabela = [], []
    for pesos in camadas:
        us = [zigue(w) for w in pesos]
        k = min(range(wb), key=lambda k: sum(bits_peso(u, k, qe, wb) for u in us))
        bits = []
        for u in us:
            q = u >> k
            if q < qe:
                bits += [1] * q + [0] + [(u >> (k - 1 - i)) & 1 for i in range(k)]
            else:
                bits += [1] * qe + [(u >> (wb - 1 - i)) & 1 for i in range(wb)]
        bits += [0] * (-len(bits) % WW)
        tabela.append((k, len(palavras)))
        palavras += [int("".join(map(str, bits[i:i + WW])), 2) for i in range(0, len(bits), WW)]
    return palavras, tabela


def decodifica(palavras, tabela, contas, wb, qe):
    """o caminho de volta, em Python, para conferir o fluxo"""
    saida = []
    for (k, inicio), n in zip(tabela, contas):
        bits = "".join(format(p, "0%db" % WW) for p in palavras[inicio:])
        i = 0
        for _ in range(n):
            q = 0
            while q < qe and bits[i] == "1":
                q, i = q + 1, i + 1
            if q == qe:
                u, i = int(bits[i:i + wb], 2), i + wb
            else:
                i += 1
                u = (q << k) | (int(bits[i:i + k], 2) if k else 0)
                i += k
            saida.append(u >> 1 if u % 2 == 0 else -(u >> 1) - 1)
    return saida


# ---------------------------------------------------------------- a NPU

def siena(*args):
    r = subprocess.run([sys.executable, "-m", "siena"] + list(args), cwd=RAIZ, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("siena %s:\n%s" % (" ".join(args), r.stdout + r.stderr))
    return r.stdout


def gera_plana(rede, nome):
    """a NPU de 1 MAC sem mudança: uma cópia da rede com um siena.toml em build/, e siena generate"""
    pasta_rede = SAIDA / "redes" / nome
    pasta_rede.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(rede / "rede_fixa.json", pasta_rede / "rede_fixa.json")
    (pasta_rede / "siena.toml").write_text('[target]\narchitecture = "npu"\nmacs = 1\n', encoding="utf-8")
    destino = SAIDA / (nome + "_plana")
    siena("generate", "--out", str(destino), str(pasta_rede / "siena.toml"))
    return destino


def pesos_da_pasta(pasta, rede):
    """os pesos de pesos.hex, com sinal, divididos por camada na ordem da memória (1 MAC: saída por saída)"""
    npu = (pasta / "npu.v").read_text(encoding="utf-8")
    wb = int(re.search(r"wire\s+\[(\d+):0\] w;", npu).group(1)) + 1
    lb = int(re.search(r"wire\s+\[(\d+):0\] layer;", npu).group(1)) + 1
    assert re.search(r"\.NM\(1\)", npu), "só NPU de 1 MAC"
    brutos = [int(x, 16) for x in (pasta / "pesos.hex").read_text().split()]
    pesos = [v - (1 << wb) if v >> (wb - 1) else v for v in brutos]
    camadas = json.load(open(rede / "rede_fixa.json", encoding="utf-8"))["camadas"]
    contas = [c["entradas"] * c["saidas"] for c in camadas]
    assert sum(contas) == len(pesos), "pesos.hex tem %d palavras, a rede %d pesos" % (len(pesos), sum(contas))
    partes, i = [], 0
    for n in contas:
        partes.append(pesos[i:i + n])
        i += n
    ln = len((pasta / "comandos.hex").read_text().split())
    return partes, wb, lb, ln


def instancia(texto, nome):
    """o trecho de uma instância no npu.v gerado: do 'modulo #(' até o ');' da instância"""
    m = re.search(r"\n    \w+ #\(\n(?:(?!\n    \w+ #\().)*?\) %s \(\n.*?\n    \);\n" % nome, texto, re.S)
    assert m, nome
    return m


def troca_memoria(pasta, palavras, tabela, wb, lb, ln, qe, ch, modulo):
    """troca u_weights pelo descompressor e faz a NPU esperar por ele (run_g = run & w_ok)"""
    profundidade = len(palavras) + 2                  # o descompressor pode ler até 2 palavras adiante
    aw = max(1, (profundidade - 1).bit_length())
    (pasta / "pesos_rice.hex").write_text(
        "".join("%0*x\n" % (-(-WW // 4), p) for p in palavras + [0, 0]), encoding="utf-8")
    largura = -(-(5 + aw) // 4)
    (pasta / "rice_camadas.hex").write_text(
        "".join("%0*x\n" % (largura, (k << aw) | inicio) for k, inicio in tabela + [(0, 0)] * (ln - len(tabela))),
        encoding="utf-8")

    npu = (pasta / "npu.v").read_text(encoding="utf-8")
    m = instancia(npu, "u_weights")
    novo = """
    %s #(
        .WB(%d),
        .WW(%d),
        .DEPTH(%d),
        .LN(%d),
        .LB(%d),
        .QE(%d),
        .CH(%d),
        .STREAM_FILE("pesos_rice.hex"),
        .TABLE_FILE("rice_camadas.hex")
    ) u_weights (
        .clk(clk),
        .rst(rst),
        .restart(start | (pos_end & ~last_pos)),
        .layer(layer),
        .take(run_g),
        .ok(w_ok),
        .w(w)
    );
""" % (modulo, wb, WW, profundidade, ln, lb, qe, ch)
    npu = npu[:m.start()] + novo + npu[m.end():]
    for nome in ("u_agu", "u_lanes"):
        m = instancia(npu, nome)
        trecho = m.group(0)
        assert trecho.count(".run(run)") == 1
        npu = npu[:m.start()] + trecho.replace(".run(run)", ".run(run_g)") + npu[m.end():]
    npu = npu.replace("\n// Auxiliar Wires\n", "\n// Auxiliar Wires\n"
                      "    wire          run_g;            // run, held while the next weight is not ready\n"
                      "    wire          w_ok;\n", 1)
    npu = npu.replace("\n    npu_fsm #(", "\n    assign run_g = run & w_ok;\n\n    npu_fsm #(", 1)
    npu = npu.replace("// Description: Written by siena/npu_writer.py: do not edit.",
                      "// Description: Written by siena/npu_writer.py, then changed by\n"
                      "//              experiments/compressao_pesos/compressao.py: the weights are\n"
                      "//              Rice-coded in pesos_rice.hex and decoded by weights_rice.", 1)
    (pasta / "npu.v").write_text(npu, encoding="utf-8")

    destino = pasta / "compressao" / (modulo + ".v")
    destino.parent.mkdir(exist_ok=True)
    shutil.copyfile(EXP / "rtl" / (modulo + ".v"), destino)
    manifesto = json.load(open(pasta / "siena.json", encoding="utf-8"))
    manifesto["project"]["sources"].insert(0, "compressao/%s.v" % modulo)
    manifesto["generated"]["compressao"] = {"palavras": len(palavras), "qe": qe, "ch": ch,
                                            "camadas": [{"k": k, "inicio": i} for k, i in tabela]}
    json.dump(manifesto, open(pasta / "siena.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def testa(pasta, medir):
    m = flow.test(pasta)
    t = m["test"]
    r = {"teste": t["status"], "latencia": t.get("latency"), "linha": t.get("line", t.get("detail"))}
    if medir and t["status"] == "PASS":
        r.update(flow.measure(pasta)["measure"])
    return r


# ---------------------------------------------------------------- o experimento

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rede", action="append", type=pathlib.Path, help="pasta com rede_fixa.json (repete)")
    ap.add_argument("--ch", type=int, default=4, help="bits lidos por ciclo depois do prefixo (padrão 4)")
    ap.add_argument("--serial", action="store_true",
                    help="o descompressor de um bit por ciclo (rtl/weights_rice_serial.v); --ch não vale")
    ap.add_argument("--sem-medir", action="store_true", help="só os testes, sem o Yosys")
    a = ap.parse_args()
    global SAIDA
    sufixo = "_serial" if a.serial else "_ch%d" % a.ch
    SAIDA = SAIDA / sufixo[1:]                         # uma pasta por variante: rodam juntas sem se pisar

    linhas = []
    for rede in a.rede or REDES:
        rede = rede.resolve()
        nome = rede.name
        print("==", nome)
        plana = gera_plana(rede, nome)
        partes, wb, lb, ln = pesos_da_pasta(plana, rede)
        n = sum(len(p) for p in partes)
        qe = min(range(2, 17), key=lambda qe: len(codifica(partes, wb, qe)[0]))
        palavras, tabela = codifica(partes, wb, qe)
        assert decodifica(palavras, tabela, [len(p) for p in partes], wb, qe) == [w for p in partes for w in p]
        print("  %d pesos de %d bits -> %d palavras de %d bits (%.1f bits por peso), QE %d, k por camada %s"
              % (n, wb, len(palavras), WW, len(palavras) * WW / n, qe, [k for k, _ in tabela]))

        rice = SAIDA / (nome + "_rice")
        if rice.exists():
            shutil.rmtree(rice)
        shutil.copytree(plana, rice, ignore=shutil.ignore_patterns("build", "*.fst"))
        troca_memoria(rice, palavras, tabela, wb, lb, ln, qe, a.ch,
                      "weights_rice_serial" if a.serial else "weights_rice")

        for rotulo, pasta, mem in (("plana", plana, (n, wb)), ("rice", rice, (len(palavras) + 2, WW))):
            r = testa(pasta, not a.sem_medir)
            print("  %-6s %s" % (rotulo, r["linha"]))
            if "m10k" in r:
                print("         Yosys: %(luts)s LUTs, %(registers)s registradores, %(m10k)s M10K, %(mlab)s MLAB" % r)
            linhas.append({"rede": nome, "versao": rotulo, "memoria": mem, **r})

    json.dump(linhas, open(EXP / "results" / ("compressao%s.json" % sufixo), "w", encoding="utf-8"), indent=1,
              ensure_ascii=False)
    tabela = ["Saída de `compressao.py %s`. Memória de pesos: palavras x bits (no fluxo comprimido, 2 "
              "palavras de folga no fim). M10K pela conta, com blocos de 512, 1024, 2048, 4096 e 8192 palavras "
              "(512 x 20, 1K x 10, 2K x 5, 4K x 2, 8K x 1; o Quartus montou a memória de 16384 x 20 em 8K x 1). "
              "Yosys: `siena measure`, Cyclone V. Latência: ciclos do "
              "testbench do siena, da entrada à saída." % ("--serial" if a.serial else "--ch %d" % a.ch), "",
              "| rede | versão | memória de pesos | M10K pela conta (512 / 1K / 2K / 4K / 8K) | teste | latência "
              "(ciclos) | LUTs | registradores | M10K | MLAB |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for r in linhas:
        p, w = r["memoria"]
        tabela.append("| %s | %s | %d x %d = %d bits | %s | %s | %s | %s | %s | %s | %s |" % (
            r["rede"], r["versao"], p, w, p * w, " / ".join(str(blocos(p, w, f)) for f in (512, 1024, 2048, 4096, 8192)),
            r["teste"], r["latencia"], r.get("luts", "-"), r.get("registers", "-"), r.get("m10k", "-"),
            r.get("mlab", "-")))
    (EXP / "results" / ("compressao%s.md" % sufixo)).write_text("\n".join(tabela) + "\n", encoding="utf-8")
    print("\n".join(tabela))


if __name__ == "__main__":
    main()
