"""
API de Señal Temprana. El tablero (y cualquier otro sistema de la entidad) consume el modelo por aquí,
nunca leyendo la base o el archivo del modelo directamente: un solo punto de acceso, documentado en /docs.
"""
import os
import sys
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun.caracteristicas import CATEGORICAS, NUMERICAS, a_matriz, agregar_tasas_historicas, motivos_principales  # noqa: E402

motor = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
RUTA_MODELO = Path(os.environ.get("DIR_MODELOS", "/modelos")) / "modelo.joblib"
_paquete = None

app = FastAPI(title="Señal Temprana", version="1.0",
              description="Riesgo de adición en valor o prórroga de contratos públicos (SECOP II), estimado al firmar.")


def paquete():
    global _paquete
    if _paquete is None:
        _paquete = joblib.load(RUTA_MODELO)
    return _paquete


def consulta(sql, **p):
    with motor.connect() as cx:
        return [dict(r._mapping) for r in cx.execute(text(sql), p)]


@app.get("/salud")
def salud():
    n = consulta("SELECT count(*) AS n FROM contratos_riesgo")[0]["n"]
    return {"estado": "ok", "contratos_puntuados": n, "modelo_cargado": RUTA_MODELO.exists()}


@app.get("/metricas")
def metricas():
    return consulta("SELECT valor FROM metadatos WHERE clave = 'metricas'")[0]["valor"]


@app.get("/importancia")
def importancia():
    return consulta("SELECT * FROM importancia_variables ORDER BY importancia_shap DESC")


@app.get("/filtros")
def filtros():
    q = lambda c: [r["v"] for r in consulta(f"SELECT DISTINCT {c} AS v FROM contratos_riesgo WHERE {c} IS NOT NULL ORDER BY 1")]
    return {"anio_firma": q("anio_firma"), "tipo_de_contrato": q("tipo_de_contrato"), "departamento": q("departamento")}


@app.get("/ranking")
def ranking(anio: Optional[int] = None, tipo: Optional[str] = None, departamento: Optional[str] = None,
            solo_vigentes: bool = False, limite: int = Query(100, le=5000)):
    """Contratos ordenados de mayor a menor riesgo: la lista de priorización para auditoría."""
    cond, p = ["1=1"], {"limite": limite}
    if anio is not None:
        cond.append("anio_firma = :anio"); p["anio"] = anio
    if tipo:
        cond.append("tipo_de_contrato = :tipo"); p["tipo"] = tipo
    if departamento:
        cond.append("departamento = :dep"); p["dep"] = departamento
    if solo_vigentes:
        cond.append("censurado = 1")
    return consulta(f"""SELECT id_contrato, nombre_entidad, nit_entidad, tipo_de_contrato, modalidad_de_contratacion,
                               departamento, anio_firma, fecha_de_firma, precio_base, duracion_pactada_dias,
                               riesgo, percentil_en_anio, motivo_1, motivo_2, motivo_3, censurado, y
                        FROM contratos_riesgo WHERE {' AND '.join(cond)}
                        ORDER BY riesgo DESC, puntaje_crudo DESC LIMIT :limite""", **p)


@app.get("/contratos/{id_contrato}")
def contrato(id_contrato: str):
    fila = consulta("SELECT * FROM contratos_riesgo WHERE id_contrato = :i", i=id_contrato)
    if not fila:
        raise HTTPException(404, "Contrato no encontrado en el alcance")
    contrib = consulta("SELECT * FROM contribuciones_shap WHERE id_contrato = :i", i=id_contrato)[0]
    contrib.pop("id_contrato")
    return {"contrato": fila[0], "contribuciones": contrib}


@app.get("/entidades")
def entidades(limite: int = Query(50, le=1000), min_contratos: int = 20):
    return consulta("""SELECT * FROM resumen_entidades WHERE contratos >= :m
                       ORDER BY riesgo_medio DESC LIMIT :l""", m=min_contratos, l=limite)


@app.get("/entidades/{nit}")
def entidad(nit: str):
    r = consulta("SELECT * FROM resumen_entidades WHERE nit_entidad = :n", n=nit)
    if not r:
        raise HTTPException(404, "Entidad no encontrada")
    return {"resumen": r[0], "top_contratos": consulta(
        """SELECT id_contrato, tipo_de_contrato, anio_firma, precio_base, riesgo, motivo_1
           FROM contratos_riesgo WHERE nit_entidad = :n ORDER BY riesgo DESC LIMIT 20""", n=nit)}


@app.get("/departamentos")
def departamentos():
    return consulta("SELECT * FROM resumen_departamentos ORDER BY riesgo_medio DESC")


class ContratoNuevo(BaseModel):
    """Datos conocidos AL FIRMAR. Las variables que falten se tratan como desconocidas (el modelo lo admite)."""
    variables: dict = Field(..., examples=[{"tipo_de_contrato": "Obra", "departamento": "Antioquia",
                                            "log_precio_base": 20.5, "duracion_pactada_dias": 180,
                                            "oferente_unico": 1, "ent_contratos_previos": 40,
                                            "ent_desviaciones_previas": 15}])


@app.post("/puntuar")
def puntuar(c: ContratoNuevo):
    """Puntúa un contrato que no está en la base, con exactamente la misma transformación del entrenamiento."""
    pk = paquete()
    df = pd.DataFrame([c.variables])
    for col in ("prov_contratos_previos", "prov_desviaciones_previas", "ent_contratos_previos", "ent_desviaciones_previas"):
        if col not in df:
            df[col] = 0
    df = agregar_tasas_historicas(df, pk["p0"])
    desconocidas = [v for v in c.variables if v not in CATEGORICAS + NUMERICAS + [
        "prov_desviaciones_previas", "ent_desviaciones_previas"]]
    X = a_matriz(df, pk["categorias"])
    crudo = pk["modelo"].predict_proba(X)[:, 1]
    sv = pk["modelo"].predict(X, pred_contrib=True)[0, :-1]
    return {"riesgo": float(pk["calibrador"].predict(crudo)[0]), "motivos": motivos_principales(sv, pk["variables"]),
            "variables_ignoradas": desconocidas}
