"""Editor de imagem: fundo branco, ajustes, filtros, geometria, traços, texto, seleção/colagem e histórico."""

import io
import zipfile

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


def test_preparar_reduz_imagem_grande_e_mantem_transparencia():
    grande = Image.new("RGBA", (5000, 1000), (0, 0, 0, 0))
    p = editor.preparar(grande)
    assert p.mode == "RGBA" and max(p.size) == editor.TAM_MAXIMO
    assert p.getpixel((0, 0))[3] == 0
    assert editor.sobre_branco(p).getpixel((0, 0)) == (255, 255, 255)


def test_recortar_sobras_deixa_margem():
    img = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    img.paste((0, 0, 0, 255), (50, 60, 70, 90))
    assert editor.recortar_sobras(img).size == (20 + 2 * editor.MARGEM_RECORTE, 30 + 2 * editor.MARGEM_RECORTE)


def test_arquivo_livre_nao_sobrescreve(tmp_path):
    (tmp_path / "carimbo.png").write_bytes(b"x")
    assert editor.arquivo_livre(tmp_path, "carimbo").name == "carimbo (2).png"


# ---------- passos do histórico ----------

def sessao(img=None):
    return editor.Sessao(editor.preparar(img or carimbo_ficticio()), "carimbo.jpg")


def render(s, passos, pendente=None):
    return s.renderizar(editor.limpar_passos(passos), editor.limpar_passo(pendente) if pendente else None)


def test_passo_fundo_tira_o_papel():
    saida = render(sessao(), [{"tipo": "fundo"}])
    assert saida.getpixel((20, 20))[3] == 0 and saida.getpixel((250, 105))[3] == 255


def test_girar_espelhar_e_recortar_mudam_a_geometria():
    s = sessao()
    assert render(s, [{"tipo": "girar", "graus": 90}]).size == (600, 900)
    assert render(s, [{"tipo": "girar", "graus": 90}, {"tipo": "girar", "graus": -90}]).size == (900, 600)
    assert render(s, [{"tipo": "recortar", "x": 100, "y": 50, "l": 300, "a": 200}]).size == (300, 200)
    # recorte fora da imagem fica dentro dela
    assert render(s, [{"tipo": "recortar", "x": 800, "y": 500, "l": 999, "a": 999}]).size == (100, 100)
    img = Image.new("RGB", (4, 2), "white")
    img.putpixel((0, 0), (255, 0, 0))
    assert render(sessao(img), [{"tipo": "espelhar", "eixo": "h"}]).getpixel((3, 0))[:3] == (255, 0, 0)
    assert render(sessao(img), [{"tipo": "girar", "graus": 90}]).getpixel((1, 0))[:3] == (255, 0, 0)   # horário


def test_endireitar_aumenta_a_imagem_com_cantos_transparentes():
    saida = render(sessao(), [{"tipo": "angulo", "graus": 10}])
    assert saida.width > 900 and saida.height > 600 and saida.getpixel((0, 0))[3] == 0


def test_filtros():
    img = Image.new("RGB", (10, 10), (200, 30, 30))
    r, g, b, _ = render(sessao(img), [{"tipo": "filtro", "nome": "cinza"}]).getpixel((5, 5))
    assert r == g == b
    assert render(sessao(img), [{"tipo": "filtro", "nome": "inverter"}]).getpixel((5, 5))[:3] == (55, 225, 225)
    doc = render(sessao(), [{"tipo": "filtro", "nome": "documento"}])
    assert doc.getpixel((880, 20))[:3] == (255, 255, 255)    # papel na sombra vira branco
    assert doc.getpixel((675, 375))[0] < 60                   # assinatura fica escura
    assert render(sessao(), [{"tipo": "filtro", "nome": "desfocar"}]).size == (900, 600)


def test_borracha_e_restaurar_inclusive_depois_do_fundo():
    s = sessao()
    apagar = {"tipo": "traco", "modo": "apagar", "r": 20, "pontos": [[250, 105]]}
    restaurar = {"tipo": "traco", "modo": "restaurar", "r": 20, "pontos": [[250, 105]]}
    assert render(s, [apagar]).getpixel((250, 105))[3] == 0
    assert render(s, [apagar, restaurar]).getpixel((250, 105))[3] == 255
    # restaurar também traz de volta o papel que o "remover fundo" tirou
    papel = {"tipo": "traco", "modo": "restaurar", "r": 10, "pontos": [[20, 20]]}
    assert render(s, [{"tipo": "fundo"}, papel]).getpixel((20, 20))[3] == 255


def test_borracha_com_cor_cobre_e_restaurar_traz_de_volta():
    s = sessao()
    # o anel azul do carimbo passa em (250, 105); a borracha branca cobre sem deixar transparente
    branca = {"tipo": "traco", "modo": "borracha", "cor": "#ffffff", "r": 20, "pontos": [[250, 105]]}
    assert render(s, [branca]).getpixel((250, 105)) == (255, 255, 255, 255)
    cinza = dict(branca, cor="#f0eee8")
    assert render(s, [cinza]).getpixel((250, 105)) == (240, 238, 232, 255)
    restaurar = {"tipo": "traco", "modo": "restaurar", "r": 20, "pontos": [[250, 105]]}
    assert render(s, [branca, restaurar]).getpixel((250, 105))[:3] == AZUL


def test_colagem_esticada_so_para_um_lado():
    s = sessao()
    # o pedaço 100x50 do canto vira 300x50: só a largura cresce
    passos = [{"tipo": "colar", "origem": {"estado": 0, "x": 0, "y": 0, "l": 100, "a": 50}, "x": 500, "y": 500, "l": 300, "a": 50}]
    assert editor.limpar_passos(passos)[0]["l"] == 300
    saida = render(s, [{"tipo": "apagar_area", "x": 0, "y": 0, "l": 900, "a": 600}] + [dict(passos[0], origem={**passos[0]["origem"]})])
    alfa = saida.getchannel("A")
    assert alfa.getbbox() == (500, 500, 800, 550)


def caixa_de_tinta(img):
    """Retângulo onde há tinta escura (o texto) numa imagem de papel claro."""
    return img.convert("L").point(lambda v: 255 if v < 100 else 0).getbbox()


def test_texto_centralizado_na_caixa_e_estilos():
    s = editor.Sessao(Image.new("RGBA", (800, 300), "white"), "papel.png")
    base = {"tipo": "texto", "texto": "OI", "cor": "#000000", "tamanho": 60, "x": 100, "y": 50}
    esq = caixa_de_tinta(render(s, [dict(base, largura=600)]))
    centro = caixa_de_tinta(render(s, [dict(base, largura=600, alinhar="centro")]))
    direita = caixa_de_tinta(render(s, [dict(base, largura=600, alinhar="direita")]))
    assert esq[0] < 110 and abs((centro[0] + centro[2]) / 2 - 400) < 6 and abs(direita[2] - 700) < 8
    largo = caixa_de_tinta(render(s, [dict(base, negrito=True)]))
    assert largo[2] - largo[0] > esq[2] - esq[0]   # negrito é mais largo
    for fonte in ("times", "courier"):
        assert caixa_de_tinta(render(s, [dict(base, fonte=fonte, italico=True)]))
    assert editor.limpar_passo(dict(base, fonte="comic", alinhar="xpto"))["fonte"] == "arial"


def test_texto_reaberto_editado_ou_apagado():
    s = editor.Sessao(Image.new("RGBA", (800, 300), "white"), "papel.png")
    t = {"tipo": "texto", "texto": "ANTES", "cor": "#000000", "tamanho": 60, "x": 100, "y": 50}
    editado = dict(t, texto="DEPOIS", x=400, substitui=0)
    caixa = caixa_de_tinta(render(s, [t, editado]))
    assert caixa[0] >= 400   # o antigo sumiu, o novo está no lugar novo
    assert caixa_de_tinta(render(s, [t, {"tipo": "ocultar", "alvo": 0}])) is None
    assert caixa_de_tinta(render(s, [t])) is not None   # o cache não guardou a versão escondida
    assert caixa_de_tinta(s.renderizar(editor.limpar_passos([t]), ocultar={0})) is None   # caixa aberta na tela
    assert caixa_de_tinta(render(s, [t])) is not None
    with pytest.raises(ValueError):
        editor.limpar_passos([{"tipo": "ocultar", "alvo": 0}])   # só um texto que veio antes
    with pytest.raises(ValueError):
        editor.limpar_passos([{"tipo": "girar", "graus": 90}, {"tipo": "ocultar", "alvo": 0}])


def test_paginas_fora_da_memoria_continuam_renderizando():
    sessoes = [sessao() for _ in range(editor.SESSOES_EM_MEMORIA + 2)]
    assert sessoes[0]._original is None   # guardada em PNG
    girar = [{"tipo": "girar", "graus": 90}]
    assert render(sessoes[0], girar).size == (600, 900)
    assert sessoes[1]._original is None or sessoes[0]._original is not None
    for x in sessoes:
        x.fechar()


def test_pincel_e_texto():
    s = sessao()
    pincel = {"tipo": "traco", "modo": "pincel", "cor": "#ff0000", "r": 6, "pontos": [[20, 20], [80, 20]]}
    assert render(s, [pincel]).getpixel((50, 20)) == (255, 0, 0, 255)
    texto = {"tipo": "texto", "texto": "TESTE", "cor": "#00ff00", "tamanho": 60, "x": 450, "y": 20}
    verdes = (0, 255, 0) in [c[1][:3] for c in render(s, [texto]).crop((450, 20, 700, 100)).getcolors(100000)]
    assert verdes


def test_selecao_apagar_e_colar_de_um_estado_anterior():
    s = sessao()
    apagar = {"tipo": "apagar_area", "x": 90, "y": 90, "l": 320, "a": 320}
    colar = {"tipo": "colar", "origem": {"estado": 0, "x": 90, "y": 90, "l": 320, "a": 320}, "x": 500, "y": 0, "escala": 0.5}
    saida = render(s, [apagar, colar])
    assert saida.getpixel((250, 105))[3] == 0                       # o carimbo saiu do lugar
    assert saida.getpixel((500 + (250 - 90) // 2, (105 - 90) // 2))[2] > 120   # e foi colado (azul) pela metade


def test_colar_anexo_e_fora_da_imagem_nao_quebra():
    s = sessao()
    s.anexos.append(Image.new("RGBA", (50, 50), (0, 0, 255, 255)))
    saida = render(s, [{"tipo": "colar", "origem": {"anexo": 0}, "x": -25, "y": 580, "escala": 1}])
    assert saida.getpixel((0, 599)) == (0, 0, 255, 255) and saida.size == (900, 600)
    assert render(s, [{"tipo": "colar", "origem": {"anexo": 0}, "x": 5000, "y": 5000}]).size == (900, 600)
    assert render(s, [{"tipo": "colar", "origem": {"anexo": 7}, "x": 0, "y": 0}]).size == (900, 600)


def test_pendente_e_desfazer_usam_o_cache_sem_mudar_o_original():
    s = sessao()
    original = s.original.copy()
    passos = [{"tipo": "girar", "graus": 90}, {"tipo": "fundo"}]
    render(s, passos)
    assert len(s.cache) == 1
    com_pendente = render(s, passos, {"tipo": "melhorar", "brilho": 50})
    assert com_pendente.size == (600, 900) and len(s.cache) == 1   # a prévia não entra no cache
    assert render(s, passos[:1]).size == (600, 900)               # desfazer = um passo a menos
    assert s.original.tobytes() == original.tobytes()


def test_passos_invalidos_sao_recusados():
    for ruim in ({"tipo": "xpto"}, {"tipo": "girar", "graus": 45}, {"tipo": "filtro", "nome": "sepia"},
                 {"tipo": "traco", "modo": "pincel", "pontos": []}, {"tipo": "texto", "texto": "  "},
                 {"tipo": "espelhar", "eixo": "z"}, "texto"):
        with pytest.raises(ValueError):
            editor.limpar_passo(ruim)
    with pytest.raises(ValueError):
        editor.limpar_passos([{"tipo": "colar", "origem": {"estado": 1}}])   # estado ainda não existe
    with pytest.raises(ValueError):
        editor.limpar_passos([{"tipo": "fundo"}] * (editor.MAX_PASSOS + 1))
    p = editor.limpar_passo({"tipo": "traco", "modo": "pincel", "cor": "vermelho", "r": 9999, "pontos": [[1, 2]], "extra": 1})
    assert p["cor"] == "#000000" and p["r"] == 1000 and "extra" not in p


# ---------- tela e rotas ----------

def test_tela_editor_abre_e_aparece_no_menu(cliente):
    html = cliente.get("/editor").get_data(as_text=True)
    assert "<h1>Editor de imagem</h1>" in html
    for id_ in ("tela", "sobre", "desfazer", "refazer", "historico", "tamanho", "cor", "texto", "porTexto",
                "aplicarRecorte", "angulo", "fundoPrevia", "limiar", "suavidade", "pontinhos", "tinta", "brilho",
                "contraste", "saturacao", "nitidez", "escalaColagem", "selApagar", "selCopiar", "selRecortar",
                "selColar", "nome", "formato", "recortarSobras", "salvar"):
        assert f'id="{id_}"' in html, id_
    for f in ("selecao", "borracha", "apagar", "restaurar", "pincel", "texto", "recortar"):
        assert f'data-ferramenta="{f}"' in html, f
    assert 'data-ferramenta="mao"' not in html   # mover a vista agora é Ctrl + arrastar
    for id_ in ("corBorracha", "contaGotas", "tamanhoLimpar", "paginas", "pagAnterior", "pagProxima"):
        assert f'id="{id_}"' in html, id_
    # lateral em caixas que abrem e fecham; só Ferramentas começa aberta
    # layout tipo Pré-visualização: ferramentas na barra de cima, ajustes num painel que abre e fecha,
    # miniaturas das páginas à esquerda e "Salvar…" num painel pequeno
    for id_ in ("verMiniaturas", "miniaturas", "verAjustes", "painelAjustes", "abrirSalvar", "barraSalvar"):
        assert f'id="{id_}"' in html, id_
    for caixa in ("limpar", "girar", "melhorar", "filtros", "historico"):
        assert f'data-caixa="{caixa}"' in html, caixa
    assert html.count('<details class="ficha-cartao caixa"') == 5
    # texto numa caixa por cima da imagem (com alça para arrastar) e lupa do "Escolher cor"
    for id_ in ("caixaTexto", "alcaTexto", "lupa"):
        assert f'id="{id_}"' in html, id_
    assert "Escolher cor" in html and "Pegar\n" not in html and ">Pegar<" not in html and "Abrir…" not in html
    assert html.count('" open>') == 1 and 'data-caixa="limpar" open>' in html
    assert ".zip" in html
    for f in editor.FILTROS:
        assert f'data-filtro="{f}"' in html, f
    assert 'href="/editor" aria-current="page"' in html
    assert 'href="/editor"' in cliente.get("/converter").get_data(as_text=True)


def abrir_imagem(cliente, conteudo=None, nome="carimbo.jpg"):
    conteudo = conteudo or png_de(carimbo_ficticio(), "JPEG")
    return cliente.post("/editor/enviar", data={"arquivo": (conteudo, nome)}, content_type="multipart/form-data")


def test_enviar_e_renderizar_passos(cliente):
    d = abrir_imagem(cliente).get_json()
    assert d["largura"] == 900 and d["sugestao"] == "carimbo editado"
    r = cliente.post("/editor/render", json={"id": d["id"], "passos": [{"tipo": "fundo"}, {"tipo": "girar", "graus": 90}]})
    assert r.mimetype == "image/png"
    saida = Image.open(io.BytesIO(r.data))
    assert saida.size == (600, 900) and saida.getpixel((5, 5))[3] == 0
    r = cliente.post("/editor/render", json={"id": d["id"], "passos": [], "pendente": {"tipo": "angulo", "graus": 5}})
    assert Image.open(io.BytesIO(r.data)).width > 900


def test_render_esconde_o_texto_aberto_na_tela(cliente):
    d = abrir_imagem(cliente, png_de(Image.new("RGB", (400, 200), "white")), "papel.png").get_json()
    t = [{"tipo": "texto", "texto": "OLA", "cor": "#000000", "tamanho": 60, "x": 20, "y": 20}]
    com = Image.open(io.BytesIO(cliente.post("/editor/render", json={"id": d["id"], "passos": t}).data))
    sem = Image.open(io.BytesIO(cliente.post("/editor/render", json={"id": d["id"], "passos": t, "ocultar": [0, 9, "x"]}).data))
    assert caixa_de_tinta(com) and caixa_de_tinta(sem) is None


def test_render_recusa_passo_ruim_e_id_desconhecido(cliente):
    d = abrir_imagem(cliente).get_json()
    assert cliente.post("/editor/render", json={"id": d["id"], "passos": [{"tipo": "xpto"}]}).status_code == 400
    assert cliente.post("/editor/render", json={"id": "naoexiste", "passos": []}).status_code == 404
    assert cliente.post(f"/editor/remover/{d['id']}").get_json() == {"ok": True}
    assert cliente.post("/editor/render", json={"id": d["id"], "passos": []}).status_code == 404


def test_pdf_abre_todas_as_paginas(cliente):
    d = abrir_imagem(cliente, pdf(2), "documento.pdf").get_json()
    assert d["largura"] > 0 and d["nome_arquivo"] == "documento.pdf" and d["sugestao"] == "documento editado"
    assert [p["nome"] for p in d["paginas"]] == ["documento – pág. 1", "documento – pág. 2"]
    assert d["id"] == d["paginas"][0]["id"]


def zip_de(arquivos):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, dados in arquivos:
            z.writestr(nome, dados)
    b.seek(0)
    return b


def test_zip_abre_imagens_e_paginas_de_pdf_em_ordem(cliente):
    conteudo = zip_de([("Paciente/folha10.jpg", png_de(carimbo_ficticio(), "JPEG").getvalue()),
                       ("Paciente/folha2.pdf", pdf(2).getvalue()),
                       ("Paciente/notas.txt", b"ignorado"), ("__MACOSX/._folha2.pdf", b"lixo")])
    d = abrir_imagem(cliente, conteudo, "Paciente.zip").get_json()
    assert [p["nome"] for p in d["paginas"]] == ["folha2 – pág. 1", "folha2 – pág. 2", "folha10"]
    assert d["sugestao"] == "Paciente editado"
    r = cliente.post("/editor/render", json={"id": d["paginas"][2]["id"], "passos": [], "max": 300})
    assert max(Image.open(io.BytesIO(r.data)).size) == 300   # miniatura


def test_zip_vazio_ou_invalido(cliente):
    r = abrir_imagem(cliente, zip_de([("nota.txt", b"x")]), "vazio.zip")
    assert r.status_code == 400 and "nenhum PDF ou imagem" in r.get_json()["erro"]
    r = abrir_imagem(cliente, io.BytesIO(b"nao e zip"), "ruim.zip")
    assert r.status_code == 400 and "zip inválido" in r.get_json()["erro"]


def test_formato_nao_suportado(cliente):
    r = abrir_imagem(cliente, io.BytesIO(b"texto"), "nota.txt")
    assert r.status_code == 400 and "formato não suportado" in r.get_json()["erro"]


def test_anexo_colado_de_fora(cliente):
    d = abrir_imagem(cliente).get_json()
    r = cliente.post(f"/editor/anexo/{d['id']}", data={"arquivo": (png_de(Image.new("RGB", (40, 30), "red")), "colada.png")},
                     content_type="multipart/form-data").get_json()
    assert r == {"anexo": 0, "largura": 40, "altura": 30}
    passos = [{"tipo": "colar", "origem": {"anexo": 0}, "x": 0, "y": 0, "escala": 1}]
    saida = Image.open(io.BytesIO(cliente.post("/editor/render", json={"id": d["id"], "passos": passos}).data))
    assert saida.getpixel((10, 10)) == (255, 0, 0, 255)
    ruim = cliente.post(f"/editor/anexo/{d['id']}", data={"arquivo": (io.BytesIO(b"x"), "x.png")},
                        content_type="multipart/form-data")
    assert ruim.status_code == 400


def salvar(cliente, id_, passos, nome="carimbo editado", formato="png", recortar=True):
    return cliente.post("/editor/salvar", json={"id": id_, "passos": passos, "nome": nome, "formato": formato,
                                                "recortar": recortar})


def test_salvar_png_recortado_e_jpg_sem_sobrescrever(cliente, downloads):
    d = abrir_imagem(cliente).get_json()
    r = salvar(cliente, d["id"], [{"tipo": "fundo"}]).get_json()
    salvo = downloads / "carimbo editado.png"
    assert r["arquivo"] == salvo.name
    with Image.open(salvo) as s:
        assert s.mode == "RGBA" and s.width < 900 and s.getpixel((0, 0))[3] == 0   # sobras recortadas
    r2 = salvar(cliente, d["id"], [{"tipo": "fundo"}], nome="carimbo editado.png", recortar=False).get_json()
    assert r2["arquivo"] == "carimbo editado (2).png" and (r2["largura"], r2["altura"]) == (900, 600)
    r3 = salvar(cliente, d["id"], [{"tipo": "fundo"}], formato="jpg").get_json()
    with Image.open(downloads / r3["arquivo"]) as j:
        assert r3["arquivo"] == "carimbo editado.jpg" and j.format == "JPEG" and j.getpixel((0, 0))[0] > 240


def test_salvar_recusa_nome_vazio_e_imagem_vazia(cliente, downloads):
    d = abrir_imagem(cliente).get_json()
    assert salvar(cliente, d["id"], [], nome="  ").status_code == 400
    tudo = [{"tipo": "apagar_area", "x": 0, "y": 0, "l": 900, "a": 600}]
    assert "vazia" in salvar(cliente, d["id"], tudo).get_json()["erro"]
    assert list(downloads.iterdir()) == []


def test_mostrar_so_arquivo_salvo_nesta_sessao(cliente, downloads):
    assert cliente.post("/editor/mostrar", json={"caminho": "/etc/hosts"}).status_code == 404


def abrir_varias(cliente):
    conteudo = zip_de([("a.jpg", png_de(carimbo_ficticio(), "JPEG").getvalue()),
                       ("b.jpg", png_de(carimbo_ficticio(sombra=False), "JPEG").getvalue())])
    return abrir_imagem(cliente, conteudo, "Paciente.zip").get_json()["paginas"]


def salvar_paginas(cliente, paginas, formato, nome="Paciente editado", recortar=False):
    return cliente.post("/editor/salvar_paginas", json={"paginas": paginas, "nome": nome, "formato": formato,
                                                        "recortar": recortar})


def test_salvar_paginas_em_pdf_e_em_pasta_de_jpgs(cliente, downloads):
    pags = abrir_varias(cliente)
    pedido = [{"id": pags[0]["id"], "passos": [{"tipo": "girar", "graus": 90}]}, {"id": pags[1]["id"], "passos": []}]
    r = salvar_paginas(cliente, pedido, "pdf").get_json()
    assert r["arquivo"] == "Paciente editado.pdf" and r["paginas"] == 2
    from pypdfium2 import PdfDocument
    doc = PdfDocument(str(downloads / r["arquivo"]))
    assert len(doc) == 2 and doc[0].get_size()[0] < doc[0].get_size()[1]   # a 1ª saiu girada
    doc.close()
    assert salvar_paginas(cliente, pedido, "pdf", nome="Paciente editado.pdf").get_json()["arquivo"] == "Paciente editado (2).pdf"

    r = salvar_paginas(cliente, pedido, "jpg").get_json()
    pasta = downloads / "Paciente editado"
    assert r["arquivo"] == pasta.name and sorted(x.name for x in pasta.iterdir()) == ["página 01.jpg", "página 02.jpg"]
    with Image.open(pasta / "página 01.jpg") as j:
        assert j.format == "JPEG" and j.size == (600, 900)
    assert salvar_paginas(cliente, pedido, "jpg").get_json()["arquivo"] == "Paciente editado (2)"
    assert cliente.post("/editor/mostrar", json={"caminho": "/nada"}).status_code == 404


def test_salvar_paginas_recusa_pagina_vazia_nome_vazio_e_id_desconhecido(cliente, downloads):
    pags = abrir_varias(cliente)
    vazia = [{"id": pags[0]["id"], "passos": []},
             {"id": pags[1]["id"], "passos": [{"tipo": "apagar_area", "x": 0, "y": 0, "l": 900, "a": 600}]}]
    r = salvar_paginas(cliente, vazia, "jpg")
    assert r.status_code == 400 and "página 2 ficou vazia" in r.get_json()["erro"]
    assert salvar_paginas(cliente, vazia, "pdf").status_code == 400
    assert salvar_paginas(cliente, vazia[:1], "pdf", nome=" ").status_code == 400
    assert salvar_paginas(cliente, [], "pdf").status_code == 400
    assert salvar_paginas(cliente, [{"id": "naoexiste", "passos": []}], "pdf").status_code == 404
    assert list(downloads.iterdir()) == []


def test_editor_volta_limpo_depois_de_salvar(cliente):
    html = cliente.get("/editor").get_data(as_text=True)
    # depois de salvar, o editor fecha o arquivo e volta à tela de entrada, com o aviso do que foi salvo
    trecho = html[html.index('caminhoSalvo = d.caminho;'):]
    trecho = trecho[:trecho.index("};")]
    assert trecho.index('$("msgSalvo").textContent = msg.textContent;') < trecho.index("fecharArquivo();") \
        < trecho.index('$("avisoSalvo").hidden = false;')
    fechar = html[html.index("function fecharArquivo()"):]
    fechar = fechar[:fechar.index("\n}\n")]
    assert "/editor/remover/" in fechar and "atual = null;" in fechar
    assert '$("entrada").hidden = false;' in fechar and '$("editor").hidden = true;' in fechar
    assert 'classList.remove("editando")' in fechar
    # o aviso fica na tela de entrada, com o "Mostrar no Finder"
    entrada = html[html.index('id="entrada"'):html.index('id="editor"')]
    assert 'id="avisoSalvo"' in entrada and 'id="mostrarSalvo"' in entrada
    # abrir outro arquivo esconde o aviso
    assert '$("avisoSalvo").hidden = true;' in html
