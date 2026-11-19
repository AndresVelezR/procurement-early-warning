"""
Solo para pruebas locales con datos SINTÉTICOS: simula lo que en el servidor hacen el actualizador y el seguimiento
diario, para que el tablero tenga contratos recién llegados y desviaciones detectadas con fecha.

  1. Llegadas: los contratos firmados en los últimos ~90 días del corte se marcan como llegados por el actualizador
     (origen = 'diario', cargado = firma + 0 a 4 días).
  2. Desviaciones: los terminados con y = 1 y una parte de los vigentes (más probable cuanto mayor su riesgo) reciben
     una fila en desviaciones_observadas, con valor de hoy, días de prórroga y fecha en que se conocieron.

Nunca se corre contra la base real. Uso (dentro del contenedor de la API, después de cargar_db.py):
    python pruebas/sembrar_demo.py
"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun.seguimiento import asegurar_esquema  # noqa: E402

motor = create_engine(os.environ["DATABASE_URL"])
rng = np.random.default_rng(7)
with motor.begin() as cx:
    asegurar_esquema(cx)
    reales = cx.execute(text("SELECT count(*) FROM contratos_riesgo WHERE nombre_entidad NOT LIKE 'Entidad de prueba%'")).scalar()
    if reales:
        sys.exit("La base tiene contratos reales: no se siembra nada.")
    c = pd.read_sql(text("""SELECT id_contrato, fecha_de_firma, fin_pactado, duracion_pactada_dias, censurado, y,
                                   y_adicion, y_prorroga, riesgo, precio_base, descuento_adjudicacion
                            FROM contratos_riesgo"""), cx)
    fin = c["fecha_de_firma"].max()
    llegan = c["fecha_de_firma"] >= fin - pd.Timedelta(days=90)
    cargado = c.loc[llegan, "fecha_de_firma"] + pd.to_timedelta(rng.integers(0, 5, llegan.sum()), unit="D")
    cx.execute(text("UPDATE contratos_riesgo SET origen = 'corte', cargado = NULL"))
    cx.execute(text("UPDATE contratos_riesgo SET origen = 'diario', cargado = :f WHERE id_contrato = :i"),
               [{"i": i, "f": f.to_pydatetime()} for i, f in zip(c.loc[llegan, "id_contrato"], cargado)])

    hoy = fin + pd.Timedelta(days=2)
    terminados = (c["censurado"] == 0) & (c["y"] == 1)
    vigentes = (c["censurado"] == 1) & (rng.random(len(c)) < 0.55 * c["riesgo"].fillna(0))
    d = c[terminados | vigentes].copy()
    dur = d["duracion_pactada_dias"].fillna(180).clip(lower=15)
    avance = np.where(d["censurado"] == 1, rng.uniform(0.15, 0.9, len(d)), rng.uniform(0.5, 1.05, len(d)))
    d["t"] = (d["fecha_de_firma"] + pd.to_timedelta(dur * avance, unit="D")).clip(upper=hoy)
    adic = np.where(d["censurado"] == 1, rng.random(len(d)) < 0.5, d["y_adicion"] == 1)
    prorr = np.where(d["censurado"] == 1, ~adic | (rng.random(len(d)) < 0.3), d["y_prorroga"] == 1)
    inicial = d["precio_base"] * (1 - d["descuento_adjudicacion"].fillna(0).clip(0, 0.9))
    # Unos pocos pasan del tope legal (50 %): así el tablero tiene casos "sobre tope".
    sube = np.where(rng.random(len(d)) < 0.06, rng.uniform(0.52, 0.9, len(d)), rng.uniform(0.04, 0.45, len(d)))
    filas = pd.DataFrame({
        "id_contrato": d["id_contrato"], "n_adiciones_valor": np.where(adic, rng.integers(1, 4, len(d)), 0),
        "primera_adicion_valor": np.where(adic, d["t"], pd.NaT),
        "dias_adicionados": np.where(prorr, np.round(dur * rng.uniform(0.05, 0.8, len(d))), 0.0),
        "fecha_fin_publicada": d["fin_pactado"], "valor_actual": np.where(adic, inicial * (1 + sube), inicial),
        "fecha_detectada": d["t"].dt.date, "t_spark": d["t"], "t_viva": d["t"]})
    filas["primera_adicion_valor"] = pd.to_datetime(filas["primera_adicion_valor"])
    cx.execute(text("DELETE FROM desviaciones_observadas"))
    filas.to_sql("desviaciones_observadas", cx, if_exists="append", index=False, chunksize=5000)
    cx.execute(text("INSERT INTO actualizaciones (tipo, desde, contratos_nuevos, detalle) VALUES "
                    "('seguimiento', CAST(:f AS date), 0, '{}'::jsonb)"), {"f": hoy.date()})
print(f"Sembrado: {int(llegan.sum())} llegadas recientes, {len(filas)} desviaciones observadas.")
