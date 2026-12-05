import os
import sqlite3
import threading
import time


class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS leituras(ts REAL, sensor TEXT, valor REAL);
                CREATE INDEX IF NOT EXISTS ix_leituras ON leituras(sensor, ts);
                CREATE TABLE IF NOT EXISTS alertas(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    usuario TEXT, sensor TEXT, operador TEXT, valor REAL,
                    dispositivo TEXT, acao TEXT,
                    ativo INTEGER DEFAULT 1, disparado INTEGER DEFAULT 0, criado REAL
                );
                """)
            self.db.commit()

    # ---- leituras ----
    def add_leitura(self, sensor, valor, ts=None):
        with self.lock:
            self.db.execute(
                "INSERT INTO leituras VALUES (?,?,?)",
                (ts or time.time(), sensor, valor),
            )
            self.db.commit()

    def historico(self, sensor, desde, ate=None):
        with self.lock:
            cur = self.db.execute(
                "SELECT ts, valor FROM leituras WHERE sensor=? AND ts>=? AND ts<=? ORDER BY ts",
                (sensor, desde, ate or time.time() + 1),
            )
            return [(r["ts"], r["valor"]) for r in cur.fetchall()]

    def podar(self, dias):
        with self.lock:
            self.db.execute(
                "DELETE FROM leituras WHERE ts < ?", (time.time() - dias * 86400,)
            )
            self.db.commit()

    # ---- alertas ----
    def add_alerta(self, usuario, sensor, operador, valor, dispositivo=None, acao=None):
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO alertas(usuario,sensor,operador,valor,dispositivo,acao,criado) VALUES (?,?,?,?,?,?,?)",
                (usuario, sensor, operador, valor, dispositivo, acao, time.time()),
            )
            self.db.commit()
            return cur.lastrowid

    def contar_alertas(self, usuario):
        with self.lock:
            return self.db.execute(
                "SELECT COUNT(*) FROM alertas WHERE usuario=? AND ativo=1", (usuario,)
            ).fetchone()[0]

    def listar_alertas(self, usuario):
        with self.lock:
            cur = self.db.execute(
                "SELECT * FROM alertas WHERE usuario=? AND ativo=1 ORDER BY id",
                (usuario,),
            )
            return [dict(r) for r in cur.fetchall()]

    def alertas_do_sensor(self, sensor):
        with self.lock:
            cur = self.db.execute(
                "SELECT * FROM alertas WHERE sensor=? AND ativo=1", (sensor,)
            )
            return [dict(r) for r in cur.fetchall()]

    def remover_alerta(self, usuario, alerta_id):
        with self.lock:
            cur = self.db.execute(
                "UPDATE alertas SET ativo=0 WHERE id=? AND usuario=? AND ativo=1",
                (alerta_id, usuario),
            )
            self.db.commit()
            return cur.rowcount > 0

    def set_disparado(self, alerta_id, valor):
        with self.lock:
            self.db.execute(
                "UPDATE alertas SET disparado=? WHERE id=?", (valor, alerta_id)
            )
            self.db.commit()
