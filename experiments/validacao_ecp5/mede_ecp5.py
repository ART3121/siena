"""A NPU e o SAPHO num Lattice ECP5, com posicionamento e roteamento, para validar em outra família
o que o Yosys mostrou no Cyclone V.

Uso, da raiz do projeto, depois de experiments/sapho_vs_npu/compara.py e de
experiments/compressao_pesos/compressao.py --serial e --ch 8 (que deixam os circuitos em build/):

    python3 experiments/validacao_ecp5/mede_ecp5.py [--sementes N]

O fluxo é o aberto do ECP5, o mais maduro que existe: Yosys synth_ecp5 e nextpnr-ecp5, do OSS CAD
Suite baixado em local/ferramentas/oss-cad-suite (fora do git). Os atrasos do nextpnr-ecp5 vêm da
base do Project Trellis, levantada da ferramenta da Lattice; o do Cyclone V (nextpnr-mistral) ainda é
experimental, e é por isso que a validação é feita aqui e não no Cyclone V.

Dispositivo LFE5U-85F, encapsulamento CABGA381, grau de velocidade 6, o mais lento: cabe o SAPHO com
folga. Sem arquivo de pinos: o nextpnr escolhe os pinos. Os blocos de RAM do ECP5 (DP16KD) têm 18 Kbit,
não os 10 Kbit do M10K, então o número de blocos não se transfere para o DE10-Nano; o que se compara é
a proporção entre os circuitos. A frequência é a que o nextpnr-ecp5 dá depois do roteamento, com várias
sementes de posicionamento, porque ela varia de uma semente para outra.

Os circuitos:
  NPU de 1 MAC, sem compressão          build/compressao_pesos/serial/tile_cnn_plana
  NPU de 1 MAC, pesos em Rice, serial   build/compressao_pesos/serial/tile_cnn_rice
  NPU de 1 MAC, pesos em Rice, CH = 8   build/compressao_pesos/ch8/tile_cnn_rice
  SAPHO com a CNN em C±                 build/sapho_vs_npu/cnn_sapho/cnn_sapho
As NPUs com os fontes do manifesto (siena.json) e as memórias carregadas dos .hex; o SAPHO pelo mesmo
caminho de siena/synthesis.py (processor.v do YANC sem as guardas do $readmemb, memórias dos .mif).
As latências são as da simulação bit a bit (siena test) e, no SAPHO, a de compara.py.

Escreve results/ecp5.json (tudo, semente a semente) e results/ecp5.md (as tabelas).
"""
import argparse
import json
import pathlib
import statistics
import subprocess
import sys
import tempfile

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
sys.path.insert(0, str(RAIZ))
from siena import synthesis, tools  # noqa: E402

BIN = RAIZ / "local" / "ferramentas" / "oss-cad-suite" / "bin"
DISPOSITIVO = ["--85k", "--package", "CABGA381", "--speed", "6"]
NOME_DISPOSITIVO = "LFE5U-85F-6BG381"
ALVO_MHZ = 100              # restrição de relógio pedida ao nextpnr; o resultado é o que ele alcança
LATENCIA_SAPHO = 432695     # ciclos entre saídas, compara.py e Quartus
LIMITE = 3600               # segundos por execução

BUILD = RAIZ / "build"
CIRCUITOS = [
    ("NPU, 1 MAC, sem compressão", "npu", BUILD / "compressao_pesos" / "serial" / "tile_cnn_plana"),
    ("NPU, 1 MAC, pesos em Rice, serial", "npu", BUILD / "compressao_pesos" / "serial" / "tile_cnn_rice"),
    ("NPU, 1 MAC, pesos em Rice, CH = 8", "npu", BUILD / "compressao_pesos" / "ch8" / "tile_cnn_rice"),
    ("SAPHO com a CNN em C±", "sapho", BUILD / "sapho_vs_npu" / "cnn_sapho" / "cnn_sapho"),
]


def fontes_npu(pasta):
    m = json.load(open(pasta / "siena.json", encoding="utf-8"))
    teste = m.get("test", {})
    assert teste.get("status") == "PASS", "%s: o siena test não passou ou não rodou" % pasta
    return [pasta / f for f in m["project"]["sources"]], m["project"]["top"], teste["latency"]


def fontes_sapho(pasta, tmp):
    """os fontes do processador como siena/synthesis.py os lê: processor.v sem as guardas"""
    sapho = tools.yanc() / "SAPHO"
    fonte = (sapho / "processor.v").read_text(encoding="utf-8")
    assert fonte.count(synthesis.GUARDA) == 2, "o processor.v do YANC mudou: as guardas do $readmemb sumiram"
    copia = tmp / "processor.v"
    copia.write_text(fonte.replace(synthesis.GUARDA, "\tinitial $readmemb(FNAME, mem);\n"), encoding="utf-8")
    arquivos = [copia] + [sapho / f for f in ("core.v", "ula.v", "addr_dec.v", "instr_dec.v")]
    return arquivos + [pasta / "cnn_sapho.v"], "cnn_sapho", LATENCIA_SAPHO


def roda(args, cwd, oque):
    r = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, encoding="utf-8",
                       errors="replace", timeout=LIMITE)
    if r.returncode:
        raise SystemExit("%s falhou (%d):\n%s" % (oque, r.returncode, (r.stdout + r.stderr)[-3000:]))
    return r.stdout + r.stderr


def sintetiza(arquivos, topo, pasta, tmp, defer):
    rede = tmp / "rede.json"
    stat = tmp / "stat.json"
    ler = "read_verilog -defer" if defer else "read_verilog"
    roteiro = "%s %s; synth_ecp5 -top %s -json %s; tee -q -o %s stat -json" % (
        ler, " ".join(a.as_posix() for a in arquivos), topo, rede.as_posix(), stat.as_posix())
    roda([BIN / "yosys", "-q", "-p", roteiro], pasta, "yosys (%s)" % topo)
    return rede, json.load(open(stat, encoding="utf-8"))["design"]["num_cells_by_type"]


def posiciona(rede, semente, tmp):
    relatorio = tmp / ("relatorio_%d.json" % semente)
    log = roda([BIN / "nextpnr-ecp5"] + DISPOSITIVO + ["--json", rede, "--report", relatorio,
               "--freq", ALVO_MHZ, "--seed", semente, "--timing-allow-fail"], tmp, "nextpnr-ecp5")
    r = json.load(open(relatorio, encoding="utf-8"))
    uso = {k: v["used"] for k, v in r["utilization"].items() if v["used"]}
    fmax = {k: v["achieved"] for k, v in r["fmax"].items()}
    assert len(fmax) == 1, "esperava um relógio só: %s" % fmax
    return uso, list(fmax.values())[0], log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sementes", type=int, default=5)
    a = ap.parse_args()
    assert (BIN / "nextpnr-ecp5").exists(), "falta o OSS CAD Suite em %s" % BIN.parent

    versoes = {"yosys": roda([BIN / "yosys", "-V"], RAIZ, "yosys").strip(),
               "nextpnr": roda([BIN / "nextpnr-ecp5", "--version"], RAIZ, "nextpnr").strip().splitlines()[0]}
    saida = {"dispositivo": NOME_DISPOSITIVO, "alvo_mhz": ALVO_MHZ, "versoes": versoes, "circuitos": []}
    for rotulo, tipo, pasta in CIRCUITOS:
        with tempfile.TemporaryDirectory() as t:
            tmp = pathlib.Path(t)
            if tipo == "npu":
                arquivos, topo, latencia = fontes_npu(pasta)
            else:
                arquivos, topo, latencia = fontes_sapho(pasta, tmp)
            rede, celulas = sintetiza(arquivos, topo, pasta, tmp, defer=(tipo == "sapho"))
            rodadas = []
            for s in range(1, a.sementes + 1):
                uso, fmax, _ = posiciona(rede, s, tmp)
                rodadas.append({"semente": s, "uso": uso, "fmax": fmax})
                print("%-40s semente %d: %.1f MHz" % (rotulo, s, fmax), flush=True)
        saida["circuitos"].append({"circuito": rotulo, "pasta": str(pasta.relative_to(RAIZ)), "topo": topo,
                                   "latencia": latencia, "celulas_yosys": celulas, "rodadas": rodadas})
    (AQUI / "results").mkdir(exist_ok=True)
    json.dump(saida, open(AQUI / "results" / "ecp5.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    escreve(saida)


def escreve(d):
    def campo(uso, *nomes):
        return sum(uso.get(n, 0) for n in nomes)

    linhas = ["Saída de `mede_ecp5.py`: %s, Yosys `synth_ecp5` e nextpnr-ecp5 (posicionamento e roteamento), "
              "relógio pedido de %d MHz. %s; %s." % (d["dispositivo"], d["alvo_mhz"], d["versoes"]["yosys"],
                                                    d["versoes"]["nextpnr"]), "",
              "Recursos depois do roteamento (iguais em todas as sementes, conferido pelo script). "
              "Frequência máxima nas %d sementes: mediana, e mínimo a máximo." % len(d["circuitos"][0]["rodadas"]),
              "Tempo por inferência = latência / frequência mediana.", "",
              "| circuito | LUT4 | FF | DP16KD (18 Kbit) | multiplicadores 18x18 | RAM distribuída (16x4) "
              "| Fmax mediana (MHz) | Fmax mín. a máx. | latência (ciclos) | tempo por inferência (ms) |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for c in d["circuitos"]:
        usos = [r["uso"] for r in c["rodadas"]]
        f = [r["fmax"] for r in c["rodadas"]]
        u = usos[0]
        nao_var = ("TRELLIS_COMB", "TRELLIS_FF", "DP16KD", "MULT18X18D", "TRELLIS_RAMW")
        assert all(all(x.get(k) == u.get(k) for k in nao_var) for x in usos), c["circuito"]
        med = statistics.median(f)
        linhas.append("| %s | %d | %d | %d | %d | %d | %.1f | %.1f a %.1f | %d | %.2f |" % (
            c["circuito"], campo(u, "TRELLIS_COMB"), campo(u, "TRELLIS_FF"), campo(u, "DP16KD"),
            campo(u, "MULT18X18D"), c["celulas_yosys"].get("TRELLIS_DPR16X4", 0),
            med, min(f), max(f), c["latencia"], c["latencia"] / med / 1e3))
    linhas += ["", "LUT4 é o `TRELLIS_COMB` do nextpnr: as LUT4 usadas como lógica ou como somador (cada slice "
               "tem duas). RAM distribuída conta as `TRELLIS_DPR16X4` do Yosys, memórias de 16 x 4 bits feitas "
               "de slices. Os blocos DP16KD têm 18 Kbit e não se convertem em M10K."]
    (AQUI / "results" / "ecp5.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print("\n".join(linhas))


if __name__ == "__main__":
    main()
