import threading
import time
from collections import defaultdict, deque

import config
from devices import normalizar

PALAVRAS_SIM = {"sim", "s", "confirmo", "confirmar", "confirma", "pode"}
PALAVRAS_NAO = {"nao", "n", "cancela", "cancelar", "cancele"}


def chave_numero(n):
    """Tolera o '9' extra de números brasileiros (55 + DDD + 8 últimos dígitos)."""
    d = config.digitos(n)
    return d[:4] + d[-8:] if d.startswith("55") and len(d) >= 12 else d


class Seguranca:
    def __init__(self):
        self._autorizados = {chave_numero(n) for n in config.NUMEROS_AUTORIZADOS}
        self._janela = defaultdict(deque)
        self._avisou = {}
        self._pendentes = {}
        self._lock = threading.Lock()

    # allowlist de números
    def autorizado(self, numero):
        return chave_numero(numero) in self._autorizados

    # limite de mensagens por minuto
    def rate_ok(self, usuario):
        """'ok' | 'aviso' (bloqueou agora, avise) | 'silencio' (já avisado)."""
        agora = time.time()
        with self._lock:
            q = self._janela[usuario]
            while q and agora - q[0] > 60:
                q.popleft()
            if len(q) < config.LIMITE_MSGS_POR_MIN:
                q.append(agora)
                self._avisou.pop(usuario, None)
                return "ok"
            if not self._avisou.get(usuario):
                self._avisou[usuario] = True
                return "aviso"
            return "silencio"

    # confirmação de ações sensíveis (decidida FORA do LLM)
    def criar_pendente(self, usuario, dispositivo, acao, duracao_min):
        with self._lock:
            self._pendentes[usuario] = {
                "dispositivo": dispositivo,
                "acao": acao,
                "duracao_min": duracao_min,
                "expira": time.time() + config.CONFIRMACAO_TTL_S,
            }

    def tem_pendente(self, usuario):
        with self._lock:
            p = self._pendentes.get(usuario)
            if p and p["expira"] < time.time():
                del self._pendentes[usuario]
                return False
            return p is not None

    def consumir_pendente(self, usuario):
        with self._lock:
            p = self._pendentes.pop(usuario, None)
        if p and p["expira"] >= time.time():
            return p
        return None

    @staticmethod
    def eh_sim(texto):
        return normalizar(texto) in PALAVRAS_SIM

    @staticmethod
    def eh_nao(texto):
        return normalizar(texto) in PALAVRAS_NAO
