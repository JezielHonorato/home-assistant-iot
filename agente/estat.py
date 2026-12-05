import statistics
import time


def hora(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def resumir(pontos, limiar_tendencia):
    """Retorna média, mín, máx, tendência. `pontos` ordenados por ts."""
    if len(pontos) < 2:
        return None
    vals = [v for _, v in pontos]
    t_min = min(pontos, key=lambda p: p[1])
    t_max = max(pontos, key=lambda p: p[1])

    terco = max(1, len(vals) // 3)
    ini = statistics.fmean(vals[:terco])
    fim = statistics.fmean(vals[-terco:])
    variacao = fim - ini
    if variacao > limiar_tendencia:
        tendencia = "subindo"
    elif variacao < -limiar_tendencia:
        tendencia = "descendo"
    else:
        tendencia = "estável"

    return {
        "amostras": len(vals),
        "media": round(statistics.fmean(vals), 2),
        "minimo": round(t_min[1], 2),
        "hora_minimo": hora(t_min[0]),
        "maximo": round(t_max[1], 2),
        "hora_maximo": hora(t_max[0]),
        "primeiro": round(vals[0], 2),
        "ultimo": round(vals[-1], 2),
        "variacao": round(variacao, 2),
        "tendencia": tendencia,
        "de": hora(pontos[0][0]),
        "ate": hora(pontos[-1][0]),
    }
