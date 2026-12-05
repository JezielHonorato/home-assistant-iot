import json
import queue
import threading
import time

import paho.mqtt.client as mqtt

import audit
import config
import devices


class Bus:
    def __init__(self):
        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="agente-llm",
        )
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

        self.leituras = {}  # sensor -> (valor, ts)
        self.estados = {}  # dispositivo -> "ON"/"OFF"
        self.sensor_online = None  # True/False/None

        self.on_leitura = None  # callback(sensor, valor, ts)  -> fila de eventos
        self.on_mensagem = None  # callback(payload dict)      -> fila de mensagens
        self._q_eventos = queue.Queue()
        self._q_msgs = queue.Queue()

    # ciclo de vida
    def start(self):
        while True:
            try:
                self.client.connect(config.MQTT_HOST, config.MQTT_PORT, 60)
                break
            except Exception as e:
                print("MQTT indisponível:", e, flush=True)
                time.sleep(3)
        threading.Thread(
            target=self._worker, args=(self._q_eventos, "eventos"), daemon=True
        ).start()
        threading.Thread(
            target=self._worker, args=(self._q_msgs, "mensagens"), daemon=True
        ).start()
        self.client.loop_start()

    def _worker(self, fila, nome):
        while True:
            fn, args = fila.get()
            try:
                fn(*args)
            except Exception as e:  # um erro não pode matar o worker
                audit.log("erro_worker", fila=nome, erro=repr(e))

    # callbacks MQTT
    def _on_connect(self, client, userdata, flags, reason_code, properties):
        print("Agente conectado ao MQTT", flush=True)
        for t in list(devices.TOPICOS_ENTRADA_SENSOR) + list(
            devices.TOPICOS_ENTRADA_ESTADO
        ):
            client.subscribe(t)
        client.subscribe("casa/sensor/status")
        client.subscribe("bot/entrada")

    def _on_message(self, client, userdata, msg):
        topic = msg.topic
        payload = msg.payload.decode(errors="ignore").strip()

        if topic in devices.TOPICOS_ENTRADA_SENSOR:
            try:
                valor = float(payload)
            except ValueError:
                return
            sensor = devices.TOPICOS_ENTRADA_SENSOR[topic]
            ts = time.time()
            self.leituras[sensor] = (valor, ts)
            if self.on_leitura:
                self._q_eventos.put((self.on_leitura, (sensor, valor, ts)))

        elif topic in devices.TOPICOS_ENTRADA_ESTADO:
            self.estados[devices.TOPICOS_ENTRADA_ESTADO[topic]] = payload.upper()

        elif topic == "casa/sensor/status":
            self.sensor_online = payload.lower() == "online"

        elif topic == "bot/entrada":
            try:
                dados = json.loads(payload)
                if not isinstance(dados, dict):
                    raise ValueError("payload não é objeto")
            except ValueError:
                audit.log("entrada_invalida", payload=payload[:200])
                return
            if self.on_mensagem:
                self._q_msgs.put((self.on_mensagem, (dados,)))

    # publicação
    def _publicar(self, topic, payload, retain=False):
        if topic not in devices.TOPICOS_PUBLICAVEIS:
            audit.log("publicacao_bloqueada", topic=topic)
            raise PermissionError(f"tópico não permitido: {topic}")
        self.client.publish(topic, payload, retain=retain)

    def comandar(self, dispositivo, estado):
        """Liga/desliga um dispositivo REGISTRADO. estado: 'ON' | 'OFF'."""
        if dispositivo not in devices.DISPOSITIVOS or estado not in ("ON", "OFF"):
            raise PermissionError("dispositivo/estado inválido")
        self._publicar(devices.DISPOSITIVOS[dispositivo]["topic_set"], estado)

    def enviar_whatsapp(self, texto, to=None):
        dados = {"text": texto}
        if to:
            dados["to"] = to
        self._publicar("bot/saida", json.dumps(dados, ensure_ascii=False))

    def aguardar_estado(self, dispositivo, esperado, timeout=3.0):
        """Espera o estado retornado pelo dispositivo (confirmação real, não presumida)."""
        fim = time.time() + timeout
        while time.time() < fim:
            if self.estados.get(dispositivo) == esperado:
                return True
            time.sleep(0.1)
        return self.estados.get(dispositivo) == esperado
