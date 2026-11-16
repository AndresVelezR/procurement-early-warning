"""
Carga los resultados del entrenamiento (carpeta /modelos) en PostgreSQL, que es lo que consultan la API y el tablero.

Tablas:
  contratos_riesgo       una fila por contrato del alcance, con su riesgo, percentil y 3 motivos.
  contribuciones_shap    cuánto empujó cada variable el riesgo de cada contrato (para la ficha).
  importancia_variables  importancia global (SHAP medio absoluto en prueba 2024).
  metadatos              métricas y parámetros del modelo (JSON).
Vistas:
  resumen_entidades, resumen_departamentos   agregados para el tablero.
Se reemplaza todo en una transacción: si algo falla, la base queda como estaba.
"""
import json
import os
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

DIR = Path(os.environ.get("DIR_MODELOS", "/modelos"))
URL = os.environ["DATABASE_URL"]

punt = pd.read_parquet(DIR / "puntajes.parquet")
contrib = pd.read_parquet(DIR / "contribuciones_shap.parquet")
imp = pd.read_csv(DIR / "importancia_shap.csv")
metricas = json.loads((DIR / "metricas.json").read_text())



def copiar(tabla, cx, columnas, filas):
    """Método de inserción para pandas.to_sql con COPY: la carga masiva nativa de PostgreSQL
    (mucho más rápida que INSERT y sin el límite de 65.535 parámetros por sentencia)."""
    nombre = f'"{tabla.name}"'
    cols = ", ".join(f'"{c}"' for c in columnas)
    with cx.connection.cursor() as cur, cur.copy(f"COPY {nombre} ({cols}) FROM STDIN") as cp:
        for fila in filas:
            cp.write_row(fila)


motor = create_engine(URL)
with motor.begin() as cx:
    cx.execute(text("DROP VIEW IF EXISTS resumen_entidades, resumen_departamentos"))
    punt.to_sql("contratos_riesgo", cx, if_exists="replace", index=False, chunksize=50_000, method=copiar)
    contrib.to_sql("contribuciones_shap", cx, if_exists="replace", index=False, chunksize=50_000, method=copiar)
    imp.to_sql("importancia_variables", cx, if_exists="replace", index=False)
    cx.execute(text("DROP TABLE IF EXISTS metadatos"))
    cx.execute(text("CREATE TABLE metadatos (clave text PRIMARY KEY, valor jsonb)"))
    cx.execute(text("INSERT INTO metadatos VALUES ('metricas', CAST(:v AS jsonb))"), {"v": json.dumps(metricas)})
    for sql in [
        "ALTER TABLE contratos_riesgo ADD PRIMARY KEY (id_contrato)",
        "ALTER TABLE contribuciones_shap ADD PRIMARY KEY (id_contrato)",
        "CREATE INDEX ON contratos_riesgo (riesgo DESC)",
        "CREATE INDEX ON contratos_riesgo (anio_firma, tipo_de_contrato, departamento)",
        "CREATE INDEX ON contratos_riesgo (nit_entidad)",
        """CREATE VIEW resumen_entidades AS
           SELECT nit_entidad, max(nombre_entidad) AS nombre_entidad, max(departamento) AS departamento,
                  count(*) AS contratos, avg(riesgo) AS riesgo_medio,
                  avg(y) FILTER (WHERE censurado = 0) AS tasa_observada,
                  sum(CASE WHEN percentil_en_anio >= 0.9 THEN 1 ELSE 0 END) AS contratos_top10
           FROM contratos_riesgo GROUP BY nit_entidad""",
        """CREATE VIEW resumen_departamentos AS
           SELECT departamento, count(*) AS contratos, avg(riesgo) AS riesgo_medio,
                  avg(y) FILTER (WHERE censurado = 0) AS tasa_observada,
                  sum(precio_base) AS precio_base_total
           FROM contratos_riesgo GROUP BY departamento""",
    ]:
        cx.execute(text(sql))
print(f"CARGA LISTA: {len(punt)} contratos, {len(imp)} variables", flush=True)
