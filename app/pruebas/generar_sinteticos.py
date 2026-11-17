"""
Datos SINTÉTICOS con el mismo esquema de refined, para probar el flujo completo (entrenar -> base -> API -> tablero)
en el portátil sin bajar datos reales. Se planta una señal conocida: si el modelo no la encuentra, algo está roto.
Uso: python pruebas/generar_sinteticos.py <carpeta_salida> [filas]
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun.caracteristicas import CATEGORICAS, NUMERICAS  # noqa: E402

salida, n = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 20_000
rng = np.random.default_rng(0)
tipos = rng.choice(["Obra", "Interventoría", "Consultoría", "Suministros", "Compraventa"], n, p=[.17, .04, .03, .42, .34])
anio = rng.choice([2021, 2022, 2023, 2024, 2025, 2026], n, p=[.18, .18, .18, .18, .18, .10])
df = pd.DataFrame({
    "id_contrato": [f"CO1.PCCNTR.{i}" for i in range(n)], "proceso_de_compra": [f"CO1.BDOS.{i}" for i in range(n)],
    "notice_uid": [f"CO1.NTC.{i}" for i in range(n)], "nombre_entidad": [f"Entidad {i % 300}" for i in range(n)],
    "nit_entidad": [str(800000000 + i % 300) for i in range(n)], "documento_proveedor": [f"h{i % 3000}" for i in range(n)],
    "fecha_de_firma": pd.to_datetime([f"{a}-{rng.integers(1, 11 if a == 2026 else 13):02d}-15" for a in anio]),
    "anio_firma": anio, "tipo_de_contrato": tipos,
    # Nombres reales de SECOP (los mismos del mapa del tablero), con algo de "No Definido".
    "departamento": rng.choice(["Antioquia", "Distrito Capital de Bogotá", "Valle del Cauca", "Nariño", "Chocó", "Atlántico",
                                "Bolívar", "Santander", "Meta", "Amazonas", "Cauca", "Boyacá", "La Guajira", "Huila",
                                "San Andrés, Providencia y Santa Catalina", "No Definido"], n),
})
for c in CATEGORICAS:
    if c not in df:
        df[c] = rng.choice(["A", "B", "C"], n)
for c in NUMERICAS:
    if c not in ("prov_tasa_hist", "ent_tasa_hist"):
        df[c] = rng.normal(size=n)
df["duracion_pactada_dias"] = rng.integers(30, 720, n).astype(float)
df["log_precio_base"] = rng.normal(18, 2, n)
df["oferente_unico"] = rng.integers(0, 2, n).astype(float)
for p in ("prov", "ent"):
    df[f"{p}_contratos_previos"] = rng.integers(0, 50, n).astype(float)
# Señal plantada: obra/interventoría, contratos largos y de un solo oferente se desvían más.
logit = (-2 + 1.2 * np.isin(tipos, ["Obra", "Interventoría"]) + 0.002 * df.duracion_pactada_dias
         + 0.8 * df.oferente_unico + 0.3 * rng.normal(size=n))
df["y"] = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
df["y_adicion"] = df.y * rng.integers(0, 2, n)
df["y_prorroga"] = df.y - df.y_adicion
for p in ("prov", "ent"):
    df[f"{p}_desviaciones_previas"] = np.floor(df[f"{p}_contratos_previos"] * rng.uniform(0, .4, n))
df["fecha_de_fin_del_contrato"] = df.fecha_de_firma + pd.to_timedelta(df.duracion_pactada_dias, unit="D")
df["fin_pactado"] = df.fecha_de_fin_del_contrato
# Mismo criterio que refined.py con fecha de corte 2026-11-16: censurado si el fin pactado es posterior al límite.
df["censurado"] = (df.fin_pactado >= pd.Timestamp("2026-08-18")).astype(int)
df["tiene_proceso"] = 1
df["conjunto"] = np.select([anio <= 2022, anio == 2023, anio == 2024], ["entrenamiento", "validacion", "prueba"], "monitoreo")
salida.mkdir(parents=True, exist_ok=True)
df.to_parquet(salida, partition_cols=["conjunto"], index=False)
print(f"{n} filas sintéticas en {salida} · tasa y = {df.y.mean():.3f}")
