"""De onde vem a área: ALMs estimados módulo a módulo, sem desfazer a hierarquia, na NPU atual e nas novas; e o
caminho do controle, versão a versão. E o caminho mais
lento de cada uma. Cerca de um minuto; precisa dos circuitos em build/limite/.

    .venv/bin/python experiments/limite_npu/modulos.py

A soma dos módulos passa do total do circuito, porque aqui a síntese não junta lógica de módulos vizinhos.
As três primeiras versões do sequenciador estão em rtl/antigos/ só para leitura: o gerador atual não as usa. Se os
circuitos delas não estiverem mais em build/, o caminho gravado em results/modulos.json fica como está.
"""
import collections
import concurrent.futures as cf
import json
import subprocess
import tempfile

import alm
import experimento as e
import mede
from siena import synthesis, tools

ATUAL = {"mac": "conta", "npu_lanes_full": "controle", "npu_agu": "controle", "npu_fsm": "controle", "npu_window": "controle", "npu_pad": "controle",
         "ram": "controle", "requant": "vies_relu_sat", "npu_act_mem": "ativacoes", "npu": "selecao_pesos", "npu_out": "resto", "npu_cfg_dec": "resto"}
NOVA = {"planes_lane": "conta", "planes_mac": "conta", "planes_fseq": "controle", "planes_out": "vies_relu_sat", "planes_ram2": "ativacoes",
        "planes_rom": "selecao_pesos", "net_tile_cnn": "resto"}
CAMINHO = ["planos_L1", "planos_lfsr_L1", "planos_w_L1", "planos_f_L1"]


def modulos(nome):
    pasta = mede.RAIZ / "build/limite" / nome
    p = mede.projeto(pasta)
    with tempfile.TemporaryDirectory() as t:
        r = "read_verilog -D AREA_ONLY %s; synth_intel_alm -family cyclonev -top %s -noiopad -noclkbuf -noflatten -run :map_luts; %s; write_json -selected %s/n.json" % (
            " ".join(p["sources"]), p["top"], synthesis.FIM.format(abc=tools.find("yosys-abc").as_posix(), json=t + "/s.json"), t)
        subprocess.run([tools.find("yosys"), "-q", "-p", r], cwd=pasta, capture_output=True, text=True, timeout=300)
        m = json.load(open(t + "/n.json"))["modules"]
    f = collections.Counter()
    for n, mod in m.items():
        if not any(c["type"].startswith("MISTRAL") for c in mod["cells"].values()):
            continue
        partes = [x for x in n.replace("$paramod", "").split("\\") if x and not x.startswith("$")]
        base = next((x for x in partes if x in ATUAL or x in NOVA), None)
        assert base, n
        f[(ATUAL | NOVA)[base]] += alm.empacota(mod)["alms"]
    return dict(f, soma=sum(f.values()))


def critico(nome):
    """o caminho entre registradores mais lento no ECP5, em ns (nextpnr, uma semente)"""
    pasta = mede.RAIZ / "build/limite" / nome
    p = mede.projeto(pasta)
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([mede.BIN / "yosys", "-q", "-p", "read_verilog -D SPLIT_MARKS %s; synth_ecp5 -top %s -json %s/n.json" % (" ".join(p["sources"]), p["top"], t)],
                       cwd=pasta, capture_output=True)
        subprocess.run([mede.BIN / "nextpnr-ecp5"] + mede.ECP5 + ["--json", t + "/n.json", "--report", t + "/r.json", "--seed", "1"], capture_output=True)
        c = json.load(open(t + "/r.json"))["critical_paths"]
    c = max((x for x in c if "async" not in x["from"] + x["to"]), key=lambda x: sum(y["delay"] for y in x["path"]))
    return {"ns": round(sum(y["delay"] for y in c["path"]), 1), "de": c["path"][0]["from"]["cell"], "ate": c["path"][-1]["to"]["cell"]}


if __name__ == "__main__":
    nomes = ["base_tile_cnn_m1", "p10_L1", "p10_L1_estreita", "m18_L1"]
    velhos = [mede.RAIZ / "build/limite" / n for n in CAMINHO]
    r = {}
    with cf.ThreadPoolExecutor(3) as ex:
        r["critico"] = dict(zip(("base_tile_cnn_m1", "p10_L1", "m18_L1"), ex.map(critico, ("base_tile_cnn_m1", "p10_L1", "m18_L1"))))
    with cf.ThreadPoolExecutor(4) as ex:
        r["modulos"] = dict(zip(nomes, ex.map(modulos, nomes)))
    if all(p.exists() for p in velhos):
        m = mede.mede(velhos)
        assert all(v["teste"] == "PASS" for v in m.values())
        r["caminho"] = {p.name: {k: v[k] for k in ("alms_est", "luts", "regs", "m10k", "intervalo")} for p, v in m.items()}
    e.guarda("modulos.json", r)
    print(json.dumps(r, indent=1))
