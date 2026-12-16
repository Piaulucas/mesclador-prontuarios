"""Arrasto próprio das folhas na tela Mesclar (pointer events no lugar do drag-and-drop nativo)."""


def _codigo(cliente):
    resposta = cliente.get("/static/arrasto.js")
    assert resposta.status_code == 200
    codigo = resposta.get_data(as_text=True)
    resposta.close()
    return codigo


def test_mesclar_usa_o_arrasto_proprio_e_nao_o_nativo(cliente):
    pagina = cliente.get("/mesclar").get_data(as_text=True)
    assert 'src="/static/arrasto.js"' in pagina and "criarArrasto({" in pagina
    assert "ArrastoLogica.mover(itens, de, para)" in pagina
    # nada do drag-and-drop nativo nos cartões nem da barrinha azul antiga
    for trecho in ("c.draggable = true", 'c.addEventListener("drag', 'c.addEventListener("drop"', "alvo-antes", "alvo-depois", "arrastandoId"):
        assert trecho not in pagina, trecho
    assert 'draggable="false"' in pagina   # a miniatura não inicia arrasto de imagem
    # reordenar só pelo arrasto: sem botões de mover
    for acao in ("esquerda", "direita", "mover"):
        assert f'data-acao="{acao}"' not in pagina
    # página levantada e vaga aberta, com reduced-motion respeitado
    for trecho in (".folha-levantada {", "rotate(", ".folha-vaga {", "border: 2px dashed var(--acento)",
                   "background: var(--alvo)", "@media (prefers-reduced-motion: reduce)", "touch-action: manipulation"):
        assert trecho in pagina or trecho in _codigo(cliente), trecho


def test_arquivos_do_computador_continuam_entrando_pelo_tipo_files(cliente):
    pagina = cliente.get("/mesclar").get_data(as_text=True)
    assert '.includes("Files")' in pagina and "ativarEntrada(enviar);" in pagina


def test_logica_pura_separada_do_dom(cliente):
    codigo = _codigo(cliente)
    for trecho in ("function destinoNaGrade(celulas, x, y)", "function estadoDoGesto({ tipo, dx, dy, tempo })",
                   "function velocidadeRolagem(y, altura,", "function mover(lista, de, para)",
                   "raiz.ArrastoLogica = logica", "module.exports = logica"):
        assert trecho in codigo, trecho
    # constantes combinadas: 6 px no mouse, 280 ms no toque, 80 px de borda, 18 px por quadro, 160 ms
    for trecho in ("LIMIAR_MOUSE = 6;", "ESPERA_TOQUE = 280;", "MARGEM_ROLAGEM = 80;", "ROLAGEM_MAXIMA = 18;",
                   "DURACAO = 160;"):
        assert trecho in codigo, trecho
    # destino: célula que contém o ponteiro ou a mais próxima, medida em coordenadas da página
    assert "if (dx === 0 && dy === 0) return i;" in codigo
    assert "r.left + sx" in codigo and "g.x + raiz.scrollX" in codigo
    # toque: deslizar antes da espera é rolagem
    assert 'distancia > TOLERANCIA_TOQUE ? "cancelar" : "esperar"' in codigo


def test_gesto_completo_no_dom(cliente):
    codigo = _codigo(cliente)
    for trecho in (
        '"pointerdown"', "cloneNode(true)", 'pointerEvents: "none"', 'position: "fixed"',
        'g.cartao.style.display = "none"',           # fica montado: a miniatura não recarrega
        "`→ ${n}`", "`Soltar aqui · posição ${n}`",
        "requestAnimationFrame(rolar)", "raiz.scrollBy(0, v)",
        'e.key !== "Escape"', "colocarVaga(atual.origem)",
        "aoSoltar(atual.origem, atual.destino)",
        "(prefers-reduced-motion: reduce)",
    ):
        assert trecho in codigo, trecho
    # toque: bloqueia a rolagem (ouvinte não passivo) e o menu de contexto durante o arrasto
    assert 'raiz.addEventListener("touchmove", aoTocarMover, { passive: false })' in codigo
    assert 'raiz.addEventListener("contextmenu", aoMenu)' in codigo


def test_ouvintes_de_window_sao_as_mesmas_funcoes_no_add_e_no_remove(cliente):
    codigo = _codigo(cliente)
    for evento, funcao in (("pointermove", "aoMover"), ("pointerup", "aoSoltarPonteiro"),
                           ("pointercancel", "aoCancelarPonteiro"), ("keydown", "aoTeclar"),
                           ("contextmenu", "aoMenu")):
        assert f'raiz.addEventListener("{evento}", {funcao})' in codigo, evento
        assert f'raiz.removeEventListener("{evento}", {funcao})' in codigo, evento
        assert codigo.count(f'addEventListener("{evento}"') == 1, evento
    assert 'raiz.removeEventListener("touchmove", aoTocarMover, { passive: false })' in codigo
    assert "https://" not in codigo   # funciona offline
