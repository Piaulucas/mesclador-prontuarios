"""Tela "Editor de imagem": recortar, girar, endireitar, melhorar, filtros, tirar o fundo branco,
borracha (com cor ou transparente), pincel e texto, com histórico que se desfaz passo a passo.

Recebe uma imagem, um PDF ou um .zip enviado na hora. PDF e zip abrem todas as páginas, cada uma
com o próprio histórico. Salva PNG/JPG de uma imagem, uma pasta de JPGs (uma por página) ou um PDF
com todas as páginas, sempre em Downloads e sem sobrescrever nada.

Histórico não destrutivo: a tela manda a lista de passos e o servidor refaz tudo a partir do
original (com cache do último estado), então o original nunca muda e desfazer é tirar um passo.
Cada passo usa as coordenadas da imagem como ela estava naquele momento, então traços e textos
continuam no lugar certo depois de recortes e giros.

O fundo sai assim: a luz do papel é estimada por região (fotos de celular têm sombra), a imagem é
"clareada" por essa luz para o papel virar branco, e cada pixel ganha transparência conforme o quanto
é mais escuro que o papel. A cor das bordas é corrigida para não ficar um halo branco.
"""

import hashlib
import io
import json
import platform
import re
import subprocess
import uuid
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, request, send_file
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageMath, ImageOps

from . import imagens, pdfs

TAM_MAXIMO = 2400      # lado maior da imagem de trabalho: nitidez boa e prévia rápida
MARGEM_RECORTE = 8     # pixels transparentes deixados em volta ao recortar as sobras
CORES_TINTA = {"preta": (25, 25, 30), "azul": (20, 50, 160)}
FILTROS = {"cinza": "Preto e branco", "documento": "Documento", "inverter": "Inverter cores", "desfocar": "Desfocar"}
MAX_PASSOS = 500
MAX_PONTOS = 20000
MAX_TEXTO = 500
ESTADOS_EM_CACHE = 4
SESSOES_EM_MEMORIA = 3   # páginas com imagem aberta na memória; as outras ficam guardadas em PNG
MAX_PAGINAS = 80
MAX_ANEXOS = 50        # imagens coladas de fora (⌘V) por imagem aberta
PASTA_FONTES = "/System/Library/Fonts/Supplemental"
FONTES = {"arial": "Arial", "times": "Times New Roman", "courier": "Courier New"}   # as mesmas da tela
ALINHAMENTOS = {"esquerda": ("left", "la", 0), "centro": ("center", "ma", 0.5), "direita": ("right", "ra", 1)}

# conta pixel a pixel com expressão fixa (escrita aqui, nunca vinda de fora); unsafe_eval é o nome no Pillow novo
_avaliar = getattr(ImageMath, "unsafe_eval", None) or ImageMath.eval


def _conta(expressao, **canais):
    return _avaliar(expressao, **canais).convert("L")


# ---------- leitura das opções e dos passos ----------

def _numero(valor, minimo, maximo, padrao=0, real=False):
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return padrao
    if v != v:   # NaN
        return padrao
    v = max(minimo, min(maximo, v))
    return v if real else int(v)


def _sim(valor):
    return str(valor).lower() in ("1", "true", "on", "sim")


def _cor(valor, padrao="#000000"):
    v = str(valor or "").strip().lower()
    return v if re.fullmatch(r"#[0-9a-f]{6}", v) else padrao


def opcoes(dados):
    """Opções de "Remover fundo" e "Melhorar", limitadas."""
    return {
        "fundo": str(dados.get("fundo", "1")).lower() not in ("0", "false", "off", "nao"),
        "limiar": _numero(dados.get("limiar"), 0, 100, 30),
        "suavidade": _numero(dados.get("suavidade"), 0, 100, 40),
        "brilho": _numero(dados.get("brilho"), -100, 100),
        "contraste": _numero(dados.get("contraste"), -100, 100),
        "saturacao": _numero(dados.get("saturacao"), -100, 100),
        "nitidez": _sim(dados.get("nitidez")),
        "pontinhos": _sim(dados.get("pontinhos")),
        "tinta": dados.get("tinta") if dados.get("tinta") in CORES_TINTA else "original",
    }


def limpar_passo(p):
    """Valida um passo vindo da tela e devolve só os campos conhecidos. ValueError se não servir."""
    if not isinstance(p, dict):
        raise ValueError("passo inválido")
    tipo = p.get("tipo")
    if tipo == "fundo":
        o = opcoes(p)
        return {"tipo": tipo, **{k: o[k] for k in ("limiar", "suavidade", "pontinhos", "tinta")}}
    if tipo == "melhorar":
        o = opcoes(p)
        return {"tipo": tipo, **{k: o[k] for k in ("brilho", "contraste", "saturacao", "nitidez")}}
    if tipo == "filtro":
        if p.get("nome") not in FILTROS:
            raise ValueError("filtro desconhecido")
        return {"tipo": tipo, "nome": p["nome"]}
    if tipo == "girar":
        graus = _numero(p.get("graus"), -180, 180)
        if graus not in (90, -90, 180, -180):
            raise ValueError("giro inválido")
        return {"tipo": tipo, "graus": graus}
    if tipo == "espelhar":
        if p.get("eixo") not in ("h", "v"):
            raise ValueError("eixo inválido")
        return {"tipo": tipo, "eixo": p["eixo"]}
    if tipo == "angulo":
        return {"tipo": tipo, "graus": round(_numero(p.get("graus"), -45, 45, real=True), 2)}
    if tipo == "recortar":
        return {"tipo": tipo, **{k: _numero(p.get(k), 0, 100000) for k in ("x", "y", "l", "a")}}
    if tipo == "apagar_area":
        return {"tipo": tipo, **{k: _numero(p.get(k), 0, 100000) for k in ("x", "y", "l", "a")}}
    if tipo == "colar":
        origem = p.get("origem") if isinstance(p.get("origem"), dict) else {}
        if "anexo" in origem:
            origem = {"anexo": _numero(origem.get("anexo"), 0, MAX_ANEXOS - 1)}
        else:
            origem = {"estado": _numero(origem.get("estado"), 0, MAX_PASSOS),
                      **{k: _numero(origem.get(k), 0, 100000) for k in ("x", "y", "l", "a")}}
        passo = {"tipo": tipo, "origem": origem, "escala": round(_numero(p.get("escala"), 0.05, 10, 1, real=True), 3),
                 "x": _numero(p.get("x"), -100000, 100000), "y": _numero(p.get("y"), -100000, 100000)}
        if p.get("l") and p.get("a"):   # tamanho final livre (esticar só para um lado)
            passo["l"], passo["a"] = _numero(p.get("l"), 1, 20000), _numero(p.get("a"), 1, 20000)
        return passo
    if tipo == "traco":
        modo = p.get("modo")
        if modo not in ("apagar", "restaurar", "pincel", "borracha"):
            raise ValueError("traço inválido")
        pontos = p.get("pontos")
        if not isinstance(pontos, list) or not pontos or len(pontos) > MAX_PONTOS:
            raise ValueError("traço sem pontos")
        pontos = [[round(_numero(x, -100000, 100000, real=True), 1), round(_numero(y, -100000, 100000, real=True), 1)]
                  for x, y in (pt if isinstance(pt, (list, tuple)) and len(pt) == 2 else (0, 0) for pt in pontos)]
        return {"tipo": tipo, "modo": modo, "r": round(_numero(p.get("r"), 0.5, 1000, 5, real=True), 2),
                "cor": _cor(p.get("cor")), "pontos": pontos}
    if tipo == "texto":
        texto = str(p.get("texto", ""))[:MAX_TEXTO]
        if not texto.strip():
            raise ValueError("texto vazio")
        passo = {"tipo": tipo, "texto": texto, "cor": _cor(p.get("cor")), "tamanho": _numero(p.get("tamanho"), 6, 600, 40),
                 "x": _numero(p.get("x"), -100000, 100000, real=True), "y": _numero(p.get("y"), -100000, 100000, real=True),
                 "fonte": p.get("fonte") if p.get("fonte") in FONTES else "arial",
                 "negrito": _sim(p.get("negrito")), "italico": _sim(p.get("italico")),
                 "alinhar": p.get("alinhar") if p.get("alinhar") in ALINHAMENTOS else "esquerda",
                 "largura": _numero(p.get("largura"), 0, 100000, real=True)}
        if p.get("substitui") is not None:   # texto reaberto e editado: o antigo deixa de aparecer
            passo["substitui"] = _numero(p.get("substitui"), 0, MAX_PASSOS)
        return passo
    if tipo == "ocultar":   # texto reaberto e apagado
        return {"tipo": tipo, "alvo": _numero(p.get("alvo"), 0, MAX_PASSOS)}
    raise ValueError("tipo de passo desconhecido")


def limpar_passos(lista):
    if not isinstance(lista, list) or len(lista) > MAX_PASSOS:
        raise ValueError("lista de passos inválida")
    passos = [limpar_passo(p) for p in lista]
    for i, p in enumerate(passos):   # a colagem só pode copiar de um estado anterior a ela
        if p["tipo"] == "colar" and p["origem"].get("estado", 0) > i:
            raise ValueError("colagem de um estado que ainda não existe")
        alvo = _alvo(p)
        if alvo is not None and (alvo >= i or passos[alvo]["tipo"] != "texto"):
            raise ValueError("só dá para trocar um texto que veio antes")
    return passos


def _alvo(p):
    """Índice do texto que este passo esconde (texto editado ou apagado), ou None."""
    if p["tipo"] == "ocultar":
        return p["alvo"]
    return p.get("substitui") if p["tipo"] == "texto" else None


# ---------- processamento ----------

def preparar(img):
    """Imagem de trabalho: RGBA, lado maior até TAM_MAXIMO, com a rotação da câmera aplicada."""
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGBA")
    img.thumbnail((TAM_MAXIMO, TAM_MAXIMO), Image.LANCZOS)
    return img


def sobre_branco(img):
    """RGBA -> RGB com as partes transparentes viradas branco."""
    if img.mode != "RGBA":
        return img.convert("RGB")
    fundo = Image.new("RGBA", img.size, "white")
    return Image.alpha_composite(fundo, img).convert("RGB")


def _no_rgb(img, funcao):
    """Aplica funcao(RGB) e mantém a transparência que já existia."""
    alfa = img.getchannel("A")
    rgb = funcao(img.convert("RGB")).convert("RGB")
    return Image.merge("RGBA", (*rgb.split(), alfa))


def luz_do_papel(img):
    """Estimativa da cor do papel em cada ponto (some com o traço fino e acompanha sombras)."""
    passo = max(1, max(img.size) // 300)
    pequena = img.reduce(passo) if passo > 1 else img.copy()
    papel = pequena.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(6))
    return papel.resize(img.size, Image.BILINEAR)


def _normalizar(img):
    """Divide pela luz do papel: o papel vira branco e a tinta mantém a cor."""
    papel = luz_do_papel(img)
    canais = [_conta("min(float(c) * 255 / max(p, 1), 255)", c=c, p=p) for c, p in zip(img.split(), papel.split())]
    return Image.merge("RGB", canais)


def _tabela_alfa(limiar, suavidade):
    """Escuridão (0..255) -> opacidade. Abaixo do início some; depois do fim fica opaco."""
    inicio = 6 + limiar * 1.5
    largura = 2 + suavidade * 1.2
    return [0 if d <= inicio else 255 if d >= inicio + largura else round((d - inicio) / largura * 255)
            for d in range(256)]


def remover_fundo(img, limiar=30, suavidade=40, pontinhos=False):
    """RGB -> RGBA com o papel transparente."""
    img = _normalizar(img.convert("RGB"))
    r, g, b = img.split()
    escuridao = ImageOps.invert(ImageChops.darker(ImageChops.darker(r, g), b))   # canal mais escuro manda
    alfa = escuridao.point(_tabela_alfa(limiar, suavidade))
    if pontinhos:
        # tira manchinhas isoladas (sujeira, poeira do scanner) sem comer o traço
        mascara = alfa.point(lambda v: 255 if v > 0 else 0).filter(ImageFilter.MinFilter(3)).filter(
            ImageFilter.MaxFilter(5))
        alfa = ImageChops.multiply(alfa, mascara)
    # tira o branco que ficou misturado nas bordas: cor = 255 - (255 - c) * 255 / alfa
    canais = [_conta("max(255 - min((255 - float(c)) * 255 / max(al, 1), 255), 0)", c=c, al=alfa)
              for c in (r, g, b)]
    return Image.merge("RGBA", (*canais, alfa))


def melhorar(img, brilho=0, contraste=0, saturacao=0, nitidez=False):
    """Ajustes de imagem inteira (RGB). Brilho/contraste/saturação de -100 a +100."""
    img = img.convert("RGB")
    if brilho:
        img = ImageEnhance.Brightness(img).enhance(1 + brilho / 100)
    if contraste:
        img = ImageEnhance.Contrast(img).enhance(1 + contraste / 100)
    if saturacao:
        img = ImageEnhance.Color(img).enhance(1 + saturacao / 100)
    if nitidez:
        img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=2))
    return img


def processar(img, o):
    """Melhorar + (opcional) remover fundo, num passo só. Devolve RGBA."""
    img = melhorar(sobre_branco(img.convert("RGBA")), o["brilho"], o["contraste"], o["saturacao"], o["nitidez"])
    if not o["fundo"]:
        return img.convert("RGBA")
    return _fundo(img.convert("RGBA"), o)


def _fundo(img, o):
    alfa_antigo = img.getchannel("A")
    saida = remover_fundo(sobre_branco(img), o["limiar"], o["suavidade"], o["pontinhos"])
    if o["tinta"] in CORES_TINTA:
        cor = Image.new("RGB", saida.size, CORES_TINTA[o["tinta"]])
        saida = Image.merge("RGBA", (*cor.split(), saida.getchannel("A")))
    saida.putalpha(ImageChops.multiply(saida.getchannel("A"), alfa_antigo))
    return saida


def _documento(rgb):
    """Papel branco e escrita bem preta (bom para foto de documento)."""
    cinza = ImageOps.autocontrast(_normalizar(rgb).convert("L"), cutoff=1)
    return cinza.point(lambda v: 0 if v < 70 else 255 if v > 200 else round((v - 70) * 255 / 130))


def filtro(img, nome):
    if nome == "cinza":
        return _no_rgb(img, ImageOps.grayscale)
    if nome == "documento":
        return _no_rgb(img, _documento)
    if nome == "inverter":
        return _no_rgb(img, ImageOps.invert)
    if nome == "desfocar":
        return img.filter(ImageFilter.GaussianBlur(2))
    raise ValueError(nome)


def _mascara_traco(tamanho, pontos, r):
    """Máscara L do traço com pontas e juntas redondas."""
    m = Image.new("L", tamanho, 0)
    d = ImageDraw.Draw(m)
    pts = [tuple(p) for p in pontos]
    if len(pts) > 1:
        d.line(pts, fill=255, width=max(1, round(r * 2)), joint="curve")
    for x, y in (pts if len(pts) < 400 else pts[::4] + [pts[-1]]):
        d.ellipse((x - r, y - r, x + r, y + r), fill=255)
    return m


@lru_cache(maxsize=16)
def fonte_texto(tamanho, fonte="arial", negrito=False, italico=False):
    nome = FONTES.get(fonte, "Arial") + {(0, 0): "", (1, 0): " Bold", (0, 1): " Italic", (1, 1): " Bold Italic"}[(bool(negrito), bool(italico))]
    for caminho in (f"{PASTA_FONTES}/{nome}.ttf", f"{PASTA_FONTES}/Arial.ttf"):
        try:
            return ImageFont.truetype(caminho, tamanho)
        except OSError:
            continue
    return ImageFont.load_default(tamanho)


def _rgb_de(cor):
    return tuple(int(cor[i:i + 2], 16) for i in (1, 3, 5))


def _area(img, p):
    x, y = min(p["x"], img.width - 1), min(p["y"], img.height - 1)
    return x, y, max(x + 1, min(img.width, x + p["l"])), max(y + 1, min(img.height, y + p["a"]))


def colar_em(img, pedaco, x, y):
    """Cola o pedaço (RGBA) por cima, na posição x, y (pode sair da imagem: o excesso é cortado)."""
    novo = img.copy()
    esq, topo = max(0, -x), max(0, -y)
    if esq >= pedaco.width or topo >= pedaco.height or x >= img.width or y >= img.height:
        return novo
    novo.alpha_composite(pedaco, dest=(max(0, x), max(0, y)), source=(esq, topo))
    return novo


def aplicar(img, fonte, p, pedaco=None):
    """Aplica um passo. img = resultado; fonte = mesma imagem sem fundo removido nem borracha
    (de onde o pincel "Restaurar" copia). Devolve (img, fonte) novas, sem mexer nas recebidas.
    pedaco: para "colar", a imagem copiada (antes da escala)."""
    t = p["tipo"]
    if t == "apagar_area":
        novo = img.copy()
        alfa = novo.getchannel("A")
        ImageDraw.Draw(alfa).rectangle(_area(img, p), fill=0)
        novo.putalpha(alfa)
        return novo, fonte
    if t == "colar":
        if pedaco is None:
            return img, fonte
        if p.get("l"):
            if pedaco.size != (p["l"], p["a"]):
                pedaco = pedaco.resize((p["l"], p["a"]), Image.LANCZOS)
        elif p["escala"] != 1:
            pedaco = pedaco.resize((max(1, round(pedaco.width * p["escala"])), max(1, round(pedaco.height * p["escala"]))),
                                   Image.LANCZOS)
        return colar_em(img, pedaco, p["x"], p["y"]), colar_em(fonte, pedaco, p["x"], p["y"])
    if t == "fundo":
        return _fundo(img, p), fonte
    if t == "melhorar":
        m = lambda i: _no_rgb(i, lambda rgb: melhorar(rgb, p["brilho"], p["contraste"], p["saturacao"], p["nitidez"]))
        return m(img), m(fonte)
    if t == "filtro":
        return filtro(img, p["nome"]), filtro(fonte, p["nome"])
    if t == "girar":
        modo = {90: Image.Transpose.ROTATE_270, -90: Image.Transpose.ROTATE_90}.get(p["graus"], Image.Transpose.ROTATE_180)
        return img.transpose(modo), fonte.transpose(modo)
    if t == "espelhar":
        modo = Image.Transpose.FLIP_LEFT_RIGHT if p["eixo"] == "h" else Image.Transpose.FLIP_TOP_BOTTOM
        return img.transpose(modo), fonte.transpose(modo)
    if t == "angulo":
        if not p["graus"]:
            return img, fonte
        g = lambda i: i.rotate(-p["graus"], resample=Image.BICUBIC, expand=True, fillcolor=(0, 0, 0, 0))
        return g(img), g(fonte)   # positivo = sentido horário
    if t == "recortar":
        caixa = _area(img, p)
        return img.crop(caixa), fonte.crop(caixa)
    if t == "traco":
        mascara = _mascara_traco(img.size, p["pontos"], p["r"])
        if p["modo"] == "apagar":
            novo = img.copy()
            novo.putalpha(ImageChops.multiply(img.getchannel("A"), ImageOps.invert(mascara)))
            return novo, fonte
        if p["modo"] == "restaurar":
            return Image.composite(fonte, img, mascara), fonte
        cor = Image.new("RGBA", img.size, (*_rgb_de(p["cor"]), 255))
        pinta = lambda i: Image.composite(cor, i, mascara)
        if p["modo"] == "borracha":   # cobre com a cor (branco do papel), e o Restaurar traz de volta o que havia
            return pinta(img), fonte
        return pinta(img), pinta(fonte)
    if t == "texto":
        def escrever(i):
            i = i.copy()
            tam = p["tamanho"]
            alinhar, ancora, fracao = ALINHAMENTOS[p.get("alinhar", "esquerda")]
            letra = fonte_texto(tam, p.get("fonte", "arial"), p.get("negrito"), p.get("italico"))
            largura = p.get("largura") or 0
            if not largura:   # sem caixa: a largura é a do texto, e o alinhamento vale entre as linhas
                largura = max(letra.getlength(linha) for linha in p["texto"].split("\n"))
            ImageDraw.Draw(i).multiline_text((p["x"] + largura * fracao, p["y"]), p["texto"], fill=(*_rgb_de(p["cor"]), 255),
                                             font=letra, anchor=ancora, align=alinhar, spacing=round(tam * 0.2))
            return i
        return escrever(img), escrever(fonte)
    if t == "ocultar":   # o efeito está em Sessao.renderizar (o texto alvo é pulado)
        return img, fonte
    raise ValueError(t)


def recortar_sobras(img, margem=MARGEM_RECORTE):
    """Corta as bordas totalmente transparentes, deixando uma margem pequena."""
    caixa = img.getchannel("A").getbbox() if img.mode == "RGBA" else None
    if not caixa:
        return img
    esq, topo, dir_, base = caixa
    return img.crop((max(0, esq - margem), max(0, topo - margem),
                     min(img.width, dir_ + margem), min(img.height, base + margem)))


def arquivo_livre(pasta, nome, sufixo=".png"):
    """pasta/nome.png, ou nome (2).png, (3)... se já existir. Nunca sobrescreve."""
    candidato = Path(pasta) / f"{nome}{sufixo}"
    n = 2
    while candidato.exists():
        candidato = Path(pasta) / f"{nome} ({n}){sufixo}"
        n += 1
    return candidato


class Sessao:
    """Uma imagem (ou página) aberta: o original e um cache dos últimos estados do histórico.

    Para um zip de muitas páginas caber na memória, o original fica guardado em PNG e só as
    SESSOES_EM_MEMORIA usadas por último mantêm a imagem aberta e o cache de estados."""

    _recentes = OrderedDict()   # id(sessão) -> sessão, da usada há mais tempo à mais recente

    def __init__(self, original, nome):
        self.nome = nome
        buf = io.BytesIO()
        original.save(buf, "PNG", compress_level=1)
        self._png = buf.getvalue()
        self._original = original
        self.cache = OrderedDict()   # chave do histórico -> (img, fonte)
        self.anexos = []             # imagens coladas de fora (⌘V)
        self._usar()

    def _usar(self):
        r = Sessao._recentes
        r[id(self)] = self
        r.move_to_end(id(self))
        while len(r) > SESSOES_EM_MEMORIA:
            _, velha = r.popitem(last=False)
            velha._original = None
            velha.cache.clear()

    @property
    def original(self):
        self._usar()
        if self._original is None:
            with Image.open(io.BytesIO(self._png)) as aberta:
                aberta.load()
                self._original = aberta.copy()
        return self._original

    def fechar(self):
        Sessao._recentes.pop(id(self), None)
        self._original = None
        self.cache.clear()

    def _pedaco(self, passos, p, estados):
        """A imagem que o passo "colar" usa: um anexo, ou um retângulo de um estado anterior."""
        o = p["origem"]
        if "anexo" in o:
            return self.anexos[o["anexo"]] if o["anexo"] < len(self.anexos) else None
        k = o["estado"]
        img = estados[k] if k in estados else self.renderizar(passos[:k])
        return img.crop(_area(img, o))

    def renderizar(self, passos, pendente=None, ocultar=()):
        """ocultar: índices de textos que não aparecem (o que está aberto para edição na tela)."""
        ocultos = {a for a in map(_alvo, passos) if a is not None} | set(ocultar)
        chaves, h = [], ""
        for p in passos:
            h = hashlib.sha1((h + json.dumps(p, sort_keys=True)).encode()).hexdigest()
            chaves.append(h)
        original = self.original
        k, estado = 0, (original, original)
        limite = min(ocultos, default=len(passos))   # estados guardados depois de um texto oculto não servem
        for i in range(min(len(passos), limite), 0, -1):   # o maior começo do histórico que já está pronto
            if chaves[i - 1] in self.cache:
                k, estado = i, self.cache[chaves[i - 1]]
                self.cache.move_to_end(chaves[i - 1])
                break
        precisa = {p["origem"]["estado"] for p in passos + ([pendente] if pendente else [])
                   if p["tipo"] == "colar" and "estado" in p["origem"]}
        estados = {k: estado[0]} if k in precisa else {}
        for i in range(k, len(passos)):
            p = passos[i]
            if i not in ocultos:
                pedaco = self._pedaco(passos, p, estados) if p["tipo"] == "colar" else None
                estado = aplicar(*estado, p, pedaco)
            if i + 1 in precisa:
                estados[i + 1] = estado[0]
        if passos and k < len(passos) and not ocultar:
            self.cache[chaves[-1]] = estado
            while len(self.cache) > ESTADOS_EM_CACHE:
                self.cache.popitem(last=False)
        if pendente:   # prévia de um ajuste ainda não aplicado: não entra no cache
            pedaco = self._pedaco(passos, pendente, estados) if pendente["tipo"] == "colar" else None
            estado = aplicar(*estado, pendente, pedaco)
        return estado[0]


def _pasta_downloads():
    return Path(current_app.config.get("PASTA_DOWNLOADS") or Path.home() / "Downloads")


def criar_blueprint(temp):
    bp = Blueprint("editor", __name__, url_prefix="/editor")
    temp = Path(temp)
    sessoes = {}   # id -> Sessao

    def ler_pedido():
        d = request.get_json(silent=True) or {}
        s = sessoes.get(str(d.get("id", ""))) or abort(404)
        try:
            passos = limpar_passos(d.get("passos", []))
            pendente = limpar_passo(d["pendente"]) if d.get("pendente") else None
        except ValueError as e:
            abort(400, str(e))
        return s, passos, pendente, d

    def abrir_paginas(nome, dados):
        """Gera (nome da página, imagem preparada) de uma imagem ou de todas as páginas de um PDF."""
        tipo = pdfs.tipo_do_arquivo(nome)
        entrada = temp / f"editor_entrada_{uuid.uuid4().hex[:12]}{Path(nome).suffix.lower()}"
        entrada.write_bytes(dados)
        try:
            if tipo == "pdf":
                for n, img in imagens.paginas_do_pdf(entrada):
                    yield f"{Path(nome).stem} – pág. {n}", preparar(img)
            else:
                with pdfs.abrir_imagem(entrada) as aberta:
                    aberta.load()
                    img = aberta.copy()
                yield Path(nome).stem, preparar(img)
        finally:
            entrada.unlink(missing_ok=True)

    @bp.post("/enviar")
    def enviar():
        """Abre uma imagem, um PDF (todas as páginas) ou um .zip (todas as imagens e páginas, em ordem)."""
        f = request.files.get("arquivo")
        if not f or not f.filename:
            return jsonify(erro="Escolha uma imagem."), 400
        nome = Path(f.filename).name
        if Path(nome).suffix.lower() == ".zip":
            try:
                arquivos, _ = pdfs.arquivos_do_zip(f.stream)
            except Exception as e:
                return jsonify(erro=f"{nome}: zip inválido ({e})"), 400
            if not arquivos:
                return jsonify(erro=f"{nome}: nenhum PDF ou imagem dentro do zip"), 400
        elif pdfs.tipo_do_arquivo(nome) in ("img", "pdf"):
            arquivos = [(nome, f.read())]
        else:
            return jsonify(erro=f"{nome}: formato não suportado. Use JPG, PNG, TIFF, HEIC, PDF ou .zip."), 400
        temp.mkdir(parents=True, exist_ok=True)
        paginas = []
        try:
            for arquivo, dados in arquivos:
                try:
                    for nome_pag, img in abrir_paginas(arquivo, dados):
                        if len(paginas) >= MAX_PAGINAS:
                            raise ValueError(f"mais de {MAX_PAGINAS} páginas")
                        id_ = uuid.uuid4().hex[:12]
                        sessoes[id_] = Sessao(img, nome_pag)
                        paginas.append({"id": id_, "nome": nome_pag, "largura": img.width, "altura": img.height})
                except Exception as e:
                    raise ValueError(f"{arquivo}: não consegui abrir ({e})") from e
        except ValueError as e:
            for pag in paginas:
                sessoes.pop(pag["id"]).fechar()
            return jsonify(erro=str(e)), 400
        return jsonify(**paginas[0], nome_arquivo=nome, sugestao=f"{Path(nome).stem} editado", paginas=paginas)

    @bp.post("/render")
    def render():
        """A imagem com os passos do histórico (e o ajuste pendente), em PNG."""
        s, passos, pendente, d = ler_pedido()
        ocultar = d.get("ocultar") if isinstance(d.get("ocultar"), list) else []
        ocultar = {int(i) for i in ocultar if isinstance(i, int) and 0 <= i < len(passos) and passos[i]["tipo"] == "texto"}
        saida = s.renderizar(passos, pendente, ocultar)
        lado = _numero(d.get("max"), 0, TAM_MAXIMO)   # miniatura das páginas que não estão em edição
        if lado and max(saida.size) > lado:
            saida = saida.copy()
            saida.thumbnail((lado, lado), Image.LANCZOS)
        buf = io.BytesIO()
        saida.save(buf, "PNG", compress_level=1)
        buf.seek(0)
        return send_file(buf, mimetype="image/png", max_age=0)

    @bp.post("/anexo/<id_>")
    def anexo(id_):
        """Imagem colada de fora (⌘V): guardada para o passo "colar"."""
        s = sessoes.get(id_) or abort(404)
        f = request.files.get("arquivo")
        if not f:
            return jsonify(erro="Nenhuma imagem colada."), 400
        if len(s.anexos) >= MAX_ANEXOS:
            return jsonify(erro="Limite de imagens coladas atingido."), 400
        try:
            with Image.open(f.stream) as aberta:
                img = preparar(aberta)
        except Exception:
            return jsonify(erro="Não consegui ler a imagem colada."), 400
        s.anexos.append(img)
        return jsonify(anexo=len(s.anexos) - 1, largura=img.width, altura=img.height)

    @bp.post("/remover/<id_>")
    def remover(id_):
        s = sessoes.pop(id_, None)
        if s:
            s.fechar()
        return jsonify(ok=True)

    @bp.post("/salvar")
    def salvar():
        """Refaz o histórico no tamanho de trabalho e grava PNG (transparente) ou JPG em Downloads."""
        s, passos, pendente, d = ler_pedido()
        nome = pdfs.limpar_nome_arquivo(str(d.get("nome", "")).strip())
        formato = "jpg" if d.get("formato") == "jpg" else "png"
        nome = re.sub(r"\.(png|jpe?g)$", "", nome, flags=re.I).strip()
        if not nome:
            return jsonify(erro="Dê um nome para o arquivo."), 400
        img = s.renderizar(passos, pendente)
        if d.get("recortar"):
            img = recortar_sobras(img)
        if img.getchannel("A").getbbox() is None:
            return jsonify(erro="A imagem ficou vazia (tudo transparente)."), 400
        downloads = _pasta_downloads()
        if not downloads.is_dir():
            return jsonify(erro=f"Pasta Downloads não encontrada: {downloads}"), 400
        destino = arquivo_livre(downloads, nome, f".{formato}")
        dpi = (imagens.DPI_EXPORTACAO, imagens.DPI_EXPORTACAO)
        if formato == "jpg":
            sobre_branco(img).save(destino, "JPEG", quality=92, dpi=dpi)
        else:
            img.save(destino, "PNG", dpi=dpi)
        current_app.config.setdefault("ARQUIVOS_EDITOR", set()).add(destino.resolve())
        return jsonify(ok=True, caminho=str(destino), arquivo=destino.name, largura=img.width, altura=img.height)

    @bp.post("/salvar_paginas")
    def salvar_paginas():
        """Todas as páginas, na ordem: uma pasta em Downloads com um JPG por página, ou um PDF só."""
        d = request.get_json(silent=True) or {}
        formato = "pdf" if d.get("formato") == "pdf" else "jpg"
        nome = pdfs.limpar_nome_arquivo(str(d.get("nome", "")).strip())
        nome = re.sub(r"\.(png|jpe?g|pdf)$", "", nome, flags=re.I).strip()
        if not nome:
            return jsonify(erro="Dê um nome para o arquivo."), 400
        lista = d.get("paginas")
        if not isinstance(lista, list) or not lista or len(lista) > MAX_PAGINAS:
            return jsonify(erro="Nenhuma página para salvar."), 400
        pedidos = []
        for item in lista:
            s = sessoes.get(str((item or {}).get("id", ""))) or abort(404)
            try:
                pedidos.append((s, limpar_passos(item.get("passos", []))))
            except ValueError as e:
                abort(400, str(e))
        downloads = _pasta_downloads()
        if not downloads.is_dir():
            return jsonify(erro=f"Pasta Downloads não encontrada: {downloads}"), 400

        def paginas_prontas():   # uma de cada vez, para não segurar todas na memória
            for n, (s, passos) in enumerate(pedidos, 1):
                img = s.renderizar(passos)
                if d.get("recortar"):
                    img = recortar_sobras(img)
                if img.getchannel("A").getbbox() is None:
                    raise ValueError(f"A página {n} ficou vazia (tudo transparente).")
                yield n, sobre_branco(img)

        dpi = imagens.DPI_EXPORTACAO
        if formato == "pdf":
            destino = arquivo_livre(downloads, nome, ".pdf")
            temporario = temp / f"editor_saida_{uuid.uuid4().hex[:12]}.pdf"
            temp.mkdir(parents=True, exist_ok=True)
            try:
                for n, img in paginas_prontas():
                    img.save(temporario, "PDF", resolution=dpi, append=n > 1)
            except ValueError as e:
                temporario.unlink(missing_ok=True)
                return jsonify(erro=str(e)), 400
            temporario.replace(destino)
        else:
            prontas = []
            try:   # confere todas antes de criar a pasta
                for n, img in paginas_prontas():
                    b = io.BytesIO()
                    img.save(b, "JPEG", quality=92, dpi=(dpi, dpi))
                    prontas.append((n, b.getvalue()))
            except ValueError as e:
                return jsonify(erro=str(e)), 400
            destino = arquivo_livre(downloads, nome, "")
            destino.mkdir()
            for n, dados in prontas:
                (destino / f"página {n:02d}.jpg").write_bytes(dados)
        current_app.config.setdefault("ARQUIVOS_EDITOR", set()).add(destino.resolve())
        return jsonify(ok=True, caminho=str(destino), arquivo=destino.name, paginas=len(pedidos))

    @bp.post("/mostrar")
    def mostrar():
        """Mostra no Finder um arquivo salvo nesta sessão."""
        caminho = Path(str((request.get_json(silent=True) or {}).get("caminho", ""))).resolve()
        if caminho not in current_app.config.get("ARQUIVOS_EDITOR", set()):
            abort(404)
        if platform.system() != "Darwin":
            return jsonify(erro="Mostrar no Finder só funciona no macOS."), 400
        subprocess.run(["open", "-R", str(caminho)], check=False)
        return jsonify(ok=True)

    return bp
