import json
import os
import threading
import time

import config

_lock = threading.Lock()


def log(evento, usuario=None, **dados):
    registro = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evento": evento,
        "usuario": usuario,
    }
    registro.update(dados)
    linha = json.dumps(registro, ensure_ascii=False, default=str)
    try:
        os.makedirs(os.path.dirname(config.AUDIT_PATH), exist_ok=True)
        with _lock, open(config.AUDIT_PATH, "a", encoding="utf-8") as f:
            f.write(linha + "\n")
    except OSError as e:
        print("AUDIT-ERRO:", e, linha, flush=True)
    print("AUDIT", linha, flush=True)
