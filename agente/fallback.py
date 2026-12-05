import devices

AJUDA = (
    "📋 *Comandos diretos*\n"
    "/status - leituras e dispositivos\n"
    "/temperatura · /umidade\n"
    "/ligar <ventilador|lampada|bomba> [min]\n"
    "/desligar <dispositivo>\n"
    "/alertas - seus alertas\n"
    "/resumo - resumo do dia\n"
    "Ou escreva em linguagem natural (quando a IA estiver ativa)."
)


def _fmt_leituras(res):
    linhas = []
    for l in res.get("leituras", []):
        if "erro" in l:
            linhas.append(f"• {l['sensor'].capitalize()}: {l['erro']}")
        else:
            extra = f"{l['aviso']}" if l.get("aviso") else ""
            linhas.append(
                f"• {l['sensor'].capitalize()}: {l['valor']:g}{l['unidade']}{extra}"
            )
    return "\n".join(linhas) or "Sem leituras."


def _fmt_dispositivos(res):
    icone = {"ON": "ligado", "OFF": "desligado"}
    return "\n".join(
        f"• {d['rotulo']}: {icone.get(d['estado'], '❔ desconhecido')}"
        for d in res["dispositivos"]
    )


def processar(texto, usuario, ferr, jobs):
    partes = texto.strip().split()
    cmd = partes[0].lower().lstrip("/")
    args = partes[1:]

    if cmd in ("ajuda", "help", "start", "menu"):
        return AJUDA

    if cmd == "status":
        return (
            "*Status*\n"
            + _fmt_leituras(ferr.executar("ler_sensor", {"nome": "todos"}, usuario))
            + "\n"
            + _fmt_dispositivos(ferr.executar("listar_dispositivos", {}, usuario))
        )

    if cmd in ("temperatura", "umidade"):
        return _fmt_leituras(ferr.executar("ler_sensor", {"nome": cmd}, usuario))

    if cmd in ("ligar", "desligar"):
        if not args:
            return f"Use: /{cmd} <{'|'.join(devices.DISPOSITIVOS)}>"
        dur = None
        if len(args) > 1:
            try:
                dur = float(args[-1].replace(",", "."))
                args = args[:-1]
            except ValueError:
                pass
        nome = " ".join(args)
        r = ferr.executar(
            "controlar_dispositivo",
            {"nome": nome, "acao": cmd, "duracao_min": dur},
            usuario,
        )
        if r.get("status") == "aguardando_confirmacao":
            return r["mensagem"]
        if "erro" in r:
            return f"{r['erro']}"
        extra = (
            f" (desliga em {r['desliga_automaticamente_em_min']:g} min)"
            if r.get("desliga_automaticamente_em_min")
            else ""
        )
        aviso = (
            ""
            if r["confirmado_pelo_dispositivo"]
            else " sem confirmação do dispositivo"
        )
        return f" {r['dispositivo']} {r['estado']}{extra}.{aviso}"

    if cmd == "alertas":
        r = ferr.executar("listar_alertas", {}, usuario)
        return (
            "*Seus alertas*\n" + "\n".join(r["alertas"])
            if r["alertas"]
            else "Você não tem alertas ativos."
        )

    if cmd == "resumo":
        jobs.resumo(destino=usuario)
        return None

    return "Comando não reconhecido. Envie /ajuda."
