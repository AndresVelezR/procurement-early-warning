"""Puntuación compartida por la API (consulta en vivo, simulador) y el actualizador diario."""
import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from .caracteristicas import VARIABLES, a_matriz, agregar_tasas_historicas
from .explicaciones import motivos


@lru_cache(maxsize=1)
def tasa_habitual() -> float | None:
    """«Lo habitual»: tasa de desviación de los terminados de 2025-2026 (validación del modelo en uso, metricas.json).
    Es la misma cifra que el tablero llama «lo habitual» (tablero/base.tasa_habitual)."""
    try:
        m = json.loads((Path(os.environ.get("DIR_MODELOS", "/modelos")) / "metricas.json").read_text())
        tabla = m["operativo"]["validacion"]["tabla"]
        return float(next(r["tasa_base"] for r in tabla if r["modelo"] == "LightGBM operativo (2021-2023)"))
    except (OSError, KeyError, StopIteration, ValueError):
        return None


def efectos_en_probabilidad(crudo: float, contribuciones: dict, calibrador) -> dict:
    """Cuántos puntos de probabilidad aporta cada característica a ESTE contrato, en la escala que ve el auditor.

    Los SHAP de LightGBM están en log-odds del puntaje sin calibrar (suman exactamente ese puntaje), así que no se
    pueden leer como porcentajes. Aquí, para cada característica por separado: probabilidad calibrada del contrato
    menos la que tendría si esa característica no aportara nada (su SHAP en 0, como en un contrato típico en ese
    rasgo). Resultado en fracción (0,20 = 20 puntos). No son aditivos entre sí: la calibración isotónica va por
    escalones, de modo que dos factores pueden mover lo mismo y la suma no tiene por qué dar la probabilidad."""
    if crudo is None or not contribuciones:
        return {}
    c = min(max(float(crudo), 1e-9), 1 - 1e-9)
    logit = np.log(c / (1 - c))
    nombres = [k for k, v in contribuciones.items() if v is not None]
    vals = np.array([float(contribuciones[k]) for k in nombres])
    riesgo = float(calibrador.predict([c])[0])
    sin = calibrador.predict(1 / (1 + np.exp(-(logit - vals))))
    return {k: riesgo - float(x) for k, x in zip(nombres, sin)}


def puntuar(filas: list[dict], paquete: dict) -> list[dict]:
    """filas: dicts con las variables crudas + historial (prov_/ent_ contratos_previos y desviaciones_previas)."""
    df = pd.DataFrame(filas)
    for c in ("prov_contratos_previos", "prov_desviaciones_previas", "ent_contratos_previos", "ent_desviaciones_previas"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0) if c in df else 0
    df = agregar_tasas_historicas(df, paquete["p0"])
    X = a_matriz(df, paquete["categorias"])
    crudo = paquete["modelo"].predict_proba(X)[:, 1]
    contrib = paquete["modelo"].predict(X, pred_contrib=True)[:, :-1]
    riesgo = paquete["calibrador"].predict(crudo)
    salida = []
    for i, fila in enumerate(df.to_dict("records")):
        fila = {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in fila.items()}
        salida.append({
            "riesgo": float(riesgo[i]), "puntaje_crudo": float(crudo[i]),
            "motivos_sube": motivos(contrib[i], VARIABLES, fila, paquete["p0"], 3, 1, tasa_habitual()),
            "motivos_baja": motivos(contrib[i], VARIABLES, fila, paquete["p0"], 2, -1, tasa_habitual()),
            "contribuciones": dict(zip(VARIABLES, map(float, contrib[i]))),
            "efectos": efectos_en_probabilidad(crudo[i], dict(zip(VARIABLES, map(float, contrib[i]))),
                                               paquete["calibrador"]),
            "variables": {k: fila.get(k) for k in VARIABLES + ["prov_contratos_previos", "prov_desviaciones_previas",
                                                             "ent_contratos_previos", "ent_desviaciones_previas"]},
        })
    return salida
