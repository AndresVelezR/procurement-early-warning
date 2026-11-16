"""
Fase 0 - Perfilamiento de la zona raw con Spark (corre en EMR Serverless).

Produce, por dataset: filas, columnas, peso en S3, y por columna: nulos, vacíos, valores distintos
(aproximados), largo máximo, qué tan "numérica" o "fecha" se ve y los valores más frecuentes cuando
son pocos. Además, los primeros hechos sobre llaves y cruces entre las tres tablas.

Todo se lee como TEXTO a propósito: en raw no se adivinan tipos. Este perfil es justamente la
evidencia para decidir los tipos de la zona trusted.

Uso: perfilamiento.py <bucket> <fecha_corte>
Salida: s3://<bucket>/artifacts/perfiles/fecha_corte=<fecha>/perfil.json
"""
import json
import sys

from pyspark import StorageLevel
from pyspark.sql import SparkSession, functions as F

BUCKET, FECHA = sys.argv[1], sys.argv[2]
DATASETS = ["contratos", "procesos", "adiciones"]
TIPOS_ALCANCE = ["Obra", "Interventoría", "Consultoría", "Suministros", "Compraventa"]
MAX_DISTINTOS_PARA_TOP = 25

spark = SparkSession.builder.appName("perfilamiento-raw").getOrCreate()


def ruta(ds):
    return f"s3://{BUCKET}/raw/{ds}/fecha_corte={FECHA}/"


def leer(ds):
    # multiLine: hay textos libres con saltos de línea dentro de comillas.
    # escape='"': Socrata escapa las comillas duplicándolas ("").
    # Los archivos _manifest.json y _SUCCESS se ignoran solos (Spark salta los que empiezan por _).
    df = (spark.read.option("header", True).option("multiLine", True).option("escape", '"')
          .csv(ruta(ds)))
    return df.withColumnRenamed(":id", "socrata_id")


def peso_bytes(ds):
    jvm = spark.sparkContext._jvm
    conf = spark.sparkContext._jsc.hadoopConfiguration()
    path = jvm.org.apache.hadoop.fs.Path(ruta(ds))
    return int(path.getFileSystem(conf).getContentSummary(path).getLength())


def perfil_columnas(df):
    cols = [c for c in df.columns if c != "particion"]   # 'particion' la agrega Spark desde la ruta
    aggs = [F.count(F.lit(1)).alias("__filas")]
    for c in cols:
        col = F.col(f"`{c}`")
        aggs += [
            F.count(col).alias(f"{c}__no_nulos"),
            F.sum(F.when(F.trim(col) == "", 1).otherwise(0)).alias(f"{c}__vacios"),
            F.approx_count_distinct(col).alias(f"{c}__distintos"),
            F.max(F.length(col)).alias(f"{c}__largo_max"),
            F.count(col.cast("double")).alias(f"{c}__numericos"),
            F.count(F.to_timestamp(col)).alias(f"{c}__fechas"),
        ]
    fila = df.agg(*aggs).collect()[0].asDict()
    filas = fila["__filas"]
    salida = []
    for c in cols:
        no_nulos = fila[f"{c}__no_nulos"] or 0
        num, fec = fila[f"{c}__numericos"] or 0, fila[f"{c}__fechas"] or 0
        if no_nulos == 0:
            tipo = "vacía"
        elif fec / no_nulos >= 0.99:
            tipo = "fecha"
        elif num / no_nulos >= 0.99:
            tipo = "numérica"
        else:
            tipo = "texto"
        info = {
            "columna": c, "tipo_sugerido": tipo,
            "nulos": filas - no_nulos, "pct_nulos": round(100 * (filas - no_nulos) / filas, 2),
            "vacios": fila[f"{c}__vacios"] or 0,
            "distintos_aprox": fila[f"{c}__distintos"], "largo_max": fila[f"{c}__largo_max"],
            "pct_numericos": round(100 * num / no_nulos, 2) if no_nulos else None,
            "pct_fechas": round(100 * fec / no_nulos, 2) if no_nulos else None,
        }
        if info["distintos_aprox"] and info["distintos_aprox"] <= MAX_DISTINTOS_PARA_TOP:
            top = df.groupBy(f"`{c}`").count().orderBy(F.desc("count")).limit(8).collect()
            info["top"] = [[r[0], r["count"]] for r in top]
        salida.append(info)
    return filas, salida


def notice_uid(col):
    return F.regexp_extract(col, r"noticeUID=([^&]+)", 1)


def contar_distintos(df, col):
    return df.select(col).where(F.col(col).isNotNull()).distinct().count()


resultado = {"fecha_corte": FECHA, "datasets": {}, "llaves": {}, "cruces": {}}
dfs = {}
for ds in DATASETS:
    df = leer(ds).persist(StorageLevel.MEMORY_AND_DISK)   # se reutiliza varias veces: se guarda
    dfs[ds] = df
    filas, columnas = perfil_columnas(df)
    resultado["datasets"][ds] = {"filas": filas, "n_columnas": len(columnas),
                                 "peso_s3_mb": round(peso_bytes(ds) / 1e6, 1), "columnas": columnas}

c, p, a = dfs["contratos"], dfs["procesos"], dfs["adiciones"]

# --- Llaves: ¿qué es una fila? Se compara filas contra valores distintos (conteo exacto). ---
filas_p = resultado["datasets"]["procesos"]["filas"]
por_proceso = p.groupBy("id_del_proceso").count()
resultado["llaves"] = {
    "contratos": {"filas": resultado["datasets"]["contratos"]["filas"],
                  "id_contrato_distintos": contar_distintos(c, "id_contrato"),
                  "id_contrato_nulos": c.where(F.col("id_contrato").isNull()).count(),
                  "socrata_id_distintos": contar_distintos(c, "socrata_id")},
    "procesos": {"filas": filas_p,
                 "id_del_proceso_distintos": contar_distintos(p, "id_del_proceso"),
                 "id_del_portafolio_distintos": contar_distintos(p, "id_del_portafolio"),
                 "id_contrato_no_nulos": p.where(F.col("id_contrato").isNotNull()).count(),
                 "id_contrato_distintos": contar_distintos(p, "id_contrato"),
                 "procesos_con_mas_de_1_fila": por_proceso.where("count > 1").count(),
                 "max_filas_por_proceso": por_proceso.agg(F.max("count")).collect()[0][0]},
    "adiciones": {"filas": resultado["datasets"]["adiciones"]["filas"],
                  "identificador_distintos": contar_distintos(a, "identificador"),
                  "id_contrato_distintos": contar_distintos(a, "id_contrato")},
}

# --- Cruces: ¿qué fracción de una tabla encuentra pareja en la otra? ---
def pct_cruce(izq, col_izq, der, col_der):
    claves_izq = izq.select(F.col(col_izq).alias("k")).where("k IS NOT NULL AND k <> ''").distinct()
    claves_der = der.select(F.col(col_der).alias("k")).where("k IS NOT NULL AND k <> ''").distinct()
    total = claves_izq.count()
    con_pareja = claves_izq.join(claves_der, "k", "left_semi").count()
    return {"claves_izq": total, "con_pareja": con_pareja,
            "pct": round(100 * con_pareja / total, 2) if total else None}

c_notice = c.withColumn("notice", notice_uid("urlproceso"))
p_notice = p.withColumn("notice", notice_uid("urlproceso"))
alcance = c.where(F.col("tipo_de_contrato").isin(TIPOS_ALCANCE)
                  & (F.year(F.to_timestamp("fecha_de_firma")).between(2021, 2024)))
resultado["cruces"] = {
    "contratos.proceso_de_compra -> procesos.id_del_portafolio":
        pct_cruce(c, "proceso_de_compra", p, "id_del_portafolio"),
    "contratos.id_contrato -> procesos.id_contrato":
        pct_cruce(c, "id_contrato", p, "id_contrato"),
    "contratos.noticeUID(urlproceso) -> procesos.noticeUID(urlproceso)":
        pct_cruce(c_notice, "notice", p_notice, "notice"),
    "adiciones.id_contrato -> contratos.id_contrato":
        pct_cruce(a, "id_contrato", c, "id_contrato"),
    "contratos.id_contrato -> adiciones.id_contrato":
        pct_cruce(c, "id_contrato", a, "id_contrato"),
    "ALCANCE contratos 2021-2024 (5 tipos) .proceso_de_compra -> procesos.id_del_portafolio":
        pct_cruce(alcance, "proceso_de_compra", p, "id_del_portafolio"),
    "ALCANCE contratos 2021-2024 (5 tipos) .id_contrato -> procesos.id_contrato":
        pct_cruce(alcance, "id_contrato", p, "id_contrato"),
}
resultado["alcance"] = {
    "contratos_en_alcance": alcance.count(),
    "por_tipo": [[r[0], r[1]] for r in alcance.groupBy("tipo_de_contrato").count().collect()],
}

texto = json.dumps(resultado, ensure_ascii=False, indent=1, default=str)
(spark.createDataFrame([(texto,)], ["value"]).coalesce(1).write.mode("overwrite")
 .text(f"s3://{BUCKET}/artifacts/perfiles/fecha_corte={FECHA}/perfil.json"))
print("PERFIL LISTO")
spark.stop()
