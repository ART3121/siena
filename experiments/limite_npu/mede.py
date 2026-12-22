"""Mede circuitos em paralelo: simulação bit a bit, área no Cyclone V (Yosys) e Fmax no ECP5 (nextpnr).

    python3 experiments/limite_npu/mede.py PASTA [PASTA ...] [--ecp5] [--sementes N] [--json ARQ]

Cada PASTA é um circuito gerado, com siena.json (a entrada "project": fontes, topo, testbench). As
medidas são independentes e rodam ao mesmo tempo, em até NUCLEOS processos. O roteiro do Yosys é o de
`siena measure` (siena/synthesis.py), e o do ECP5 o de experiments/validacao_ecp5/mede_ecp5.py.

Os multiplicadores são contados em blocos DSP do Cyclone V: um bloco faz um produto de até 27x27, dois
de até 18x19 ou três de até 9x9 (Cyclone V Device Handbook, capítulo dos blocos DSP).
"""
import argparse
import concurrent.futures as cf
import json
import pathlib
import re
import statistics
import subprocess
import sys
import tempfile

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from siena import simulate, synthesis, tools  # noqa: E402
from siena.paths import projeto  # noqa: E402
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import alm  # noqa: E402

BIN = RAIZ / "local" / "ferramentas" / "oss-cad-suite" / "bin"
ECP5 = ["--85k", "--package", "CABGA381", "--speed", "6", "--freq", "150", "--timing-allow-fail"]
NUCLEOS = 4
# o que há na 5CSEBA6U23I7, a Cyclone V da DE10-Nano
CHIP = {"alms": 41910, "m10k": 553, "dsp": 112}


def simula(pasta):
    """o testbench no Verilator (compila em segundos e roda dezenas de vezes mais rápido que o Icarus)"""
    p = projeto(pasta)
    v = tools.find("verilator")
    with tempfile.TemporaryDirectory() as t:
        r = subprocess.run([v, "--binary", "--main", "-j", "1", "-Wno-fatal", "-Wno-TIMESCALEMOD", "--timing", "--x-assign", "unique",
                            "--x-initial", "unique", "-O3", "-CFLAGS", "-O1", "--top-module", "net_tb", "-Mdir", t] + p["sources"]
                           + [p["testbench"]], cwd=pasta, capture_output=True, text=True, env=tools.environment(v))
        if r.returncode:
            return {"teste": "FALHOU", "detalhe": (r.stdout + r.stderr)[-600:]}
        # registros começam com lixo (semente fixa), e não com zero: um reset que falta aparece aqui
        r = subprocess.run([t + "/Vnet_tb", "+nowave", "+verilator+rand+reset+2", "+verilator+seed+7"], cwd=pasta,
                           capture_output=True, text=True, timeout=1800)
    m = re.search(r"net_tb: PASSED, (\d+) samples, latency of (\d+) cycles, one sample every (\d+)", r.stdout)
    if not m:
        return {"teste": "FALHOU", "detalhe": (r.stdout + r.stderr).strip()[-600:]}
    return {"teste": "PASS", "amostras": int(m[1]), "latencia": int(m[2]), "intervalo": int(m[3])}


def cyclonev(pasta):
    """o roteiro de `siena measure`, e a netlist mapeada para a estimativa de ALMs (alm.py)"""
    p = projeto(pasta)
    with tempfile.TemporaryDirectory() as t:
        roteiro = "read_verilog -D AREA_ONLY %s; synth_intel_alm -family cyclonev -top %s -noiopad -noclkbuf -run :map_luts; %s; select -module {topo}; write_json -selected %s/n.json".replace("{topo}", p["top"]) % (
            " ".join(p["sources"]), p["top"], synthesis.FIM.format(abc=tools.find("yosys-abc").as_posix(), json=t + "/s.json"), t)
        r = subprocess.run([tools.find("yosys"), "-q", "-p", roteiro], cwd=pasta, capture_output=True, text=True, timeout=1800)
        if r.returncode:
            return {"erro_yosys": (r.stdout + r.stderr).strip()[-400:]}
        c = json.load(open(t + "/s.json"))["design"]["num_cells_by_type"]
        emp = alm.empacota(json.load(open(t + "/n.json"))["modules"][p["top"]])
    luts, regs, _, m10k, mlab = synthesis.resume(c)
    n = lambda t: c.get("MISTRAL_MUL" + t, 0)  # noqa: E731
    dsp = n("27X27") + -(-n("18X18") // 2) + -(-n("9X9") // 3)
    return {"luts": luts, "arit": c.get("MISTRAL_ALUT_ARITH", 0), "regs": regs, "dsp": dsp, "m10k": m10k, "mlab": mlab,
            "alms_est": emp["alms"]}


def ecp5(pasta, sementes):
    p = projeto(pasta)
    with tempfile.TemporaryDirectory() as t:
        rede, stat = t + "/rede.json", t + "/stat.json"
        r = subprocess.run([BIN / "yosys", "-q", "-p", "read_verilog -D SPLIT_MARKS %s; synth_ecp5 -top %s -json %s; tee -q -o %s stat -json"
                            % (" ".join(p["sources"]), p["top"], rede, stat)], cwd=pasta, capture_output=True, text=True)
        if r.returncode:
            return {"erro_ecp5": (r.stdout + r.stderr)[-300:]}
        fmax, uso = [], {}
        for s in range(1, sementes + 1):
            r = subprocess.run([BIN / "nextpnr-ecp5"] + ECP5 + ["--json", rede, "--report", t + "/r.json", "--seed", str(s)],
                               capture_output=True, text=True)
            if r.returncode:
                return {"erro_ecp5": r.stderr[-300:]}
            rel = json.load(open(t + "/r.json"))
            fmax += [v["achieved"] for v in rel["fmax"].values()]
            uso = {k: v["used"] for k, v in rel["utilization"].items() if v["used"]}
    return {"fmax_ecp5": round(statistics.median(fmax), 1), "fmax_min": round(min(fmax), 1), "fmax_max": round(max(fmax), 1),
            "ecp5": {k: uso.get(k, 0) for k in ("TRELLIS_COMB", "TRELLIS_FF", "DP16KD", "MULT18X18D", "TRELLIS_RAMW")}}


def mede(pastas, com_ecp5=False, sementes=3, sim=True):
    """{pasta: medidas}, tudo ao mesmo tempo"""
    pastas = [pathlib.Path(p).resolve() for p in pastas]
    saida = {p: {} for p in pastas}
    with cf.ThreadPoolExecutor(NUCLEOS) as ex:
        tarefas = {}
        for p in pastas:
            tarefas[ex.submit(cyclonev, p)] = p
            if sim:
                tarefas[ex.submit(simula, p)] = p
            if com_ecp5:
                tarefas[ex.submit(ecp5, p, sementes)] = p
        for f in cf.as_completed(tarefas):
            try:
                saida[tarefas[f]].update(f.result())
            except Exception as e:                      # noqa: BLE001  uma medida não derruba as outras
                saida[tarefas[f]].setdefault("erros", []).append(str(e)[-400:])
    return saida


class _Ciclos(dict):
    """os ciclos por janela que gera.py escreveu no siena.json da pasta"""
    def get(self, nome, padrao=None):
        f = RAIZ / "build/limite" / nome / "siena.json"
        return json.load(open(f)).get("ciclos", padrao)


CICLOS = _Ciclos()

COLUNAS = ["teste", "alms_est", "luts", "regs", "dsp", "m10k", "mlab", "intervalo", "fmax_ecp5"]


def tabela(saida):
    linhas = ["| circuito | " + " | ".join(COLUNAS) + " |", "|---" * (len(COLUNAS) + 1) + "|"]
    for p, m in saida.items():
        linhas.append("| %s | %s |" % (p.name, " | ".join(str(m.get(c, "")) for c in COLUNAS)))
        for k in ("erro_yosys", "erro_ecp5", "detalhe", "erros"):
            if m.get(k):
                linhas.append("  %s: %s" % (k, m[k]))
    return "\n".join(linhas)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pastas", nargs="+")
    ap.add_argument("--ecp5", action="store_true")
    ap.add_argument("--sementes", type=int, default=3)
    ap.add_argument("--json")
    a = ap.parse_args()
    s = mede(a.pastas, a.ecp5, a.sementes)
    print(tabela(s))
    if a.json:
        json.dump({p.name: m for p, m in s.items()}, open(a.json, "w"), indent=1)
