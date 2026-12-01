// Calculadora de horas: balão no canto de todas as telas. O cálculo é feito no servidor
// (/calculadora/), o mesmo que os testes conferem; os campos ficam lembrados entre as telas.
(() => {
  const q = id => document.getElementById(id);
  const balao = q("calcBalao"), pilula = q("calcPilula");
  if (!balao) return;
  const campos = {inicio_hora: q("calcInicioHora"), inicio_data: q("calcInicioData"),
                  fim_hora: q("calcFimHora"), fim_data: q("calcFimData")};
  const resultado = q("calcResultado"), total = q("calcTotal"), detalhe = q("calcDetalhe");
  const botaoCopiar = q("calcCopiar");
  let hhmm = "", pedido = 0, espera;

  function lembrar(chave) { try { return localStorage.getItem(chave); } catch (erro) { return null; } }
  function guardar(chave, valor) { try { localStorage.setItem(chave, valor); } catch (erro) { /* sem armazenamento */ } }
  const dataHora = iso => `${iso.slice(8, 10)}/${iso.slice(5, 7)} ${iso.slice(11, 16)}`;

  function mostrar(estado, principal, texto) {
    resultado.className = "calc-resultado " + estado;
    total.textContent = principal; detalhe.textContent = texto;
    botaoCopiar.disabled = estado !== "ok";
  }

  async function calcular() {
    const corpo = {};
    for (const [nome, campo] of Object.entries(campos)) corpo[nome] = campo.value;
    guardar("calcCampos", JSON.stringify(corpo));
    if (!corpo.inicio_hora || !corpo.fim_hora) { hhmm = ""; mostrar("vazio", "—", "Preencha início e fim."); return; }
    const meu = ++pedido;
    try {
      const resposta = await fetch("/calculadora/", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(corpo)});
      const dados = await resposta.json();
      if (meu !== pedido) return;  // chegou a resposta de um cálculo antigo
      if (!resposta.ok) { hhmm = ""; mostrar("erro", "—", dados.erro || "Não foi possível calcular."); return; }
      hhmm = dados.hhmm;
      const partes = [`${dados.hhmm} · ${String(dados.decimal).replace(".", ",")} h`];
      if (dados.texto !== dados.curto) partes.unshift(dados.texto.split(" (")[0]);
      if (dados.inicio) partes.push(`${dataHora(dados.inicio)} → ${dataHora(dados.fim)}`);
      else if (dados.virou_dia) partes.push("passou da meia-noite");
      mostrar("ok", dados.curto, partes.join(" · "));
    } catch (erro) { if (meu === pedido) mostrar("erro", "—", "O app não respondeu."); }
  }

  function abrir(sim, focar = true) {
    balao.hidden = !sim; pilula.hidden = sim;
    pilula.setAttribute("aria-expanded", String(sim));
    guardar("calcAberta", sim ? "sim" : "nao");
    if (focar) (sim ? campos.inicio_hora : pilula).focus();
  }

  try {
    const salvos = JSON.parse(lembrar("calcCampos")) || {};
    for (const [nome, campo] of Object.entries(campos)) if (salvos[nome]) campo.value = salvos[nome];
  } catch (erro) { /* campos lembrados inválidos: começa vazio */ }
  for (const campo of Object.values(campos)) campo.addEventListener("input", () => {
    clearTimeout(espera); espera = setTimeout(calcular, 150);
  });
  q("calcForm").addEventListener("submit", evento => { evento.preventDefault(); calcular(); });
  q("calcLimpar").addEventListener("click", () => {
    for (const campo of Object.values(campos)) campo.value = "";
    calcular(); campos.inicio_hora.focus();
  });
  botaoCopiar.addEventListener("click", async () => {
    if (!hhmm) return;
    try { await navigator.clipboard.writeText(hhmm); botaoCopiar.textContent = "Copiado"; }
    catch (erro) { botaoCopiar.textContent = "Não copiou"; }
    setTimeout(() => { botaoCopiar.textContent = "Copiar HH:MM"; }, 1500);
  });
  q("calcFechar").addEventListener("click", () => abrir(false));
  pilula.addEventListener("click", () => abrir(true));
  balao.addEventListener("keydown", evento => { if (evento.key === "Escape") abrir(false); });

  abrir(lembrar("calcAberta") === "sim", false);
  calcular();
})();
