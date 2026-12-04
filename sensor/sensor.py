import time
import random
import paho.mqtt.client as mqtt

BROKER = "mosquitto"
PORT = 1883

TOPIC_TEMPERATURA = "casa/sensor/temperatura"
TOPIC_UMIDADE = "casa/sensor/umidade"

TOPIC_VENTILADOR_SET = "casa/dispositivo/ventilador/set"
TOPIC_VENTILADOR_STATE = "casa/dispositivo/ventilador/state"

ventilador_ligado = False


def on_connect(client, userdata, flags, reason_code, properties):
    print("Conectado ao MQTT!")

    client.subscribe(TOPIC_VENTILADOR_SET)

    client.publish(TOPIC_VENTILADOR_STATE, "OFF", retain=True)


def on_message(client, userdata, message):
    global ventilador_ligado

    comando = message.payload.decode().upper()

    if comando == "ON":
        ventilador_ligado = True
        print("Ventilador LIGADO!")

    elif comando == "OFF":
        ventilador_ligado = False
        print("Ventilador DESLIGADO!")

    else:
        print("Comando desconhecido:", comando)
        return

    estado = "ON" if ventilador_ligado else "OFF"

    client.publish(TOPIC_VENTILADOR_STATE, estado, retain=True)


client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)

client.on_connect = on_connect
client.on_message = on_message

print("Conectando ao Mosquitto...")

while True:
    try:
        client.connect(BROKER, PORT, 60)
        break
    except Exception as e:
        print("MQTT ainda não disponível:", e)
        time.sleep(3)

client.loop_start()

print("Sensor virtual iniciado!")

temperatura = 26.0
umidade = 60.0

while True:
    temperatura += random.uniform(-0.5, 0.5)
    umidade += random.uniform(-1.5, 1.5)

    temperatura = max(20, min(35, temperatura))
    umidade = max(25, min(80, umidade))

    client.publish(TOPIC_TEMPERATURA, round(temperatura, 2))

    client.publish(TOPIC_UMIDADE, round(umidade, 2))

    estado = "LIGADO" if ventilador_ligado else "DESLIGADO"

    print(
        f"Temperatura: {temperatura:.2f} °C | "
        f"Umidade: {umidade:.2f}% | "
        f"Ventilador: {estado}"
    )

    time.sleep(5)
