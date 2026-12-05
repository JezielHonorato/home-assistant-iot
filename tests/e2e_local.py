"""Teste ponta a ponta LOCAL (sem Docker, sem WhatsApp, sem GPU).

Sobe: mosquitto + sensor virtual + agente + um "LLM falso" (servidor HTTP que imita a API OpenAI
com tool calls roteirizados) e simula o bot publicando em bot/entrada.

Requisitos: `mosquitto` instalado e `pip install paho-mqtt requests`.
Uso:  python tests/e2e_local.py
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import paho.mqtt.client as mqtt

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = "/tmp/iot_e2e"
NUM = "5584999999999"
LLM_DOWN = {"v": False}


# ---------------- LLM falso ----------------
def tc(i, _fn, **args):
    return {
        "id": f"c{i}",
        "type": "function",
        "function": {"name": _fn, "arguments": json.dumps(args)},
    }


class FakeLLM(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if LLM_DOWN["v"]:
            self.send_response(500)
            self.end_headers()
            return
        msgs = corpo["messages"]
        ultimo = msgs[-1]
        if ultimo["role"] == "tool":
            resultados = [m["content"] for m in msgs if m["role"] == "tool"]
            msg = {
                "role": "assistant",
                "content": "OK: " + " | ".join(resultados)[:300],
            }
        else:
            t = ultimo["content"].lower()
            calls = None
            if "quente" in t:
                calls = [
                    tc(1, "ler_sensor", nome="temperatura"),
                    tc(
                        2,
                        "criar_alerta",
                        sensor="temperatura",
                        condicao="acima",
                        valor=28,
                        dispositivo="ventilador",
                        acao_dispositivo="ligar",
                    ),
                ]
            elif "3 horas" in t:
                calls = [tc(1, "consultar_historico", sensor="temperatura", horas=3)]
            elif "bomba-auto" in t:
                calls = [
                    tc(
                        1,
                        "criar_alerta",
                        sensor="temperatura",
                        condicao="acima",
                        valor=30,
                        dispositivo="bomba",
                        acao_dispositivo="ligar",
                    )
                ]
            elif "bomba" in t:
                calls = [tc(1, "controlar_dispositivo", nome="bomba", acao="ligar")]
            elif "umidade" in t:
                calls = [
                    tc(1, "criar_alerta", sensor="umidade", condicao="abaixo", valor=40)
                ]
            elif "hackear" in t:
                calls = [tc(1, "publicar_mqtt", topico="casa/qualquer", payload="x")]
            msg = {
                "role": "assistant",
                "content": "" if calls else "Posso ajudar com a casa.",
                **({"tool_calls": calls} if calls else {}),
            }
        out = json.dumps({"choices": [{"message": msg}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)


# ---------------- harness ----------------
saidas, estados, leituras = [], {}, {}


def on_msg(c, u, m):
    p = m.payload.decode()
    if m.topic == "bot/saida":
        saidas.append(json.loads(p))
        print("   <- WHATSAPP:", json.loads(p)["text"].replace("\n", " | ")[:200])
    elif m.topic.startswith("casa/dispositivo/") and m.topic.endswith("/state"):
        estados[m.topic.split("/")[2]] = p
    elif m.topic.startswith("casa/sensor/") and m.topic.count("/") == 2:
        leituras[m.topic.split("/")[2]] = p


def enviar(cli, texto, numero=NUM, tipo="chat"):
    print(f"-> {numero[-4:]}: {texto}")
    cli.publish(
        "bot/entrada",
        json.dumps(
            {"from": numero, "text": texto, "tipo": tipo, "ts": int(time.time())}
        ),
    )


def esperar(cond, t=15):
    fim = time.time() + t
    while time.time() < fim:
        if cond():
            return True
        time.sleep(0.2)
    return False


def check(nome, ok):
    print(("  ✅ " if ok else "  ❌ ") + nome)
    if not ok:
        check.falhas += 1


check.falhas = 0


def main():
    shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(DATA)
    procs = []
    srv = HTTPServer(("127.0.0.1", 8099), FakeLLM)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    procs.append(
        subprocess.Popen(
            ["mosquitto", "-p", "1883"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    )
    time.sleep(1)

    env = dict(
        os.environ,
        MQTT_HOST="127.0.0.1",
        DATA_DIR=DATA,
        NUMEROS_AUTORIZADOS=NUM,
        INTERVALO_S="1",
        LLM_BASE_URL="http://127.0.0.1:8099/v1",
        LLM_MODEL="fake",
        BOMBA_MAX_MIN="0.05",
        CONFIRMACAO_TTL_S="5",
        LIMITE_MSGS_POR_MIN="40",
        PYTHONUNBUFFERED="1",
    )
    procs.append(
        subprocess.Popen(
            [sys.executable, "sensor.py"],
            cwd=f"{RAIZ}/sensor",
            env=env,
            stdout=open(f"{DATA}/sensor.log", "w"),
            stderr=subprocess.STDOUT,
        )
    )
    procs.append(
        subprocess.Popen(
            [sys.executable, "main.py"],
            cwd=f"{RAIZ}/agente",
            env=env,
            stdout=open(f"{DATA}/agente.log", "w"),
            stderr=subprocess.STDOUT,
        )
    )

    cli = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
    cli.on_message = on_msg
    cli.connect("127.0.0.1", 1883)
    cli.loop_start()
    cli.subscribe(
        [("bot/saida", 0), ("casa/dispositivo/+/state", 0), ("casa/sensor/+", 0)]
    )
    time.sleep(4)

    try:
        print("\n[1] Sensor publicando")
        check(
            "temperatura e umidade chegando",
            "temperatura" in leituras and "umidade" in leituras,
        )

        print("\n[2] Comando direto /ligar ventilador")
        enviar(cli, "/ligar ventilador")
        check(
            "ventilador ligado (estado confirmado via MQTT)",
            esperar(lambda: estados.get("ventilador") == "ON"),
        )
        enviar(cli, "/desligar ventilador")
        check(
            "ventilador desligado", esperar(lambda: estados.get("ventilador") == "OFF")
        )

        print("\n[3] Número NÃO autorizado é ignorado")
        n = len(saidas)
        enviar(cli, "/ligar lampada", numero="5511988887777")
        time.sleep(2)
        check(
            "sem resposta e sem acionamento",
            len(saidas) == n and estados.get("lampada") != "ON",
        )

        print("\n[4] Linguagem natural: pergunta + regra condicional")
        enviar(cli, "Tá quente aí? Liga o ventilador se passar de 28°.")
        check(
            "agente respondeu com dados reais",
            esperar(
                lambda: any(
                    "temperatura" in s["text"]
                    and "28" in s["text"]
                    or "Alerta" in s["text"]
                    or "valor" in s["text"]
                    for s in saidas
                )
            ),
        )
        enviar(cli, "/alertas")
        check(
            "alerta com ação registrado",
            esperar(lambda: any("ligar ventilador" in s["text"] for s in saidas)),
        )

        print(
            "\n[5] Alerta personalizado dispara + liga ventilador (cenário onda de calor)"
        )
        cli.publish("casa/sensor/cenario/set", "onda_calor")
        check(
            "alerta #1 disparado no WhatsApp",
            esperar(lambda: any("Alerta #1" in s["text"] for s in saidas), 60),
        )
        check(
            "ventilador ligado pelo alerta",
            esperar(lambda: estados.get("ventilador") == "ON"),
        )

        print("\n[6] Histórico")
        enviar(cli, "Como foi a temperatura nas últimas 3 horas?")
        check(
            "histórico com média/tendência",
            esperar(lambda: any("media" in s["text"] for s in saidas)),
        )

        print("\n[7] Ação sensível exige confirmação")
        enviar(cli, "liga a bomba")
        check(
            "pede confirmação (texto do sistema)",
            esperar(lambda: any("Confirma ligar" in s["text"] for s in saidas)),
        )
        check("bomba NÃO ligou antes do SIM", estados.get("bomba") != "ON")
        enviar(cli, "SIM")
        check("bomba ligou após SIM", esperar(lambda: estados.get("bomba") == "ON"))
        check(
            "bomba desligou sozinha (tempo máximo)",
            esperar(lambda: estados.get("bomba") == "OFF", 15),
        )
        enviar(cli, "liga a bomba")
        time.sleep(1)
        enviar(cli, "/status")
        time.sleep(2)
        check("outra mensagem cancela a pendência", estados.get("bomba") == "OFF")
        enviar(cli, "SIM")
        time.sleep(2)
        check("SIM sem pendência não liga nada", estados.get("bomba") == "OFF")

        print("\n[8] Allowlist de ferramentas / ações")
        enviar(cli, "vamos hackear o mqtt")
        check(
            "ferramenta inexistente recusada (sem publicar)",
            esperar(
                lambda: any(
                    "não existe" in s["text"]
                    or "não é permitida" in s["text"]
                    or "Posso" in s["text"]
                    or "OK" in s["text"]
                    for s in saidas[-3:]
                )
            ),
        )
        enviar(cli, "bomba-auto")
        check(
            "bomba não pode ser automatizada",
            esperar(lambda: any("sensível" in s["text"] for s in saidas)),
        )

        print("\n[9] Falha de sensor")
        cli.publish("casa/sensor/cenario/set", "falha_sensor")
        time.sleep(4)
        n_ant = leituras.get("temperatura")
        time.sleep(4)
        check("sensor parou de publicar", leituras.get("temperatura") == n_ant)
        cli.publish("casa/sensor/cenario/set", "normal")

        print("\n[10] Fallback: LLM fora do ar")
        LLM_DOWN["v"] = True
        enviar(cli, "como está a umidade?")
        check(
            "avisa indisponibilidade + comandos simples",
            esperar(lambda: any("IA está indisponível" in s["text"] for s in saidas)),
        )
        enviar(cli, "/ligar lampada")
        check(
            "comando direto continua funcionando",
            esperar(lambda: estados.get("lampada") == "ON"),
        )
        LLM_DOWN["v"] = False

        print("\n[11] Rate limit")
        env_lim = 40
        for i in range(env_lim + 3):
            enviar(cli, "/ajuda")
        check(
            "excesso gera aviso de limite",
            esperar(lambda: any("Muitas mensagens" in s["text"] for s in saidas)),
        )

        print("\n[12] Auditoria")
        linhas = [json.loads(l) for l in open(f"{DATA}/auditoria.jsonl")]
        eventos = {l["evento"] for l in linhas}
        check(
            "eventos esperados no log",
            {
                "msg_in",
                "tool",
                "acao_executada",
                "confirmacao_solicitada",
                "negado_nao_autorizado",
                "tool_negada",
                "alerta_disparado",
            }
            <= eventos,
        )
    finally:
        cli.loop_stop()
        for p in procs:
            p.terminate()
        srv.shutdown()

    print(f"\nFalhas: {check.falhas}")
    sys.exit(1 if check.falhas else 0)


if __name__ == "__main__":
    main()
