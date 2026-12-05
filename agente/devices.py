import re
import unicodedata

import config


def normalizar(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip()


SENSORES = {
    "temperatura": {
        "rotulo": "Temperatura",
        "unidade": "°C",
        "topic": "casa/sensor/temperatura",
        "entity": "sensor.temperatura_casa",
        "faixa": (-10.0, 60.0),
        "limiar_tendencia": 0.3,
        "anomalia_min_abs": 2.0,
        "apelidos": ["temperatura", "temp", "calor", "quente", "frio", "graus"],
    },
    "umidade": {
        "rotulo": "Umidade",
        "unidade": "%",
        "topic": "casa/sensor/umidade",
        "entity": "sensor.umidade_casa",
        "faixa": (0.0, 100.0),
        "limiar_tendencia": 1.0,
        "anomalia_min_abs": 8.0,
        "apelidos": ["umidade", "humidade", "umido", "seco"],
    },
}

DISPOSITIVOS = {
    "ventilador": {
        "rotulo": "Ventilador",
        "sensivel": False,
        "max_min": None,
        "entity": "switch.ventilador",
        "topic_set": "casa/dispositivo/ventilador/set",
        "topic_state": "casa/dispositivo/ventilador/state",
        "apelidos": ["ventilador", "fan", "ventoinha", "climatizador"],
    },
    "lampada": {
        "rotulo": "Lâmpada",
        "sensivel": False,
        "max_min": None,
        "entity": "switch.lampada",
        "topic_set": "casa/dispositivo/lampada/set",
        "topic_state": "casa/dispositivo/lampada/state",
        "apelidos": ["lampada", "luz", "luzes", "iluminacao"],
    },
    "bomba": {
        "rotulo": "Bomba d'água",
        "sensivel": True,  # exige confirmação para LIGAR
        "max_min": config.BOMBA_MAX_MIN,  # tempo máximo de acionamento
        "entity": "switch.bomba",
        "topic_set": "casa/dispositivo/bomba/set",
        "topic_state": "casa/dispositivo/bomba/state",
        "apelidos": ["bomba", "bomba dagua", "bomba d agua", "agua", "irrigacao"],
    },
}

TOPICOS_ENTRADA_SENSOR = {v["topic"]: k for k, v in SENSORES.items()}
TOPICOS_ENTRADA_ESTADO = {v["topic_state"]: k for k, v in DISPOSITIVOS.items()}
TOPICOS_PUBLICAVEIS = {v["topic_set"] for v in DISPOSITIVOS.values()} | {"bot/saida"}


def _resolver(nome, registro):
    n = normalizar(nome)
    if not n:
        return None
    if n in registro:
        return n
    for chave, info in registro.items():
        for ap in info["apelidos"]:
            if n == ap or ap in n.split() or (" " in ap and ap in n):
                return chave
    return None


def resolver_dispositivo(nome):
    return _resolver(nome, DISPOSITIVOS)


def resolver_sensor(nome):
    return _resolver(nome, SENSORES)


def resolver_sensores(nome):
    """'todos'/'tudo' -> ambos; senão um só (ou lista vazia)."""
    if normalizar(nome) in ("", "todos", "tudo", "ambos", "all"):
        return list(SENSORES)
    s = resolver_sensor(nome)
    return [s] if s else []


ACOES_ON = {
    "on",
    "ligar",
    "liga",
    "ligue",
    "ligado",
    "ativar",
    "ativa",
    "acender",
    "acende",
    "1",
    "true",
}
ACOES_OFF = {
    "off",
    "desligar",
    "desliga",
    "desligue",
    "desligado",
    "desativar",
    "desativa",
    "apagar",
    "apaga",
    "0",
    "false",
}


def normalizar_acao(acao):
    a = normalizar(acao)
    if a in ACOES_ON:
        return "ON"
    if a in ACOES_OFF:
        return "OFF"
    return None


def normalizar_condicao(c):
    c = normalizar(c)
    if c in {
        ">",
        "acima",
        "maior",
        "passar",
        "passa",
        "acima de",
        "maior que",
        "above",
        "gt",
        "subir",
        "sobe",
    }:
        return ">"
    if c in {
        "<",
        "abaixo",
        "menor",
        "cair",
        "cai",
        "abaixo de",
        "menor que",
        "below",
        "lt",
        "descer",
    }:
        return "<"
    return None
