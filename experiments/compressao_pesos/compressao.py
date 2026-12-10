"""Pesos comprimidos sem perda na NPU em série: código de Rice, descomprimido no hardware.

Da raiz do repositório, com o OSS CAD Suite:

    python3 experiments/compressao_pesos/compressao.py [--rede PASTA ...] [--serial | --ch 4] [--sem-medir]

A compressão está no gerador (compress_weights, siena/rice.py, hardware/modules/npu/compress_weights/weights_rice*.v).
Para cada rede (padrão: networks/tile_cnn e a tile_cnn com escala por camada de 20 bits de
experiments/area_npu/redes/tile_cnn_camada20), em build/compressao_pesos/VARIANTE/ (serial, ch4...):

  1. gera com o siena a NPU de 1 MAC sem compressão (pasta NOME_plana), testa e mede no Yosys;
  2. gera a mesma NPU com compress_weights = true e o decode_bits da variante (pasta NOME_rice),
     testa e mede.

O teste é o testbench do siena (net_tb.v): cada saída, bit a bit, contra a referência; os pesos que
chegam ao MAC são os mesmos, só demoram mais. Os resultados vão para results/compressao_VARIANTE.md.

Os blocos M10K de cada memória são também contados pela configuração de bloco que gasta menos no
Cyclone V (conta, não medida: o Quartus escolhe a configuração, veja block_depth em docs/guide.md);
o Yosys não respeita block_depth.
"""
import argparse
import json
import pathlib
import shutil
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
EXP = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
from siena import config, flow  # noqa: E402

SAIDA = RAIZ / "build/compressao_pesos"
REDES = [RAIZ / "networks/tile_cnn", RAIZ / "experiments/area_npu/redes/tile_cnn_camada20"]
MODOS = [(8192, 1), (4096, 2), (2048, 5), (1024, 10), (512, 20), (256, 40)]


def blocos(palavras, largura, fundo):
    """M10K de uma memória palavras x largura montada com blocos de `fundo` palavras (a configuração que o
    Quartus usa com block_depth = fundo, se ele escolher a mais funda permitida)"""
    w = dict(MODOS)[fundo]
    return -(-palavras // fundo) * -(-largura // w)


def gera(rede, nome, alvo, bits):
    """a NPU de 1 MAC de uma cópia da rede em build/, sem compressão (bits = 0) ou com decode_bits = bits"""
    pasta_rede = SAIDA / "redes" / nome
    pasta_rede.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(rede / "rede_fixa.json", pasta_rede / "rede_fixa.json")
    texto = '[target]\narchitecture = "npu"\nmacs = 1\n'
    if bits:
        texto += "compress_weights = true\ndecode_bits = %d\n" % bits
    arquivo = pasta_rede / ("rice%d.toml" % bits if bits else "siena.toml")
    arquivo.write_text(texto, encoding="utf-8")
    return flow.generate(config.load(arquivo, output=alvo))


def testa(pasta, medir):
    m = flow.test(pasta)
    t = m["test"]
    r = {"teste": t["status"], "latencia": t.get("latency"), "linha": t.get("line", t.get("detail"))}
    if medir and t["status"] == "PASS":
        r.update(flow.measure(pasta)["measure"])
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rede", action="append", type=pathlib.Path, help="pasta com rede_fixa.json (repete)")
    ap.add_argument("--ch", type=int, default=4, choices=(2, 4, 8),
                    help="bits lidos por ciclo depois do prefixo, decodificador de janela (padrão 4)")
    ap.add_argument("--serial", action="store_true", help="o decodificador de um bit por ciclo (decode_bits = 1)")
    ap.add_argument("--sem-medir", action="store_true", help="só os testes, sem o Yosys")
    a = ap.parse_args()
    global SAIDA
    bits = 1 if a.serial else a.ch
    sufixo = "_serial" if a.serial else "_ch%d" % a.ch
    SAIDA = SAIDA / sufixo[1:]                         # uma pasta por variante: rodam juntas sem se pisar

    linhas = []
    for rede in a.rede or REDES:
        rede = rede.resolve()
        nome = rede.name
        print("==", nome)
        plana, rice = SAIDA / (nome + "_plana"), SAIDA / (nome + "_rice")
        mp = gera(rede, nome, plana, 0)
        mr = gera(rede, nome, rice, bits)
        c = mr["generated"]["compressed_weights"]
        camadas = json.load(open(rede / "rede_fixa.json", encoding="utf-8"))["camadas"]
        n = sum(k["entradas"] * k["saidas"] for k in camadas)
        wb = max(k["bits_peso"] for k in camadas)
        print("  %d pesos de %d bits -> %d palavras de %d bits (%.1f bits por peso), QE %d, k por camada %s"
              % (n, wb, c["words"], c["word_bits"], c["bits_per_weight"], c["escape_ones"], c["k_per_layer"]))
        print("  latência prevista: %d (plana), %d (rice)" % (mp["generated"]["predicted_latency"],
                                                             mr["generated"]["predicted_latency"]))

        for rotulo, pasta, mem in (("plana", plana, (n, wb)), ("rice", rice, (c["words"] + 2, c["word_bits"]))):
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
