import os
import re


def _int(nome, padrao):
    try:
        return int(os.getenv(nome, padrao))
    except ValueError:
        return int(padrao)


def _float(nome, padrao):
    try:
        return float(os.getenv(nome, padrao))
    except ValueError:
        return float(padrao)


def digitos(n):
    return re.sub(r"\D", "", str(n or ""))


MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = _int("MQTT_PORT", 1883)

NUMEROS_AUTORIZADOS = [
    digitos(n) for n in os.getenv("NUMEROS_AUTORIZADOS", "").split(",") if digitos(n)
]

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://host.docker.internal:11434/v1").rstrip(
    "/"
)
LLM_MODEL = os.getenv("LLM_MODEL", "hermes3:8b")
LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")
LLM_TIMEOUT_S = _int("LLM_TIMEOUT_S", 90)
LLM_MAX_PASSOS = _int("LLM_MAX_PASSOS", 5)

HA_URL = os.getenv("HA_URL", "http://homeassistant:8123").rstrip("/")
HA_TOKEN = os.getenv("HA_TOKEN", "")

DATA_DIR = os.getenv("DATA_DIR", "/data")
DB_PATH = os.path.join(DATA_DIR, "agente.db")
AUDIT_PATH = os.path.join(DATA_DIR, "auditoria.jsonl")

# Segurança / limites
LIMITE_MSGS_POR_MIN = _int("LIMITE_MSGS_POR_MIN", 6)
CONFIRMACAO_TTL_S = _int("CONFIRMACAO_TTL_S", 60)
BOMBA_MAX_MIN = _float("BOMBA_MAX_MIN", 10)
MAX_CHARS_MSG = _int("MAX_CHARS_MSG", 500)
MAX_ALERTAS_POR_USUARIO = _int("MAX_ALERTAS_POR_USUARIO", 10)

# Operação
RESUMO_HORA = os.getenv("RESUMO_HORA", "18:00")
SENSOR_OBSOLETO_S = _int("SENSOR_OBSOLETO_S", 60)
ANOMALIA_COOLDOWN_MIN = _int("ANOMALIA_COOLDOWN_MIN", 30)
RETENCAO_DIAS = _int("RETENCAO_DIAS", 14)
