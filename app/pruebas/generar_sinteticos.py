"""
Datos SINTÉTICOS con el mismo esquema de refined, para probar el flujo completo (entrenar -> base -> API -> tablero)
en el portátil sin bajar datos reales. Se planta una señal conocida: si el modelo no la encuentra, algo está roto.

Para que el tablero se pueda revisar con formas realistas: cada entidad pertenece a UN departamento (como en SECOP),
las modalidades y los tipos usan los nombres reales, y unas pocas entidades se desvían mucho más que el resto (deben
salir por encima del límite en el gráfico de embudo). Los nombres de entidad son ficticios ("Entidad de prueba N").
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

DEPTOS = ["Antioquia", "Atlántico", "Distrito Capital de Bogotá", "Bolívar", "Boyacá", "Caldas", "Caquetá", "Cauca",
          "Cesar", "Córdoba", "Cundinamarca", "Chocó", "Huila", "La Guajira", "Magdalena", "Meta", "Nariño",
          "Norte de Santander", "Quindío", "Risaralda", "Santander", "Sucre", "Tolima", "Valle del Cauca", "Arauca",
          "Casanare", "Putumayo", "Amazonas", "Guainía", "Guaviare", "Vaupés", "Vichada",
          "San Andrés, Providencia y Santa Catalina"]
# Peso de cada departamento (más contratos donde hay más población) y un efecto propio sobre la desviación.
peso_dep = np.array([14, 5, 18, 5, 4, 2, 1, 3, 2, 3, 6, 2, 2, 2, 2, 2, 3, 2, 1, 2, 5, 2, 2, 8, 1, 1, 1, .5, .3, .4,
                     .3, .4, .4])
efecto_dep = rng.normal(0, 0.35, len(DEPTOS))
N_ENT = 600
dep_ent = rng.choice(len(DEPTOS), N_ENT, p=peso_dep / peso_dep.sum())
tamano_ent = rng.lognormal(0, 1.1, N_ENT)                       # unas pocas entidades firman muchísimo
efecto_ent = rng.normal(0, 0.25, N_ENT)
efecto_ent[rng.choice(N_ENT, 12, replace=False)] += 1.4          # entidades que se desvían de forma sistemática
ent = rng.choice(N_ENT, n, p=tamano_ent / tamano_ent.sum())

TIPOS = ["Obra", "Interventoría", "Consultoría", "Suministros", "Compraventa"]
tipos = rng.choice(TIPOS, n, p=[.17, .04, .03, .42, .34])
MODALIDADES = ["Contratación directa", "Mínima cuantía", "Selección abreviada de menor cuantía", "Licitación pública",
               "Concurso de méritos abierto", "Selección abreviada subasta inversa", "Contratación régimen especial"]
efecto_mod = dict(zip(MODALIDADES, [0.55, -0.35, 0.1, 0.25, 0.3, -0.45, 0.4]))
modalidad = rng.choice(MODALIDADES, n, p=[.22, .30, .12, .08, .05, .13, .10])
anio = rng.choice([2021, 2022, 2023, 2024, 2025, 2026], n, p=[.17, .17, .17, .17, .18, .14])
mes = np.array([rng.integers(1, 12 if a == 2026 else 13) for a in anio])
dia = rng.integers(1, 29, n)
df = pd.DataFrame({
    "id_contrato": [f"CO1.PCCNTR.{i}" for i in range(n)], "proceso_de_compra": [f"CO1.BDOS.{i}" for i in range(n)],
    "notice_uid": [f"CO1.NTC.{i}" for i in range(n)], "nombre_entidad": [f"Entidad de prueba {e}" for e in ent],
    "nit_entidad": [str(800000000 + e) for e in ent], "documento_proveedor": [f"h{i}" for i in rng.integers(0, 4000, n)],
    "fecha_de_firma": pd.to_datetime({"year": anio, "month": mes, "day": dia}),
    "anio_firma": anio, "tipo_de_contrato": tipos, "modalidad_de_contratacion": modalidad,
    "departamento": [DEPTOS[dep_ent[e]] for e in ent],
})
df.loc[rng.random(n) < 0.01, "departamento"] = "No Definido"
for c in CATEGORICAS:
    if c not in df:
        df[c] = rng.choice(["A", "B", "C"], n)
for c in NUMERICAS:
    if c not in ("prov_tasa_hist", "ent_tasa_hist"):
        df[c] = rng.normal(size=n)
df["duracion_pactada_dias"] = np.where(np.isin(tipos, ["Obra", "Interventoría"]), rng.integers(90, 720, n),
                                       rng.integers(15, 360, n)).astype(float)
df["log_precio_base"] = rng.normal(18, 1.8, n) + np.isin(tipos, ["Obra", "Interventoría"]) * 1.5
df["descuento_adjudicacion"] = np.clip(rng.beta(1.2, 12, n), 0, 0.6)
df["oferente_unico"] = (rng.random(n) < np.where(modalidad == "Contratación directa", 0.95, 0.25)).astype(float)
df["proveedores_unicos_con"] = np.where(df.oferente_unico == 1, 1, rng.integers(2, 12, n)).astype(float)
for p in ("prov", "ent"):
    df[f"{p}_contratos_previos"] = rng.integers(0, 50, n).astype(float)
# Señal plantada: obra/interventoría, contratos largos, un solo oferente, ciertas modalidades, departamento y entidad.
logit = (-2.1 + 1.2 * np.isin(tipos, ["Obra", "Interventoría"]) + 0.002 * df.duracion_pactada_dias
         + 0.6 * df.oferente_unico + pd.Series(modalidad).map(efecto_mod).values + efecto_dep[dep_ent[ent]]
         + efecto_ent[ent] + 0.3 * rng.normal(size=n))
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
