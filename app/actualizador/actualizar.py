"""
Actualizador diario: trae de datos.gov.co los contratos del alcance firmados desde la última carga, calcula sus
variables con el motor en línea (el mismo de la consulta en vivo), los puntúa y los inserta en la base.

- Idempotente: re-procesa los últimos días con traslape y usa INSERT ... ON CONFLICT (no duplica).
- No toca los contratos de la carga por lotes (origen = 'corte'): esos tienen historial point-in-time exacto.
- Lo programa un temporizador de systemd en el servidor (todos los días, 6:00 hora de Colombia).
Uso: python actualizador/actualizar.py [--desde AAAA-MM-DD]
"""
import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import joblib
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun import en_linea  # noqa: E402
from comun.caracteristicas import VARIABLES  # noqa: E402
from comun.puntuacion import puntuar  # noqa: E402

TRASLAPE_DIAS = 3
LOTE_PROCESOS = 40

ap = argparse.ArgumentParser()
ap.add_argument("--desde")
args = ap.parse_args()
motor = create_engine(os.environ["DATABASE_URL"])
paquete = joblib.load(Path(os.environ.get("DIR_MODELOS", "/modelos")) / "modelo.joblib")
token, sal = en_linea.token_y_sal()
secop = en_linea.Secop(token)
t0 = time.time()


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


with motor.connect() as cx:
    ultima = cx.execute(text("SELECT max(fecha_de_firma) FROM contratos_riesgo")).scalar()
    corte = cx.execute(text("SELECT valor #>> '{}' FROM metadatos WHERE clave = 'fecha_corte'")).scalar()
desde = args.desde or (ultima.date() - timedelta(days=TRASLAPE_DIAS)).isoformat()
hasta = (date.today() + timedelta(days=1)).isoformat()
log(f"Buscando contratos firmados entre {desde} y {hasta} (última firma en base: {ultima})")

# 1. Contratos nuevos del alcance (paginando por :id, el mismo método de la ingesta).
tipos = ",".join(f"'{t}'" for t in en_linea.TIPOS)
contratos, ultimo_id = [], ""
while True:
    pagina = secop.consultar(en_linea.CONTRATOS, **{
        "$select": "*,:id", "$order": ":id", "$limit": 5000,
        "$where": f"tipo_de_contrato in({tipos}) AND fecha_de_firma >= '{desde}' AND fecha_de_firma < '{hasta}'"
                  + (f" AND :id > '{ultimo_id}'" if ultimo_id else "")})
    contratos += pagina
    if len(pagina) < 5000:
        break
    ultimo_id = pagina[-1][":id"]
with motor.connect() as cx:
    de_corte = {r[0] for r in cx.execute(text("SELECT id_contrato FROM contratos_riesgo WHERE origen = 'corte' "
                                             "AND fecha_de_firma >= CAST(:d AS timestamp)"), {"d": desde})}
contratos = [c for c in contratos if c.get("id_contrato") not in de_corte]
log(f"{len(contratos)} contratos por puntuar")

# 2. Procesos (en lotes por portafolio) y variables.
portafolios = sorted({c["proceso_de_compra"] for c in contratos if c.get("proceso_de_compra")})
procesos = []
for i in range(0, len(portafolios), LOTE_PROCESOS):
    procesos += secop.procesos_de_portafolio(portafolios[i:i + LOTE_PROCESOS])
por_portafolio = {}
for p in procesos:
    por_portafolio.setdefault(en_linea._texto(p.get("id_del_portafolio")), []).append(p)


def historial(cx, tipo, actor, columna, antes):
    if not actor:
        return 0, 0
    f = cx.execute(text("SELECT contratos, desviaciones FROM historial_actores WHERE tipo_actor = :t AND actor = :a"),
                   {"t": tipo, "a": actor}).first()
    n = cx.execute(text(f"SELECT count(*) FROM contratos_riesgo WHERE origen = 'diario' AND {columna} = :a "
                        f"AND fecha_de_firma < CAST(:f AS timestamp)"), {"a": actor, "f": antes}).scalar()
    return (int(f[0]) if f else 0) + int(n), (int(f[1]) if f else 0)


filas, fichas = [], []
with motor.connect() as cx:
    for c in contratos:
        proc = en_linea.elegir_proceso(por_portafolio.get(c.get("proceso_de_compra"), []), en_linea.notice_uid(c.get("urlproceso")))
        v = en_linea.variables(c, proc)
        ficha = en_linea.ficha_basica(c, proc)
        prov = en_linea.seudonimo(c.get("documento_proveedor"), sal)
        v["prov_contratos_previos"], v["prov_desviaciones_previas"] = historial(cx, "prov", prov, "documento_proveedor", ficha["fecha_de_firma"])
        v["ent_contratos_previos"], v["ent_desviaciones_previas"] = historial(cx, "ent", ficha["nit_entidad"], "nit_entidad", ficha["fecha_de_firma"])
        filas.append(v)
        fichas.append({**ficha, "documento_proveedor": prov, "contrato": c, "proceso": proc})

if not filas:
    with motor.begin() as cx:   # igual deja constancia: el tablero muestra que la revisión diaria sí corrió
        cx.execute(text("INSERT INTO actualizaciones (tipo, desde, contratos_nuevos, detalle) VALUES "
                        "('diaria', :d, 0, CAST(:j AS jsonb))"),
                   {"d": desde, "j": json.dumps({"desde": desde, "segundos": round(time.time() - t0, 1)})})
    log("ACTUALIZACIÓN LISTA: nada nuevo en SECOP II desde la última carga.")
    sys.exit(0)

# 3. Puntuar con el modelo desplegado (mismo módulo que la API).
res = puntuar(filas, paquete)


def fin_pactado(c, dur):
    inicio = en_linea._fecha(c.get("fecha_de_inicio_del_contrato")) or en_linea._fecha(c.get("fecha_de_firma"))
    if inicio and dur:
        return (inicio + timedelta(days=int(dur))).date()
    fin = en_linea._fecha(c.get("fecha_de_fin_del_contrato"))
    return fin.date() if fin else None


riesgo_rows, var_rows, shap_rows = [], [], []
for f, v, r in zip(fichas, filas, res):
    rv = r["variables"]
    riesgo_rows.append({
        "id_contrato": f["id_contrato"], "proceso_de_compra": f["proceso_de_compra"], "nombre_entidad": f["nombre_entidad"],
        "nit_entidad": f["nit_entidad"], "documento_proveedor": f["documento_proveedor"],
        "tipo_de_contrato": v["tipo_de_contrato"], "modalidad_de_contratacion": v["modalidad_de_contratacion"],
        "departamento": v["departamento"], "orden": v["orden"], "sector": v["sector"],
        "fecha_de_firma": datetime.fromisoformat(f["fecha_de_firma"]) if f["fecha_de_firma"] else None,
        "fin_pactado": fin_pactado(f["contrato"], v["duracion_pactada_dias"]), "anio_firma": f["anio_firma"],
        "conjunto": "nuevo", "censurado": 1, "y": None, "y_adicion": None, "y_prorroga": None,
        "descuento_adjudicacion": v["descuento_adjudicacion"], "duracion_pactada_dias": v["duracion_pactada_dias"],
        "proveedores_unicos_con": v["proveedores_unicos_con"], "oferente_unico": v["oferente_unico"],
        "ent_tasa_hist": rv["ent_tasa_hist"], "prov_tasa_hist": rv["prov_tasa_hist"],
        "prov_contratos_previos": v["prov_contratos_previos"], "ent_contratos_previos": v["ent_contratos_previos"],
        "precio_base": f["precio_base"], "riesgo": r["riesgo"], "puntaje_crudo": r["puntaje_crudo"],
        "percentil_en_anio": None,
        **{f"motivo_{j + 1}": (r["motivos_sube"][j] if len(r["motivos_sube"]) > j else None) for j in range(3)},
        "origen": "diario"})
    var_rows.append({"id_contrato": f["id_contrato"], **{k: rv.get(k) for k in VARIABLES},
                     "prov_desviaciones_previas": v["prov_desviaciones_previas"],
                     "ent_desviaciones_previas": v["ent_desviaciones_previas"]})
    shap_rows.append({"id_contrato": f["id_contrato"], **r["contribuciones"]})


def upsert(cx, tabla, filas):
    """Carga a una tabla temporal con COPY y fusiona con INSERT ... ON CONFLICT (idempotente)."""
    cols = list(filas[0].keys())
    lista = ", ".join(f'"{c}"' for c in cols)
    cx.execute(text(f'CREATE TEMP TABLE tmp_{tabla} (LIKE "{tabla}" INCLUDING DEFAULTS) ON COMMIT DROP'))
    raw = cx.connection.driver_connection
    with raw.cursor() as cur, cur.copy(f"COPY tmp_{tabla} ({lista}) FROM STDIN") as cp:
        for f in filas:
            cp.write_row([f[c] for c in cols])
    sets = ", ".join(f'"{c}" = EXCLUDED."{c}"' for c in cols if c != "id_contrato")
    cx.execute(text(f'INSERT INTO "{tabla}" ({lista}) SELECT {lista} FROM tmp_{tabla} '
                    f'ON CONFLICT (id_contrato) DO UPDATE SET {sets}'))


with motor.begin() as cx:
    upsert(cx, "contratos_riesgo", riesgo_rows)
    upsert(cx, "variables_contrato", var_rows)
    upsert(cx, "contribuciones_shap", shap_rows)
    anios = sorted({r["anio_firma"] for r in riesgo_rows if r["anio_firma"]})
    cx.execute(text("""UPDATE contratos_riesgo c SET percentil_en_anio = s.p FROM (
                         SELECT id_contrato, cume_dist() OVER (PARTITION BY anio_firma ORDER BY puntaje_crudo) AS p
                         FROM contratos_riesgo WHERE anio_firma = ANY(:a)) s
                       WHERE c.id_contrato = s.id_contrato AND c.origen = 'diario'"""), {"a": anios})
    detalle = {"desde": desde, "segundos": round(time.time() - t0, 1), "procesos_encontrados": len(procesos),
               "riesgo_alto": sum(r["riesgo"] >= 0.5 for r in riesgo_rows), "fecha_corte_modelo": corte}
    cx.execute(text("INSERT INTO actualizaciones (tipo, desde, contratos_nuevos, detalle) VALUES "
                    "('diaria', :d, :n, CAST(:j AS jsonb))"), {"d": desde, "n": len(riesgo_rows), "j": json.dumps(detalle)})
log(f"ACTUALIZACIÓN LISTA: {len(riesgo_rows)} contratos puntuados en {time.time() - t0:.0f} s "
    f"({detalle['riesgo_alto']} con riesgo ≥ 0,5)")
