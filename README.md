# Sistema IoT com Agente LLM

Sensor virtual → MQTT → Home Assistant (dashboard e alertas) → WhatsApp, com um agente de IA (Hermes via Ollama) que entende pedidos em linguagem natural e controla a casa dentro de regras de segurança.

```
Sensor ──MQTT──► Mosquitto ◄──► Home Assistant
                    ▲  │
        bot/entrada │  └ bot/saida
                    │        │
        Agente LLM ◄┘   Bot WhatsApp ◄──► WhatsApp
        (Ollama)
```

## Pré-requisitos

- Docker e Docker Compose
- [Ollama](https://ollama.com) com um modelo que suporte tool calling: `ollama pull hermes3:8b`
- Um número de WhatsApp para o bot (pode ser o seu mesmo, veja `MODO_MESMO_NUMERO` no passo 1)

## Como rodar

**1. Configurar**

```bash
cp .env.example .env
```

Edite o `.env`:

| Variável | Valor |
|---|---|
| `NUMEROS_AUTORIZADOS` | seu número com DDI e DDD, sem símbolos (ex.: `5584999999999`). Vários: separe por vírgula |
| `MODO_MESMO_NUMERO` | `true` se você vai usar o mesmo número do bot (conversa pelo chat "Você"); `false` se tiver outro número para o bot |
| `LLM_BASE_URL` / `LLM_MODEL` | padrão: Ollama no host (`http://host.docker.internal:11434/v1`, `hermes3:8b`) |

**2. Ativar o LLM (Ollama)**

*Opção A – Ollama instalado no seu computador:*

```bash
ollama pull hermes3:8b        # baixa o modelo (~5 GB, só uma vez)
ollama run hermes3:8b "oi"    # teste rápido; saia com /bye
```

O container do agente precisa alcançar o Ollama. No **Linux**, o Ollama escuta só em `127.0.0.1` por padrão e o container
não o enxerga. Libere:

```bash
sudo systemctl edit ollama
# adicione as linhas abaixo, salve e saia:
#   [Service]
#   Environment="OLLAMA_HOST=0.0.0.0"
sudo systemctl restart ollama
```

(No Windows/macOS com Docker Desktop normalmente não precisa; se der erro de conexão, defina a variável `OLLAMA_HOST=0.0.0.0` e reinicie o Ollama.)

*Opção B – Ollama dentro do Docker:*

```bash
docker compose --profile ollama up -d
docker exec ollama ollama pull hermes3:8b
```

e no `.env` use `LLM_BASE_URL=http://ollama:11434/v1`.

*Opção C – API na nuvem:* aponte `LLM_BASE_URL`, `LLM_MODEL` e `LLM_API_KEY` para um provedor compatível com a API da OpenAI e com tool calling.

Depois de subir o sistema (passo 3), confirme que o agente enxerga o modelo:

```bash
docker compose exec agente python -c "import requests; print(requests.get('http://host.docker.internal:11434/api/tags').status_code)"
```

Deve imprimir `200`. (Na opção B troque o endereço por `http://ollama:11434/api/tags`.)
A primeira resposta do modelo demora mais, pois ele é carregado na memória. Se seu computador for fraco, use um modelo menor (ex.: `qwen2.5:3b`) e ajuste `LLM_MODEL`.

**3. Subir tudo**

```bash
docker compose up -d --build
```

**4. Conectar o WhatsApp**

```bash
docker compose logs -f bot
```

Escaneie o QR code (WhatsApp > Aparelhos conectados > Conectar um aparelho) e espere `WhatsApp pronto!`.
Se o QR sair quebrado, aumente a largura do terminal.

**5. Configurar o Home Assistant**

1. Abra http://localhost:8123 e crie o usuário.
2. Configurações → Dispositivos e serviços → Adicionar integração → **MQTT** → broker `mosquitto`, porta `1883`.
3. Se necessário, reinicie: `docker compose restart homeassistant`. O dashboard **IoT Casa** aparece na barra lateral.
4. *(Opcional, recomendado)* Crie um token de longa duração (Perfil → Segurança) e coloque em `HA_TOKEN` no `.env`;
   depois `docker compose up -d agente`. Com o token o agente lê dados direto do HA.

**6. Testar**

No WhatsApp (chat "Você" no modo mesmo número, ou conversando com o bot), envie `/status` (testa o sistema) e depois
"Como está a temperatura?" (testa o LLM). No modo mesmo número as respostas chegam com 🤖.

## Como usar

**Comandos diretos** (funcionam sem o LLM):
`/status` · `/temperatura` · `/umidade` · `/ligar ventilador` · `/desligar ventilador` · `/ligar bomba 2` · `/alertas` · `/resumo` · `/ajuda`

**Linguagem natural:**
- "Tá quente aí? Liga o ventilador se passar de 28°."
- "Como foi a temperatura nas últimas 3 horas?"
- "Me avisa quando a umidade cair abaixo de 40%."

Ligar a **bomba** exige responder **SIM** em até 60 s e ela desliga sozinha após o tempo máximo (`BOMBA_MAX_MIN`).

**Cenários do sensor** (seletor no dashboard ou MQTT):
`normal` · `onda_calor` · `queda_umidade` · `falha_sensor`

```bash
docker exec mosquitto mosquitto_pub -t casa/sensor/cenario/set -m onda_calor
```

## Segurança (resumo)

Só números autorizados são atendidos · o agente só usa 7 ferramentas e só publica em tópicos de dispositivos cadastrados ·
ações sensíveis pedem confirmação · limite de 6 mensagens/min · log de auditoria em `agente/data/auditoria.jsonl` ·
se o LLM falhar, os comandos diretos e as automações do HA continuam.

## Problemas comuns

| Sintoma | Solução |
|---|---|
| "Entity not found" no dashboard | Adicione a integração MQTT (passo 5) e reinicie o HA. Confira se chegam dados: `docker exec mosquitto mosquitto_sub -t 'casa/#' -v` |
| Temperatura em °F | Configurações → Sistema → Geral → Sistema de unidades = Métrico; reinicie o HA |
| Bot: "profile appears to be in use" | `docker compose up -d --build bot`; se persistir, apague `bot/data/.wwebjs_auth` e escaneie o QR de novo |
| Bot não reage às mensagens | Confira o número em `NUMEROS_AUTORIZADOS` (com `55`) e veja `docker compose logs -f bot` |
| Agente responde "IA indisponível" | O Ollama não está acessível: rode o teste do passo 2, confira `ollama list`, o `LLM_BASE_URL` e o `OLLAMA_HOST=0.0.0.0` (Linux). Veja o erro em `docker compose logs agente` |

## Estrutura

```
docker-compose.yml   .env.example
sensor/        sensor virtual, dispositivos e cenários
bot/           ponte WhatsApp ↔ MQTT (whatsapp-web.js)
agente/        agente LLM: ferramentas, segurança, alertas, anomalias, resumo
homeassistant/ configuration.yaml, automations.yaml, dashboards/iot_casa.yaml
mosquitto/     configuração do broker
tests/         e2e_local.py (teste local com LLM simulado)
docs/          roteiro do vídeo e mensagens de teste
```

Teste local (sem Docker): `python tests/e2e_local.py` (requer `mosquitto`, `paho-mqtt`, `requests`).

## Avisos

- `whatsapp-web.js` é não oficial: há risco de bloqueio do número. Nunca versione `.env` nem `bot/data/` (já no `.gitignore`).
- O broker de laboratório não tem senha (porta exposta só em 127.0.0.1).

## Uso responsável de IA

Código, automações, dashboard e documentos foram gerados com apoio do assistente Claude (Anthropic) e revisados e
testados pelo(s) autor(es). *(Ajuste para refletir o que vocês de fato fizeram.)*