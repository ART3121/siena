"""Gera a identidade visual do SIENA: ícone, símbolo, logo e a folha de apresentação.

Uso, desta pasta:

    python3 gera.py

Precisa de rsvg-convert (librsvg) e das fontes Red Hat Display e Red Hat Text
instaladas (SIL OFL 1.1). Os SVG finais não dependem de fonte: o texto sai
convertido em contornos.

O símbolo é um leque de nove setores que convergem num nó.
"""
import math
import pathlib
import subprocess

AQUI = pathlib.Path(__file__).resolve().parent
FONTES = pathlib.Path("/usr/share/fonts/redhat")

TINTA = "#17263A"          # azul escuro, o mesmo do documento
QUEIMADO = "#C4572B"       # terra de siena queimada
CRU = "#E3A368"            # terra de siena crua
CREME = "#F6EEE3"
TEXTO_SIENA = "#A8431F"    # siena para letra sobre fundo claro
CINZA = "#4A5666"
CINZA_CLARO = "#BFC5CC"


def mistura(a, b, t):
    a, b = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def tons(n):
    """Do queimado nas pontas ao cru no centro."""
    meio = (n - 1) / 2
    return [mistura(QUEIMADO, CRU, (1 - abs(i - meio) / meio) ** 1.15) for i in range(n)]


def polar(cx, cy, r, graus):
    a = math.radians(graus)
    return cx + r * math.cos(a), cy - r * math.sin(a)


def setor(cx, cy, r0, R, a1, a2, cor):
    (x1, y1), (x2, y2) = polar(cx, cy, r0, a1), polar(cx, cy, R, a1)
    (x3, y3), (x4, y4) = polar(cx, cy, R, a2), polar(cx, cy, r0, a2)
    return ('<path fill="%s" d="M%.1f %.1f L%.1f %.1f A%g %g 0 0 0 %.1f %.1f L%.1f %.1f A%g %g 0 0 1 %.1f %.1f Z"/>'
            % (cor, x1, y1, x2, y2, R, R, x3, y3, x4, y4, r0, r0, x1, y1))


# As duas versões do leque, desenhadas num quadro de 512 com o nó à direita.
COMPLETO = dict(n=9, cx=398, r0=66, R=296, abertura=88, folga=0.40, no=34)   # de 48 px para cima
REDUZIDO = dict(n=5, cx=392, r0=70, R=300, abertura=90, folga=0.42, no=40)   # até 32 px


def leque(p, cor_no, cy=256):
    largura = p["abertura"] / (p["n"] + (p["n"] - 1) * p["folga"])
    passo = largura * (1 + p["folga"])
    inicio = 180 - p["abertura"] / 2
    s = "".join(setor(p["cx"], cy, p["r0"], p["R"], inicio + i * passo, inicio + i * passo + largura, cor)
                for i, cor in enumerate(tons(p["n"])))
    return s + '<circle cx="%g" cy="%g" r="%g" fill="%s"/>' % (p["cx"], cy, p["no"], cor_no)


def caixa(p, cy=256):
    """Os limites do leque: esquerda, topo, largura, altura."""
    meia = p["R"] * math.sin(math.radians(p["abertura"] / 2))
    return p["cx"] - p["R"], cy - meia, p["R"] + p["no"], 2 * meia


def svg(largura, altura, conteudo, caixa_vista=None):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="%s">%s</svg>\n'
            % (caixa_vista or "0 0 %g %g" % (largura, altura), conteudo))


def icone(p):
    return svg(512, 512, '<rect width="512" height="512" rx="112" fill="%s"/>%s' % (TINTA, leque(p, CREME)))


def simbolo(p, cor_no):
    x, y, w, h = caixa(p)
    return svg(w, h, leque(p, cor_no), "%.1f %.1f %.1f %.1f" % (x - 8, y - 8, w + 16, h + 16))


INICIAIS = [("S", "ynthesis of "), ("I", "nference "), ("E", "ngines")], [("", "for "), ("N", "eural "), ("A", "cceleration")]


def logo(escuro, com_frase=True):
    """O símbolo, o nome e a frase. Devolve o conteúdo e o tamanho."""
    cor_nome = CREME if escuro else TINTA
    cor_frase = CINZA_CLARO if escuro else CINZA
    cor_inicial = CRU if escuro else TEXTO_SIENA
    x, y, w, h = caixa(COMPLETO)
    k = 0.62
    alto = h * k
    s = '<g transform="translate(%.1f %.1f) scale(%g)">%s</g>' % (-x * k, -y * k, k, leque(COMPLETO, CREME if escuro else TINTA))
    tx = w * k + 46
    if com_frase:
        base = alto / 2 + 8
        s += ('<text x="%.1f" y="%.1f" font-family="Red Hat Display" font-weight="700" font-size="148" '
              'letter-spacing="20" fill="%s">SIENA</text>' % (tx, base, cor_nome))
        for i, linha in enumerate(INICIAIS):
            s += '<text x="%.1f" y="%.1f" font-family="Red Hat Display" font-weight="500" font-size="30" fill="%s">' % (tx + 4, base + 54 + i * 39, cor_frase)
            for inicial, resto in linha:
                if inicial:
                    s += '<tspan font-weight="800" fill="%s">%s</tspan>' % (cor_inicial, inicial)
                s += resto
            s += "</text>"
    else:
        s += ('<text x="%.1f" y="%.1f" font-family="Red Hat Display" font-weight="700" font-size="170" '
              'letter-spacing="23" fill="%s">SIENA</text>' % (tx, alto / 2 + 60, cor_nome))
    tamanho, afasta = (148, 20) if com_frase else (170, 23)
    nome = largura_texto("RedHatDisplay-Bold.otf", tamanho, "SIENA") + 4 * afasta
    return s, tx + nome, alto


def contornos(origem, destino):
    """Converte o texto em contornos, para o SVG não depender da fonte."""
    subprocess.run(["rsvg-convert", "-f", "svg", str(origem), "-o", str(destino)], check=True)


def png(origem, destino, largura):
    subprocess.run(["rsvg-convert", "-w", str(largura), str(origem), "-o", str(destino)], check=True)


def grava(nome, texto, com_texto=False):
    destino = AQUI / nome
    if com_texto:
        bruto = AQUI / ("_" + nome)
        bruto.write_text(texto, encoding="utf-8")
        contornos(bruto, destino)
        bruto.unlink()
    else:
        destino.write_text(texto, encoding="utf-8")
    return destino


# ---- a folha de apresentação -------------------------------------------------

def largura_texto(fonte, tamanho, texto):
    from fontTools.ttLib import TTFont
    f = largura_texto.cache.setdefault(fonte, TTFont(FONTES / fonte))
    cmap, hmtx, upm = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    return sum(hmtx[cmap.get(ord(c), ".notdef")][0] for c in texto) * tamanho / upm


largura_texto.cache = {}


def paragrafo(x, y, largura, texto, tamanho=17, cor=CINZA, entrelinha=1.42):
    linhas, atual = [], ""
    for palavra in texto.split():
        tenta = (atual + " " + palavra).strip()
        if largura_texto("RedHatText-Regular.otf", tamanho, tenta) > largura and atual:
            linhas.append(atual)
            atual = palavra
        else:
            atual = tenta
    linhas.append(atual)
    return "".join('<text x="%g" y="%.1f" font-family="Red Hat Text" font-size="%g" fill="%s">%s</text>'
                   % (x, y + i * tamanho * entrelinha, tamanho, cor, l) for i, l in enumerate(linhas))


def rotulo(x, y, texto, tamanho=13, cor=CINZA, peso=600, ancora="start"):
    return ('<text x="%g" y="%g" font-family="Red Hat Text" font-weight="%d" font-size="%g" letter-spacing="1.2" '
            'text-anchor="%s" fill="%s">%s</text>' % (x, y, peso, tamanho, ancora, cor, texto.upper()))


def titulo(x, y, texto, tamanho=21):
    return ('<text x="%g" y="%g" font-family="Red Hat Display" font-weight="700" font-size="%g" fill="%s">%s</text>'
            % (x, y, tamanho, TINTA, texto))


def folha():
    L, A = 1400, 920
    s = '<rect width="%d" height="%d" fill="#FFFFFF"/>' % (L, A)
    s += titulo(60, 78, "SIENA", 34) + rotulo(60, 104, "identidade visual, proposta de 5 de dezembro de 2026", 12)
    s += '<rect x="60" y="122" width="1280" height="2" fill="%s"/>' % QUEIMADO

    # os dois painéis do logo
    for i, escuro in enumerate((False, True)):
        y0 = 150 + i * 282
        s += '<rect x="60" y="%d" width="760" height="262" rx="18" fill="%s"/>' % (y0, TINTA if escuro else CREME)
        conteudo, w, h = logo(escuro)
        k = 0.78
        s += '<g transform="translate(%.1f %.1f) scale(%g)">%s</g>' % (60 + (760 - w * k) / 2, y0 + (262 - h * k) / 2, k, conteudo)

    # o ícone e a versão reduzida
    x0 = 870
    s += rotulo(x0, 168, "ícone")
    s += '<g transform="translate(%d 186) scale(%g)"><rect width="512" height="512" rx="112" fill="%s"/>%s</g>' % (x0, 168 / 512, TINTA, leque(COMPLETO, CREME))
    s += rotulo(x0 + 84, 376, "de 48 px para cima", 11, ancora="middle")
    x = x0 + 208
    for lado in (96, 48, 32, 16):
        s += '<g transform="translate(%d %d) scale(%g)"><rect width="512" height="512" rx="112" fill="%s"/>%s</g>' % (x, 354 - lado, lado / 512, TINTA, leque(REDUZIDO, CREME))
        s += rotulo(x + lado / 2, 376, str(lado), 11, ancora="middle")
        x += lado + 22
    s += rotulo(x0 + 208, 204, "versão reduzida, cinco setores", 11)

    # as cores
    s += rotulo(x0, 428, "cores: terra de siena, tinta e creme")
    cores = [("Queimado", QUEIMADO), ("Cru", CRU), ("Tinta", TINTA), ("Creme", CREME), ("De texto", TEXTO_SIENA)]
    for i, (nome, cor) in enumerate(cores):
        x = x0 + i * 94
        s += '<rect x="%d" y="446" width="80" height="80" rx="10" fill="%s" stroke="#D9D2C7" stroke-width="%d"/>' % (x, cor, 1 if cor == CREME else 0)
        s += '<text x="%d" y="548" font-family="Red Hat Text" font-weight="600" font-size="12.5" fill="%s">%s</text>' % (x, TINTA, nome)
        s += '<text x="%d" y="566" font-family="Red Hat Mono, monospace" font-size="12.5" fill="%s">%s</text>' % (x, CINZA, cor)

    # a letra
    s += rotulo(x0, 618, "letra")
    s += '<text x="%d" y="668" font-family="Red Hat Display" font-weight="700" font-size="40" letter-spacing="5" fill="%s">SIENA</text>' % (x0, TINTA)
    s += '<text x="%d" y="668" font-family="Red Hat Display" font-weight="500" font-size="26" fill="%s">Aa Bb Cc 0123</text>' % (x0 + 190, CINZA)
    s += paragrafo(x0, 698, 470, "Red Hat Display: Bold no nome, com as letras afastadas, e Medium na frase. "
                                 "Licença SIL OFL 1.1.", 14.5)

    # a ideia
    s += '<rect x="60" y="742" width="1280" height="1" fill="#D9D2C7"/>'
    ideias = [
        ("Nove setores", "O piso da Piazza del Campo, em Siena, é uma concha dividida em nove setores que convergem para um ponto."),
        ("Muitas entradas, um nó", "É o desenho de um neurônio, e o do MAC do projeto: vários produtos somados num acumulador."),
        ("Para a frente", "O leque aponta para a direita, no sentido da inferência, e fecha no nome."),
        ("Terra de siena", "As duas cores do leque são as do pigmento, cru e queimado, sobre o azul que o documento já usa."),
    ]
    for i, (t, texto) in enumerate(ideias):
        x = 60 + i * 325
        s += titulo(x, 792, t, 19) + paragrafo(x, 822, 285, texto, 15.5)
    return svg(L, A, s)


def main():
    grava("siena-icone.svg", icone(COMPLETO))
    grava("siena-icone-reduzido.svg", icone(REDUZIDO))
    grava("siena-simbolo.svg", simbolo(COMPLETO, TINTA))
    grava("siena-simbolo-fundo-escuro.svg", simbolo(COMPLETO, CREME))
    for nome, escuro in (("siena-logo.svg", False), ("siena-logo-fundo-escuro.svg", True)):
        conteudo, w, h = logo(escuro)
        grava(nome, svg(w, h, conteudo, "-12 -12 %.1f %.1f" % (w + 24, h + 24)), com_texto=True)
    conteudo, w, h = logo(False, com_frase=False)
    grava("siena-logo-sem-frase.svg", svg(w, h, conteudo, "-12 -12 %.1f %.1f" % (w + 24, h + 24)), com_texto=True)

    # cartão de 1280 x 640, o tamanho da imagem de prévia do GitHub
    conteudo, w, h = logo(True)
    k = 1.0
    cartao = ('<rect width="1280" height="640" fill="%s"/><g transform="translate(%.1f %.1f) scale(%g)">%s</g>'
              % (TINTA, (1280 - w * k) / 2, (640 - h * k) / 2, k, conteudo))
    grava("siena-cartao.svg", svg(1280, 640, cartao), com_texto=True)

    grava("folha.svg", folha(), com_texto=True)

    png(AQUI / "siena-icone.svg", AQUI / "siena-icone-512.png", 512)
    png(AQUI / "siena-icone-reduzido.svg", AQUI / "siena-icone-32.png", 32)
    png(AQUI / "siena-logo.svg", AQUI / "siena-logo.png", 1200)
    png(AQUI / "siena-cartao.svg", AQUI / "siena-cartao.png", 1280)
    png(AQUI / "folha.svg", AQUI / "folha.png", 2100)
    subprocess.run(["rsvg-convert", "-f", "pdf", str(AQUI / "folha.svg"), "-o", str(AQUI / "folha.pdf")], check=True)
    for f in sorted(AQUI.iterdir()):
        print("%8d  %s" % (f.stat().st_size, f.name))


if __name__ == "__main__":
    main()
