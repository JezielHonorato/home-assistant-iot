import os
import random
import threading
import time

import paho.mqtt.client as mqtt

BROKER = os.getenv("MQTT_HOST", "mosquitto")
PORT = int(os.getenv("MQTT_PORT", "1883"))
INTERVALO_S = float(os.getenv("INTERVALO_S", "5"))

TOPIC_TEMPERATURA = "casa/sensor/temperatura"
TOPIC_UMIDADE = "casa/sensor/umidade"
TOPIC_STATUS = "casa/sensor/status"
TOPIC_CENARIO_SET = "casa/sensor/cenario/set"
TOPIC_CENARIO_STATE = "casa/sensor/cenario/state"

CENARIOS = ["normal", "onda_calor", "queda_umidade", "falha_sensor"]
DISPOSITIVOS = ["ventilador", "lampada", "bomba"]
TOPIC_DISP_SET = "casa/dispositivo/+/set"

lock = threading.Lock()
estados = {d: False for d in DISPOSITIVOS}
cenario = "normal"


def topic_state(nome):
    return f"casa/dispositivo/{nome}/state"


def on_connect(client, userdata, flags, reason_code, properties):
    print("Conectado ao MQTT!", flush=True)
    client.subscribe(TOPIC_DISP_SET)
    client.subscribe(TOPIC_CENARIO_SET)
    with lock:
        client.publish(
            TOPIC_STATUS,
            "offline" if cenario == "falha_sensor" else "online",
            retain=True,
        )
        client.publish(TOPIC_CENARIO_STATE, cenario, retain=True)
        for nome, ligado in estados.items():
            client.publish(topic_state(nome), "ON" if ligado else "OFF", retain=True)


def on_message(client, userdata, message):
    global cenario
    payload = message.payload.decode(errors="ignore").strip()

    if message.topic == TOPIC_CENARIO_SET:
        novo = payload.lower()
        if novo not in CENARIOS:
            print("Cenário desconhecido:", payload, flush=True)
            return
        with lock:
            cenario = novo
        client.publish(TOPIC_CENARIO_STATE, novo, retain=True)
        client.publish(
            TOPIC_STATUS, "offline" if novo == "falha_sensor" else "online", retain=True
        )
        print(f"*** Cenário alterado para: {novo}", flush=True)
        return

    partes = message.topic.split("/")  # casa/dispositivo/<nome>/set
    if len(partes) == 4 and partes[1] == "dispositivo" and partes[3] == "set":
        nome = partes[2]
        if nome not in estados:
            print("Dispositivo desconhecido:", nome, flush=True)
            return
        comando = payload.upper()
        if comando not in ("ON", "OFF"):
            print("Comando desconhecido:", comando, flush=True)
            return
        with lock:
            estados[nome] = comando == "ON"
        client.publish(topic_state(nome), comando, retain=True)
        print(
            f"{nome.capitalize()} {'LIGADO' if comando == 'ON' else 'DESLIGADO'}!",
            flush=True,
        )


def step(temp, umid, cen, ventilador):
    """Avança a simulação em um passo."""
    if cen == "onda_calor":
        temp += random.uniform(0.3, 0.8) - (0.6 if ventilador else 0.0)
    else:
        # limitar randomidade da temperatura, para smpre tender a 26 garus
        temp += (26.0 - temp) * 0.08 + random.uniform(-0.4, 0.4)
        if ventilador:
            temp -= random.uniform(0.2, 0.7)

    if cen == "queda_umidade":
        umid += random.uniform(-3.0, -1.0)
    else:
        umid += (60.0 - umid) * 0.05 + random.uniform(-1.5, 1.5)

    # limitar valores para os intervalos temp = [18.0, 42.0] e umid = [10.0, 85.0]
    return max(18.0, min(42.0, temp)), max(10.0, min(85.0, umid))


def main():
    client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
    client.will_set(TOPIC_STATUS, "offline", retain=True)
    client.on_connect = on_connect
    client.on_message = on_message

    print("Conectando ao Mosquitto...", flush=True)
    while True:
        try:
            client.connect(BROKER, PORT, 60)
            break
        except Exception as e:
            print("MQTT ainda não disponível:", e, flush=True)
            time.sleep(3)

    client.loop_start()
    print("Sensor virtual iniciado!", flush=True)

    # valores médios de temperatura e umidade
    temperatura, umidade = 26.0, 60.0

    while True:
        with lock:
            cen = cenario
            vent = estados["ventilador"]

        if cen == "falha_sensor":
            print("Sensor em FALHA (sem publicar leituras)", flush=True)
        else:
            temperatura, umidade = step(temperatura, umidade, cen, vent)
            client.publish(TOPIC_TEMPERATURA, round(temperatura, 2))
            client.publish(TOPIC_UMIDADE, round(umidade, 2))
            print(
                f"[{cen}] Temperatura: {temperatura:.2f} °C | Umidade: {umidade:.2f}% | "
                f"Ventilador: {'LIGADO' if vent else 'DESLIGADO'}",
                flush=True,
            )
        time.sleep(INTERVALO_S)


if __name__ == "__main__":
    main()
