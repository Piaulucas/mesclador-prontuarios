"""Calculadora de horas do balão no canto (substitui o antigo painel de tarefas)."""

import pytest

from mesclador import calculadora


def test_balao_substitui_o_painel_de_tarefas_em_todas_as_telas(cliente):
    for rota in ("/", "/painel/", "/mesclar", "/converter", "/editor", "/pendencias/", "/horas/"):
        html = cliente.get(rota).get_data(as_text=True)
        assert 'id="calcBalao"' in html and 'id="calcPilula"' in html, rota
        for campo in ('id="calcInicioHora" type="time"', 'id="calcInicioData" type="date"',
                      'id="calcFimHora" type="time"', 'id="calcFimData" type="date"'):
            assert campo in html, campo
        assert 'src="/static/calculadora.js"' in html
        assert "calc-dica" not in html and "Preencha início e fim" not in html  # sem legenda explicativa
        assert "tarefasPainel" not in html and "tarefas.js" not in html
    assert cliente.get("/static/tarefas.js").status_code == 404
    assert cliente.get("/tarefas/janela").status_code == 404
    codigo = cliente.get("/static/calculadora.js").get_data(as_text=True)
    for trecho in ('fetch("/calculadora/"', '"calcCampos"', '"calcAberta"', "navigator.clipboard.writeText(hhmm)",
                   'evento.key === "Escape"', "meu !== pedido"):
        assert trecho in codigo, trecho
    assert "https://" not in codigo


@pytest.mark.parametrize("inicio, fim, hhmm, virou", [
    ("08:00", "12:30", "04:30", False),
    ("22:00", "06:00", "08:00", True),   # virada do dia só com horários
    ("23:50", "00:10", "00:20", True),
    ("10:00", "10:00", "00:00", False),
    ("0730", "9h15", "01:45", False),    # formatos digitados à mão
])
def test_so_horarios_calcula_diferenca_curta(inicio, fim, hhmm, virou):
    r = calculadora.calcular(inicio, fim)
    assert (r["hhmm"], r["virou_dia"], r["inicio"]) == (hhmm, virou, None)


def test_com_datas_passa_de_24h_e_vira_varios_dias():
    r = calculadora.calcular("22:15", "06:45", "2026-11-28", "2026-11-30")
    assert r["hhmm"] == "32:30" and r["minutos"] == 32 * 60 + 30 and r["decimal"] == 32.5
    assert r["texto"] == "1 dia 8h 30min (32h 30min)" and r["curto"] == "32h 30min"
    assert r["dias"] == 2 and r["virou_dia"] is False
    assert (r["inicio"], r["fim"]) == ("2026-11-28T22:15", "2026-11-30T06:45")
    assert calculadora.calcular("08:00", "08:00", "01/11/2026", "04/11/2026")["texto"] == "3 dias 0h 00min (72h 00min)"
    # virada de mês e de ano
    assert calculadora.calcular("20:00", "02:00", "2026-12-31", "2027-01-01")["hhmm"] == "06:00"


def test_uma_data_so_vale_para_as_duas_pontas():
    r = calculadora.calcular("22:00", "03:00", "2026-11-30")
    assert (r["inicio"], r["fim"], r["virou_dia"]) == ("2026-11-30T22:00", "2026-12-01T03:00", True)
    r = calculadora.calcular("22:00", "03:00", fim_data="2026-12-01")
    assert (r["inicio"], r["fim"]) == ("2026-11-30T22:00", "2026-12-01T03:00")


@pytest.mark.parametrize("args, trecho", [
    (("", "10:00"), "horário de início"),
    (("10:00", "25:00"), "Horário de fim inválido"),
    (("10:00", "abc"), "Horário de fim inválido"),
    (("10:00", "09:00", "2026-11-02", "2026-11-01"), "fim está antes do início"),
    (("10:00", "11:00", "31/02/2026"), "Data de início inválida"),
])
def test_entradas_invalidas(args, trecho):
    with pytest.raises(calculadora.ErroCalculo, match=trecho):
        calculadora.calcular(*args)


def test_rota_da_calculadora(cliente):
    r = cliente.post("/calculadora/", json={"inicio_hora": "19:30", "fim_hora": "07:00",
                                             "inicio_data": "2026-11-01", "fim_data": "2026-11-03"})
    assert r.status_code == 200 and r.get_json()["hhmm"] == "35:30"
    r = cliente.post("/calculadora/", json={"inicio_hora": "19:30", "fim_hora": ""})
    assert r.status_code == 400 and "fim" in r.get_json()["erro"]
    assert cliente.post("/calculadora/", data="x").status_code == 400
