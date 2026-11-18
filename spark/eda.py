"""
EDA orientado a hipótesis sobre la zona REFINED, SOLO con el conjunto de ENTRENAMIENTO (firmados 2021-2022, no
censurados). No mira 2023 (validación) ni 2024 (prueba): si el análisis exploratorio usara sus etiquetas, las
decisiones de variables quedarían contaminadas por los datos con que luego se evalúa (fuga por el analista).

Cada bloque responde una hipótesis y guarda la evidencia que justifica una decisión de preprocesamiento o de variable:
  H1  calidad      ¿qué variables traen nulos y el nulo dice algo de la desviación?    → nulo como información
  H2  distribución ¿el precio base es muy asimétrico?                                   → logaritmo
  H3-H9 relación   ¿la tasa de desviación cambia con tamaño, plazo, competencia, momento de la firma, historial?
  H10 historial    ¿la tasa cruda de la entidad es ruidosa cuando tiene pocos contratos? → suavizado bayesiano (m)
  H11 categorías   ¿cuántas categorías raras hay?                                       → agrupar las de < 30 casos
  H12 redundancia  ¿qué variables numéricas dicen casi lo mismo?                        → correlación de Spearman
  H13 poder        ¿cuánto separa cada variable sola? (precisión promedio univariada; azar = tasa base)
Todo se calcula con agregaciones distribuidas; al driver solo llegan tablas resumen (decenas de filas).
Salida: s3://<bucket>/artifacts/perfiles/fecha_corte=<f>/eda.json
Uso: eda.py <bucket> <fecha_corte>
"""
import json
import math
import sys

from pyspark.ml.feature import QuantileDiscretizer, VectorAssembler
from pyspark.ml.stat import Correlation
from pyspark.sql import SparkSession, Window, functions as F

BUCKET, FECHA = sys.argv[1], sys.argv[2]
spark = SparkSession.builder.appName("eda").getOrCreate()
d = (spark.read.parquet(f"s3://{BUCKET}/refined/modelo/fecha_corte={FECHA}/conjunto=entrenamiento/")
     .where("censurado = 0")
     .withColumn("precio_base", F.expm1("log_precio_base"))
     .withColumn("ent_tasa_cruda", F.col("ent_desviaciones_previas") / F.col("ent_contratos_previos"))
     .withColumn("prov_tasa_cruda", F.col("prov_desviaciones_previas") / F.col("prov_contratos_previos"))
     .withColumn("regimen_especial", F.lower("modalidad_de_contratacion").contains("régimen especial").cast("int"))
     .cache())
N = d.count()
P0 = d.agg(F.avg("y")).first()[0]
R = {"fecha_corte": FECHA, "conjunto": "entrenamiento (2021-2022, no censurados)", "n": N, "tasa_base": P0}

NUMERICAS = ["precio_base", "duracion_pactada_dias", "descuento_adjudicacion", "dias_publicacion_a_firma",
             "dias_publicacion_a_adjudicacion", "proveedores_invitados", "proveedores_que_manifestaron",
             "respuestas_al_procedimiento", "proveedores_unicos_con", "numero_de_lotes", "ent_contratos_previos",
             "prov_contratos_previos", "ent_tasa_cruda", "prov_tasa_cruda"]
BINARIAS = ["oferente_unico", "cierre_vigencia", "ley_garantias", "es_grupo", "es_pyme", "pago_adelantado",
            "recursos_pgn", "recursos_sgp", "recursos_regalias", "regimen_especial"]
CATEGORICAS = ["tipo_de_contrato", "modalidad_de_contratacion", "justificacion_modalidad_de", "orden", "sector",
               "rama", "departamento", "entidad_centralizada", "segmento_unspsc", "origen_de_los_recursos",
               "destino_gasto"]

# ---------------------------------------------------------------- H1 calidad: nulos y si el nulo es informativo
nulos = []
fila = d.agg(*[F.avg(F.col(c).isNull().cast("int")).alias(f"{c}__pct") for c in NUMERICAS],
             *[F.avg(F.when(F.col(c).isNull(), F.col("y"))).alias(f"{c}__y_nulo") for c in NUMERICAS],
             *[F.avg(F.when(F.col(c).isNotNull(), F.col("y"))).alias(f"{c}__y_dato") for c in NUMERICAS]).first().asDict()
for c in NUMERICAS:
    nulos.append({"variable": c, "pct_nulos": fila[f"{c}__pct"], "tasa_si_nulo": fila[f"{c}__y_nulo"],
                  "tasa_si_dato": fila[f"{c}__y_dato"]})
R["h1_nulos"] = nulos

# ---------------------------------------------------------------- H2 distribución del precio base
q = d.approxQuantile("precio_base", [0.01, 0.10, 0.25, 0.50, 0.75, 0.90, 0.99], 0.001)
sk = d.agg(F.skewness("precio_base").alias("crudo"), F.skewness("log_precio_base").alias("log"),
           F.kurtosis("precio_base").alias("curtosis_crudo"), F.kurtosis("log_precio_base").alias("curtosis_log")).first()
R["h2_precio"] = {"percentiles": dict(zip(["p01", "p10", "p25", "p50", "p75", "p90", "p99"], q)),
                  "asimetria_crudo": sk["crudo"], "asimetria_log": sk["log"],
                  "curtosis_crudo": sk["curtosis_crudo"], "curtosis_log": sk["curtosis_log"],
                  "histograma_log": [r.asDict() for r in d.where(F.col("log_precio_base").isNotNull())
                                     .groupBy(F.floor("log_precio_base").alias("log_entero")).count()
                                     .orderBy("log_entero").collect()]}


# ---------------------------------------------------------------- H3-H9 tasa de desviación por deciles / grupos
def por_deciles(col, k=10):
    """Corta en deciles (los nulos van a su propio grupo) y da tamaño, rango y tasa de desviación de cada uno."""
    qd = QuantileDiscretizer(numBuckets=k, inputCol=col, outputCol="_b", handleInvalid="keep", relativeError=0.001)
    b = qd.fit(d.select(col, "y")).transform(d.select(col, "y"))
    return [r.asDict() for r in b.groupBy("_b").agg(
        F.count("*").alias("n"), F.min(col).alias("desde"), F.max(col).alias("hasta"), F.avg("y").alias("tasa"))
        .orderBy("_b").collect()]


R["relacion_numericas"] = {c: por_deciles(c) for c in NUMERICAS}
R["relacion_binarias"] = {c: [r.asDict() for r in d.groupBy(F.col(c).alias("valor")).agg(
    F.count("*").alias("n"), F.avg("y").alias("tasa"), F.avg("y_adicion").alias("tasa_adicion"),
    F.avg("y_prorroga").alias("tasa_prorroga")).orderBy("valor").collect()] for c in BINARIAS}
R["relacion_mes"] = [r.asDict() for r in d.groupBy("mes_firma").agg(F.count("*").alias("n"), F.avg("y").alias("tasa"))
                     .orderBy("mes_firma").collect()]
R["relacion_tipo"] = [r.asDict() for r in d.groupBy("tipo_de_contrato").agg(
    F.count("*").alias("n"), F.avg("y").alias("tasa"), F.avg("y_adicion").alias("tasa_adicion"),
    F.avg("y_prorroga").alias("tasa_prorroga")).orderBy(F.desc("tasa")).collect()]

# ---------------------------------------------------------------- H10 historial: ruido de la tasa cruda según n
grupos_n = (F.when(F.col("ent_contratos_previos").isNull() | (F.col("ent_contratos_previos") == 0), "0")
            .when(F.col("ent_contratos_previos") < 5, "1-4").when(F.col("ent_contratos_previos") < 20, "5-19")
            .when(F.col("ent_contratos_previos") < 100, "20-99").otherwise("100+"))
h10 = (d.withColumn("grupo", grupos_n).groupBy("grupo").agg(
    F.count("*").alias("n"), F.avg("y").alias("tasa"), F.stddev("ent_tasa_cruda").alias("desv_tasa_cruda"),
    F.corr("ent_tasa_cruda", "y").alias("corr_tasa_cruda_y")).orderBy("grupo").collect())
R["h10_historial_por_tamano"] = [r.asDict() for r in h10]


def precision_promedio(s):
    """PR-AUC como precisión promedio por escalones, con los empates agrupados en un solo umbral (la misma definición
    de sklearn.average_precision_score con que se mide el modelo). No se usa BinaryClassificationEvaluator de Spark:
    interpola en línea recta entre umbrales y, con variables discretas (muchos empates), infla el área (p. ej. una
    binaria casi sin relación daba 0,32 con tasa base 0,20). s: DataFrame con columnas y (0/1) y s (puntaje)."""
    g = s.groupBy("s").agg(F.sum("y").alias("tp"), F.count("*").alias("n"))
    w = Window.orderBy(F.desc("s")).rowsBetween(Window.unboundedPreceding, 0)
    g = g.withColumn("TP", F.sum("tp").over(w)).withColumn("N", F.sum("n").over(w))
    return g.agg(F.sum(F.col("tp") * F.col("TP") / F.col("N")) / F.sum("tp")).first()[0]


suavizado = []
for m in (0, 5, 20, 50, 100):
    n_, d_ = F.coalesce("ent_contratos_previos", F.lit(0)), F.coalesce("ent_desviaciones_previas", F.lit(0))
    # m = 0 es la tasa cruda; una entidad sin historia recibe la tasa general en todos los casos.
    s = d.select(F.col("y").cast("double").alias("y"),
                 F.when(n_ + m == 0, F.lit(P0)).otherwise((d_ + m * P0) / (n_ + m)).alias("s"))
    suavizado.append({"m": m, "pr_auc_univariada": precision_promedio(s)})
R["h10_suavizado_m"] = suavizado

# ---------------------------------------------------------------- H11 cardinalidad y categorías raras
R["h11_categorias"] = []
for c in CATEGORICAS:
    t = d.groupBy(c).count()
    a = t.agg(F.count("*").alias("k"), F.sum((F.col("count") < 30).cast("int")).alias("raras"),
              F.sum(F.when(F.col("count") < 30, F.col("count"))).alias("filas_raras")).first()
    R["h11_categorias"].append({"variable": c, "categorias": a["k"], "con_menos_de_30": a["raras"],
                                "filas_en_raras": a["filas_raras"] or 0})

# ---------------------------------------------------------------- H12 redundancia (Spearman sobre filas completas)
cols_corr = ["log_precio_base", "duracion_pactada_dias", "descuento_adjudicacion", "dias_publicacion_a_firma",
             "proveedores_invitados", "proveedores_que_manifestaron", "respuestas_al_procedimiento",
             "proveedores_unicos_con", "ent_contratos_previos", "prov_contratos_previos"]
completas = d.select(*[F.col(c).cast("double") for c in cols_corr]).na.drop()
vec = VectorAssembler(inputCols=cols_corr, outputCol="v").transform(completas).select("v")
mat = Correlation.corr(vec, "v", "spearman").first()[0].toArray().tolist()
R["h12_spearman"] = {"variables": cols_corr, "filas_completas": completas.count(), "matriz": mat}

# ---------------------------------------------------------------- H13 poder univariado (PR-AUC; azar = tasa base)
poder = []
for c in NUMERICAS + BINARIAS:
    s = d.select(F.col("y").cast("double").alias("y"), F.col(c).cast("double").alias("s")).na.fill({"s": -1e18})
    a1 = precision_promedio(s)
    a2 = precision_promedio(s.withColumn("s", -F.col("s")))    # la variable puede asociarse al revés
    poder.append({"variable": c, "pr_auc": max(a1, a2), "direccion": "+" if a1 >= a2 else "-"})
R["h13_poder_univariado"] = sorted(poder, key=lambda x: -x["pr_auc"])

def limpio(o):
    """NaN e infinito no son JSON válido (la API fallaría al servirlos): se guardan como null."""
    if isinstance(o, dict):
        return {k: limpio(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [limpio(v) for v in o]
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


texto = json.dumps(limpio(json.loads(json.dumps(R, default=float))), ensure_ascii=False, indent=1, allow_nan=False)
(spark.createDataFrame([(texto,)], ["value"]).coalesce(1).write.mode("overwrite")
 .text(f"s3://{BUCKET}/artifacts/perfiles/fecha_corte={FECHA}/eda.json"))
print("EDA LISTO", N, P0)
