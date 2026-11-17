"""Puntuación compartida por la API (consulta en vivo, simulador) y el actualizador diario."""
import numpy as np
import pandas as pd

from .caracteristicas import VARIABLES, a_matriz, agregar_tasas_historicas
from .explicaciones import motivos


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
            "motivos_sube": motivos(contrib[i], VARIABLES, fila, paquete["p0"], 3, 1),
            "motivos_baja": motivos(contrib[i], VARIABLES, fila, paquete["p0"], 2, -1),
            "contribuciones": dict(zip(VARIABLES, map(float, contrib[i]))),
            "variables": {k: fila.get(k) for k in VARIABLES + ["prov_contratos_previos", "prov_desviaciones_previas",
                                                             "ent_contratos_previos", "ent_desviaciones_previas"]},
        })
    return salida
