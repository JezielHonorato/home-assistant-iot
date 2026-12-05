import time
import config
import requests
import urllib.parse
from datetime import datetime, timezone


def _ts(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


class HA:
    def __init__(self):
        self.ativo = bool(config.HA_TOKEN)
        self._h = {"Authorization": f"Bearer {config.HA_TOKEN}"}

    def _get(self, caminho, params=None):
        r = requests.get(
            config.HA_URL + caminho, headers=self._h, params=params, timeout=5
        )
        r.raise_for_status()
        return r.json()

    def estado(self, entity_id):
        """-> (valor_float, idade_s) ou None."""
        if not self.ativo:
            return None
        try:
            d = self._get(f"/api/states/{entity_id}")
            return float(d["state"]), max(0.0, time.time() - _ts(d["last_updated"]))
        except Exception:
            return None

    def historico(self, entity_id, desde_ts):
        """-> [(ts, valor)] ou None (falha/indisponível)."""
        if not self.ativo:
            return None
        try:
            ini = datetime.fromtimestamp(desde_ts, tz=timezone.utc).isoformat()
            d = self._get(
                "/api/history/period/" + urllib.parse.quote(ini, safe=""),
                {
                    "filter_entity_id": entity_id,
                    "minimal_response": "1",
                    "no_attributes": "1",
                },
            )
            pontos = []
            for item in (d[0] if d else []):
                try:
                    pontos.append(
                        (
                            _ts(item.get("last_changed") or item["last_updated"]),
                            float(item["state"]),
                        )
                    )
                except (ValueError, KeyError):
                    continue  # 'unavailable', 'unknown'
            return pontos or None
        except Exception:
            return None
