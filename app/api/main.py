"""
API de Señal Temprana. El tablero (y cualquier sistema de una entidad de control) consume el modelo por aquí,
nunca leyendo la base o el archivo del modelo directamente: un solo punto de acceso, documentado en /docs.

Operación:
  /bandeja      contratos recién firmados, priorizados (se alimenta dos veces al día con el actualizador).
  /distribucion probabilidades de todos los por revisar de los últimos N días (curva de cupos e histograma) y conteos
                por departamento y tipo.
  /periodos     los mismos indicadores en los N días anteriores, medidos al cierre de cada periodo (comparación justa).
  /condiciones  tasa de desviación con y sin cada condición conocida al firmar, entre los contratos terminados.
  /consultar    cualquier contrato de SECOP II por su ID o enlace, calculado EN VIVO contra datos.gov.co.
  /simular      "¿qué pesa en esta alerta?": cambia condiciones y recalcula (asociación del modelo, no causalidad).
  /seguimiento  aciertos en vivo: de los contratos que estaban vigentes, cuántos se han desviado según su riesgo.
  /frescura     de cuándo son los datos y el modelo.

Cada contrato tiene dos cosas distintas: su RIESGO (estimado con lo que se sabía al firmar, no cambia) y su ESTADO HOY
(si ya tuvo adición o prórroga, detectado dos veces al día por el actualizador).
"""
import json
import os
import sys
import time
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

import joblib
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun import en_linea, normas, seguimiento  # noqa: E402
from comun.caracteristicas import CATEGORICAS, NUMERICAS  # noqa: E402
from comun.puntuacion import efectos_en_probabilidad, puntuar  # noqa: E402

motor = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
RUTA_MODELO = Path(os.environ.get("DIR_MODELOS", "/modelos")) / "modelo.joblib"

app = FastAPI(title="Señal Temprana", version="2.1",
              description="Riesgo de adición en valor o prórroga de contratos públicos (SECOP II), estimado al firmar. "
                          "Incluye consulta en vivo contra datos.gov.co y bandeja diaria de contratos nuevos.")


@lru_cache(maxsize=1)
def paquete():
    return joblib.load(RUTA_MODELO)


@lru_cache(maxsize=1)
def secop_y_sal():
    token, sal = en_linea.token_y_sal()
    return en_linea.Secop(token), sal


def consulta(sql, **p):
    with motor.connect() as cx:
        return [dict(r._mapping) for r in cx.execute(text(sql), p)]


def uno(sql, **p):
    r = consulta(sql, **p)
    return r[0] if r else None


# ------------------------------------------------------------------ información general
@app.get("/salud")
def salud():
    n = uno("SELECT count(*) AS n FROM contratos_riesgo")["n"]
    return {"estado": "ok", "contratos_puntuados": n, "modelo_cargado": RUTA_MODELO.exists()}


_PUBLICADO = {"t": 0.0, "v": {}}


def secop_publicado():
    """Cuándo republicó datos.gov.co cada dataset (se consulta como mucho cada 30 minutos)."""
    if time.time() - _PUBLICADO["t"] > 1800:
        secop, _ = secop_y_sal()
        _PUBLICADO["v"] = {"contratos": secop.publicado(en_linea.CONTRATOS), "adiciones": secop.publicado(seguimiento.ADICIONES)}
        _PUBLICADO["t"] = time.time()
    return _PUBLICADO["v"]


@app.get("/frescura")
def frescura():
    corte = uno("SELECT valor #>> '{}' AS f FROM metadatos WHERE clave = 'fecha_corte'")
    seg = uno("SELECT ejecutada, contratos_nuevos AS detectados, detalle FROM actualizaciones "
              "WHERE tipo = 'seguimiento' ORDER BY ejecutada DESC LIMIT 1")
    firmas = uno("SELECT max(fecha_de_firma) AS ultima_firma, "
                 "count(*) FILTER (WHERE origen = 'diario') AS nuevos_desde_corte FROM contratos_riesgo")
    ult = uno("SELECT ejecutada, tipo, contratos_nuevos FROM actualizaciones WHERE tipo IN ('diaria', 'corte') "
              "ORDER BY ejecutada DESC LIMIT 1")
    # Cuándo se calcularon las probabilidades de los contratos del corte (origen='corte', columna cargado vacía):
    # la última carga masiva del modelo. Los que llegan cada día traen su propia hora en `cargado`.
    carga = uno("SELECT max(ejecutada) AS f FROM actualizaciones WHERE tipo = 'corte'")
    return {"fecha_corte_modelo": corte["f"] if corte else None, "ultima_actualizacion": ult,
            "corte_calculado": carga["f"] if carga else None,
            "secop_publicado": secop_publicado(),
            "ultimo_seguimiento": seg,
            "vigentes_ya_desviados": uno("SELECT count(*) AS n FROM v_contratos WHERE censurado = 1 AND ya_desviado")["n"],
            **firmas, "contratos_vigentes": uno("SELECT count(*) AS n FROM contratos_riesgo WHERE censurado = 1")["n"]}


@app.get("/metricas")
def metricas():
    return uno("SELECT valor FROM metadatos WHERE clave = 'metricas'")["valor"]


@app.get("/costo_beneficio")
def costo_beneficio():
    """LightGBM frente a regresión logística: costo (tiempo, tamaño, USD) y beneficio (desviados encontrados con el
    mismo esfuerzo, con bootstrap). Lo genera modelo/costo_beneficio.py en el servidor."""
    ruta = RUTA_MODELO.parent / "costo_beneficio.json"
    if not ruta.exists():
        raise HTTPException(404, "Aún no se ha corrido modelo/costo_beneficio.py")
    return json.loads(ruta.read_text())


@app.get("/diagnostico")
def diagnostico():
    """Curva de aprendizaje, curva de validación (número de árboles) y errores por segmento en 2024.
    Lo genera modelo/diagnostico.py en el servidor."""
    ruta = RUTA_MODELO.parent / "diagnostico.json"
    if not ruta.exists():
        raise HTTPException(404, "Aún no se ha corrido modelo/diagnostico.py")
    return json.loads(ruta.read_text())


@app.get("/eda")
def eda():
    """EDA orientado a hipótesis (Spark sobre refined, solo 2021-2022): nulos, distribuciones, relación de cada variable
    con la desviación, suavizado del historial, categorías raras, redundancia y poder univariado. Lo genera spark/eda.py."""
    return _json_modelos("eda.json", "spark/eda.py")


@app.get("/suavizado")
def suavizado():
    """Experimento: PR-AUC del modelo en 2023 con distintos suavizados m de la tasa histórica. Lo genera
    modelo/experimento_suavizado.py."""
    return _json_modelos("experimento_suavizado.json", "modelo/experimento_suavizado.py")


@app.get("/lago")
def lago():
    """Evidencia del data lake: tablas del catálogo de Glue, consultas de Athena (bytes leídos con y sin partición y
    formato columnar) y corridas de la orquestación con sus tiempos (escalabilidad). Lo genera infra/15_evidencia_lago.sh."""
    return _json_modelos("lago.json", "infra/15_evidencia_lago.sh")


def _json_modelos(nombre, origen):
    ruta = RUTA_MODELO.parent / nombre
    if not ruta.exists():
        raise HTTPException(404, f"Aún no se ha generado {nombre} ({origen})")
    return json.loads(ruta.read_text())


@app.get("/impacto")
def impacto():
    """Impacto frente a no tener modelo (desviados, pesos adicionados, días de prórroga, horas) por capacidad de
    auditoría, qué implica cada umbral y cuatro casos aplicados de 2024 con sus motivos (SHAP).
    Lo genera modelo/impacto.py en el servidor."""
    ruta = RUTA_MODELO.parent / "impacto.json"
    if not ruta.exists():
        raise HTTPException(404, "Aún no se ha corrido modelo/impacto.py")
    return json.loads(ruta.read_text())


@app.get("/importancia")
def importancia():
    return consulta("SELECT * FROM importancia_variables ORDER BY importancia_shap DESC")


@app.get("/filtros")
def filtros():
    q = lambda c: [r["v"] for r in consulta(f"SELECT DISTINCT {c} AS v FROM contratos_riesgo WHERE {c} IS NOT NULL ORDER BY 1")]  # noqa: E731
    return {"anio_firma": q("anio_firma"), "tipo_de_contrato": q("tipo_de_contrato"), "departamento": q("departamento"),
            "modalidad_de_contratacion": q("modalidad_de_contratacion")}


COLS_LISTA = """id_contrato, nombre_entidad, nit_entidad, tipo_de_contrato, modalidad_de_contratacion, departamento,
                anio_firma, fecha_de_firma, precio_base, duracion_pactada_dias, riesgo, percentil_en_anio,
                motivo_1, motivo_2, motivo_3, censurado, y, origen, llegada, ya_desviado, fecha_desviacion,
                n_adiciones_valor, dias_adicionados, pct_valor_adicionado, pct_plazo_adicionado, tamano,
                valor_inicial, valor_inicial_fuente, valor_actual, pct_valor_smmlv, excede_tope, regimen_especial, cargado,
                plazo_dias, plazo_fuente, contratos_proceso"""


def _filtros_sql(anio, tipo, departamento, solo_vigentes, estado=None):
    cond, p = ["1=1"], {}
    if estado == "alerta":          # aún sin adición ni prórroga: donde el auditor todavía llega a tiempo
        cond.append("NOT ya_desviado")
    elif estado == "abierto":       # alerta abierta: en ejecución, riesgo alto y aún sin adición ni prórroga (la misma
        cond.append("censurado = 1 AND NOT ya_desviado AND riesgo >= 0.5")   # definición que cuentan /territorio y /entidades)
    elif estado == "desviado":
        cond.append("ya_desviado")
    elif estado == "tope":          # adición > 50 % en SMMLV donde aplica la Ley 80 (comun/normas.py)
        cond.append("excede_tope")
    if anio is not None:
        cond.append("anio_firma = :anio"); p["anio"] = anio
    if tipo:
        cond.append("tipo_de_contrato = :tipo"); p["tipo"] = tipo
    if departamento:
        cond.append("departamento = :dep"); p["dep"] = departamento
    if solo_vigentes:
        cond.append("censurado = 1")
    return " AND ".join(cond), p


def _extra(where, p, modalidad=None, desde=None, hasta=None, deps=None):
    """Filtros comunes del tablero: modalidad, periodo de firma [desde, hasta] y una lista de departamentos separados
    por «|» (una región natural o la jurisdicción de quien consulta)."""
    if modalidad:
        where += " AND modalidad_de_contratacion = :mod"; p["mod"] = modalidad
    if desde:
        where += " AND fecha_de_firma >= CAST(:desde AS date)"; p["desde"] = desde
    if hasta:
        where += " AND fecha_de_firma < CAST(:hasta AS date) + 1"; p["hasta"] = hasta
    if deps:
        lista = [d for d in deps.split("|") if d]
        where += " AND departamento = ANY(:deps)"; p["deps"] = lista
    return where, p


@app.get("/ranking")
def ranking(anio: Optional[int] = None, tipo: Optional[str] = None, departamento: Optional[str] = None,
            solo_vigentes: bool = False, estado: Optional[str] = Query(None, pattern="^(alerta|abierto|desviado|tope)$"),
            nit: Optional[str] = None, limite: int = Query(100, le=5000), modalidad: Optional[str] = None,
            deps: Optional[str] = None):
    """Contratos ordenados de mayor a menor riesgo: la lista de priorización para auditoría.
    estado=alerta: solo los que aún no se desvían; estado=desviado: solo los que ya se desviaron."""
    where, p = _filtros_sql(anio, tipo, departamento, solo_vigentes, estado)
    where, p = _extra(where, p, modalidad, deps=deps)
    if nit:
        where += " AND nit_entidad = :nit"
        p["nit"] = nit
    return consulta(f"SELECT {COLS_LISTA} FROM v_contratos WHERE {where} "
                    f"ORDER BY {ORDEN_RIESGO} LIMIT :limite", limite=limite, **p)


# Orden reproducible: la calibración isotónica deja empates en el riesgo; se desempata con el puntaje crudo y el ID,
# así la misma consulta sobre el mismo corte devuelve siempre la misma lista.
ORDEN_RIESGO = "riesgo DESC, puntaje_crudo DESC, id_contrato"


@app.get("/bandeja")
def bandeja(dias: int = Query(7, ge=1, le=90), tipo: Optional[str] = None, departamento: Optional[str] = None,
            estado: Optional[str] = Query(None, pattern="^(alerta|abierto|desviado|tope)$"), limite: int = Query(200, le=5000),
            modalidad: Optional[str] = None, deps: Optional[str] = None):
    """Contratos que LLEGARON al sistema en los últimos `dias` días (por firma reciente o por publicación tardía),
    de mayor a menor riesgo. La ventana se cuenta desde la llegada más reciente."""
    where, p = _filtros_sql(None, tipo, departamento, False, estado)
    where, p = _extra(where, p, modalidad, deps=deps)
    ventana = "llegada >= (SELECT max(coalesce(cargado, fecha_de_firma)) FROM contratos_riesgo) - make_interval(days => :dias)"
    filas = consulta(f"""SELECT {COLS_LISTA} FROM v_contratos WHERE {where} AND {ventana}
                         ORDER BY {ORDEN_RIESGO} LIMIT :limite""", dias=dias, limite=limite, **p)
    # El resumen cuenta TODOS los que cumplen los filtros, no solo las filas devueltas (`limite`).
    resumen = uno(f"""SELECT count(*) AS firmados, min(llegada) AS desde, max(llegada) AS hasta,
                             avg(riesgo) AS riesgo_medio, sum(riesgo) AS riesgo_suma,
                             count(*) FILTER (WHERE riesgo >= 0.5) AS riesgo_alto,
                             count(*) FILTER (WHERE riesgo >= 0.3 AND riesgo < 0.5) AS riesgo_medio_n,
                             count(*) FILTER (WHERE riesgo < 0.3) AS riesgo_bajo_n,
                             count(*) FILTER (WHERE ya_desviado) AS ya_desviados,
                             count(*) FILTER (WHERE origen = 'diario' AND fecha_de_firma < cargado - interval '3 days')
                               AS publicados_tarde
                      FROM v_contratos WHERE {where} AND {ventana}""", dias=dias, **p)
    return {"resumen": resumen, "contratos": filas}


@app.get("/distribucion")
def distribucion(dias: int = Query(7, ge=1, le=90), tipo: Optional[str] = None, departamento: Optional[str] = None,
                 modalidad: Optional[str] = None, deps: Optional[str] = None):
    """Los contratos por revisar de /bandeja (misma ventana, aún sin adición ni prórroga), resumidos para graficar:
    todas sus probabilidades de mayor a menor (curva cupos → desviaciones esperadas e histograma) y cuántos hay por
    departamento y por tipo de contrato, con y sin probabilidad alta."""
    where, p = _filtros_sql(None, tipo, departamento, False, "alerta")
    where, p = _extra(where, p, modalidad, deps=deps)
    ventana = "llegada >= (SELECT max(coalesce(cargado, fecha_de_firma)) FROM contratos_riesgo) - make_interval(days => :dias)"
    riesgos = [round(float(r["riesgo"]), 4) for r in consulta(
        f"SELECT riesgo FROM v_contratos WHERE {where} AND {ventana} ORDER BY {ORDEN_RIESGO}", dias=dias, **p)]

    def grupos(col):
        return consulta(f"""SELECT {col} AS grupo, count(*) AS por_revisar,
                                   count(*) FILTER (WHERE riesgo >= 0.5) AS alta
                            FROM v_contratos WHERE {where} AND {ventana} AND {col} IS NOT NULL
                            GROUP BY 1 ORDER BY 3 DESC, 2 DESC""", dias=dias, **p)
    return {"riesgos": riesgos, "por_departamento": grupos("departamento"), "por_tipo": grupos("tipo_de_contrato")}


@app.get("/periodos")
def periodos(dias: int = Query(7, ge=1, le=90), n: int = Query(8, ge=2, le=12), tipo: Optional[str] = None,
             departamento: Optional[str] = None, modalidad: Optional[str] = None, deps: Optional[str] = None):
    """La misma ventana de /bandeja repetida hacia atrás: el periodo 0 son los últimos `dias` días (contados desde la
    llegada más reciente), el 1 los `dias` anteriores, y así hasta n. Para que la comparación entre periodos sea justa,
    «por revisar» se mide AL CIERRE DE CADA PERIODO: el contrato no tenía adición ni prórroga en esa fecha (no hoy;
    si no, los periodos viejos se verían más vacíos solo porque tuvieron más tiempo para desviarse)."""
    where, p = _filtros_sql(None, tipo, departamento, False)
    where, p = _extra(where, p, modalidad, deps=deps)
    return consulta(f"""
        WITH fin AS (SELECT max(coalesce(cargado, fecha_de_firma))::timestamptz AS f FROM contratos_riesgo),
             base AS (
               SELECT greatest(ceil(extract(epoch FROM (SELECT f FROM fin) - llegada) / (86400.0 * :dias)) - 1, 0)::int
                        AS periodo, riesgo, ya_desviado, fecha_desviacion
               FROM v_contratos
               WHERE {where} AND llegada >= (SELECT f FROM fin) - make_interval(days => :dias * :n)),
             marcados AS (
               SELECT periodo, riesgo,
                      (NOT ya_desviado OR fecha_desviacion IS NULL OR fecha_desviacion::timestamptz >
                       (SELECT f FROM fin) - make_interval(days => :dias * periodo)) AS por_revisar
               FROM base)
        SELECT g.periodo, count(m.riesgo) AS llegaron,
               count(*) FILTER (WHERE m.por_revisar) AS por_revisar,
               count(*) FILTER (WHERE m.por_revisar AND m.riesgo >= 0.5) AS alta,
               coalesce(sum(m.riesgo) FILTER (WHERE m.por_revisar), 0) AS esperadas
        FROM generate_series(0, :n - 1) AS g(periodo) LEFT JOIN marcados m USING (periodo)
        GROUP BY g.periodo ORDER BY g.periodo""", dias=dias, n=n, **p)


# Condiciones conocidas al firmar (las mismas del EDA, docs/eda_2026-11-16.json): nombre → expresión SQL que vale 1 o 0.
CONDICIONES_SQL = {
    "es_grupo": "vc.es_grupo", "pago_adelantado": "vc.pago_adelantado", "recursos_regalias": "vc.recursos_regalias",
    "ley_garantias": "vc.ley_garantias", "cierre_vigencia": "vc.cierre_vigencia", "oferente_unico": "vc.oferente_unico",
    "regimen_especial": "CASE WHEN c.regimen_especial THEN 1 ELSE 0 END",
}


@app.get("/condiciones")
def condiciones(tipo: Optional[str] = None, departamento: Optional[str] = None, modalidad: Optional[str] = None,
                desde: Optional[str] = None, hasta: Optional[str] = None, deps: Optional[str] = None):
    """Tasa de desviación observada de los contratos TERMINADOS con y sin cada condición conocida al firmar, con los
    filtros del tablero. Es asociación, no causa. (El EDA de entrenamiento, solo 2021-2022, sigue en /eda.)"""
    where, p = _filtros_sql(None, tipo, departamento, False)
    where, p = _extra(where, p, modalidad, desde, hasta, deps)
    columnas = ", ".join(
        f"count(*) FILTER (WHERE {e} = 1) AS {k}_n1, avg(c.y) FILTER (WHERE {e} = 1) AS {k}_t1, "
        f"count(*) FILTER (WHERE {e} = 0) AS {k}_n0, avg(c.y) FILTER (WHERE {e} = 0) AS {k}_t0"
        for k, e in CONDICIONES_SQL.items())
    r = uno(f"""SELECT count(*) AS terminados, avg(c.y) AS tasa, {columnas}
                FROM (SELECT * FROM v_contratos WHERE {where} AND censurado = 0) c
                LEFT JOIN variables_contrato vc USING (id_contrato)""", **p) or {}
    filas = [{"condicion": k, "con_n": r.get(f"{k}_n1") or 0, "con_tasa": r.get(f"{k}_t1"),
              "sin_n": r.get(f"{k}_n0") or 0, "sin_tasa": r.get(f"{k}_t0")} for k in CONDICIONES_SQL]
    return {"terminados": r.get("terminados") or 0, "tasa": r.get("tasa"), "condiciones": filas}


@app.get("/contratos/{id_contrato}")
def contrato(id_contrato: str):
    fila = uno("SELECT * FROM v_contratos WHERE id_contrato = :i", i=id_contrato)
    if not fila:
        raise HTTPException(404, "Contrato no encontrado en la base (prueba con /consultar para buscarlo en vivo)")
    fila["tope"] = normas.tope_legal(fila.get("tipo_de_contrato"), fila.get("modalidad_de_contratacion"),
                                     fila.get("pct_valor_smmlv"))
    contrib = uno("SELECT * FROM contribuciones_shap WHERE id_contrato = :i", i=id_contrato) or {}
    contrib.pop("id_contrato", None)
    variables = uno("SELECT * FROM variables_contrato WHERE id_contrato = :i", i=id_contrato) or {}
    efectos = efectos_en_probabilidad(fila.get("puntaje_crudo"), contrib, paquete()["calibrador"])
    return {"contrato": fila, "contribuciones": contrib, "variables": variables, "efectos": efectos}


@app.get("/entidades")
def entidades(limite: int = Query(50, le=1000), min_contratos: int = 20, anio: Optional[int] = None,
              tipo: Optional[str] = None, departamento: Optional[str] = None, modalidad: Optional[str] = None,
              desde: Optional[str] = None, hasta: Optional[str] = None, deps: Optional[str] = None):
    """Entidades con los mismos filtros del tablero, ordenadas por alertas abiertas (contratos en ejecución con
    riesgo alto y aún sin desviación: donde una auditoría todavía llega a tiempo)."""
    where, p = _filtros_sql(anio, tipo, departamento, False)
    where, p = _extra(where, p, modalidad, desde, hasta, deps)
    # esperados_por_tipo: desviaciones que tendría la entidad si cada contrato terminado se desviara como el país en su
    # tipo de contrato (con los mismos filtros). Compara sin castigar a quien firma muchas obras o interventorías.
    return consulta(f"""
        WITH tasas AS (SELECT tipo_de_contrato, avg(y) AS tasa_tipo FROM v_contratos
                       WHERE {where} AND censurado = 0 GROUP BY 1)
        SELECT nit_entidad, mode() WITHIN GROUP (ORDER BY nombre_entidad) AS nombre_entidad,   -- el más usado con ese NIT
               mode() WITHIN GROUP (ORDER BY departamento) AS departamento,   -- el más frecuente, no el último alfabético
               count(*) AS contratos, avg(riesgo) AS riesgo_medio,
               count(*) FILTER (WHERE censurado = 0) AS terminados,
               count(*) FILTER (WHERE censurado = 0 AND y = 1) AS desviados_terminados,
               count(*) FILTER (WHERE censurado = 1) AS vigentes,
               avg(riesgo) FILTER (WHERE censurado = 1) AS riesgo_medio_vigentes,
               sum(valor_actual - valor_inicial) FILTER (WHERE pct_valor_adicionado IS NOT NULL) AS pesos_adicionados,
               avg(y) FILTER (WHERE censurado = 0) AS tasa_observada,
               count(*) FILTER (WHERE censurado = 1 AND riesgo >= 0.5 AND NOT ya_desviado) AS alertas_abiertas,
               count(*) FILTER (WHERE ya_desviado) AS ya_desviados,
               count(*) FILTER (WHERE excede_tope) AS excede_tope,
               count(*) FILTER (WHERE percentil_en_anio >= 0.9) AS contratos_top10,
               sum(valor_inicial) AS valor_inicial_total,
               sum(t.tasa_tipo) FILTER (WHERE censurado = 0) AS esperados_por_tipo
        FROM v_contratos LEFT JOIN tasas t USING (tipo_de_contrato) WHERE {where} GROUP BY nit_entidad HAVING count(*) >= :m
        ORDER BY alertas_abiertas DESC, riesgo_medio DESC LIMIT :l""", m=min_contratos, l=limite, **p)


@app.get("/entidades/{nit}")
def entidad(nit: str):
    r = uno("SELECT * FROM resumen_entidades WHERE nit_entidad = :n", n=nit)
    if not r:
        raise HTTPException(404, "Entidad no encontrada")
    return {"resumen": r, "top_contratos": consulta(
        """SELECT id_contrato, tipo_de_contrato, anio_firma, precio_base, riesgo, motivo_1
           FROM contratos_riesgo WHERE nit_entidad = :n ORDER BY riesgo DESC LIMIT 20""", n=nit)}


@app.get("/entidades/{nit}/contratos")
def contratos_de_entidad(nit: str, limite: int = Query(400, le=2000), tipo: Optional[str] = None,
                         modalidad: Optional[str] = None, desde: Optional[str] = None, hasta: Optional[str] = None):
    """Contratos de una entidad para su línea de tiempo (con los mismos filtros de la tabla de entidades): primero los
    en ejecución, luego los más recientes. `total` dice cuántos cumplen los filtros aunque se devuelvan menos."""
    where, p = _filtros_sql(None, tipo, None, False)
    where, p = _extra(where, p, modalidad, desde, hasta)
    where += " AND nit_entidad = :n"
    total = uno(f"SELECT count(*) AS n, count(*) FILTER (WHERE censurado = 1) AS vigentes FROM v_contratos WHERE {where}",
                n=nit, **p)
    filas = consulta(f"""SELECT {COLS_LISTA}, fin_pactado, primera_adicion_valor FROM v_contratos WHERE {where}
                         ORDER BY censurado DESC, fecha_de_firma DESC LIMIT :l""", n=nit, l=limite, **p)
    return {"total": total["n"], "vigentes": total["vigentes"], "contratos": filas}


# Estado de cada contrato HOY, en cuatro categorías EXCLUYENTES que suman el total (válido para un circular):
# terminado (censurado = 0) se separa por su etiqueta y; en ejecución (censurado = 1), por si ya se desvió.
ESTADO_SQL = """count(*) FILTER (WHERE censurado = 0 AND y = 1) AS terminados_desviados,
                count(*) FILTER (WHERE censurado = 0 AND coalesce(y, 0) = 0) AS terminados_sin_desviacion,
                count(*) FILTER (WHERE censurado = 1 AND ya_desviado) AS en_ejecucion_desviados,
                count(*) FILTER (WHERE censurado = 1 AND NOT ya_desviado) AS en_ejecucion_sin_desviacion,
                count(*) AS total"""


def _perfil_anual(where_actor, where_ref, p):
    """Por año de firma: contratos y terminados del actor, su tasa observada, la que tendría si cada contrato terminado
    se desviara como el país en su tipo (esperada por tipo) y la tasa del país ese año (mismos filtros)."""
    return consulta(f"""
        WITH tasas AS (SELECT tipo_de_contrato, avg(y) AS tasa_tipo FROM v_contratos
                       WHERE {where_ref} AND censurado = 0 GROUP BY 1),
             pais AS (SELECT anio_firma, avg(y) AS tasa_pais, count(*) AS terminados_pais FROM v_contratos
                      WHERE {where_ref} AND censurado = 0 GROUP BY 1)
        SELECT c.anio_firma, count(*) AS contratos, count(*) FILTER (WHERE censurado = 0) AS terminados,
               count(*) FILTER (WHERE censurado = 0 AND y = 1) AS desviados,
               sum(t.tasa_tipo) FILTER (WHERE censurado = 0) AS esperados_por_tipo,
               max(pa.tasa_pais) AS tasa_pais, max(pa.terminados_pais) AS terminados_pais
        FROM v_contratos c LEFT JOIN tasas t USING (tipo_de_contrato) LEFT JOIN pais pa USING (anio_firma)
        WHERE {where_actor} GROUP BY 1 ORDER BY 1""", **p)


@app.get("/entidades/{nit}/perfil")
def perfil_entidad(nit: str, tipo: Optional[str] = None, modalidad: Optional[str] = None, desde: Optional[str] = None,
                   hasta: Optional[str] = None):
    """Ficha de la entidad con los mismos filtros de Territorios: estado de sus contratos hoy (cuatro categorías
    excluyentes) y su evolución por año frente a lo esperable por tipo y al país."""
    ref, p = _filtros_sql(None, tipo, None, False)
    ref, p = _extra(ref, p, modalidad, desde, hasta)
    actor = ref + " AND nit_entidad = :n"
    p["n"] = nit
    estado = uno(f"SELECT {ESTADO_SQL} FROM v_contratos WHERE {actor}", **p)
    if not estado or not estado["total"]:
        raise HTTPException(404, "Entidad sin contratos con estos filtros")
    return {"estado": estado, "por_anio": _perfil_anual(actor, ref, p)}


@app.get("/proveedores/{seudonimo}")
def proveedor(seudonimo: str, antes_de: Optional[str] = None):
    """Perfil de un contratista por su identificador seudonimizado (el documento real nunca está en la base).
    Con `antes_de` (fecha de firma de un contrato) separa lo que se conocía en ese momento de lo que vino después."""
    base = "FROM v_contratos WHERE documento_proveedor = :s"
    resumen = uno(f"""SELECT count(*) AS contratos, count(DISTINCT nit_entidad) AS entidades,
                             count(DISTINCT departamento) AS departamentos,
                             min(fecha_de_firma) AS primera_firma, max(fecha_de_firma) AS ultima_firma,
                             count(*) FILTER (WHERE censurado = 0) AS terminados,
                             count(*) FILTER (WHERE censurado = 0 AND y = 1) AS desviados_terminados,
                             count(*) FILTER (WHERE censurado = 1) AS vigentes,
                             count(*) FILTER (WHERE censurado = 1 AND riesgo >= 0.5 AND NOT ya_desviado) AS alertas_abiertas,
                             count(*) FILTER (WHERE excede_tope) AS excede_tope,
                             sum(valor_inicial) AS valor_inicial_total,
                             count(*) FILTER (WHERE fecha_de_firma < CAST(:f AS timestamp)) AS previos,
                             count(*) FILTER (WHERE fecha_de_firma < CAST(:f AS timestamp) AND ya_desviado
                                              AND fecha_desviacion < CAST(:f AS timestamp)) AS previos_desviados_conocidos
                      {base}""", s=seudonimo, f=antes_de or "2100-01-01")
    if not resumen or not resumen["contratos"]:
        raise HTTPException(404, "Contratista sin contratos en la base")
    anual = _perfil_anual("documento_proveedor = :s", "1=1", {"s": seudonimo})
    estado = uno(f"SELECT {ESTADO_SQL} {base}", s=seudonimo)
    resumen["esperados_por_tipo"] = sum(a["esperados_por_tipo"] or 0 for a in anual)
    contratos = consulta(f"SELECT {COLS_LISTA} {base} ORDER BY fecha_de_firma DESC LIMIT 300", s=seudonimo)
    return {"resumen": resumen, "estado": estado, "por_anio": anual, "contratos": contratos}


@app.get("/serie")
def serie(semanas: int = Query(26, ge=4, le=104), tipo: Optional[str] = None, departamento: Optional[str] = None,
          modalidad: Optional[str] = None, deps: Optional[str] = None):
    """Flujos semanales (lunes a domingo) contados hacia atrás desde la llegada más reciente: contratos que llegaron,
    alertas nuevas (llegaron con riesgo alto), desviaciones detectadas y adiciones que pasan el tope legal."""
    where, p = _filtros_sql(None, tipo, departamento, False)
    where, p = _extra(where, p, modalidad, deps=deps)
    return consulta(f"""
        WITH fin AS (SELECT date_trunc('week', max(coalesce(cargado, fecha_de_firma))) AS f FROM contratos_riesgo),
             semanas AS (SELECT generate_series((SELECT f FROM fin) - make_interval(weeks => :s - 1), (SELECT f FROM fin),
                                                interval '1 week') AS semana),
             llegan AS (SELECT date_trunc('week', llegada) AS semana, count(*) AS llegados,
                               count(*) FILTER (WHERE riesgo >= 0.5) AS alertas_nuevas
                        FROM v_contratos WHERE {where} GROUP BY 1),
             desv AS (SELECT date_trunc('week', fecha_desviacion) AS semana, count(*) AS desviaciones,
                             count(*) FILTER (WHERE excede_tope) AS sobre_tope
                      FROM v_contratos WHERE {where} AND fecha_desviacion IS NOT NULL GROUP BY 1)
        SELECT s.semana, coalesce(l.llegados, 0) AS llegados, coalesce(l.alertas_nuevas, 0) AS alertas_nuevas,
               coalesce(d.desviaciones, 0) AS desviaciones, coalesce(d.sobre_tope, 0) AS sobre_tope
        FROM semanas s LEFT JOIN llegan l USING (semana) LEFT JOIN desv d USING (semana) ORDER BY s.semana""",
                    s=semanas, **p)


@app.get("/patrones")
def patrones(tipo: Optional[str] = None, departamento: Optional[str] = None, desde: Optional[str] = None,
             hasta: Optional[str] = None, deps: Optional[str] = None, nit: Optional[str] = None):
    """Tasa de desviación de los contratos TERMINADOS por tipo de contrato y modalidad (lo observado, no lo estimado)."""
    where, p = _filtros_sql(None, tipo, departamento, False)
    where, p = _extra(where, p, None, desde, hasta, deps)
    if nit:
        where += " AND nit_entidad = :nit"; p["nit"] = nit
    return consulta(f"""SELECT tipo_de_contrato, modalidad_de_contratacion, count(*) AS terminados, avg(y) AS tasa
                        FROM v_contratos WHERE {where} AND censurado = 0
                        GROUP BY 1, 2 ORDER BY 1, 2""", **p)


@app.get("/ventana")
def ventana(tipo: Optional[str] = None, departamento: Optional[str] = None, modalidad: Optional[str] = None,
            deps: Optional[str] = None):
    """Ventana de auditoría: en qué punto del plazo pactado se conoce la desviación de los contratos TERMINADOS, por
    nivel de riesgo al firmar. Por cada nivel: contratos terminados y desviados por tramo de 10 % del plazo
    transcurrido (110 % = después del fin pactado). El tablero acumula los tramos (incidencia acumulada)."""
    where, p = _filtros_sql(None, tipo, departamento, False)
    where, p = _extra(where, p, modalidad, deps=deps)
    nivel = "CASE WHEN riesgo >= 0.5 THEN 'Alto' WHEN riesgo >= 0.3 THEN 'Medio' ELSE 'Bajo' END"
    total = consulta(f"SELECT {nivel} AS nivel, count(*) AS terminados FROM v_contratos "
                     f"WHERE {where} AND censurado = 0 GROUP BY 1", **p)
    tramos = consulta(f"""
        SELECT {nivel} AS nivel,
               least(110, 10 * ceil(10.0 * extract(epoch FROM fecha_desviacion - fecha_de_firma) / 86400.0
                                    / duracion_pactada_dias)) AS tramo, count(*) AS desviados
        FROM v_contratos WHERE {where} AND censurado = 0 AND ya_desviado AND fecha_desviacion IS NOT NULL
          AND duracion_pactada_dias > 0 GROUP BY 1, 2 ORDER BY 1, 2""", **p)
    return {"terminados": total, "tramos": tramos}


@app.get("/departamentos")
def departamentos():
    return consulta("SELECT * FROM resumen_departamentos ORDER BY riesgo_medio DESC")


@app.get("/territorio")
def territorio(anio: Optional[int] = None, tipo: Optional[str] = None, modalidad: Optional[str] = None,
               desde: Optional[str] = None, hasta: Optional[str] = None):
    """Resumen por departamento para el mapa: riesgo estimado, desviación real de los terminados y, de los que aún
    están en ejecución, cuántos tienen riesgo alto y cuántos ya se desviaron."""
    where, p = _filtros_sql(anio, tipo, None, False)
    where, p = _extra(where, p, modalidad, desde, hasta)
    return consulta(f"""
        SELECT departamento, count(*) AS contratos, avg(riesgo) AS riesgo_medio,
               avg(riesgo) FILTER (WHERE censurado = 0) AS riesgo_medio_terminados,
               avg(y) FILTER (WHERE censurado = 0) AS tasa_observada,
               count(*) FILTER (WHERE censurado = 0) AS terminados,
               count(*) FILTER (WHERE riesgo >= 0.5) AS riesgo_alto,
               count(*) FILTER (WHERE censurado = 1) AS vigentes,
               count(*) FILTER (WHERE censurado = 1 AND riesgo >= 0.5 AND NOT ya_desviado) AS alertas_vigentes,
               avg(CASE WHEN ya_desviado THEN 1.0 ELSE 0.0 END) FILTER (WHERE censurado = 1) AS vigentes_ya_desviados,
               count(*) FILTER (WHERE tamano = 'Muy alta') AS desviaciones_muy_altas,
               count(*) FILTER (WHERE ya_desviado) AS ya_desviados,
               count(*) FILTER (WHERE excede_tope) AS excede_tope,
               sum(precio_base) AS precio_base_total
        FROM v_contratos WHERE {where} GROUP BY departamento ORDER BY contratos DESC""", **p)


# ------------------------------------------------------------------ consulta EN VIVO
def puntuar_en_vivo(c: dict, secop, sal: str, proceso: Optional[dict] = None) -> dict:
    notice = en_linea.notice_uid(c.get("urlproceso"))
    if proceso is None and c.get("proceso_de_compra"):
        proceso = en_linea.elegir_proceso(secop.procesos_de_portafolio([c["proceso_de_compra"]]), notice)
    var = en_linea.variables(c, proceso)
    ficha = en_linea.ficha_basica(c, proceso)
    prov = en_linea.seudonimo(c.get("documento_proveedor"), sal)
    corte = uno("SELECT valor #>> '{}' AS f FROM metadatos WHERE clave = 'fecha_corte'")["f"]
    HIST = ("prov_contratos_previos", "prov_desviaciones_previas", "ent_contratos_previos", "ent_desviaciones_previas")
    # La foto del historial está tomada AL CORTE. Para una firma anterior al corte, si el contrato ya se puntuó al
    # corte se usa su historial calculado por Spark a la fecha de firma (exacto); si no, historial_vivo recorta la foto
    # a la fecha de firma con los contratos y desviaciones de la base.
    anterior = bool(ficha.get("fecha_de_firma")) and str(ficha["fecha_de_firma"])[:10] < str(corte)[:10]
    guardado = uno(f"SELECT {', '.join(HIST)} FROM variables_contrato WHERE id_contrato = :i",
                   i=ficha.get("id_contrato")) if anterior else None
    if guardado:
        var.update(guardado)
    else:
        with motor.connect() as cx:
            var["prov_contratos_previos"], var["prov_desviaciones_previas"] = seguimiento.historial_vivo(
                cx, "prov", prov, "documento_proveedor", ficha["fecha_de_firma"], corte)
            var["ent_contratos_previos"], var["ent_desviaciones_previas"] = seguimiento.historial_vivo(
                cx, "ent", ficha["nit_entidad"], "nit_entidad", ficha["fecha_de_firma"], corte)
    r = puntuar([var], paquete())[0]
    historial = "spark_a_la_firma" if guardado else "recortado_a_la_firma" if anterior else "al_corte_mas_nuevos"
    return {"fuente": "en_vivo", "ficha": ficha, "historial": historial, **r}


def desenlace(secop, id_contrato: str) -> dict:
    """Lo que pasó DESPUÉS de la firma, según SECOP hoy (sirve para auditar al modelo con casos reales)."""
    adic = secop.consultar("cb9c-h8sn", id_contrato=id_contrato, **{"$limit": 50})
    c = secop.contrato(id_contrato) or {}
    dias = en_linea._numero(c.get("dias_adicionados")) or 0
    n_valor = sum(1 for a in adic if a.get("tipo") == "Adicion en el valor")
    fechas = sorted(a["fecharegistro"] for a in adic if a.get("tipo") == "Adicion en el valor" and a.get("fecharegistro"))
    return {"ya_desviado": bool(n_valor or dias > 0), "adiciones_en_valor": n_valor,
            "primera_adicion": fechas[0] if fechas else None,
            "otras_modificaciones": [a.get("tipo") for a in adic if a.get("tipo") != "Adicion en el valor"][:10],
            "dias_adicionados": dias, "valor_actual": en_linea._numero(c.get("valor_del_contrato")),
            "estado_contrato": en_linea._texto(c.get("estado_contrato"))}


def valores(r: dict, d: dict, contrato: dict, contratos_proceso: int | None) -> dict:
    """Valor y plazo: lo pactado al firmar, lo que hay hoy y dónde queda frente a la ley (comun/normas.py)."""
    f, v = r["ficha"], r["variables"]
    con_adicion = bool(d.get("adiciones_en_valor"))
    # Misma regla que la vista v_contratos (comun/seguimiento.py), explicada en en_linea.valor_al_firmar.
    inicial, fuente = en_linea.valor_al_firmar(f.get("precio_base"), v.get("descuento_adjudicacion"),
                                               d.get("valor_actual"), d.get("adiciones_en_valor"), contratos_proceso)
    actual = d.get("valor_actual") or (None if con_adicion else inicial)
    pct = actual / inicial - 1 if inicial and actual and con_adicion else None
    pct = pct if pct is not None and 0 <= pct <= 5 else None
    anio_adic = int(d["primera_adicion"][:4]) if d.get("primera_adicion") else None
    smmlv = normas.pct_en_smmlv(inicial, f.get("anio_firma"), actual, anio_adic) if pct is not None else None
    plazo, dias = v.get("duracion_pactada_dias"), d.get("dias_adicionados") or 0
    plazo_fuente = "proceso" if plazo else None
    if not plazo:   # el proceso no reportó duración: la del contrato (no la cambian las prórrogas)
        plazo = en_linea.duracion_contrato_dias(contrato.get("duraci_n_del_contrato"))
        plazo_fuente = "contrato" if plazo else None
    return {"valor_inicial": inicial, "valor_inicial_fuente": fuente, "valor_actual": actual, "con_adicion": con_adicion,
            "plazo_fuente": plazo_fuente, "contratos_proceso": contratos_proceso,
            "adicionado": (actual - inicial) if pct is not None else 0,
            "pct_valor": pct, "pct_valor_smmlv": smmlv, "plazo_inicial_dias": plazo, "dias_prorroga": dias,
            "pct_plazo": dias / plazo if plazo and dias else None,
            "tope": normas.tope_legal(v.get("tipo_de_contrato"), v.get("modalidad_de_contratacion"), smmlv)}


@app.get("/consultar")
def consultar(ref: str = Query(..., description="ID del contrato (CO1.PCCNTR...), enlace de SECOP o portafolio (CO1.BDOS...)")):
    """Busca el contrato en SECOP II en este momento, calcula sus variables con el mismo código del entrenamiento y
    lo puntúa. Si el contrato ya estaba puntuado en la base, devuelve también ese puntaje (calculado al corte)."""
    try:
        tipo, valor = en_linea.interpretar_referencia(ref)
    except ValueError as e:
        raise HTTPException(422, str(e))
    secop, sal = secop_y_sal()
    proceso = None
    if tipo == "contrato":
        c = secop.contrato(valor)
        contratos = [c] if c else []
    else:
        if tipo == "notice":
            proceso = secop.proceso_por_notice(valor)
            if not proceso:
                raise HTTPException(404, "No encontré ese proceso en SECOP II.")
            valor = en_linea._texto(proceso.get("id_del_portafolio"))
        contratos = secop.contratos_de_proceso(valor)
    if not contratos:
        raise HTTPException(404, "SECOP II no tiene contratos firmados para esa referencia (si el proceso está en curso, "
                                 "aún no hay contrato que puntuar).")
    resultados = []
    for c in contratos[:10]:
        if en_linea._texto(c.get("tipo_de_contrato")) not in en_linea.TIPOS:
            resultados.append({"ficha": en_linea.ficha_basica(c, None), "fuera_de_alcance": True,
                               "mensaje": f"Tipo '{c.get('tipo_de_contrato')}': el modelo cubre obra, interventoría, "
                                          "consultoría, suministros y compraventa."})
            continue
        r = puntuar_en_vivo(c, secop, sal, proceso)
        guardado = uno("SELECT riesgo, percentil_en_anio, motivo_1, motivo_2, motivo_3, origen, censurado, y, "
                       "ya_desviado, fecha_desviacion, pct_valor_adicionado, pct_plazo_adicionado "
                       "FROM v_contratos WHERE id_contrato = :i", i=r["ficha"]["id_contrato"])
        r["en_base"] = guardado
        # Lo que pasó DESPUÉS de la firma, leído de SECOP en este momento (no entra al modelo: no hay fuga).
        r["desenlace"] = d = desenlace(secop, r["ficha"]["id_contrato"])
        portafolio = en_linea._texto(c.get("proceso_de_compra"))
        if tipo == "contrato" and portafolio:   # ¿el proceso terminó en varios contratos? (lotes, varios adjudicatarios)
            hermanos = [h for h in secop.contratos_de_proceso(portafolio)
                        if en_linea._texto(h.get("tipo_de_contrato")) in en_linea.TIPOS]
        else:
            hermanos = [h for h in contratos if en_linea._texto(h.get("tipo_de_contrato")) in en_linea.TIPOS]
        r["valores"] = valores(r, d, c, len(hermanos) or None)
        resultados.append(r)
    return {"referencia": ref, "consultado": datetime.now().isoformat(timespec="seconds"), "resultados": resultados}


@app.get("/seguimiento")
def seguimiento_en_vivo():
    """Aciertos EN VIVO: contratos que estaban vigentes al corte o llegaron después (nadie sabía su desenlace
    cuando el modelo los puntuó). Por franja de riesgo, cuántos ya se desviaron hasta hoy. Crece cada día."""
    franjas = consulta("""
        SELECT CASE WHEN riesgo >= 0.5 THEN 'Alto (≥ 0,5)' WHEN riesgo >= 0.3 THEN 'Medio (0,3–0,5)'
                    ELSE 'Bajo (< 0,3)' END AS franja,
               min(riesgo) AS desde, count(*) AS contratos, count(*) FILTER (WHERE ya_desviado) AS ya_desviados,
               avg(CASE WHEN ya_desviado THEN 1.0 ELSE 0.0 END) AS tasa
        FROM v_contratos WHERE censurado = 1 GROUP BY 1 ORDER BY 2 DESC""")
    top = uno("""SELECT count(*) AS n, avg(CASE WHEN ya_desviado THEN 1.0 ELSE 0.0 END) AS tasa FROM (
                   SELECT ya_desviado FROM v_contratos WHERE censurado = 1 ORDER BY puntaje_crudo DESC
                   LIMIT (SELECT count(*) / 10 FROM contratos_riesgo WHERE censurado = 1)) s""")
    base = uno("SELECT avg(CASE WHEN ya_desviado THEN 1.0 ELSE 0.0 END) AS tasa, count(*) AS n FROM v_contratos WHERE censurado = 1")
    tam = uno("""SELECT count(*) FILTER (WHERE pct_valor_adicionado IS NOT NULL) AS con_valor,
                        percentile_cont(0.5) WITHIN GROUP (ORDER BY pct_valor_adicionado) AS mediana_valor,
                        count(*) FILTER (WHERE pct_valor_adicionado >= 0.45) AS cerca_tope_legal,
                        percentile_cont(0.5) WITHIN GROUP (ORDER BY pct_plazo_adicionado) AS mediana_plazo
                 FROM v_contratos WHERE ya_desviado""")
    bandas = consulta("""SELECT tamano, count(*) AS contratos FROM v_contratos WHERE ya_desviado GROUP BY tamano
                         ORDER BY array_position(ARRAY['Leve','Moderada','Alta','Muy alta','Sin medir'], tamano)""")
    return {"por_tamano": bandas, "vigentes_y_nuevos": base, "top10_por_riesgo": top, "por_franja": franjas, "tamano_desviaciones": tam,
            "nota": "Estos contratos aún no terminan: la tasa sube a medida que pasan los meses."}


# ------------------------------------------------------------------ simulador
EDITABLES = {"duracion_pactada_dias", "proveedores_unicos_con", "log_precio_base", "descuento_adjudicacion",
             "dias_publicacion_a_firma", "modalidad_de_contratacion", "mes_firma", "es_grupo", "pago_adelantado"}


class Simulacion(BaseModel):
    id_contrato: Optional[str] = Field(None, description="Contrato de la base a tomar como punto de partida")
    variables: Optional[dict] = Field(None, description="O bien, las variables completas (p. ej. de /consultar)")
    cambios: dict = Field(..., examples=[{"proveedores_unicos_con": 3, "duracion_pactada_dias": 180}])


@app.post("/simular")
def simular(s: Simulacion):
    """Cambia algunas condiciones del contrato y recalcula el riesgo. Es lo que el MODELO esperaría con esas
    condiciones (asociación aprendida de los datos), no una garantía causal."""
    base = dict(s.variables or {})
    if s.id_contrato:
        base = uno("SELECT * FROM variables_contrato WHERE id_contrato = :i", i=s.id_contrato)
        if not base:
            raise HTTPException(404, "Contrato no está en la base; usa /consultar y envía sus variables.")
    if not base:
        raise HTTPException(422, "Envía id_contrato o variables.")
    malos = set(s.cambios) - EDITABLES
    if malos:
        raise HTTPException(422, f"No se pueden simular: {sorted(malos)}. Editables: {sorted(EDITABLES)}")
    nuevo = {**base, **s.cambios}
    if "proveedores_unicos_con" in s.cambios:
        nuevo["oferente_unico"] = int(float(s.cambios["proveedores_unicos_con"]) == 1)
    if "mes_firma" in s.cambios:
        nuevo["cierre_vigencia"] = int(int(s.cambios["mes_firma"]) >= 11)
    antes, despues = puntuar([base, nuevo], paquete())
    return {"riesgo_actual": antes["riesgo"], "riesgo_simulado": despues["riesgo"],
            "cambio": despues["riesgo"] - antes["riesgo"], "motivos_simulado": despues["motivos_sube"],
            "advertencia": "Simulación del modelo: muestra asociación aprendida de los datos, no causalidad."}


class ContratoNuevo(BaseModel):
    """Variables conocidas AL FIRMAR. Las que falten se tratan como desconocidas (el modelo lo admite)."""
    variables: dict = Field(..., examples=[{"tipo_de_contrato": "Obra", "departamento": "Antioquia",
                                            "log_precio_base": 20.5, "duracion_pactada_dias": 180,
                                            "oferente_unico": 1, "ent_contratos_previos": 40,
                                            "ent_desviaciones_previas": 15}])


@app.post("/puntuar")
def puntuar_manual(c: ContratoNuevo):
    """Puntúa un contrato descrito a mano (para integraciones). Para uno real de SECOP, usa /consultar."""
    conocidas = set(CATEGORICAS + NUMERICAS) | {"prov_desviaciones_previas", "ent_desviaciones_previas"}
    r = puntuar([c.variables], paquete())[0]
    return {"riesgo": r["riesgo"], "motivos": r["motivos_sube"], "motivos_que_bajan": r["motivos_baja"],
            "variables_ignoradas": [v for v in c.variables if v not in conocidas]}
