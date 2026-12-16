// Arrasto próprio para reordenar cartões numa grade (tela Mesclar prontuário), com mouse e toque.
// Sem o drag-and-drop nativo do HTML5: arrastar ARQUIVOS do computador para a tela continua com ele (base.html).
//
// Parte pura (sem DOM, testada em tests/test_arrasto.py):
//   ArrastoLogica.destinoNaGrade(celulas, x, y)   índice da célula sob o ponto ou, fora delas, da mais próxima
//   ArrastoLogica.estadoDoGesto(gesto)            "esperar" | "arrastar" | "cancelar"
//   ArrastoLogica.velocidadeRolagem(y, altura)    px por quadro (negativo sobe, positivo desce, 0 parado)
//   ArrastoLogica.mover(lista, de, para)          nova lista com o item de "de" no índice "para"
//
// Parte do DOM:
//   criarArrasto({ grade, seletor, aoSoltar(de, para) }) liga o arrasto aos cartões que casam com o seletor.
(function (raiz) {
  const LIMIAR_MOUSE = 6;      // px até o clique virar arrasto
  const ESPERA_TOQUE = 280;    // ms segurando parado antes de levantar a página no toque
  const TOLERANCIA_TOQUE = 10; // px que o dedo pode tremer durante a espera; acima disso é rolagem
  const MARGEM_ROLAGEM = 80;   // px da borda da janela onde a rolagem automática começa
  const ROLAGEM_MAXIMA = 18;   // px por quadro, colado na borda
  const DURACAO = 160;         // ms das animações

  // celulas: [{left, top, right, bottom}] em coordenadas da página; x, y também da página
  function destinoNaGrade(celulas, x, y) {
    if (!celulas.length) return 0;
    let melhor = 0, menor = Infinity;
    for (let i = 0; i < celulas.length; i++) {
      const c = celulas[i];
      const dx = x < c.left ? c.left - x : x > c.right ? x - c.right : 0;
      const dy = y < c.top ? c.top - y : y > c.bottom ? y - c.bottom : 0;
      if (dx === 0 && dy === 0) return i;   // dentro da célula
      const d = dx * dx + dy * dy;
      if (d < menor) { menor = d; melhor = i; }
    }
    return melhor;
  }

  // gesto: {tipo: "mouse"|"touch"|"pen", dx, dy, tempo} desde o pointerdown
  function estadoDoGesto({ tipo, dx, dy, tempo }) {
    const distancia = Math.hypot(dx, dy);
    if (tipo === "touch") {
      if (tempo < ESPERA_TOQUE) return distancia > TOLERANCIA_TOQUE ? "cancelar" : "esperar";
      return "arrastar";
    }
    return distancia >= LIMIAR_MOUSE ? "arrastar" : "esperar";
  }

  // mais rápida quanto mais perto da borda; y e altura em coordenadas da janela
  function velocidadeRolagem(y, altura, margem = MARGEM_ROLAGEM, maxima = ROLAGEM_MAXIMA) {
    const forca = distancia => Math.ceil(maxima * Math.min(1, (margem - Math.max(0, distancia)) / margem));
    if (y < margem) return -forca(y);
    if (y > altura - margem) return forca(altura - y);
    return 0;
  }

  function mover(lista, de, para) {
    const nova = lista.slice();
    const [item] = nova.splice(de, 1);
    nova.splice(Math.max(0, Math.min(para, nova.length)), 0, item);
    return nova;
  }

  const logica = { destinoNaGrade, estadoDoGesto, velocidadeRolagem, mover,
                   LIMIAR_MOUSE, ESPERA_TOQUE, MARGEM_ROLAGEM, ROLAGEM_MAXIMA, DURACAO };

  function criarArrasto({ grade, seletor, aoSoltar }) {
    const semMovimento = () => raiz.matchMedia && raiz.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let g = null;   // gesto em andamento: {id, tipo, x0, y0, t0, cartao, origem, ativo, ...}

    const cartoes = () => [...grade.querySelectorAll(seletor)];

    grade.addEventListener("pointerdown", e => {
      if (g || !e.isPrimary || (e.pointerType === "mouse" && e.button !== 0)) return;
      const cartao = e.target.closest(seletor);
      if (!cartao || !grade.contains(cartao)) return;
      const lista = cartoes();
      if (lista.length < 2) return;
      g = { id: e.pointerId, tipo: e.pointerType, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY,
            t0: performance.now(), cartao, origem: lista.indexOf(cartao), ativo: false };
      if (g.tipo === "touch") g.timer = setTimeout(() => avaliar(), ESPERA_TOQUE);
      ligar();
    });
    // nada de arrasto nativo de imagem/cartão: ele roubaria o gesto
    grade.addEventListener("dragstart", e => { if (e.target.closest && e.target.closest(seletor)) e.preventDefault(); });

    // ---------- ouvintes de window: as mesmas funções no add e no remove ----------
    function ligar() {
      raiz.addEventListener("pointermove", aoMover);
      raiz.addEventListener("pointerup", aoSoltarPonteiro);
      raiz.addEventListener("pointercancel", aoCancelarPonteiro);
      raiz.addEventListener("keydown", aoTeclar);
      raiz.addEventListener("touchmove", aoTocarMover, { passive: false });
      raiz.addEventListener("contextmenu", aoMenu);
    }
    function desligar() {
      raiz.removeEventListener("pointermove", aoMover);
      raiz.removeEventListener("pointerup", aoSoltarPonteiro);
      raiz.removeEventListener("pointercancel", aoCancelarPonteiro);
      raiz.removeEventListener("keydown", aoTeclar);
      raiz.removeEventListener("touchmove", aoTocarMover, { passive: false });
      raiz.removeEventListener("contextmenu", aoMenu);
    }
    function aoMover(e) {
      if (!g || e.pointerId !== g.id) return;
      g.x = e.clientX; g.y = e.clientY;
      if (g.ativo) { e.preventDefault(); posicionarCopia(); atualizarDestino(); }
      else avaliar();
    }
    function aoSoltarPonteiro(e) {
      if (!g || e.pointerId !== g.id) return;
      if (g.ativo) concluir(true); else encerrar();
    }
    function aoCancelarPonteiro(e) {
      if (!g || e.pointerId !== g.id) return;
      if (g.ativo) concluir(false); else encerrar();
    }
    function aoTeclar(e) {
      if (e.key !== "Escape" || !g) return;
      e.preventDefault(); e.stopPropagation();
      if (g.ativo) concluir(false); else encerrar();
    }
    function aoTocarMover(e) { if (g && g.ativo) e.preventDefault(); }   // sem rolar a página com o dedo
    function aoMenu(e) { if (g && (g.tipo === "touch" || g.ativo)) e.preventDefault(); }

    function avaliar() {
      if (!g || g.ativo) return;
      const estado = estadoDoGesto({ tipo: g.tipo, dx: g.x - g.x0, dy: g.y - g.y0, tempo: performance.now() - g.t0 });
      if (estado === "cancelar") encerrar();
      else if (estado === "arrastar") levantar();
    }

    // ---------- começo: mede as células, cria a cópia e abre a vaga ----------
    function levantar() {
      const lista = cartoes();
      const sx = raiz.scrollX, sy = raiz.scrollY;
      g.celulas = lista.map(c => {
        const r = c.getBoundingClientRect();
        return { left: r.left + sx, top: r.top + sy, right: r.right + sx, bottom: r.bottom + sy };
      });
      const r = g.cartao.getBoundingClientRect();
      g.dx = g.x0 - r.left; g.dy = g.y0 - r.top;   // onde o ponteiro pegou o cartão
      g.largura = r.width; g.altura = r.height;

      const copia = g.cartao.cloneNode(true);
      copia.classList.add("folha-levantada");
      copia.removeAttribute("id");
      copia.setAttribute("aria-hidden", "true");
      Object.assign(copia.style, { position: "fixed", left: "0", top: "0", width: r.width + "px",
                                   height: r.height + "px", margin: "0", pointerEvents: "none", zIndex: "1000" });
      document.body.appendChild(copia);
      g.copia = copia;
      g.numero = copia.querySelector(".folha-num");

      const vaga = document.createElement("div");
      vaga.className = "folha-vaga";
      vaga.setAttribute("aria-hidden", "true");
      vaga.style.height = r.height + "px";
      g.cartao.before(vaga);
      g.cartao.style.display = "none";   // continua montado: a miniatura não recarrega
      g.vaga = vaga;
      g.destino = g.origem;
      g.ativo = true;
      clearTimeout(g.timer);
      document.documentElement.classList.add("arrastando-folha");
      try { document.getSelection().removeAllRanges(); } catch (_) {}
      marcarDestino();
      posicionarCopia();
      g.quadro = requestAnimationFrame(rolar);
    }

    function posicionarCopia() {
      g.copia.style.transform = `translate(${g.x - g.dx}px, ${g.y - g.dy}px)` +
        (semMovimento() ? "" : " scale(1.05) rotate(2.5deg)");
    }

    function marcarDestino() {
      const n = g.destino + 1;
      if (g.numero) g.numero.textContent = `→ ${n}`;
      g.vaga.textContent = `Soltar aqui · posição ${n}`;
    }

    function atualizarDestino() {
      const destino = destinoNaGrade(g.celulas, g.x + raiz.scrollX, g.y + raiz.scrollY);
      if (destino === g.destino) return;
      colocarVaga(destino);
    }

    // põe a vaga no índice "destino" entre os outros cartões, e os outros deslizam (FLIP)
    function colocarVaga(destino) {
      const outros = cartoes().filter(c => c !== g.cartao);
      const antes = new Map(outros.map(c => [c, c.getBoundingClientRect()]));
      if (destino < outros.length) outros[destino].before(g.vaga);
      else outros[outros.length - 1].after(g.vaga);
      g.destino = destino;
      marcarDestino();
      if (semMovimento()) return;
      outros.forEach(c => {
        const a = antes.get(c), d = c.getBoundingClientRect();
        const x = a.left - d.left, y = a.top - d.top;
        if (!x && !y) return;
        c.style.transition = "none";
        c.style.transform = `translate(${x}px, ${y}px)`;
        c.getBoundingClientRect();   // força o navegador a aplicar o ponto de partida
        c.style.transition = `transform ${DURACAO}ms ease`;
        c.style.transform = "";
      });
    }

    // rolagem automática perto do topo ou do fim da janela
    function rolar() {
      if (!g || !g.ativo) return;
      const v = velocidadeRolagem(g.y, raiz.innerHeight);
      if (v) {
        const antes = raiz.scrollY;
        raiz.scrollBy(0, v);
        if (raiz.scrollY !== antes) atualizarDestino();
      }
      g.quadro = requestAnimationFrame(rolar);
    }

    // ---------- fim: a cópia desce até a vaga (ou volta, no Esc) ----------
    function concluir(aplicar) {
      const atual = g;
      cancelAnimationFrame(atual.quadro);
      desligar();
      if (!aplicar && atual.destino !== atual.origem) colocarVaga(atual.origem);
      if (atual.tipo !== "touch") engolirClique();
      const alvo = atual.vaga.getBoundingClientRect();
      const terminar = () => {
        atual.copia.remove();
        atual.vaga.remove();
        atual.cartao.style.display = "";
        document.documentElement.classList.remove("arrastando-folha");
        grade.querySelectorAll(seletor).forEach(c => { c.style.transition = ""; c.style.transform = ""; });
        g = null;
        if (aplicar && atual.destino !== atual.origem) aoSoltar(atual.origem, atual.destino);
      };
      if (semMovimento()) { terminar(); return; }
      atual.copia.style.transition = `transform ${DURACAO}ms ease`;
      atual.copia.style.transform = `translate(${alvo.left}px, ${alvo.top}px)`;
      g = { ...atual, ativo: false, finalizando: true };   // ignora novos gestos até assentar
      setTimeout(terminar, DURACAO);
    }

    function encerrar() {   // gesto que não virou arrasto
      if (g) clearTimeout(g.timer);
      desligar();
      g = null;
    }

    // depois de arrastar com o mouse, o clique que o navegador dispara ao soltar não abre nada
    function engolirClique() {
      const engolir = e => { e.stopPropagation(); e.preventDefault(); };
      raiz.addEventListener("click", engolir, true);
      setTimeout(() => raiz.removeEventListener("click", engolir, true), 0);
    }

    return { ativo: () => !!(g && g.ativo) };
  }

  raiz.ArrastoLogica = logica;
  raiz.criarArrasto = criarArrasto;
  if (typeof module !== "undefined" && module.exports) module.exports = logica;
})(typeof window !== "undefined" ? window : globalThis);
