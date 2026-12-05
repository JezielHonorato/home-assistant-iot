import threading
import time

import audit
import config
import devices
import estat

SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "ler_sensor",
            "description": "Lê o valor ATUAL de temperatura e/ou umidade. Use sempre que o usuário perguntar como está o ambiente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nome": {
                        "type": "string",
                        "enum": ["temperatura", "umidade", "todos"],
                        "description": "Qual sensor ler.",
                    }
                },
                "required": ["nome"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_historico",
            "description": "Estatísticas (média, mínimo, máximo, tendência) de um sensor nas últimas N horas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sensor": {"type": "string", "enum": ["temperatura", "umidade"]},
                    "horas": {
                        "type": "number",
                        "description": "Janela em horas (0.1 a 168). Ex.: 3 para 'últimas 3 horas'.",
                    },
                },
                "required": ["sensor", "horas"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_dispositivo",
            "description": "Liga ou desliga um dispositivo (ventilador, lampada, bomba). A bomba exige confirmação do usuário (o sistema cuida disso).",
            "parameters": {
                "type": "object",
                "properties": {
                    "nome": {
                        "type": "string",
                        "enum": ["ventilador", "lampada", "bomba"],
                    },
                    "acao": {"type": "string", "enum": ["ligar", "desligar"]},
                    "duracao_min": {
                        "type": "number",
                        "description": "Opcional: desliga sozinho após N minutos.",
                    },
                },
                "required": ["nome", "acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_alerta",
            "description": (
                "Registra um alerta personalizado: avisa no WhatsApp quando o sensor cruzar um limite. "
                "Opcionalmente também liga/desliga um dispositivo NÃO sensível (ventilador, lampada) quando disparar. "
                "Ex.: 'liga o ventilador se passar de 28°' -> sensor=temperatura, condicao=acima, valor=28, dispositivo=ventilador, acao_dispositivo=ligar."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sensor": {"type": "string", "enum": ["temperatura", "umidade"]},
                    "condicao": {"type": "string", "enum": ["acima", "abaixo"]},
                    "valor": {"type": "number"},
                    "dispositivo": {
                        "type": "string",
                        "enum": ["ventilador", "lampada"],
                    },
                    "acao_dispositivo": {
                        "type": "string",
                        "enum": ["ligar", "desligar"],
                    },
                },
                "required": ["sensor", "condicao", "valor"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "listar_dispositivos",
            "description": "Lista os dispositivos e se estão ligados ou desligados agora.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "listar_alertas",
            "description": "Lista os alertas personalizados ativos do usuário.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remover_alerta",
            "description": "Remove um alerta personalizado pelo número (id).",
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "integer"}},
                "required": ["id"],
            },
        },
    },
]


class Ferramentas:
    def __init__(self, bus, store, seg, ha):
        self.bus, self.store, self.seg, self.ha = bus, store, seg, ha
        self._timers = {}
        self._tlock = threading.Lock()
        # ALLOWLIST: o LLM só alcança estas funções
        self.FERRAMENTAS = {
            "ler_sensor": self.ler_sensor,
            "consultar_historico": self.consultar_historico,
            "controlar_dispositivo": self.controlar_dispositivo,
            "criar_alerta": self.criar_alerta,
            "listar_dispositivos": self.listar_dispositivos,
            "listar_alertas": self.listar_alertas,
            "remover_alerta": self.remover_alerta,
        }

    # ------------------------------------------------------------------
    def executar(self, nome, args, usuario):
        fn = self.FERRAMENTAS.get(nome)
        if fn is None:
            audit.log("tool_negada", usuario, tool=nome, args=args)
            return {"erro": f"ferramenta '{nome}' não existe/não é permitida"}
        if not isinstance(args, dict):
            args = {}
        try:
            res = fn(usuario, **args)
        except TypeError as e:
            res = {"erro": f"argumentos inválidos: {e}"}
        except Exception as e:
            res = {"erro": f"falha interna: {e!r}"}
        audit.log("tool", usuario, tool=nome, args=args, resultado=res)
        return res

    # ---------------- leitura ----------------
    def _valor_atual(self, sensor):
        info = devices.SENSORES[sensor]
        r = self.ha.estado(info["entity"])
        if r:
            return r[0], r[1], "home_assistant"
        if sensor in self.bus.leituras:
            v, ts = self.bus.leituras[sensor]
            return v, time.time() - ts, "mqtt"
        return None, None, None

    def ler_sensor(self, usuario, nome="todos"):
        sensores = devices.resolver_sensores(nome)
        if not sensores:
            return {
                "erro": f"sensor '{nome}' desconhecido",
                "validos": list(devices.SENSORES),
            }
        saida = []
        for s in sensores:
            info = devices.SENSORES[s]
            valor, idade, fonte = self._valor_atual(s)
            if valor is None:
                saida.append(
                    {"sensor": s, "erro": "sem leitura disponível (sensor offline?)"}
                )
                continue
            item = {
                "sensor": s,
                "valor": round(valor, 2),
                "unidade": info["unidade"],
                "idade_s": round(idade),
                "fonte": fonte,
            }
            if idade > config.SENSOR_OBSOLETO_S:
                item["aviso"] = (
                    f"leitura antiga ({round(idade)} s): possível falha do sensor"
                )
            saida.append(item)
        return {"leituras": saida, "sensor_online": self.bus.sensor_online}

    def consultar_historico(self, usuario, sensor, horas=1):
        s = devices.resolver_sensor(sensor)
        if not s:
            return {
                "erro": f"sensor '{sensor}' desconhecido",
                "validos": list(devices.SENSORES),
            }
        try:
            horas = float(horas)
        except (TypeError, ValueError):
            return {"erro": "horas inválido"}
        horas = max(0.1, min(168.0, horas))
        info = devices.SENSORES[s]
        desde = time.time() - horas * 3600

        pontos, fonte = self.ha.historico(info["entity"], desde), "home_assistant"
        if not pontos or len(pontos) < 2:
            pontos, fonte = self.store.historico(s, desde), "agente_sqlite"
        res = estat.resumir(pontos, info["limiar_tendencia"])
        if not res:
            return {"erro": "dados insuficientes no período", "amostras": len(pontos)}
        res.update(
            {
                "sensor": s,
                "unidade": info["unidade"],
                "periodo_horas": horas,
                "fonte": fonte,
            }
        )
        return res

    def listar_dispositivos(self, usuario):
        lista = []
        for nome, d in devices.DISPOSITIVOS.items():
            lista.append(
                {
                    "nome": nome,
                    "rotulo": d["rotulo"],
                    "estado": self.bus.estados.get(nome, "DESCONHECIDO"),
                    "exige_confirmacao": d["sensivel"],
                    "limite_min": d["max_min"],
                }
            )
        return {"dispositivos": lista}

    # ---------------- atuação ----------------
    def controlar_dispositivo(self, usuario, nome, acao, duracao_min=None):
        disp = devices.resolver_dispositivo(nome)
        if not disp:
            return {
                "erro": f"dispositivo '{nome}' desconhecido",
                "validos": list(devices.DISPOSITIVOS),
            }
        estado = devices.normalizar_acao(acao)
        if not estado:
            return {"erro": f"ação '{acao}' inválida (use ligar ou desligar)"}
        duracao_min = self._duracao(duracao_min)
        cfg = devices.DISPOSITIVOS[disp]

        if estado == "ON" and cfg["sensivel"]:
            dur = min(duracao_min or cfg["max_min"], cfg["max_min"])
            self.seg.criar_pendente(usuario, disp, "ON", dur)
            audit.log(
                "confirmacao_solicitada", usuario, dispositivo=disp, duracao_min=dur
            )
            return {
                "status": "aguardando_confirmacao",
                "mensagem": (
                    f"⚠️ Confirma ligar {cfg['rotulo']} por {dur} min? "
                    f"Responda *SIM* para confirmar ou *NÃO* para cancelar (expira em {config.CONFIRMACAO_TTL_S}s)."
                ),
            }
        return self._atuar(usuario, disp, estado, duracao_min, origem="usuario")

    @staticmethod
    def _duracao(v):
        try:
            v = float(v) if v is not None else None
        except (TypeError, ValueError):
            return None
        return max(0.1, min(v, 24 * 60)) if v else None

    def _atuar(self, usuario, disp, estado, duracao_min, origem):
        cfg = devices.DISPOSITIVOS[disp]
        if estado == "ON" and cfg["max_min"]:
            duracao_min = min(
                duracao_min or cfg["max_min"], cfg["max_min"]
            )  # limite de acionamento

        self._cancelar_timer(disp)
        self.bus.comandar(disp, estado)
        confirmado = self.bus.aguardar_estado(disp, estado)

        if estado == "ON" and duracao_min:
            t = threading.Timer(
                duracao_min * 60, self._expirou, args=(usuario, disp, duracao_min)
            )
            t.daemon = True
            with self._tlock:
                self._timers[disp] = t
            t.start()

        audit.log(
            "acao_executada",
            usuario,
            dispositivo=disp,
            estado=estado,
            origem=origem,
            duracao_min=duracao_min,
            confirmado=confirmado,
        )
        res = {
            "status": "ok",
            "dispositivo": cfg["rotulo"],
            "estado": "ligado" if estado == "ON" else "desligado",
            "confirmado_pelo_dispositivo": confirmado,
        }
        if estado == "ON" and duracao_min:
            res["desliga_automaticamente_em_min"] = round(duracao_min, 1)
        return res

    def _cancelar_timer(self, disp):
        with self._tlock:
            t = self._timers.pop(disp, None)
        if t:
            t.cancel()

    def _expirou(self, usuario, disp, duracao_min):
        with self._tlock:
            self._timers.pop(disp, None)
        self._atuar(usuario, disp, "OFF", None, origem="timer")
        rot = devices.DISPOSITIVOS[disp]["rotulo"]
        self.bus.enviar_whatsapp(
            f"⏱️ {rot} desligada automaticamente após {duracao_min:g} min.", to=usuario
        )

    def confirmar(self, usuario):
        p = self.seg.consumir_pendente(usuario)
        if not p:
            return "Não há ação pendente (ou a confirmação expirou)."
        audit.log("confirmacao_aceita", usuario, **p)
        r = self._atuar(
            usuario, p["dispositivo"], p["acao"], p["duracao_min"], origem="confirmacao"
        )
        rot = devices.DISPOSITIVOS[p["dispositivo"]]["rotulo"]
        txt = f"✅ {rot} {r['estado']}."
        if r.get("desliga_automaticamente_em_min"):
            txt += f" Desliga sozinha em {r['desliga_automaticamente_em_min']:g} min."
        if not r["confirmado_pelo_dispositivo"]:
            txt += " ⚠️ O dispositivo não confirmou o estado."
        return txt

    def cancelar(self, usuario):
        p = self.seg.consumir_pendente(usuario)
        audit.log("confirmacao_recusada", usuario, pendente=bool(p))
        return "Ok, ação cancelada." if p else "Não havia ação pendente."

    def acao_automatica(self, usuario, disp, estado, alerta_id):
        """Usada por alertas disparados. Nunca executa dispositivo sensível."""
        if devices.DISPOSITIVOS[disp]["sensivel"]:
            audit.log(
                "acao_automatica_negada", usuario, dispositivo=disp, alerta=alerta_id
            )
            return None
        return self._atuar(usuario, disp, estado, None, origem=f"alerta#{alerta_id}")

    # ---------------- alertas ----------------
    def criar_alerta(
        self, usuario, sensor, condicao, valor, dispositivo=None, acao_dispositivo=None
    ):
        s = devices.resolver_sensor(sensor)
        if not s:
            return {"erro": f"sensor '{sensor}' desconhecido"}
        op = devices.normalizar_condicao(condicao)
        if not op:
            return {"erro": "condição inválida (use acima ou abaixo)"}
        try:
            valor = float(valor)
        except (TypeError, ValueError):
            return {"erro": "valor inválido"}
        lo, hi = devices.SENSORES[s]["faixa"]
        if not lo <= valor <= hi:
            return {"erro": f"valor fora da faixa plausível ({lo} a {hi})"}
        if self.store.contar_alertas(usuario) >= config.MAX_ALERTAS_POR_USUARIO:
            return {
                "erro": f"limite de {config.MAX_ALERTAS_POR_USUARIO} alertas atingido; remova algum"
            }

        disp = estado = None
        if dispositivo or acao_dispositivo:
            disp = devices.resolver_dispositivo(dispositivo or "")
            estado = devices.normalizar_acao(acao_dispositivo or "")
            if not disp or not estado:
                return {
                    "erro": "para ação automática informe dispositivo e acao_dispositivo válidos"
                }
            if devices.DISPOSITIVOS[disp]["sensivel"]:
                return {
                    "erro": f"{devices.DISPOSITIVOS[disp]['rotulo']} é sensível: não pode ser acionada automaticamente. Peça o acionamento direto (com confirmação)."
                }

        aid = self.store.add_alerta(usuario, s, op, valor, disp, estado)
        return {
            "status": "ok",
            "id": aid,
            "descricao": self.descrever_alerta(
                {
                    "sensor": s,
                    "operador": op,
                    "valor": valor,
                    "dispositivo": disp,
                    "acao": estado,
                    "id": aid,
                }
            ),
        }

    @staticmethod
    def descrever_alerta(a):
        info = devices.SENSORES[a["sensor"]]
        txt = f"#{a['id']}: avisar quando {info['rotulo'].lower()} {'passar de' if a['operador'] == '>' else 'cair abaixo de'} {a['valor']:g}{info['unidade']}"
        if a.get("dispositivo"):
            txt += f" e {'ligar' if a['acao'] == 'ON' else 'desligar'} {devices.DISPOSITIVOS[a['dispositivo']]['rotulo'].lower()}"
        return txt

    def listar_alertas(self, usuario):
        al = self.store.listar_alertas(usuario)
        return {"alertas": [self.descrever_alerta(a) for a in al], "total": len(al)}

    def remover_alerta(self, usuario, id):
        try:
            ok = self.store.remover_alerta(usuario, int(id))
        except (TypeError, ValueError):
            return {"erro": "id inválido"}
        return {"status": "ok" if ok else "nao_encontrado", "id": id}
