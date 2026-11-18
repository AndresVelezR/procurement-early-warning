"""
Actualizador (lo corre un temporizador de systemd en el servidor a las 6:00 y a las 16:00 hora de Colombia, justo después
de que datos.gov.co suele republicar Adiciones y Contratos; ver despliegue/actualizar.sh).

Etapa 1 · CONTRATOS NUEVOS. Trae los IDs de los contratos del alcance firmados en los últimos VENTANA_DIAS días y
          puntúa los que todavía no están en la base. Se compara por ID (y no por "firmados ayer") porque en SECOP
          es común registrar un contrato días o semanas después de firmarlo, y datos.gov.co reemplaza el dataset
          entero cada día, así que no hay una fecha confiable de "publicado". Un contrato que llega tarde se
          puntúa el día que aparece.
Etapa 2 · SEGUIMIENTO. Reconcilia qué contratos ya tuvieron adición en valor o prórroga (comun/seguimiento.py):
          marca "ya se desvió", mide el tamaño y mantiene al día el historial de entidades y proveedores.

Idempotente: correrlo dos veces el mismo día no duplica nada.
Uso: python actualizador/actualizar.py [--desde AAAA-MM-DD] [--sin-seguimiento] [--solo-seguimiento]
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
from comun import en_linea, seguimiento  # noqa: E402
from comun.caracteristicas import VARIABLES  # noqa: E402
from comun.puntuacion import puntuar  # noqa: E402

VENTANA_DIAS = 120
LOTE_IDS = 100
LOTE_PROCESOS = 40

ap = argparse.ArgumentParser()
ap.add_argument("--desde")
ap.add_argument("--sin-seguimiento", action="store_true")
ap.add_argument("--solo-seguimiento", action="store_true")
args = ap.parse_args()
motor = create_engine(os.environ["DATABASE_URL"])
paquete = joblib.load(Path(os.environ.get("DIR_MODELOS", "/modelos")) / "modelo.joblib")
token, sal = en_linea.token_y_sal()
secop = en_linea.Secop(token)
t0 = time.time()


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


with motor.begin() as cx:
    seguimiento.asegurar_esquema(cx)
    corte = cx.execute(text("SELECT valor #>> '{}' FROM metadatos WHERE clave = 'fecha_corte'")).scalar()


def registrar(tipo, desde, n, detalle):
    with motor.begin() as cx:
        cx.execute(text("INSERT INTO actualizaciones (tipo, desde, contratos_nuevos, detalle) VALUES "
                        "(:t, :d, :n, CAST(:j AS jsonb))"), {"t": tipo, "d": desde, "n": n, "j": json.dumps(detalle)})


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


def fin_pactado(c, dur):
    inicio = en_linea._fecha(c.get("fecha_de_inicio_del_contrato")) or en_linea._fecha(c.get("fecha_de_firma"))
    if inicio and dur:
        return (inicio + timedelta(days=int(dur))).date()
    fin = en_linea._fecha(c.get("fecha_de_fin_del_contrato"))
    return fin.date() if fin else None


def contratos_nuevos():
    desde = args.desde or (date.today() - timedelta(days=VENTANA_DIAS)).isoformat()
    hasta = (date.today() + timedelta(days=1)).isoformat()
    tipos = ",".join(f"'{t}'" for t in en_linea.TIPOS)
    log(f"Etapa 1 · IDs del alcance firmados entre {desde} y {hasta}")
    ids, ultimo = [], ""
    while True:   # solo el ID: liviano aunque la ventana sea larga
        pagina = secop.consultar(en_linea.CONTRATOS, _timeout=120, **{
            "$select": "id_contrato,:id", "$order": ":id", "$limit": 50000,
            "$where": f"tipo_de_contrato in({tipos}) AND fecha_de_firma >= '{desde}' AND fecha_de_firma < '{hasta}'"
                      + (f" AND :id > '{ultimo}'" if ultimo else "")})
        ids += [p["id_contrato"] for p in pagina if p.get("id_contrato")]
        if len(pagina) < 50000:
            break
        ultimo = pagina[-1][":id"]
    with motor.connect() as cx:
        en_base = {r[0] for r in cx.execute(text("SELECT id_contrato FROM contratos_riesgo WHERE fecha_de_firma >= "
                                                 "CAST(:d AS timestamp) - interval '1 day'"), {"d": desde})}
    faltan = sorted(set(ids) - en_base)
    log(f"{len(ids):,} contratos en la ventana; {len(en_base):,} ya en la base; {len(faltan):,} por puntuar")
    if not faltan:
        registrar("diaria", desde, 0, {"desde": desde, "ids_en_ventana": len(ids), "segundos": round(time.time() - t0, 1)})
        log("Etapa 1 lista: nada nuevo en SECOP II.")
        return
    contratos = []
    for i in range(0, len(faltan), LOTE_IDS):
        lote = ",".join(f"'{x}'" for x in faltan[i:i + LOTE_IDS])
        contratos += secop.consultar(en_linea.CONTRATOS, **{"$where": f"id_contrato in({lote})", "$limit": LOTE_IDS * 2})

    portafolios = sorted({c["proceso_de_compra"] for c in contratos if c.get("proceso_de_compra")})
    procesos = []
    for i in range(0, len(portafolios), LOTE_PROCESOS):
        procesos += secop.procesos_de_portafolio(portafolios[i:i + LOTE_PROCESOS])
    por_portafolio = {}
    for p in procesos:
        por_portafolio.setdefault(en_linea._texto(p.get("id_del_portafolio")), []).append(p)

    filas, fichas = [], []
    with motor.connect() as cx:
        for c in contratos:
            proc = en_linea.elegir_proceso(por_portafolio.get(c.get("proceso_de_compra"), []),
                                           en_linea.notice_uid(c.get("urlproceso")))
            v = en_linea.variables(c, proc)
            ficha = en_linea.ficha_basica(c, proc)
            prov = en_linea.seudonimo(c.get("documento_proveedor"), sal)
            v["prov_contratos_previos"], v["prov_desviaciones_previas"] = seguimiento.historial_vivo(
                cx, "prov", prov, "documento_proveedor", ficha["fecha_de_firma"], corte)
            v["ent_contratos_previos"], v["ent_desviaciones_previas"] = seguimiento.historial_vivo(
                cx, "ent", ficha["nit_entidad"], "nit_entidad", ficha["fecha_de_firma"], corte)
            filas.append(v)
            fichas.append({**ficha, "documento_proveedor": prov, "contrato": c})

    res = puntuar(filas, paquete)
    ahora = datetime.now().astimezone()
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
            "origen": "diario", "cargado": ahora})
        var_rows.append({"id_contrato": f["id_contrato"], **{k: rv.get(k) for k in VARIABLES},
                         "prov_desviaciones_previas": v["prov_desviaciones_previas"],
                         "ent_desviaciones_previas": v["ent_desviaciones_previas"]})
        shap_rows.append({"id_contrato": f["id_contrato"], **r["contribuciones"]})

    with motor.begin() as cx:
        upsert(cx, "contratos_riesgo", riesgo_rows)
        upsert(cx, "variables_contrato", var_rows)
        upsert(cx, "contribuciones_shap", shap_rows)
        anios = sorted({r["anio_firma"] for r in riesgo_rows if r["anio_firma"]})
        cx.execute(text("""UPDATE contratos_riesgo c SET percentil_en_anio = s.p FROM (
                             SELECT id_contrato, cume_dist() OVER (PARTITION BY anio_firma ORDER BY puntaje_crudo) AS p
                             FROM contratos_riesgo WHERE anio_firma = ANY(:a)) s
                           WHERE c.id_contrato = s.id_contrato AND c.origen = 'diario'"""), {"a": anios})
    tardios = sum(1 for r in riesgo_rows if r["fecha_de_firma"] and
                  (date.today() - r["fecha_de_firma"].date()).days > 3)
    detalle = {"desde": desde, "ids_en_ventana": len(ids), "segundos": round(time.time() - t0, 1),
               "procesos_encontrados": len(procesos), "riesgo_alto": sum(r["riesgo"] >= 0.5 for r in riesgo_rows),
               "publicados_tarde": tardios, "fecha_corte_modelo": corte}
    registrar("diaria", desde, len(riesgo_rows), detalle)
    log(f"Etapa 1 lista: {len(riesgo_rows)} contratos puntuados ({detalle['riesgo_alto']} con riesgo ≥ 0,5; "
        f"{tardios} firmados hace más de 3 días, es decir, publicados tarde)")


if not args.solo_seguimiento:
    contratos_nuevos()
if not args.sin_seguimiento:
    log("Etapa 2 · seguimiento de desviaciones (adiciones en valor y prórrogas)")
    t1 = time.time()
    r = seguimiento.reconciliar(motor, secop, en_linea.TIPOS, corte, log)
    r["segundos"] = round(time.time() - t1, 1)
    registrar("seguimiento", date.today().isoformat(), r["detectados_hoy"], r)
    log(f"Etapa 2 lista: {r['desviados_total']:,} contratos con desviación registrada; {r['detectados_hoy']:,} "
        f"detectados hoy{' (primera corrida: todos cuentan como hoy)' if r['primera_corrida'] else ''}.")
log(f"ACTUALIZACIÓN LISTA en {time.time() - t0:.0f} s")
