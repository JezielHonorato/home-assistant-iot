import statistics
import threading
import time

import audit
import config
import devices
import estat
from llm import LLMIndisponivel


class Jobs:
    def __init__(self, bus, store, ferr, llm):
        self.bus, self.store, self.ferr, self.llm = bus, store, ferr, llm
        self._baseline = {}  # sensor -> (media, desvio, n, calculado_em)
        self._ult_anomalia = {}  # (sensor, direcao) -> ts
        self._ultimo_resumo = None

    def start(self):
        self.store.podar(config.RETENCAO_DIAS)
        threading.Thread(target=self._loop_resumo, daemon=True).start()

    def on_leitura(self, sensor, valor, ts):
        self.store.add_leitura(sensor, valor, ts)
        self._alertas(sensor, valor)
        self._anomalia(sensor, valor, ts)

    def _alertas(self, sensor, valor):
        info = devices.SENSORES[sensor]
        for a in self.store.alertas_do_sensor(sensor):
            cond = valor > a["valor"] if a["operador"] == ">" else valor < a["valor"]
            if cond and not a["disparado"]:
                self.store.set_disparado(a["id"], 1)
                msg = (
                    f"*Alerta #{a['id']}*: {info['rotulo'].lower()} em {valor:g}{info['unidade']} "
                    f"({'acima' if a['operador'] == '>' else 'abaixo'} de {a['valor']:g}{info['unidade']})."
                )
                if a["dispositivo"]:
                    r = self.ferr.acao_automatica(
                        a["usuario"], a["dispositivo"], a["acao"], a["id"]
                    )
                    if r:
                        msg += f"\n{r['dispositivo']} {r['estado']} automaticamente."
                audit.log(
                    "alerta_disparado",
                    a["usuario"],
                    alerta=a["id"],
                    sensor=sensor,
                    valor=valor,
                )
                self.bus.enviar_whatsapp(msg, to=a["usuario"])
            elif not cond and a["disparado"]:
                self.store.set_disparado(a["id"], 0)

    def _baseline_sensor(self, sensor, agora):
        b = self._baseline.get(sensor)
        if b and agora - b[3] < 60:
            return b
        pts = self.store.historico(sensor, agora - 86400, agora - 120)
        if len(pts) < 60:
            b = (0, 0, len(pts), agora)
        else:
            vals = [v for _, v in pts]
            b = (statistics.fmean(vals), statistics.pstdev(vals), len(vals), agora)
        self._baseline[sensor] = b
        return b

    def _anomalia(self, sensor, valor, ts):
        media, desvio, n, _ = self._baseline_sensor(sensor, ts)
        if n < 60:
            return
        info = devices.SENSORES[sensor]
        desvio = max(desvio, 0.3)
        z = (valor - media) / desvio
        if abs(z) < 3 or abs(valor - media) < info["anomalia_min_abs"]:
            return
        direcao = "alta" if z > 0 else "baixa"
        chave = (sensor, direcao)
        if ts - self._ult_anomalia.get(chave, 0) < config.ANOMALIA_COOLDOWN_MIN * 60:
            return
        self._ult_anomalia[chave] = ts
        msg = (
            f"*Anomalia detectada*: {info['rotulo'].lower()} em {valor:g}{info['unidade']} está fora do padrão "
            f"(normal ≈ {media:.1f} ± {desvio:.1f}{info['unidade']}; desvio de {abs(z):.1f}σ). "
            "Ainda pode estar abaixo do limite de alerta fixo."
        )
        audit.log(
            "anomalia",
            None,
            sensor=sensor,
            valor=valor,
            media=round(media, 2),
            desvio=round(desvio, 2),
            z=round(z, 2),
        )
        self.bus.enviar_whatsapp(msg)

    def _loop_resumo(self):
        while True:
            time.sleep(20)
            hoje = time.strftime("%Y-%m-%d")
            if (
                time.strftime("%H:%M") == config.RESUMO_HORA
                and self._ultimo_resumo != hoje
            ):
                self._ultimo_resumo = hoje
                try:
                    self.resumo()
                except Exception as e:
                    audit.log("erro_resumo", erro=repr(e))

    def _dados_do_dia(self):
        agora = time.time()
        ini = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
        dados = {}
        for s, info in devices.SENSORES.items():
            r = estat.resumir(
                self.store.historico(s, ini, agora), info["limiar_tendencia"]
            )
            if r:
                r["unidade"] = info["unidade"]
                dados[s] = r
        return dados

    def resumo(self, destino=None):
        dados = self._dados_do_dia()
        if not dados:
            texto = "Resumo do dia: ainda não há dados suficientes."
        else:
            try:
                prompt = (
                    "Escreva em português do Brasil um resumo curto (4 a 6 linhas, 1-3 emojis) do dia de uma casa "
                    "monitorada por sensores, para WhatsApp. Use APENAS estes dados e não invente nada. Mencione médias, "
                    "mínimo/máximo com horário e a tendência, e dê uma observação útil.\nDados (JSON): "
                    + str(dados)
                )
                texto = "*Resumo do dia*\n" + self.llm.completar(prompt)
            except (LLMIndisponivel, Exception):
                texto = "*Resumo do dia*\n" + "\n".join(
                    f"• {devices.SENSORES[s]['rotulo']}: média {d['media']:g}{d['unidade']}, "
                    f"mín {d['minimo']:g} ({d['hora_minimo']}), máx {d['maximo']:g} ({d['hora_maximo']}), tendência {d['tendencia']}."
                    for s, d in dados.items()
                )
        audit.log("resumo_enviado", destino, texto=texto)
        self.bus.enviar_whatsapp(texto, to=destino)
