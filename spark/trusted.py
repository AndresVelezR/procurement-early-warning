"""
Zona TRUSTED: los mismos datos de raw, limpios, con tipos, sin datos personales, en Parquet.

Decisiones aprobadas (ver docs/fase0_fichas.md para la evidencia):
 1. Parquet particionado por año de la fecha principal de cada tabla.
 2. Tipos: fechas -> timestamp; montos y conteos -> double; identificadores -> texto
    (aunque parezcan números: no se suman y perderían ceros a la izquierda).
 3. Textos sin espacios sobrantes; "" -> nulo.
 4. Se excluyen columnas personales (representante legal, cuentas bancarias, supervisores,
    ordenadores del gasto y de pago, adjudicador).
 5. Documentos de proveedores -> seudónimo SHA-256 con sal secreta (SSM). El nombre del proveedor
    solo se conserva si es persona jurídica (NIT).
 6. Procesos: 1 fila por id_del_proceso (en los duplicados, la publicación más reciente).
 7. notice_uid extraído de urlproceso, para cruzar contrato y versión exacta del proceso.
NO se filtra el alcance (tipos y años): eso es lógica de negocio y va en refined.

Uso: trusted.py <bucket> <fecha_corte>
"""
import json
import sys

import boto3
from pyspark.sql import SparkSession, Window, functions as F

BUCKET, FECHA = sys.argv[1], sys.argv[2]
spark = (SparkSession.builder.appName("trusted")
         # Las fechas se escriben tal cual (calendario actual), sin "rebase" al calendario juliano antiguo.
         .config("spark.sql.parquet.datetimeRebaseModeInWrite", "CORRECTED")
         .config("spark.sql.parquet.int96RebaseModeInWrite", "CORRECTED")
         .getOrCreate())
FECHA_MIN, FECHA_MAX = "2000-01-01", "2100-01-01"   # fuera de este rango, la fecha es un error de digitación
SAL = boto3.client("ssm", region_name="us-east-2").get_parameter(
    Name="/senal-temprana/sal_seudonimos", WithDecryption=True)["Parameter"]["Value"]

ESQUEMA = {
    "contratos": {
        "fecha_principal": "fecha_de_firma",
        "fechas": ["fecha_de_firma", "fecha_de_inicio_del_contrato", "fecha_de_fin_del_contrato",
                   "ultima_actualizacion", "fecha_inicio_liquidacion", "fecha_fin_liquidacion",
                   "fecha_de_notificaci_n_de_prorrogaci_n", "fecha_inicio_obligaciones_posconsumo",
                   "fecha_fin_obligaciones_posconsumo", "fecha_inicio_reversi_n", "fecha_fin_reversi_n"],
        "numeros": ["valor_del_contrato", "valor_de_pago_adelantado", "valor_facturado",
                    "valor_pendiente_de_pago", "valor_pagado", "valor_amortizado", "valor_pendiente_de",
                    "valor_pendiente_de_ejecucion", "saldo_cdp", "saldo_vigencia", "dias_adicionados",
                    "presupuesto_general_de_la_nacion_pgn", "sistema_general_de_participaciones",
                    "sistema_general_de_regal_as",
                    "recursos_propios_alcald_as_gobernaciones_y_resguardos_ind_genas_",
                    "recursos_de_credito", "recursos_propios"],
        "personales": ["nombre_representante_legal", "nacionalidad_representante_legal",
                       "domicilio_representante_legal", "tipo_de_identificaci_n_representante_legal",
                       "identificaci_n_representante_legal", "g_nero_representante_legal",
                       "nombre_del_banco", "tipo_de_cuenta", "n_mero_de_cuenta",
                       "nombre_ordenador_del_gasto", "tipo_de_documento_ordenador_del_gasto",
                       "n_mero_de_documento_ordenador_del_gasto", "nombre_supervisor",
                       "tipo_de_documento_supervisor", "n_mero_de_documento_supervisor",
                       "nombre_ordenador_de_pago", "tipo_de_documento_ordenador_de_pago",
                       "n_mero_de_documento_ordenador_de_pago"],
        "seudonimizar": ["documento_proveedor", "codigo_proveedor"],
    },
    "procesos": {
        "fecha_principal": "fecha_de_publicacion_del",
        "fechas": ["fecha_de_publicacion_del", "fecha_de_ultima_publicaci", "fecha_de_publicacion_fase",
                   "fecha_de_publicacion_fase_1", "fecha_de_publicacion", "fecha_de_publicacion_fase_2",
                   "fecha_de_publicacion_fase_3", "fecha_de_recepcion_de", "fecha_de_apertura_de_respuesta",
                   "fecha_de_apertura_efectiva", "fecha_adjudicacion"],
        "numeros": ["precio_base", "duracion", "proveedores_invitados", "proveedores_con_invitacion",
                    "visualizaciones_del", "proveedores_que_manifestaron", "respuestas_al_procedimiento",
                    "respuestas_externas", "conteo_de_respuestas_a_ofertas", "proveedores_unicos_con",
                    "numero_de_lotes", "valor_total_adjudicacion"],
        "personales": ["nombre_del_adjudicador", "nombre_del_proveedor"],
        "seudonimizar": ["nit_del_proveedor_adjudicado", "codigoproveedor"],
    },
    "adiciones": {
        "fecha_principal": "fecharegistro",
        "fechas": ["fecharegistro"], "numeros": [], "personales": [], "seudonimizar": [],
    },
}


def leer_raw(ds):
    return (spark.read.option("header", True).option("multiLine", True).option("escape", '"')
            .csv(f"s3://{BUCKET}/raw/{ds}/fecha_corte={FECHA}/")
            .withColumnRenamed(":id", "socrata_id").drop("particion"))


def seudonimo(col):
    # sha2(sal + documento): mismo documento -> mismo código (sirve para el historial del proveedor),
    # pero no se puede volver al documento sin conocer la sal.
    return F.when(F.col(col).isNull(), None).otherwise(F.sha2(F.concat(F.lit(SAL), F.col(col)), 256))


def limpiar(ds, df):
    cfg = ESQUEMA[ds]
    df = df.drop(*cfg["personales"])
    for c in df.columns:                       # 3. trim y "" -> nulo (todo es texto en raw)
        df = df.withColumn(c, F.when(F.trim(F.col(c)) == "", None).otherwise(F.trim(F.col(c))))
    for c in cfg["fechas"]:                    # 2. tipos (+ fechas imposibles -> nulo)
        ts = F.to_timestamp(c)
        df = df.withColumn(c, F.when(ts.between(F.lit(FECHA_MIN), F.lit(FECHA_MAX)), ts))
    for c in cfg["numeros"]:
        df = df.withColumn(c, F.col(c).cast("double"))
    if ds == "contratos":                      # 5. nombre solo si es persona jurídica
        df = df.withColumn("proveedor_adjudicado",
                           F.when(F.col("tipodocproveedor") == "NIT", F.col("proveedor_adjudicado")))
    for c in cfg["seudonimizar"]:
        df = df.withColumn(c, seudonimo(c))
    if "urlproceso" in df.columns:             # 7. versión exacta del proceso
        df = df.withColumn("notice_uid", F.regexp_extract("urlproceso", r"noticeUID=([^&]+)", 1))
        df = df.withColumn("notice_uid", F.when(F.col("notice_uid") == "", None).otherwise(F.col("notice_uid")))
    if ds == "procesos":                       # 6. una fila por proceso
        w = Window.partitionBy("id_del_proceso").orderBy(F.desc_nulls_last("fecha_de_ultima_publicaci"),
                                                         F.desc("socrata_id"))
        df = df.withColumn("_rn", F.row_number().over(w)).where("_rn = 1").drop("_rn")
    # La fecha de corte va solo en la ruta (fecha_corte=...), no como columna: repetirla duplicaba la columna en el
    # catálogo de Glue y Athena rechazaba la tabla.
    return df.withColumn("anio", F.year(cfg["fecha_principal"]))


reporte = {"fecha_corte": FECHA, "datasets": {}}
for ds in ESQUEMA:
    raw = leer_raw(ds)
    filas_raw = raw.count()
    # Evidencia: cuántas fechas válidas en formato quedan fuera del rango plausible, por columna.
    fechas_anuladas = raw.select([F.sum((F.to_timestamp(x).isNotNull() & ~F.to_timestamp(x).between(
        F.lit(FECHA_MIN), F.lit(FECHA_MAX))).cast("int")).alias(x) for x in ESQUEMA[ds]["fechas"]]
    ).collect()[0].asDict()
    t = limpiar(ds, raw)
    destino = f"s3://{BUCKET}/trusted/{ds}/fecha_corte={FECHA}/"
    # 1. Parquet por año. repartition("anio") agrupa cada año en pocos archivos grandes.
    t.repartition("anio").write.mode("overwrite").partitionBy("anio").parquet(destino)
    tt = spark.read.parquet(destino)
    reporte["datasets"][ds] = {"filas_raw": filas_raw, "filas_trusted": tt.count(),
                               "columnas_trusted": len(tt.columns),
                               "columnas_excluidas": ESQUEMA[ds]["personales"],
                               "fechas_fuera_de_rango_anuladas": {k: v for k, v in fechas_anuladas.items() if v}}

# --- Evidencia para elegir la llave del cruce contrato -> proceso (decisión 7) ---
c = spark.read.parquet(f"s3://{BUCKET}/trusted/contratos/fecha_corte={FECHA}/")
p = spark.read.parquet(f"s3://{BUCKET}/trusted/procesos/fecha_corte={FECHA}/")
alc = c.where(F.col("tipo_de_contrato").isin("Obra", "Interventoría", "Consultoría", "Suministros",
                                              "Compraventa") & F.col("anio").between(2021, 2024))
notice_p = p.where("notice_uid IS NOT NULL").groupBy("notice_uid").count()
port_p = p.groupBy("id_del_portafolio").count()
por_notice = alc.join(notice_p, "notice_uid", "left")
por_port = alc.join(port_p.withColumnRenamed("id_del_portafolio", "proceso_de_compra"), "proceso_de_compra", "left")
reporte["cruce_alcance"] = {
    "contratos_alcance": alc.count(),
    "procesos_notice_uid_filas": p.where("notice_uid IS NOT NULL").count(),
    "procesos_notice_uid_distintos": notice_p.count(),
    "por_notice_uid": {str(r[0]): r[1] for r in por_notice.groupBy("count").count().collect()},
    "por_portafolio": {str(r[0]): r[1] for r in por_port.groupBy("count").count().collect()},
}

texto = json.dumps(reporte, ensure_ascii=False, indent=1)
(spark.createDataFrame([(texto,)], ["value"]).coalesce(1).write.mode("overwrite")
 .text(f"s3://{BUCKET}/artifacts/perfiles/fecha_corte={FECHA}/trusted_reporte.json"))
print(texto)
spark.stop()
