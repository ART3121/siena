"""Sintetiza as NPUs, os circuitos dedicados, o do alkaid, os SAPHOs e os SAPHOs com NPU para Cyclone V, com o Yosys da AURORA.

Uso, da raiz do projeto:

    python3 experiments/sintetiza.py [SEÇÃO ...]

As seções são npu, serie, dedicado, alkaid, sapho e sapho_npu; sem argumentos, todas. Só as
pedidas são sintetizadas de novo: as outras ficam como estavam em
results/sintese.json. Grava results/sintese.md. Para cada circuito, o que o Yosys conta depois de
mapear (synth_intel_alm, família cyclonev): LUTs (as células ALUT, incluídas
as de soma), registros, multiplicadores (blocos DSP), blocos de memória M10K
e memórias em LUT (MLAB).

É estimativa de síntese, não resultado do Quartus: não há posicionamento,
roteamento nem frequência máxima, e a contagem do Quartus para o mesmo
Verilog pode ser outra. Serve para comparar os circuitos entre si.

O Yosys do bundle é chamado direto, e não por `aurora synth`, porque procura
o ABC numa pasta do bundle onde ele não está; aqui o roteiro de
synth_intel_alm para antes do mapeamento em LUTs e os passos finais são
repetidos com o caminho do ABC (abc9 -exe).

Cada circuito é sintetizado na pasta dele em build/, que é um projeto da
AURORA só dele, com os arquivos que o .spf lista (os módulos que ele usa,
copiados em modules/, e o que foi gerado). O circuito do alkaid só entra se
build/alkaid_NOME/ existir (compara_alkaid.py).

Os SAPHOs são os processadores de demo_sapho.py que já foram compilados
(build/sapho_NOME/NOME/NOME.v). O processor.v do SAPHO pula o $readmemb das duas memórias
quando a macro YOSYS existe, e o Yosys sempre a define: com as memórias sem
conteúdo ele apaga o processador inteiro e a contagem dá zero. Por isso a
síntese do SAPHO usa uma cópia temporária de processor.v sem essas duas
guardas (o bundle não é alterado), lê os módulos com -defer, para o
$readmemb valer com o nome de arquivo de cada processador, e roda na pasta
do processador, onde estão os .mif.

Os SAPHOs com NPU são os conjuntos de demo_sapho_npu.py que já foram gerados
e compilados: o processador, hardware/modules/sys/link_sapho.v e a rede em série,
sintetizados juntos, e o processador sozinho, para ver quanto dele sobrou.
O conjunto é sintetizado da pasta dele, por causa dos caminhos dos .hex da
rede, e os .mif do processador são copiados para lá (a AURORA faz o mesmo
quando simula).
"""
import concurrent.futures
import json
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))      # the siena package
from siena.npu_compiler import compila  # noqa: E402
from siena import npu_compiler as compila_npu  # noqa: E402
from demo_dedicado import SERIE  # noqa: E402
from demo_npu import PEDIDOS  # noqa: E402
from demo_sapho import SAPHOS  # noqa: E402
from demo_sapho_npu import CONJUNTOS  # noqa: E402
from siena.dedicated import ciclos, descreve, gera, gera_serie  # noqa: E402

from siena.synthesis import sintetiza, resume  # noqa: E402
from siena.paths import RAIZ, HARDWARE, TB, MODELOS, VETORES, GERADO, QUARTUS, REDES, MEDIDAS, MODULOS, rel, mostra, aurora, pasta_gerada, fecha_projeto, arquivos_do_projeto  # noqa: E402,F401

SAIDA = MEDIDAS / "sintese.md"
GUARDADO = MEDIDAS / "sintese.json"

DEDICADOS = [
    ("jet_linear", [1, 5]),
    ("jet_mlp_b", [3, 8, 16, 53]),
    ("jet_tagger", [4, 8, 16, 32, 64, 133, 266, 532]),
    ("jet_podada", [4, 133]),
]
ALKAID = ["jet_mlp_b", "jet_tagger"]


def tarefas_npu():
    tarefas = []
    for nome, redes, mult, esparsa in PEDIDOS:
        npu, _, destino = compila([REDES / r for r in redes], 1, mult, esparsa)
        blocos = [b for b, tem in (("ReLU", npu["HAS_RELU"]), ("conv1D", npu["HAS_CONV"]),
                                   ("deslocador variável", npu["FIXED_SHIFT"] < 0),
                                   ("%d MACs" % mult, mult > 1), ("pula nulos", esparsa)) if tem]
        tarefas.append(("npu", nome, [", ".join(blocos) or "nenhum", "%d" % npu["WMAX"]],
                        destino, arquivos_do_projeto(destino), "npu", None))
    return tarefas


def tarefas_dedicado():
    tarefas = []
    for nome, botoes in DEDICADOS:
        for mult in botoes:
            destino, plano, camadas = gera(REDES / nome, mult, 30)
            lat = sum(ciclos(c, f) for c, f in zip(camadas, plano))
            tarefas.append(("dedicado", "%s, botão %d" % (nome, mult), [descreve(plano), "%d" % lat],
                            destino, arquivos_do_projeto(destino), "net_" + nome, None))
    return tarefas


def tarefas_serie():
    tarefas = []
    for nome, nm, esparsa in SERIE:
        destino, npu, lat = gera_serie(REDES / nome, nm, 30, esparsa)
        tarefas.append(("serie", "%s, %d MACs%s" % (nome, nm, ", pula nulos" if esparsa else ""),
                        ["%d" % nm, "%d" % lat],
                        destino, arquivos_do_projeto(destino), "net_" + nome, None))
    return tarefas


def tarefas_alkaid():
    tarefas = []
    for nome in ALKAID:
        pasta = GERADO / ("alkaid_" + nome)
        if pasta.exists():
            meta = json.load(open(pasta / "metadata.json", encoding="utf-8"))
            fontes = [rel(f) for f in sorted(pasta.glob("src/**/*.v")) if "wrapper" not in f.name]
            tarefas.append(("alkaid", nome, ["0", "%d" % meta["latency"]], pasta, fontes, meta["top_module"], None))
    return tarefas


def tarefas_sapho():
    medido = MEDIDAS / "sapho.json"
    medido = json.load(open(medido, encoding="utf-8")) if medido.exists() else {}
    tarefas = []
    for rede, forma, bits in SAPHOS:
        nome = "%s_%s%s" % (rede, forma, "" if bits == 32 else "_b%d" % bits)
        destino = GERADO / ("sapho_" + nome)
        if (destino / nome / nome / (nome + ".v")).exists():
            lat = "%d" % medido[nome]["latencia"] if nome in medido else "?"
            tarefas.append(("sapho", nome, ["%d" % bits, lat], destino, [], nome, "sapho"))
    return tarefas


def tarefas_sapho_npu():
    medido = MEDIDAS / "sapho_npu.json"
    medido = json.load(open(medido, encoding="utf-8")) if medido.exists() else {}
    tarefas, vistos = [], set()
    for nome, m in medido.items():
        proc = m["processador"]
        destino = GERADO / nome
        fonte = destino / proc / proc / (proc + ".v")
        if (m["rede"], m["mult"], m["sem_laco"]) not in CONJUNTOS or not fonte.exists() or not (destino / "system.v").exists():
            continue
        for mif in fonte.parent.glob("*.mif"):
            shutil.copyfile(mif, destino / mif.name)
        if proc not in vistos:
            vistos.add(proc)
            tarefas.append(("sapho_npu", "%s, só o processador" % proc, ["%d" % m["bits"], ""], destino, [], proc, "sapho"))
        tarefas.append(("sapho_npu", "%s com a NPU de %s, %d MAC%s" % (proc, m["rede"], m["mult"], "" if m["mult"] == 1 else "s"),
                        ["%d" % m["bits"], "%d" % m["latencia"]],
                        destino, [rel(fonte)] + [f for f in arquivos_do_projeto(destino) if f != rel(fonte)],
                        nome, "conjunto"))
    return tarefas


SECOES = {"npu": tarefas_npu, "serie": tarefas_serie, "dedicado": tarefas_dedicado, "alkaid": tarefas_alkaid,
          "sapho": tarefas_sapho, "sapho_npu": tarefas_sapho_npu}


def main():
    pedidas = sys.argv[1:] or list(SECOES)
    assert all(p in SECOES for p in pedidas), "seções: %s" % ", ".join(SECOES)
    guardadas = json.load(open(GUARDADO, encoding="utf-8")) if GUARDADO.exists() else []
    tarefas = [t for secao in pedidas for t in SECOES[secao]()]

    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        futuros = [ex.submit(sintetiza, t[3], t[4], t[5], t[6]) for t in tarefas]
        resultados = []
        for t, f in zip(tarefas, futuros):
            resultados.append(resume(f.result()))
            print("%-9s %-32s %s" % (t[0], t[1], resultados[-1]), flush=True)

    # uma linha por circuito: seção, rótulo, as duas colunas próprias da seção, as cinco contagens
    linhas = [l for l in guardadas if l[0] not in pedidas]
    linhas += [[t[0], t[1], t[2], r] for t, r in zip(tarefas, resultados)]
    SAIDA.parent.mkdir(exist_ok=True)
    json.dump(linhas, open(GUARDADO, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=0)

    cab = {"npu": "| conjunto | blocos gerados | memória de pesos | LUTs | registros | multiplicadores | M10K | MLAB |",
           "dedicado": "| circuito | multiplicadores por camada | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |",
           "serie": "| circuito | MACs | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |",
           "alkaid": "| rede | multiplicadores pedidos | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |",
           "sapho": "| processador | palavra (bits) | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |",
           "sapho_npu": "| circuito | palavra (bits) | latência (ciclos) | LUTs | registros | multiplicadores | M10K | MLAB |"}
    titulo = {"npu": "NPU, uma por conjunto de redes", "dedicado": "Circuito dedicado em camadas, por botão",
              "serie": "Circuito dedicado em série (a rede fixa em memória)",
              "alkaid": "Circuito do alkaid (todo em paralelo, registro a cada 5 somadores)",
              "sapho": "A rede em C± em um processador SAPHO (programa e pesos em memória)",
              "sapho_npu": "Um processador SAPHO com a NPU da rede no link (o processador, o adaptador e a rede em série)"}
    texto = ["# Síntese para Cyclone V com o Yosys", "",
             "Escrito por experiments/sintetiza.py. Contagem de células depois de synth_intel_alm (família",
             "cyclonev), sem pinos. É estimativa de síntese: não há posicionamento, roteamento nem",
             "frequência máxima, e o Quartus pode contar diferente. LUTs inclui as células de soma.",
             "MLAB é contado em células de 32 palavras de 1 bit (a regra do Yosys para memória em LUT).", ""]
    for secao in SECOES:
        da_secao = [l for l in linhas if l[0] == secao]
        if da_secao:
            texto += ["## " + titulo[secao], "", cab[secao], "|---|---|---|---|---|---|---|---|"]
            texto += ["| %s | %s | %s |" % (l[1], " | ".join(l[2]), " | ".join(str(v) for v in l[3])) for l in da_secao]
            texto.append("")
    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text("\n".join(texto), encoding="utf-8", newline="\n")
    print("escrito", mostra(SAIDA))


if __name__ == "__main__":
    main()
