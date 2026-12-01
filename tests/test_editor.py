"""Editor de imagem: tirar o fundo branco de carimbos/assinaturas fictícios, melhorar e salvar PNG."""

import io

import pytest
from PIL import Image, ImageDraw

from mesclador import editor
from tests.conftest import pdf

AZUL = (30, 60, 170)


def carimbo_ficticio(sombra=True):
    """Papel (com sombra de foto, se pedido), anel azul de carimbo e traço preto de assinatura."""
    img = Image.new("RGB", (900, 600), (248, 248, 244))
    d = ImageDraw.Draw(img)
    if sombra:
        for x in range(900):
            v = 248 - x * 60 // 900
            d.line([(x, 0), (x, 600)], fill=(v, v, v - 4))
    d.ellipse([100, 100, 400, 400], outline=AZUL, width=10)
    d.line([(500, 300), (850, 450)], fill=(20, 20, 20), width=5)
    return img


def png_de(img, formato="PNG"):
    b = io.BytesIO()
    img.save(b, formato)
    b.seek(0)
    return b


@pytest.fixture
def downloads(tmp_path, cliente):
    d = tmp_path / "Downloads"
    d.mkdir()
    cliente.application.config["PASTA_DOWNLOADS"] = d
    return d


def enviar(cliente, conteudo, nome="carimbo.jpg"):
    return cliente.post("/editor/enviar", data={"arquivo": (conteudo, nome)}, content_type="multipart/form-data")


# ---------- processamento ----------

def test_papel_fica_transparente_e_tinta_fica_opaca_mesmo_com_sombra():
    saida = editor.processar(carimbo_ficticio(), editor.opcoes({}))
    assert saida.mode == "RGBA"
    alfa = saida.getchannel("A")
    assert alfa.getpixel((20, 20)) == 0          # papel claro
    assert alfa.getpixel((880, 20)) == 0         # papel na sombra
    r, g, b, a = saida.getpixel((250, 105))      # anel do carimbo
    assert a == 255 and b > r + 80                # continua azul
    assert saida.getpixel((675, 375))[3] == 255  # assinatura


def test_bordas_nao_ficam_com_halo_branco():
    img = Image.new("RGB", (60, 60), "white")
    img.paste((190, 190, 230), (20, 20, 40, 40))   # tinta clara: fica semitransparente
    saida = editor.remover_fundo(img, limiar=0, suavidade=100)
    r, g, b, a = saida.getpixel((30, 30))
    assert 0 < a < 255
    assert r < 190 and g < 190 and b < 230          # a cor foi "desmisturada" do branco


def test_sensibilidade_maior_remove_traco_fraco():
    img = Image.new("RGB", (40, 40), "white")
    img.paste((200, 200, 200), (10, 10, 30, 30))    # cinza bem fraco
    fraco = editor.remover_fundo(img, limiar=0, suavidade=0).getpixel((20, 20))[3]
    forte = editor.remover_fundo(img, limiar=100, suavidade=0).getpixel((20, 20))[3]
    assert fraco == 255 and forte == 0


def test_limpar_pontinhos_tira_sujeira_e_mantem_traco():
    img = Image.new("RGB", (100, 100), "white")
    img.putpixel((10, 10), (0, 0, 0))                                  # sujeira de 1 pixel
    ImageDraw.Draw(img).line([(30, 50), (90, 50)], fill=(0, 0, 0), width=5)
    sem = editor.remover_fundo(img, pontinhos=False)
    com = editor.remover_fundo(img, pontinhos=True)
    assert sem.getpixel((10, 10))[3] > 0 and com.getpixel((10, 10))[3] == 0
    assert com.getpixel((60, 50))[3] == 255


def test_cor_da_tinta_pinta_o_traco_e_mantem_transparencia():
    saida = editor.processar(carimbo_ficticio(), editor.opcoes({"tinta": "preta"}))
    assert saida.getpixel((250, 105)) == (*editor.CORES_TINTA["preta"], 255)
    assert saida.getpixel((20, 20))[3] == 0


def test_sem_remover_fundo_a_imagem_fica_opaca():
    saida = editor.processar(carimbo_ficticio(), editor.opcoes({"fundo": "0"}))
    assert saida.getchannel("A").getextrema() == (255, 255)


def test_melhorar_muda_brilho():
    img = Image.new("RGB", (10, 10), (100, 100, 100))
    assert editor.melhorar(img, brilho=50).getpixel((0, 0))[0] > 100
    assert editor.melhorar(img, brilho=-50).getpixel((0, 0))[0] < 100


def test_opcoes_limitam_valores_estranhos():
    o = editor.opcoes({"limiar": "999", "brilho": "-500", "contraste": "abc", "tinta": "verde", "nitidez": "1"})
    assert o["limiar"] == 100 and o["brilho"] == -100 and o["contraste"] == 0
    assert o["tinta"] == "original" and o["nitidez"] is True and o["fundo"] is True


def test_preparar_reduz_imagem_grande_e_poe_transparencia_sobre_branco():
    grande = Image.new("RGBA", (5000, 1000), (0, 0, 0, 0))
    p = editor.preparar(grande)
    assert p.mode == "RGB" and max(p.size) == editor.TAM_MAXIMO
    assert p.getpixel((0, 0)) == (255, 255, 255)


def test_recortar_sobras_deixa_margem():
    img = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    img.paste((0, 0, 0, 255), (50, 60, 70, 90))
    assert editor.recortar_sobras(img).size == (20 + 2 * editor.MARGEM_RECORTE, 30 + 2 * editor.MARGEM_RECORTE)


def test_arquivo_livre_nao_sobrescreve(tmp_path):
    (tmp_path / "carimbo.png").write_bytes(b"x")
    assert editor.arquivo_livre(tmp_path, "carimbo").name == "carimbo (2).png"


# ---------- tela e rotas ----------

def test_tela_editor_abre_e_aparece_no_menu(cliente):
    html = cliente.get("/editor").get_data(as_text=True)
    assert "<h1>Editor de imagem</h1>" in html
    for id_ in ("tela", "tamanho", "desfazer", "limiar", "suavidade", "pontinhos", "tinta", "brilho",
                "contraste", "saturacao", "nitidez", "nome", "recortar", "salvar"):
        assert f'id="{id_}"' in html, id_
    assert 'data-modo="apagar"' in html and 'data-modo="restaurar"' in html
    assert 'href="/editor" aria-current="page"' in html
    assert 'href="/editor"' in cliente.get("/converter").get_data(as_text=True)


def test_enviar_e_receber_png_sem_fundo(cliente):
    r = enviar(cliente, png_de(carimbo_ficticio(), "JPEG"))
    d = r.get_json()
    assert r.status_code == 200 and d["largura"] == 900 and d["sugestao"] == "carimbo sem fundo"
    img = cliente.get(f"/editor/imagem/{d['id']}?limiar=30&suavidade=40")
    assert img.mimetype == "image/png"
    saida = Image.open(io.BytesIO(img.data))
    assert saida.mode == "RGBA" and saida.getpixel((20, 20))[3] == 0


def test_pdf_usa_a_primeira_pagina(cliente):
    d = enviar(cliente, pdf(2), "documento.pdf").get_json()
    assert d["largura"] > 0 and d["nome"] == "documento.pdf"


def test_formato_nao_suportado(cliente):
    r = enviar(cliente, io.BytesIO(b"texto"), "nota.txt")
    assert r.status_code == 400 and "formato não suportado" in r.get_json()["erro"]


def test_imagem_inexistente_e_remover(cliente):
    assert cliente.get("/editor/imagem/naoexiste").status_code == 404
    d = enviar(cliente, png_de(carimbo_ficticio())).get_json()
    assert cliente.post(f"/editor/remover/{d['id']}").get_json() == {"ok": True}
    assert cliente.get(f"/editor/imagem/{d['id']}").status_code == 404


def salvar(cliente, img, nome="carimbo sem fundo", recortar="1"):
    return cliente.post("/editor/salvar", data={"imagem": (png_de(img), "imagem.png"), "nome": nome,
                                                "recortar": recortar}, content_type="multipart/form-data")


def test_salvar_grava_png_transparente_recortado_em_downloads(cliente, downloads):
    img = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    img.paste((30, 60, 170, 255), (100, 100, 150, 120))
    d = salvar(cliente, img).get_json()
    salvo = downloads / "carimbo sem fundo.png"
    assert d["arquivo"] == salvo.name and salvo.exists()
    with Image.open(salvo) as s:
        assert s.mode == "RGBA" and s.size == (50 + 2 * editor.MARGEM_RECORTE, 20 + 2 * editor.MARGEM_RECORTE)
    # segunda vez não sobrescreve; sem recorte mantém o tamanho
    d2 = salvar(cliente, img, nome="carimbo sem fundo.png", recortar="0").get_json()
    assert d2["arquivo"] == "carimbo sem fundo (2).png" and (d2["largura"], d2["altura"]) == (300, 300)


def test_salvar_recusa_nome_vazio_imagem_vazia_e_nao_png(cliente, downloads):
    cheia = Image.new("RGBA", (10, 10), (0, 0, 0, 255))
    assert salvar(cliente, cheia, nome="  ").status_code == 400
    vazia = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    assert "vazia" in salvar(cliente, vazia).get_json()["erro"]
    r = cliente.post("/editor/salvar", data={"imagem": (png_de(Image.new("RGB", (5, 5)), "JPEG"), "x.png"),
                                             "nome": "x"}, content_type="multipart/form-data")
    assert r.status_code == 400
    assert list(downloads.iterdir()) == []


def test_mostrar_so_arquivo_salvo_nesta_sessao(cliente, downloads):
    assert cliente.post("/editor/mostrar", json={"caminho": "/etc/hosts"}).status_code == 404
