"""
Prueba de PARIDAD: ¿el motor en línea (comun/en_linea.py) calcula las mismas variables que Spark (refined.py)?
Toma una muestra de contratos ya calculados por Spark, los vuelve a traer EN VIVO de datos.gov.co, recalcula sus
variables y compara una por una. Se excluye el historial (en línea viene de una foto al corte, por diseño).

Diferencias esperables y legítimas: registros que la fuente modificó después de la fecha de corte.
Uso (dentro del contenedor de la API):  python pruebas/paridad.py [n]
"""
import json
import math
import os
import random
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun import en_linea  # noqa: E402
from comun.caracteristicas import CATEGORICAS, NUMERICAS  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
HISTORIAL = {"prov_contratos_previos", "ent_contratos_previos", "prov_tasa_hist", "ent_tasa_hist"}
COMPARAR = [v for v in CATEGORICAS + NUMERICAS if v not in HISTORIAL]

motor = create_engine(os.environ["DATABASE_URL"])
with motor.connect() as cx:
    ids = [r[0] for r in cx.execute(text("SELECT id_contrato FROM contratos_riesgo WHERE origen = 'corte' "
                                         "AND anio_firma = 2024"))]
random.seed(42)
ids = random.sample(ids, min(N, len(ids)))
with motor.connect() as cx:
    spark = {r["id_contrato"]: r for r in (dict(x._mapping) for x in cx.execute(
        text("SELECT * FROM variables_contrato WHERE id_contrato = ANY(:i)"), {"i": ids}))}

token, _ = en_linea.token_y_sal()
secop = en_linea.Secop(token)
vivos = []
for i in range(0, len(ids), 100):
    lista = ",".join(f"'{x}'" for x in ids[i:i + 100])
    vivos += secop.consultar(en_linea.CONTRATOS, **{"$where": f"id_contrato in({lista})", "$limit": 1000})
portafolios = sorted({c["proceso_de_compra"] for c in vivos if c.get("proceso_de_compra")})
procesos = []
for i in range(0, len(portafolios), 40):
    procesos += secop.procesos_de_portafolio(portafolios[i:i + 40])
por_port = {}
for p in procesos:
    por_port.setdefault(en_linea._texto(p.get("id_del_portafolio")), []).append(p)


def igual(a, b):
    nulo = lambda x: x is None or (isinstance(x, float) and math.isnan(x))  # noqa: E731
    if nulo(a) or nulo(b):
        return nulo(a) and nulo(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(b)))
    return str(a) == str(b)


coinciden = {v: 0 for v in COMPARAR}
ejemplos = {}
n = 0
for c in vivos:
    s = spark.get(c.get("id_contrato"))
    if not s:
        continue
    proc = en_linea.elegir_proceso(por_port.get(c.get("proceso_de_compra"), []), en_linea.notice_uid(c.get("urlproceso")))
    v = en_linea.variables(c, proc)
    n += 1
    for k in COMPARAR:
        if igual(v.get(k), s.get(k)):
            coinciden[k] += 1
        elif k not in ejemplos:
            ejemplos[k] = {"id_contrato": c["id_contrato"], "en_linea": v.get(k), "spark": s.get(k)}

total = sum(coinciden.values()) / (n * len(COMPARAR)) if n else 0
informe = {"contratos_comparados": n, "variables_comparadas": len(COMPARAR), "coincidencia_global": round(total, 4),
           "por_variable": {k: round(coinciden[k] / n, 4) for k in COMPARAR} if n else {},
           "ejemplos_de_diferencia": ejemplos}
print(json.dumps(informe, ensure_ascii=False, indent=1, default=str))
