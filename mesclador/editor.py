"""Tela "Editor de imagem": tira o fundo claro (papel) de carimbos e assinaturas e melhora a imagem.

Ferramenta avulsa: recebe uma imagem enviada na hora e salva um PNG transparente em Downloads.
Não abre, não lê e não grava prontuários.

O fundo sai assim: a luz do papel é estimada por região (fotos de celular têm sombra), a imagem é
"clareada" por essa luz para o papel virar branco, e cada pixel ganha transparência conforme o quanto
é mais escuro que o papel. A cor das bordas é corrigida para não ficar um halo branco.
"""

import io
import platform
import subprocess
import uuid
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, request, send_file
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageMath, ImageOps

from . import imagens, pdfs

TAM_MAXIMO = 2400      # lado maior da imagem de trabalho: nitidez boa e prévia rápida
MARGEM_RECORTE = 8     # pixels transparentes deixados em volta ao recortar as sobras
CORES_TINTA = {"preta": (25, 25, 30), "azul": (20, 50, 160)}

# conta pixel a pixel com expressão fixa (escrita aqui, nunca vinda de fora); unsafe_eval é o nome no Pillow novo
_avaliar = getattr(ImageMath, "unsafe_eval", None) or ImageMath.eval


def _conta(expressao, **canais):
    return _avaliar(expressao, **canais).convert("L")


def _numero(valor, minimo, maximo, padrao=0):
    try:
        v = int(float(valor))
    except (TypeError, ValueError):
        return padrao
    return max(minimo, min(maximo, v))


def opcoes(dados):
    """Lê e limita as opções vindas da tela (query string ou JSON)."""
    sim = lambda k: str(dados.get(k, "")).lower() in ("1", "true", "on", "sim")
    return {
        "fundo": str(dados.get("fundo", "1")).lower() not in ("0", "false", "off", "nao"),
        "limiar": _numero(dados.get("limiar"), 0, 100, 30),
        "suavidade": _numero(dados.get("suavidade"), 0, 100, 40),
        "brilho": _numero(dados.get("brilho"), -100, 100),
        "contraste": _numero(dados.get("contraste"), -100, 100),
        "saturacao": _numero(dados.get("saturacao"), -100, 100),
        "nitidez": sim("nitidez"),
        "pontinhos": sim("pontinhos"),
        "tinta": dados.get("tinta") if dados.get("tinta") in CORES_TINTA else "original",
    }


def preparar(img):
    """Imagem de trabalho: RGB, transparência antiga sobre branco, lado maior até TAM_MAXIMO."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        fundo = Image.new("RGBA", img.size, "white")
        img = Image.alpha_composite(fundo, img)
    img = img.convert("RGB")
    img.thumbnail((TAM_MAXIMO, TAM_MAXIMO), Image.LANCZOS)
    return img


def luz_do_papel(img):
    """Estimativa da cor do papel em cada ponto (some com o traço fino e acompanha sombras)."""
    passo = max(1, max(img.size) // 300)
    pequena = img.reduce(passo) if passo > 1 else img.copy()
    papel = pequena.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(6))
    return papel.resize(img.size, Image.BILINEAR)


def _normalizar(img):
    """Divide pela luz do papel: o papel vira branco e a tinta mantém a cor."""
    papel = luz_do_papel(img)
    canais = []
    for c, p in zip(img.split(), papel.split()):
        canais.append(_conta("min(float(c) * 255 / max(p, 1), 255)", c=c, p=p))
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
    """Ajustes de imagem inteira. Brilho/contraste/saturação de -100 a +100."""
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
    """Aplica as opções e devolve RGBA (com fundo transparente se o["fundo"])."""
    img = melhorar(img, o["brilho"], o["contraste"], o["saturacao"], o["nitidez"])
    if not o["fundo"]:
        return img.convert("RGBA")
    saida = remover_fundo(img, o["limiar"], o["suavidade"], o["pontinhos"])
    if o["tinta"] in CORES_TINTA:
        cor = Image.new("RGB", saida.size, CORES_TINTA[o["tinta"]])
        saida = Image.merge("RGBA", (*cor.split(), saida.getchannel("A")))
    return saida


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


def _pasta_downloads():
    return Path(current_app.config.get("PASTA_DOWNLOADS") or Path.home() / "Downloads")


def criar_blueprint(temp):
    bp = Blueprint("editor", __name__, url_prefix="/editor")
    temp = Path(temp)
    guardadas = {}   # id -> {"caminho": Path, "nome": str}

    @bp.post("/enviar")
    def enviar():
        f = request.files.get("arquivo")
        if not f or not f.filename:
            return jsonify(erro="Escolha uma imagem."), 400
        nome = Path(f.filename).name
        sufixo = Path(nome).suffix.lower()
        tipo = pdfs.tipo_do_arquivo(nome)
        if tipo not in ("img", "pdf"):
            return jsonify(erro=f"{nome}: formato não suportado. Use JPG, PNG, TIFF, HEIC ou PDF."), 400
        entrada = temp / f"editor_entrada_{uuid.uuid4().hex[:12]}{sufixo}"
        temp.mkdir(parents=True, exist_ok=True)
        f.save(entrada)
        try:
            if tipo == "pdf":   # usa a primeira página
                _, img = next(imagens.paginas_do_pdf(entrada))
            else:
                with pdfs.abrir_imagem(entrada) as aberta:
                    aberta.load()
                    img = aberta.copy()
            img = preparar(img)
        except Exception as e:
            return jsonify(erro=f"{nome}: não consegui abrir ({e})"), 400
        finally:
            entrada.unlink(missing_ok=True)
        id_ = uuid.uuid4().hex[:12]
        caminho = temp / f"editor_{id_}.png"
        img.save(caminho)
        guardadas[id_] = {"caminho": caminho, "nome": nome}
        return jsonify(id=id_, nome=nome, sugestao=f"{Path(nome).stem} sem fundo",
                       largura=img.width, altura=img.height)

    @bp.get("/imagem/<id_>")
    def imagem(id_):
        """A imagem com as opções aplicadas, em PNG transparente e no tamanho de trabalho."""
        g = guardadas.get(id_) or abort(404)
        with Image.open(g["caminho"]) as img:
            saida = processar(img.convert("RGB"), opcoes(request.args))
        buf = io.BytesIO()
        saida.save(buf, "PNG", compress_level=1)
        buf.seek(0)
        return send_file(buf, mimetype="image/png", max_age=0)

    @bp.post("/remover/<id_>")
    def remover(id_):
        g = guardadas.pop(id_, None)
        if g:
            g["caminho"].unlink(missing_ok=True)
        return jsonify(ok=True)

    @bp.post("/salvar")
    def salvar():
        """Recebe o PNG final da tela (já com o que foi apagado) e grava em Downloads."""
        nome = pdfs.limpar_nome_arquivo(str(request.form.get("nome", "")).strip())
        if nome.lower().endswith(".png"):
            nome = nome[:-4].strip()
        if not nome:
            return jsonify(erro="Dê um nome para o arquivo."), 400
        f = request.files.get("imagem")
        if not f:
            return jsonify(erro="Nenhuma imagem para salvar."), 400
        try:
            with Image.open(f.stream) as recebida:
                if recebida.format != "PNG":
                    raise ValueError("não é PNG")
                img = recebida.convert("RGBA")
        except Exception:
            return jsonify(erro="A imagem enviada não é um PNG válido."), 400
        if request.form.get("recortar") == "1":
            img = recortar_sobras(img)
        if img.getchannel("A").getbbox() is None:
            return jsonify(erro="A imagem ficou vazia (tudo transparente)."), 400
        downloads = _pasta_downloads()
        if not downloads.is_dir():
            return jsonify(erro=f"Pasta Downloads não encontrada: {downloads}"), 400
        destino = arquivo_livre(downloads, nome)
        img.save(destino, "PNG", dpi=(imagens.DPI_EXPORTACAO, imagens.DPI_EXPORTACAO))
        current_app.config.setdefault("ARQUIVOS_EDITOR", set()).add(destino.resolve())
        return jsonify(ok=True, caminho=str(destino), arquivo=destino.name,
                       largura=img.width, altura=img.height)

    @bp.post("/mostrar")
    def mostrar():
        """Mostra no Finder um PNG salvo nesta sessão."""
        caminho = Path(str((request.get_json(silent=True) or {}).get("caminho", ""))).resolve()
        if caminho not in current_app.config.get("ARQUIVOS_EDITOR", set()):
            abort(404)
        if platform.system() != "Darwin":
            return jsonify(erro="Mostrar no Finder só funciona no macOS."), 400
        subprocess.run(["open", "-R", str(caminho)], check=False)
        return jsonify(ok=True)

    return bp
