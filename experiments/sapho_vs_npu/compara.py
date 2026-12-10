"""A saída do SAPHO contra a da NPU, com as mesmas janelas nos dois.

Uso, da raiz do projeto:

    python3 experiments/sapho_vs_npu/compara.py [--pulsos N] [--sem-rtl]

Pedido do orientador: a NPU faz a conta em ponto fixo e o SAPHO em ponto
flutuante (o dele, de 32 bits, não o IEEE 754); qual a diferença entre as
saídas, em média e no pior caso, para as mesmas entradas?

Os dois lados:

  SAPHO  o porte da CNN para o SAPHO, cnn_sapho.cmm de ClethieB-cmd/sapho_cnn
         (clone em local/vendor/sapho_cnn), compilado aqui pelo YANC que o
         siena acha (o 9.1, do bundle da AURORA 1.1.0) e simulado no
         Verilator com rtl/sapho_cnn_tb.v. O processador já compilado que
         vem no clone não serve: foi gerado por um YANC mais antigo e, com a
         biblioteca do 9.1, dá a saída errada.
  NPU    a tile_cnn de networks/tile_cnn/rede_fixa.json pelo modelo de
         referência (siena/reference.py), que é o que o hardware dá bit a
         bit. Com --sem-rtl isso fica suposto; sem a opção, as mesmas janelas
         passam pelo Verilog da NPU de 1 MAC (siena generate e siena test),
         que tem de dar PASS.

A entrada é a mesma nos dois: a janela em ponto fixo da NPU, xq = amostra
vezes 2^6, arredondada e saturada em 18 bits. A NPU recebe xq; o SAPHO, que lê
inteiros e divide por 2^20 (SCALE_IN do programa), recebe xq vezes 2^14. Os
dois veem o mesmo número, xq / 64. A rede em float (networks/tile_cnn/rede.json,
float64) recebe o mesmo xq / 64, para a diferença ser só a da aritmética.

As saídas, em contagens do ADC: a da NPU é o inteiro de saída / 2^6; a do
SAPHO, o inteiro de fout / 2^20 (SCALE_OUT). O porte escreve a saída num
inteiro de 32 bits vezes 2^20, então só representa |saída| < 2048: as
janelas em que a rede em float passa disso ficam fora das estatísticas e
são contadas à parte.

Três grupos de janelas, os mesmos de tools/quantiza_janelas.py:

  ruido   as 20 janelas de networks/tile_cnn/janelas.json, que são as do
          teste do porte (test_input_sapho.txt)
  pulsos  os N primeiros dos 20 mil pulsos sintéticos de quantiza_janelas.py,
          com a mesma semente; os 60 primeiros são os vetores de teste da
          rede_fixa.json, e o script confere isso
  fora    os 20 vetores fora da faixa de pulso da rede_fixa.json (cantos e
          amostras sorteadas na faixa inteira): a NPU satura ativações
          neles, por construção

Escreve experiments/sapho_vs_npu/results/compara.json (tudo, janela a janela)
e results/compara.md (as tabelas). O trabalho fica em build/sapho_vs_npu/.
"""
import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import time

import numpy as np

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tools"))
from siena import npu_compiler, tools  # noqa: E402
from siena.reference import camada as passa_camada  # noqa: E402
import quantiza_janelas as qj  # noqa: E402

REDE = RAIZ / "networks" / "tile_cnn"
PORTE = RAIZ / "local" / "vendor" / "sapho_cnn" / "TCC" / "sapho_cnn" / "cnn_sapho"
TRABALHO = RAIZ / "build" / "sapho_vs_npu"
RESULTADOS = AQUI / "results"
TB = AQUI / "rtl" / "sapho_cnn_tb.v"

FA = 6                      # bits de fração da entrada e da saída da NPU
ESCALA_SAPHO = 20           # SCALE_IN e SCALE_OUT do programa: 2^20
LIMITE_SAIDA = 2048.0       # |saída| que o inteiro de 32 bits do porte representa
# o processador compilado pelo YANC 9.1: sha256 (sem \r), 16 primeiros dígitos
IMPRESSAO = {"cnn_sapho.v": "4e05b40e2a0715f8",
             "cnn_sapho_data.mif": "8b6b1cfcbeed4d65",
             "cnn_sapho_inst.mif": "d4aa2eed56b53639"}
VERILATOR = ["--binary", "--main", "-j", "0", "-Wno-fatal", "-Wno-TIMESCALEMOD", "-Wno-DECLFILENAME",
             "-Wno-STMTDLY", "--timing", "--x-assign", "fast"]


def roda(args, cwd, oque, timeout=7200):
    r = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True,
                       env=tools.environment(args[0]), timeout=timeout)
    if r.returncode:
        sys.exit("%s falhou:\n%s" % (oque, (r.stdout + r.stderr)[-3000:]))
    return r.stdout + r.stderr


def impressao(arq):
    return hashlib.sha256(arq.read_bytes().replace(b"\r", b"")).hexdigest()[:16]


def janelas():
    """as janelas em float (contagens do ADC), os grupos e a xq de cada uma"""
    rede = qj.carrega_rede(REDE / "rede.json")
    fixa = json.load(open(REDE / "rede_fixa.json", encoding="utf-8"))
    ruido = np.array(json.load(open(REDE / "janelas.json", encoding="utf-8"))["janelas"], dtype=np.float64)
    # o sorteio de quantiza_janelas.main, na mesma ordem de chamadas
    rng = np.random.default_rng(2026)
    sigma = ruido.std()
    pulsos = (rng.uniform(0, qj.AMPLITUDE, (qj.AMOSTRA, 1)) * np.array(qj.FORMA)
              + rng.normal(0, sigma, (qj.AMOSTRA, len(qj.FORMA))))
    teste = [x for x, g in zip(fixa["jatos"], fixa["grupos"]) if g == "pulsos"]
    assert (qj.entrada_fixa(pulsos[:len(teste)], FA) == np.array(teste)).all(), \
        "os pulsos sorteados aqui não são os da rede_fixa.json"
    fora = np.array([x for x, g in zip(fixa["jatos"], fixa["grupos"]) if g == "fora"], dtype=np.int64)
    return rede, fixa, ruido, pulsos, fora


def saida_npu(fixa, xq):
    """a saída do modelo de referência da NPU em série (o que o hardware dá), em inteiros"""
    npu, _ = npu_compiler.dimensiona([fixa], 1, False)
    ys = []
    for x in xq:
        a = [int(v) for v in x]
        for c in fixa["camadas"]:
            a = passa_camada(a, c, npu["AB"], npu["XB"])
        assert len(a) == 1
        ys.append(a[0])
    return np.array(ys, dtype=np.int64)


def compila_sapho():
    """compila cnn_sapho.cmm em TRABALHO/cnn_sapho e confere a impressão digital"""
    assert (PORTE / "cnn_sapho.cmm").exists(), \
        "falta o clone: git clone https://github.com/ClethieB-cmd/sapho_cnn.git local/vendor/sapho_cnn"
    src = TRABALHO / "cnn_sapho"
    if src.exists():
        shutil.rmtree(src)
    src.mkdir(parents=True)
    for f in PORTE.iterdir():
        if f.is_file() and (f.suffix == ".cmm" or f.name.endswith(("_W.txt", "_b.txt", "_a.txt"))):
            shutil.copyfile(f, src / f.name)
    b = tools.yanc() / "bin"
    versao = roda([b / ("cmmcomp" + tools.EXE), "-V"], src, "cmmcomp -V").strip()
    roda([b / ("cmmcomp" + tools.EXE), "cnn_sapho.cmm", "-o", "cnn_sapho", "--lang=en"], src, "cmmcomp")
    roda([b / ("asmcomp" + tools.EXE), "cnn_sapho/cnn_sapho.asm", "-f", "100", "-c", "2000", "--lang=en"],
         src, "asmcomp")
    proc = src / "cnn_sapho"
    achada = {f: impressao(proc / f) for f in IMPRESSAO}
    if achada != IMPRESSAO:
        sys.exit("o processador compilado não é o esperado (%s): %s" % (versao, achada))
    return proc, versao


def simula_sapho(proc, entradas):
    """roda o SAPHO com as janelas (inteiros de 32 bits, 7 por janela); devolve as saídas e os ciclos"""
    sim = TRABALHO / "sim"
    if sim.exists():
        shutil.rmtree(sim)
    sim.mkdir()
    for f in proc.glob("*.mif"):
        shutil.copyfile(f, sim / f.name)
    (sim / "entradas.hex").write_text("".join("%08x\n" % (int(v) & 0xFFFFFFFF) for v in entradas.ravel()))
    n = len(entradas)
    verilator = tools.find("verilator")
    roda([verilator] + VERILATOR + ["-GN=%d" % n, "--top-module", "sapho_cnn_tb", "-Mdir", "obj",
                                    "-y", tools.yanc() / "SAPHO", TB, proc / "cnn_sapho.v"],
         sim, "verilator (compilando o SAPHO)")
    inicio = time.time()
    roda([sim / "obj" / ("Vsapho_cnn_tb" + tools.EXE)], sim, "a simulação do SAPHO")
    linhas = (sim / "saidas.txt").read_text().split("\n")
    pares = [tuple(int(v) for v in l.split()) for l in linhas if l.strip()]
    assert len(pares) == n, "o SAPHO deu %d saídas para %d janelas" % (len(pares), n)
    saidas = np.array([p[0] for p in pares], dtype=np.int64)
    ciclos = np.array([p[1] for p in pares], dtype=np.int64)
    return saidas, ciclos, time.time() - inicio


def confere_rtl(fixa, xq):
    """as janelas pelo Verilog da NPU de 1 MAC: siena generate e siena test numa cópia da rede"""
    pasta = TRABALHO / "rede" / "tile_cnn"
    if pasta.parent.exists():
        shutil.rmtree(pasta.parent)
    pasta.mkdir(parents=True)
    copia = dict(fixa, jatos=[[int(v) for v in x] for x in xq], grupos=["comparacao"] * len(xq))
    copia.pop("saida_float", None)
    json.dump(copia, open(pasta / "rede_fixa.json", "w", encoding="utf-8"))
    (pasta / "siena.toml").write_text('[target]\narchitecture = "npu"\nmacs = 1\n\n[output]\ndir = "../../npu_m1"\n')
    for passo in ("generate", "test"):
        saida = roda([sys.executable, "-m", "siena", passo, pasta], RAIZ, "siena %s" % passo)
    linha = [l for l in saida.splitlines() if l.strip().startswith("test")]
    return re.sub(r"^test\s+", "", linha[-1].strip()) if linha else saida.strip()[-300:]


def estatistica(d):
    d = np.asarray(d, dtype=np.float64)
    return {"n": int(len(d)), "media": float(d.mean()), "media_abs": float(np.abs(d).mean()),
            "max_abs": float(np.abs(d).max()), "desvio": float(d.std())}


def main():
    a = argparse.ArgumentParser(description="SAPHO contra a NPU, com as mesmas janelas")
    a.add_argument("--pulsos", type=int, default=2000, help="quantos pulsos sintéticos (padrão: 2000)")
    a.add_argument("--sem-rtl", action="store_true", help="não passa as janelas pelo Verilog da NPU")
    a.add_argument("--reler", action="store_true", help="só reescreve results/compara.md a partir do .json")
    args = a.parse_args()
    if args.reler:
        escreve(json.load(open(RESULTADOS / "compara.json", encoding="utf-8")))
        return
    TRABALHO.mkdir(parents=True, exist_ok=True)
    RESULTADOS.mkdir(exist_ok=True)

    rede, fixa, ruido, pulsos, fora = janelas()
    xq = np.vstack([qj.entrada_fixa(ruido, FA), qj.entrada_fixa(pulsos[:args.pulsos], FA), fora])
    grupos = ["ruido"] * len(ruido) + ["pulsos"] * args.pulsos + ["fora"] * len(fora)
    print("%d janelas: %d ruido, %d pulsos, %d fora" % (len(xq), len(ruido), args.pulsos, len(fora)), flush=True)

    y_float = qj.passa_float(rede, xq / 2.0 ** FA)[-1][:, 0]
    y_npu = saida_npu(fixa, xq) / 2.0 ** FA

    proc, versao = compila_sapho()
    s_int, ciclos, segundos = simula_sapho(proc, xq * (1 << (ESCALA_SAPHO - FA)))
    y_sapho = s_int / 2.0 ** ESCALA_SAPHO
    print("SAPHO: %d janelas em %.0f s de simulação" % (len(xq), segundos), flush=True)

    rtl = "não conferido (--sem-rtl)" if args.sem_rtl else confere_rtl(fixa, xq)
    print("NPU no Verilog:", rtl, flush=True)

    grupos = np.array(grupos)
    representa = np.abs(y_float) < LIMITE_SAIDA
    tabela = {}
    for g in ("ruido", "pulsos", "fora", "ruido+pulsos"):
        sel = np.isin(grupos, g.split("+")) & representa
        tabela[g] = {"janelas": int(np.isin(grupos, g.split("+")).sum()),
                     "fora_da_saida_do_porte": int((np.isin(grupos, g.split("+")) & ~representa).sum()),
                     "sapho_menos_npu": estatistica(y_sapho[sel] - y_npu[sel]),
                     "sapho_menos_float": estatistica(y_sapho[sel] - y_float[sel]),
                     "npu_menos_float": estatistica(y_npu[sel] - y_float[sel])}
    passos = np.diff(ciclos)
    resultado = {
        "data": time.strftime("%Y-%m-%d"),
        "yanc": versao,
        "verilator": roda([tools.find("verilator"), "--version"], RAIZ, "verilator --version").strip(),
        "porte": "ClethieB-cmd/sapho_cnn, " + subprocess.run(
            ["git", "-C", str(PORTE), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
        "processador": IMPRESSAO,
        "npu_no_verilog": rtl,
        "ciclos_sapho": {"primeira_saida": int(ciclos[0]),
                         "entre_saidas": sorted(set(int(p) for p in passos))},
        "tabela": tabela,
        "janelas": [{"grupo": g, "xq": [int(v) for v in x], "float": float(f), "npu": float(n),
                     "sapho": float(s), "sapho_int": int(si)}
                    for g, x, f, n, s, si in zip(grupos, xq, y_float, y_npu, y_sapho, s_int)],
    }
    json.dump(resultado, open(RESULTADOS / "compara.json", "w", encoding="utf-8", newline="\n"),
              ensure_ascii=False, indent=1)
    escreve(resultado)
    print("escrito", (RESULTADOS / "compara.md").relative_to(RAIZ))


def escreve(r):
    J = r["janelas"]
    pul = [j for j in J if j["grupo"] == "pulsos"]
    f = np.array([j["float"] for j in pul])
    d = np.array([j["npu"] - j["float"] for j in pul])
    k, c = np.linalg.lstsq(np.vstack([f, np.ones_like(f)]).T, d, rcond=None)[0]
    faixas = []
    for lo, hi in ((0, 100), (100, 300), (300, 600), (600, 2048)):
        m = (f >= lo) & (f < hi)
        if m.any():
            faixas.append("| %d a %d | %d | %.3f | %.3f |" % (lo, hi, m.sum(), d[m].mean(), np.abs(d[m]).max()))
    fora = [j for j in J if j["grupo"] == "fora" and abs(j["float"]) >= LIMITE_SAIDA]
    # de onde vem o erro de ganho: a rede em float só com os pesos arredondados a 14 bits de fração
    rede = qj.carrega_rede(REDE / "rede.json")
    for cam in rede["camadas"]:
        cam["W"] = np.rint(cam["W"] * 2.0 ** 14) / 2.0 ** 14
    yw = qj.passa_float(rede, np.array([j["xq"] for j in pul]) / 2.0 ** FA)[-1][:, 0]
    kw, cw = np.linalg.lstsq(np.vstack([f, np.ones_like(f)]).T, yw - f, rcond=None)[0]
    t = ["# SAPHO contra a NPU: a mesma janela nos dois", "",
         "Escrito por `experiments/sapho_vs_npu/compara.py`, %s. Tudo em simulação: o SAPHO no Verilator,"
         % r["data"],
         "a NPU pelo modelo de referência, que é o que o Verilog dá bit a bit. Marcas: [M] medido,",
         "[D] deduzido de outros números.", "",
         "## Configuração", "",
         "- SAPHO: `cnn_sapho.cmm` do porte (%s), compilado pelo %s. Impressão digital do" % (r["porte"], r["yanc"]),
         "  processador (sha256 sem `\\r`, 16 dígitos): " + ", ".join("`%s` %s" % (v, k) for k, v in r["processador"].items()) + ".",
         "- O processador já compilado que vem no porte não foi usado: com a biblioteca do YANC 9.1 ele dá",
         "  1,28 na primeira janela do teste do porte, contra 1,14 do Keras [M]. Recompilado, bate com o",
         "  gabarito do porte (`test_expected.txt`) nas 20 janelas, com diferença máxima de 1,4e-5 [M].",
         "- NPU: `networks/tile_cnn/rede_fixa.json`, pesos com 14 bits de fração, ativações com 6, 18 bits.",
         "  As mesmas janelas pelo Verilog da NPU de 1 MAC: %s [M]." % r["npu_no_verilog"],
         "- Float: `networks/tile_cnn/rede.json` em float64, com a normalização dobrada.",
         "- Entrada: a janela da NPU, xq = amostra × 2^6 em 18 bits. O SAPHO recebe xq × 2^14 e divide",
         "  por 2^20; o float recebe xq / 64. Os três veem o mesmo número.",
         "- Saída: NPU / 2^6, SAPHO / 2^20, em contagens do ADC.", "",
         "Ciclos do SAPHO por janela [M]: %s entre saídas; a primeira saída sai no ciclo %d depois do reset."
         % (", ".join(str(x) for x in r["ciclos_sapho"]["entre_saidas"]), r["ciclos_sapho"]["primeira_saida"]),
         "O artigo do ENMC dá 432.677.", "",
         "## Diferença na saída", "",
         "Em contagens do ADC: média com sinal, média do módulo, máximo do módulo e desvio [M]. Ficam de fora",
         "as janelas em que o float dá |saída| >= 2048, que o porte não representa (ver abaixo).", "",
         "| grupo | janelas | fora da faixa | comparação | média | média de \\|d\\| | máx \\|d\\| | desvio |",
         "|---|---|---|---|---|---|---|---|"]
    for g, v in r["tabela"].items():
        for chave, nome in (("sapho_menos_npu", "SAPHO − NPU"), ("sapho_menos_float", "SAPHO − float"),
                            ("npu_menos_float", "NPU − float")):
            e = v[chave]
            t.append("| %s | %d | %d | %s | %.5f | %.5f | %.5f | %.5f |"
                     % (g, v["janelas"], v["fora_da_saida_do_porte"], nome, e["media"], e["media_abs"],
                        e["max_abs"], e["desvio"]))
    t += ["", "## A diferença da NPU nos pulsos, pela amplitude", "",
          "NPU − float por faixa da saída em float, em contagens [M]:", "",
          "| saída | janelas | média | máx \\|d\\| |", "|---|---|---|---|"] + faixas + [
          "", "Ajuste linear de NPU − float contra a saída em float: %.3e × saída %+.4f, resíduo com desvio de %.4f [D]."
          % (k, c, (d - (k * f + c)).std()),
          "A diferença cresce com a amplitude: nos pulsos, a rede em ponto fixo tem um ganho %.3f%% %s que o"
          % (abs(k) * 100, "menor" if k < 0 else "maior"),
          "da rede em float.", "",
          "De onde vem [M]: a rede em float64 com os pesos arredondados a 14 bits de fração, e todo o resto",
          "em float, dá %.3e × saída %+.4f contra a rede em float, com média de |d| de %.4f e máximo de %.4f."
          % (kw, cw, np.abs(yw - f).mean(), np.abs(yw - f).max()),
          "O erro de ganho é o do arredondamento dos pesos: para uma forma de pulso fixa, os erros dos pesos",
          "somam num ganho fixo. O arredondamento das ativações acrescenta o espalhamento em volta da reta.", "",
          "## Fora da faixa", ""]
    if fora:
        for j in fora:
            t.append("- Float %.1f: o SAPHO dá o inteiro %d (%.4f), a NPU %.4f [M]."
                     % (j["float"], j["sapho_int"], j["sapho"], j["npu"]))
        t += ["", "O SAPHO satura a saída no maior inteiro de 32 bits, e a NPU na maior palavra de 18 bits;",
              "os dois param perto de 2048 contagens."]
    else:
        t.append("Nenhuma janela passou de 2048 contagens no float.")
    t += ["", "No grupo fora a NPU satura ativações no meio da rede, por construção dos vetores, e a",
          "diferença ali não mede a aritmética: mede a faixa de 18 bits."]
    (RESULTADOS / "compara.md").write_text("\n".join(t) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
