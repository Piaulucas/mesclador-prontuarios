"""Calculadora de horas do balão no canto da tela (/calculadora).

Dois jeitos de preencher:
- só os horários: a diferença é curta; se o fim for menor que o início, virou o dia
  (22:00 → 06:00 dá 8h);
- com as datas: a diferença pode passar de 24h e atravessar vários dias. Se só uma das
  datas vier preenchida, a outra é a mesma data (com a virada do dia, se o fim for menor).
"""

from datetime import date, datetime, time, timedelta

from flask import Blueprint, jsonify, request


class ErroCalculo(ValueError):
    """Entrada que a calculadora não consegue interpretar."""


def _ler_hora(valor, rotulo):
    texto = str(valor or "").strip()
    if not texto:
        raise ErroCalculo(f"Preencha o horário de {rotulo}.")
    texto = texto.replace("h", ":").replace("H", ":").rstrip(":")
    if ":" not in texto and texto.isdigit() and len(texto) in (3, 4):
        texto = f"{texto[:-2]}:{texto[-2:]}"  # 2230 → 22:30
    partes = texto.split(":")
    try:
        numeros = [int(p) for p in partes]
        if len(numeros) == 1:
            numeros.append(0)
        if len(numeros) == 2:
            numeros.append(0)
        if len(numeros) != 3:
            raise ValueError
        return time(*numeros)
    except (ValueError, TypeError):
        raise ErroCalculo(f"Horário de {rotulo} inválido: use HH:MM.") from None


def _ler_data(valor, rotulo):
    texto = str(valor or "").strip()
    if not texto:
        return None
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            pass
    raise ErroCalculo(f"Data de {rotulo} inválida: use DD/MM/AAAA.")


def formatar(segundos):
    """Duração em texto: 8h 05min, 1 dia 2h 00min (32h 00min)."""
    minutos = segundos // 60
    horas, resto = divmod(minutos, 60)
    curto = f"{horas}h {resto:02d}min"
    if horas < 24:
        return curto
    dias, horas_dia = divmod(horas, 24)
    return f"{dias} {'dia' if dias == 1 else 'dias'} {horas_dia}h {resto:02d}min ({curto})"


def calcular(inicio_hora, fim_hora, inicio_data=None, fim_data=None):
    """Diferença entre início e fim. Devolve um dicionário com o detalhamento."""
    hora_inicio, hora_fim = _ler_hora(inicio_hora, "início"), _ler_hora(fim_hora, "fim")
    data_inicio, data_fim = _ler_data(inicio_data, "início"), _ler_data(fim_data, "fim")
    com_datas = data_inicio is not None and data_fim is not None
    base = data_inicio or data_fim or date(2000, 1, 1)
    inicio = datetime.combine(data_inicio or base, hora_inicio)
    fim = datetime.combine(data_fim or base, hora_fim)
    virou_dia = False
    if fim < inicio:
        if com_datas:
            raise ErroCalculo("O fim está antes do início. Confira as datas.")
        # sem as duas datas, fim menor que o início quer dizer que passou da meia-noite
        if data_fim is not None and data_inicio is None:
            inicio -= timedelta(days=1)
        else:
            fim += timedelta(days=1)
        virou_dia = True
    segundos = int((fim - inicio).total_seconds())
    minutos = segundos // 60
    return {
        "segundos": segundos,
        "minutos": minutos,
        "hhmm": f"{minutos // 60:02d}:{minutos % 60:02d}",
        "decimal": round(segundos / 3600, 2),
        "texto": formatar(segundos),
        "curto": f"{minutos // 60}h {minutos % 60:02d}min",
        "virou_dia": virou_dia,
        "dias": (fim.date() - inicio.date()).days,
        "inicio": inicio.isoformat(timespec="minutes") if (data_inicio or data_fim) else None,
        "fim": fim.isoformat(timespec="minutes") if (data_inicio or data_fim) else None,
    }


def criar_blueprint():
    bp = Blueprint("calculadora", __name__, url_prefix="/calculadora")

    @bp.post("/")
    def calcular_rota():
        dados = request.get_json(silent=True)
        if not isinstance(dados, dict):
            return jsonify(erro="Envie os horários."), 400
        try:
            return jsonify(calcular(dados.get("inicio_hora"), dados.get("fim_hora"),
                                    dados.get("inicio_data"), dados.get("fim_data")))
        except ErroCalculo as erro:
            return jsonify(erro=str(erro)), 400

    return bp
