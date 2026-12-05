const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const mqtt = require('mqtt');
const fs = require('fs');
const path = require('path');

// Remove travas antigas do Chromium (quando o container é recriado)
function limparTravas(dir, prof = 0) {
	if (prof > 4 || !fs.existsSync(dir)) return;
	for (const nome of fs.readdirSync(dir)) {
		const p = path.join(dir, nome);
		if (/^Singleton(Lock|Cookie|Socket)$/.test(nome)) {
			try { fs.rmSync(p, { force: true }); console.log('Trava removida:', p); } catch { }
		} else if (fs.statSync(p, { throwIfNoEntry: false })?.isDirectory()) {
			limparTravas(p, prof + 1);
		}
	}
}
limparTravas('/data/.wwebjs_auth');

// MODO_MESMO_NUMERO=true: você conversa com o bot pelo chat "Você" (mensagem para si mesmo)
const MODO_MESMO_NUMERO = String(process.env.MODO_MESMO_NUMERO || '').toLowerCase() === 'true';
const PREFIXO = '[BOT]: '; // marca as respostas do bot para ele não se ler de novo
const enviados = new Set(); // ids das mensagens enviadas pelo bot

const MQTT_URL = process.env.MQTT_URL || 'mqtt://mosquitto:1883';
const TOPIC_IN = 'bot/entrada';
const TOPIC_OUT = 'bot/saida';
const TOPIC_STATUS = 'bot/status';
const INTERVALO_ENVIO_MS = 1500; // espaçamento entre envios (reduz risco de bloqueio)

// ---------- allowlist ----------
const digitos = (n) => String(n || '').replace(/\D/g, '');

// Normaliza números (DDI 55 + DDD + 8 últimos dígitos) 9 na frente
const chave = (n) => {
	const d = digitos(n);
	return d.startsWith('55') && d.length >= 12 ? d.slice(0, 4) + d.slice(-8) : d;
};
const AUTORIZADOS = new Map();
(process.env.NUMEROS_AUTORIZADOS || '')
	.split(',')
	.map((s) => digitos(s))
	.filter(Boolean)
	.forEach((n) => AUTORIZADOS.set(chave(n), n));

if (AUTORIZADOS.size === 0) {
	console.error('ERRO: defina NUMEROS_AUTORIZADOS (ex.: 5584999999999). Encerrando por segurança.');
	process.exit(1);
}
console.log(`Números autorizados: ${AUTORIZADOS.size} | modo mesmo número: ${MODO_MESMO_NUMERO}`);

// ---------- MQTT ----------
const mq = mqtt.connect(MQTT_URL, {
	reconnectPeriod: 3000,
	will: { topic: TOPIC_STATUS, payload: 'offline', retain: true },
});
mq.on('connect', () => {
	console.log('MQTT conectado');
	mq.subscribe(TOPIC_OUT);
});
mq.on('error', (e) => console.error('MQTT erro:', e.message));

// ---------- WhatsApp ----------
const wa = new Client({
	authStrategy: new LocalAuth({ dataPath: '/data/.wwebjs_auth' }),
	puppeteer: {
		headless: true,
		executablePath: process.env.PUPPETEER_EXECUTABLE_PATH || undefined,
		args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'],
	},
});

let pronto = false;

wa.on('qr', (qr) => {
	console.log('Escaneie o QR code com o WhatsApp (Aparelhos conectados):');
	qrcode.generate(qr, { small: true });
});
wa.on('authenticated', () => console.log('WhatsApp autenticado'));
wa.on('auth_failure', (m) => console.error('Falha de autenticação:', m));
wa.on('ready', () => {
	pronto = true;
	console.log('WhatsApp pronto!');
	mq.publish(TOPIC_STATUS, 'online', { retain: true });
});
wa.on('disconnected', (r) => {
	pronto = false;
	console.error('WhatsApp desconectado:', r);
	mq.publish(TOPIC_STATUS, 'offline', { retain: true });
});

// Entrada: WhatsApp -> MQTT
function publicarEntrada(numero, msg) {
	if (!AUTORIZADOS.has(chave(numero))) {
		console.log(`Ignorado: número não autorizado (...${numero.slice(-4)})`);
		return;
	}
	const payload = { from: numero, text: msg.body || '', tipo: msg.type, ts: msg.timestamp };
	mq.publish(TOPIC_IN, JSON.stringify(payload));
	console.log(`-> ${TOPIC_IN} (...${numero.slice(-4)}): ${payload.text.slice(0, 60)}`);
}

// Mensagens de outras pessoas
wa.on('message', async (msg) => {
	try {
		if (msg.fromMe || msg.isStatus || msg.from.endsWith('@g.us') || msg.from.endsWith('@broadcast')) return;
		const contato = await msg.getContact();
		publicarEntrada(digitos(contato.number || msg.from), msg);
	} catch (e) {
		console.error('Erro ao tratar mensagem:', e.message);
	}
});

// Mensagens do mesmo numero
wa.on('message_create', async (msg) => {
	try {
		if (!MODO_MESMO_NUMERO || !msg.fromMe) return;
		if (enviados.has(msg.id._serialized)) return; // resposta do próprio bot
		if ((msg.body || '').startsWith(PREFIXO.trim())) return; // impedir loop

		const meuUser = wa.info && wa.info.wid && wa.info.wid.user;
		let self = msg.from === msg.to || (msg.to || '').startsWith(`${meuUser}@`);
		if (!self) {
			try {
				const chat = await msg.getChat();
				const ct = await chat.getContact();
				self = !!ct.isMe || chat.id.user === meuUser;
			} catch (e) { /* */ }
		}
		console.log(`[self-check] fromMe, para=...${String(msg.to).slice(0, 6)}… self=${self}`);
		if (!self) return;
		publicarEntrada(digitos(meuUser), msg);
	} catch (e) {
		console.error('Erro (self):', e.message);
	}
});

// Saída: MQTT -> WhatsApp (fila sequencial)
let fila = Promise.resolve();
const esperar = (ms) => new Promise((r) => setTimeout(r, ms));

async function enviar(numero, texto) {
	const id = await wa.getNumberId(numero); // resolve o ID correto (inclusive o "9")
	if (!id) throw new Error(`número sem WhatsApp: ...${numero.slice(-4)}`);
	const enviada = await wa.sendMessage(id._serialized, MODO_MESMO_NUMERO ? PREFIXO + texto : texto);
	if (enviada && enviada.id) {
		enviados.add(enviada.id._serialized);
		if (enviados.size > 500) enviados.delete(enviados.values().next().value);
	}
	console.log(`<- enviado para ...${numero.slice(-4)}`);
}

mq.on('message', (topic, buf) => {
	if (topic !== TOPIC_OUT) return;

	let dados;
	try {
		dados = JSON.parse(buf.toString());
	} catch {
		dados = { text: buf.toString() }; // aceita texto puro
	}
	if (typeof dados !== 'object' || dados === null) dados = { text: String(dados) };

	const texto = String(dados.text || '').trim();
	if (!texto) return;

	// Destinatários: só autorizados, nunca números arbitrários
	let destinos;
	if (dados.to) {
		const k = chave(dados.to);
		destinos = AUTORIZADOS.has(k) ? [AUTORIZADOS.get(k)] : [];
		if (!destinos.length) console.log('Saída bloqueada: destinatário não autorizado');
	} else {
		destinos = [...AUTORIZADOS.values()];
	}

	for (const n of destinos) {
		fila = fila
			.then(async () => {
				if (!pronto) throw new Error('WhatsApp ainda não está pronto');
				await enviar(n, texto);
				await esperar(INTERVALO_ENVIO_MS);
			})
			.catch((e) => console.error('Falha ao enviar:', e.message));
	}
});

wa.initialize();

process.on('SIGTERM', async () => {
	try { await wa.destroy(); } catch { }
	process.exit(0);
});
