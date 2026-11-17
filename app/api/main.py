"""
API de Señal Temprana. El tablero (y cualquier sistema de una entidad de control) consume el modelo por aquí,
nunca leyendo la base o el archivo del modelo directamente: un solo punto de acceso, documentado en /docs.

Operación:
  /bandeja      contratos recién firmados, priorizados (se alimenta cada madrugada con el actualizador).
  /consultar    cualquier contrato de SECOP II por su ID o enlace, calculado EN VIVO contra datos.gov.co.
  /simular      "¿qué pasaría si...?" sobre un contrato (simulación del modelo, no relación causal).
  /frescura     de cuándo son los datos y el modelo.
"""
import os
import sys
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

import joblib
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun import en_linea  # noqa: E402
from comun.caracteristicas import CATEGORICAS, NUMERICAS  # noqa: E402
from comun.puntuacion import puntuar  # noqa: E402

motor = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
RUTA_MODELO = Path(os.environ.get("DIR_MODELOS", "/modelos")) / "modelo.joblib"

app = FastAPI(title="Señal Temprana", version="2.0",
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


@app.get("/frescura")
def frescura():
    corte = uno("SELECT valor #>> '{}' AS f FROM metadatos WHERE clave = 'fecha_corte'")
    ult = uno("SELECT ejecutada, tipo, contratos_nuevos FROM actualizaciones ORDER BY ejecutada DESC LIMIT 1")
    firmas = uno("SELECT max(fecha_de_firma) AS ultima_firma, "
                 "count(*) FILTER (WHERE origen = 'diario') AS nuevos_desde_corte FROM contratos_riesgo")
    return {"fecha_corte_modelo": corte["f"] if corte else None, "ultima_actualizacion": ult,
            **firmas, "contratos_vigentes": uno("SELECT count(*) AS n FROM contratos_riesgo WHERE censurado = 1")["n"]}


@app.get("/metricas")
def metricas():
    return uno("SELECT valor FROM metadatos WHERE clave = 'metricas'")["valor"]


@app.get("/importancia")
def importancia():
    return consulta("SELECT * FROM importancia_variables ORDER BY importancia_shap DESC")


@app.get("/filtros")
def filtros():
    q = lambda c: [r["v"] for r in consulta(f"SELECT DISTINCT {c} AS v FROM contratos_riesgo WHERE {c} IS NOT NULL ORDER BY 1")]  # noqa: E731
    return {"anio_firma": q("anio_firma"), "tipo_de_contrato": q("tipo_de_contrato"), "departamento": q("departamento")}


COLS_LISTA = """id_contrato, nombre_entidad, nit_entidad, tipo_de_contrato, modalidad_de_contratacion, departamento,
                anio_firma, fecha_de_firma, precio_base, duracion_pactada_dias, riesgo, percentil_en_anio,
                motivo_1, motivo_2, motivo_3, censurado, y, origen"""


def _filtros_sql(anio, tipo, departamento, solo_vigentes):
    cond, p = ["1=1"], {}
    if anio is not None:
        cond.append("anio_firma = :anio"); p["anio"] = anio
    if tipo:
        cond.append("tipo_de_contrato = :tipo"); p["tipo"] = tipo
    if departamento:
        cond.append("departamento = :dep"); p["dep"] = departamento
    if solo_vigentes:
        cond.append("censurado = 1")
    return " AND ".join(cond), p


@app.get("/ranking")
def ranking(anio: Optional[int] = None, tipo: Optional[str] = None, departamento: Optional[str] = None,
            solo_vigentes: bool = False, limite: int = Query(100, le=5000)):
    """Contratos ordenados de mayor a menor riesgo: la lista de priorización para auditoría."""
    where, p = _filtros_sql(anio, tipo, departamento, solo_vigentes)
    return consulta(f"SELECT {COLS_LISTA} FROM contratos_riesgo WHERE {where} "
                    f"ORDER BY riesgo DESC, puntaje_crudo DESC LIMIT :limite", limite=limite, **p)


@app.get("/bandeja")
def bandeja(dias: int = Query(7, ge=1, le=90), tipo: Optional[str] = None, departamento: Optional[str] = None,
            limite: int = Query(200, le=5000)):
    """Contratos firmados en los últimos `dias` días (respecto al más reciente cargado), de mayor a menor riesgo."""
    where, p = _filtros_sql(None, tipo, departamento, False)
    filas = consulta(f"""SELECT {COLS_LISTA} FROM contratos_riesgo
                         WHERE {where} AND fecha_de_firma >= (SELECT max(fecha_de_firma) FROM contratos_riesgo)
                                                              - make_interval(days => :dias)
                         ORDER BY riesgo DESC LIMIT :limite""", dias=dias, limite=limite, **p)
    resumen = uno(f"""SELECT count(*) AS firmados, min(fecha_de_firma) AS desde, max(fecha_de_firma) AS hasta,
                             count(*) FILTER (WHERE riesgo >= 0.5) AS riesgo_alto
                      FROM contratos_riesgo WHERE {where} AND fecha_de_firma >= (SELECT max(fecha_de_firma)
                                   FROM contratos_riesgo) - make_interval(days => :dias)""", dias=dias, **p)
    return {"resumen": resumen, "contratos": filas}


@app.get("/contratos/{id_contrato}")
def contrato(id_contrato: str):
    fila = uno("SELECT * FROM contratos_riesgo WHERE id_contrato = :i", i=id_contrato)
    if not fila:
        raise HTTPException(404, "Contrato no encontrado en la base (prueba con /consultar para buscarlo en vivo)")
    contrib = uno("SELECT * FROM contribuciones_shap WHERE id_contrato = :i", i=id_contrato) or {}
    contrib.pop("id_contrato", None)
    variables = uno("SELECT * FROM variables_contrato WHERE id_contrato = :i", i=id_contrato) or {}
    return {"contrato": fila, "contribuciones": contrib, "variables": variables}


@app.get("/entidades")
def entidades(limite: int = Query(50, le=1000), min_contratos: int = 20):
    return consulta("SELECT * FROM resumen_entidades WHERE contratos >= :m ORDER BY riesgo_medio DESC LIMIT :l",
                    m=min_contratos, l=limite)


@app.get("/entidades/{nit}")
def entidad(nit: str):
    r = uno("SELECT * FROM resumen_entidades WHERE nit_entidad = :n", n=nit)
    if not r:
        raise HTTPException(404, "Entidad no encontrada")
    return {"resumen": r, "top_contratos": consulta(
        """SELECT id_contrato, tipo_de_contrato, anio_firma, precio_base, riesgo, motivo_1
           FROM contratos_riesgo WHERE nit_entidad = :n ORDER BY riesgo DESC LIMIT 20""", n=nit)}


@app.get("/departamentos")
def departamentos():
    return consulta("SELECT * FROM resumen_departamentos ORDER BY riesgo_medio DESC")


# ------------------------------------------------------------------ consulta EN VIVO
def historial_vivo(tipo_actor: str, actor: Optional[str], columna: str, antes_de: Optional[str]):
    """Foto a la fecha de corte + contratos nuevos cargados por el actualizador antes de esta firma."""
    if not actor:
        return 0, 0
    foto = uno("SELECT contratos, desviaciones FROM historial_actores WHERE tipo_actor = :t AND actor = :a",
               t=tipo_actor, a=actor) or {"contratos": 0, "desviaciones": 0}
    nuevos = uno(f"""SELECT count(*) AS n FROM contratos_riesgo WHERE origen = 'diario' AND {columna} = :a
                     AND fecha_de_firma < CAST(:f AS timestamp)""", a=actor, f=antes_de or "2100-01-01")["n"]
    return int(foto["contratos"] or 0) + int(nuevos), int(foto["desviaciones"] or 0)


def puntuar_en_vivo(c: dict, secop, sal: str, proceso: Optional[dict] = None) -> dict:
    notice = en_linea.notice_uid(c.get("urlproceso"))
    if proceso is None and c.get("proceso_de_compra"):
        proceso = en_linea.elegir_proceso(secop.procesos_de_portafolio([c["proceso_de_compra"]]), notice)
    var = en_linea.variables(c, proceso)
    ficha = en_linea.ficha_basica(c, proceso)
    prov = en_linea.seudonimo(c.get("documento_proveedor"), sal)
    var["prov_contratos_previos"], var["prov_desviaciones_previas"] = historial_vivo("prov", prov, "documento_proveedor", ficha["fecha_de_firma"])
    var["ent_contratos_previos"], var["ent_desviaciones_previas"] = historial_vivo("ent", ficha["nit_entidad"], "nit_entidad", ficha["fecha_de_firma"])
    r = puntuar([var], paquete())[0]
    return {"fuente": "en_vivo", "ficha": ficha, **r}


def desenlace(secop, id_contrato: str) -> dict:
    """Lo que pasó DESPUÉS de la firma, según SECOP hoy (sirve para auditar al modelo con casos reales)."""
    adic = secop.consultar("cb9c-h8sn", id_contrato=id_contrato, **{"$limit": 50})
    c = secop.contrato(id_contrato) or {}
    return {"adiciones_en_valor": sum(1 for a in adic if a.get("tipo") == "Adicion en el valor"),
            "otras_modificaciones": [a.get("tipo") for a in adic if a.get("tipo") != "Adicion en el valor"][:10],
            "dias_adicionados": en_linea._numero(c.get("dias_adicionados")),
            "estado_contrato": en_linea._texto(c.get("estado_contrato"))}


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
        guardado = uno("SELECT riesgo, percentil_en_anio, motivo_1, motivo_2, motivo_3, origen, censurado, y "
                       "FROM contratos_riesgo WHERE id_contrato = :i", i=r["ficha"]["id_contrato"])
        r["en_base"] = guardado
        firma = r["ficha"]["fecha_de_firma"]
        if firma and (date.today() - datetime.fromisoformat(firma).date()).days > 60:
            r["desenlace"] = desenlace(secop, r["ficha"]["id_contrato"])
        resultados.append(r)
    return {"referencia": ref, "consultado": datetime.now().isoformat(timespec="seconds"), "resultados": resultados}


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
