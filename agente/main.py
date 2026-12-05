import threading
import time

import audit
import config
import devices
import fallback
from bus import Bus
from ha import HA
from jobs import Jobs
from llm import ClienteLLM, LLMIndisponivel
from security import Seguranca
from store import Store
from tools import Ferramentas

MEMORIA_TURNOS = 6  # mensagens lembradas por usuário
MEMORIA_TTL_S = 15 * 60

memoria = {}


def lembrar(usuario, role, content):
    h = memoria.setdefault(usuario, [])
    h.append((time.time(), role, content))
    del h[:-MEMORIA_TURNOS]


def historico(usuario):
    agora = time.time()
    return [
        {"role": r, "content": c}
        for ts, r, c in memoria.get(usuario, [])
        if agora - ts < MEMORIA_TTL_S
    ]


def main():
    if not config.NUMEROS_AUTORIZADOS:
        raise SystemExit("Defina NUMEROS_AUTORIZADOS. Encerrando por segurança.")

    store, seg, ha, bus, llm = (
        Store(config.DB_PATH),
        Seguranca(),
        HA(),
        Bus(),
        ClienteLLM(),
    )
    ferr = Ferramentas(bus, store, seg, ha)
    jobs = Jobs(bus, store, ferr, llm)

    def responder(usuario, texto):
        if texto:
            audit.log("msg_out", usuario, texto=texto)
            bus.enviar_whatsapp(texto, to=usuario)

    def tratar(payload):
        usuario = config.digitos(payload.get("from"))
        texto = str(payload.get("text", "")).strip()[: config.MAX_CHARS_MSG]

        if not seg.autorizado(usuario):
            audit.log("negado_nao_autorizado", usuario[-4:] if usuario else None)
            return
        audit.log("msg_in", usuario, texto=texto, tipo=payload.get("tipo"))

        # limite de mensagens por minuto
        rl = seg.rate_ok(usuario)
        if rl != "ok":
            if rl == "aviso":
                responder(
                    usuario,
                    f"Muitas mensagens. Limite: {config.LIMITE_MSGS_POR_MIN}/min. Aguarde um instante.",
                )
            return

        if payload.get("tipo") not in (None, "chat"):
            responder(usuario, "Por enquanto só entendo mensagens de texto. 🙂")
            return
        if not texto:
            return

        if seg.tem_pendente(usuario):
            if seg.eh_sim(texto):
                responder(usuario, ferr.confirmar(usuario))
                return
            ferr.cancelar(usuario)  # qualquer outra mensagem cancela o pendente
            if seg.eh_nao(texto):
                responder(usuario, "Ok, ação cancelada.")
                return

        # comandos diretos (/...): não dependem do LLM
        if texto.startswith("/"):
            responder(usuario, fallback.processar(texto, usuario, ferr, jobs))
            return

        # linguagem natural via agente LLM; se falhar, cai no modo simples
        try:
            resposta = llm.conversar(usuario, texto, historico(usuario), ferr)
            lembrar(usuario, "user", texto)
            lembrar(usuario, "assistant", resposta)
            responder(usuario, resposta)
        except LLMIndisponivel as e:
            audit.log("llm_indisponivel", usuario, erro=str(e)[:200])
            responder(
                usuario,
                "A IA está indisponível agora, mas os alertas automáticos seguem ativos.\n"
                "Use comandos diretos:\n" + fallback.AJUDA,
            )

    bus.on_leitura = jobs.on_leitura
    bus.on_mensagem = lambda p: _seguro(tratar, p, responder, seg)
    bus.start()
    jobs.start()
    audit.log(
        "agente_iniciado",
        modelo=config.LLM_MODEL,
        ha_rest=ha.ativo,
        autorizados=len(config.NUMEROS_AUTORIZADOS),
    )
    threading.Event().wait()


def _seguro(fn, payload, responder, seg):
    try:
        fn(payload)
    except Exception as e:
        audit.log("erro_interno", None, erro=repr(e))
        u = config.digitos(payload.get("from"))
        if u and seg.autorizado(u):
            responder(u, "Erro interno ao processar seu pedido. Tente /status.")


if __name__ == "__main__":
    main()
