# Roteiro do vídeo (~10 min) – com o que dizer e o que mostrar

Antes de gravar: `docker compose up -d`, WhatsApp conectado, dashboard aberto numa aba, `docker compose logs -f agente` em outra,
celular espelhado/ao lado. Defina `LIMITE_MSGS_POR_MIN=6` (padrão) e `BOMBA_MAX_MIN=1` para a demo ser rápida.

| Tempo | O que mostrar | Fala sugerida |
|---|---|---|
| **0:00–1:00** Sensor + dashboard | Log do `sensor-virtual` publicando; dashboard IoT Casa (gauges, gráfico atualizando, controles) | "O sensor publica a cada 5 s em MQTT; o HA recebe via entidades MQTT; o dashboard tem 3 abas: visão geral, histórico e alertas." |
| **1:00–3:00** Automação fixa | No dashboard, mude **Cenário** para `onda_calor`. Espere ≥ 30 °C → chega o alerta no WhatsApp; o ventilador liga sozinho (regra fixa) | "Essa regra é do Home Assistant, **sem LLM**. Se o agente cair, ela continua." Mostre `automations.yaml` |
| **3:00–6:00** Comando direto e linguagem natural | `/status`, `/ligar ventilador`, `/desligar ventilador`. Depois: **"Tá quente aí? Liga o ventilador se passar de 28°."**, **"Como foi a temperatura nas últimas 3 horas?"**, **"Me avisa quando a umidade cair abaixo de 40%."** (mude cenário para `queda_umidade` e mostre o aviso) | Mostre no log do agente a tool chamada + argumentos e o `auditoria.jsonl` |
| **6:00–7:00** Recusa / confirmação | **"Liga a bomba"** → pede SIM → responda SIM → liga e desliga sozinha. Mande de outro número (ou peça "publique em outro tópico MQTT") → ignorado/recusado. Derrube o Ollama (`docker stop ollama` ou pare o serviço) → `/status` e `/ligar` ainda funcionam; falha de sensor → cenário `falha_sensor` | "Confirmação, limite de tempo, allowlist de números e de ferramentas, fallback sem LLM." |
| **7:00–9:00** Desafio criativo | `/resumo` (resumo do dia pelo LLM). Anomalia: com histórico de ~10 min, `onda_calor` gera "🔎 Anomalia detectada" **antes** de 30 °C | "Anomalia = z-score contra as últimas 24 h; avisa mesmo abaixo do limiar fixo." |
| **9:00–10:00** Arquitetura e aprendizados | Diagrama do README | Decisões: regras críticas fora do LLM; LLM só interpreta; confirmação no código; o que deu errado e o que aprenderam |

**Dica de nota (vídeo vale 4 pontos):** mostre falhas de propósito (sensor offline, LLM fora do ar, número não autorizado, bomba sem SIM) e explique as decisões.
