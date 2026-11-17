"""
Zona REFINED: la tabla analítica del modelo. Una fila = un contrato del alcance, con
  - la ETIQUETA (y): 1 si tuvo al menos una "Adicion en el valor" o dias_adicionados > 0;
  - VARIABLES conocidas en el momento de la firma (nada que se entere después: eso sería fuga);
  - el CONJUNTO de la partición temporal: entrenamiento 2021-2022, validación 2023, prueba 2024 y
    monitoreo 2025-2026 (nunca se usa para entrenar: se puntúa y, cuando madura, re-evalúa el modelo).

Reglas clave:
  * Alcance: 5 tipos de contrato, firmados desde 2021 hasta la fecha de corte.
  * Censura: solo contratos cuya fecha de fin PACTADA es al menos 90 días anterior a la fecha de
    corte (si el plazo original no ha vencido, todavía no sabemos si se va a desviar).
  * No se usa valor_del_contrato (se actualiza con las adiciones -> fuga). El valor ex ante sale
    del proceso: precio_base y valor adjudicado.
  * Historial point-in-time del proveedor y de la entidad: solo cuenta lo que ya se sabía ANTES de
    la firma de cada contrato. Usa todos los años desde 2015 (2018-2020 aportan historia, no filas).

Uso: refined.py <bucket> <fecha_corte>
"""
import json
import sys
from datetime import date, timedelta

from pyspark.sql import SparkSession, Window, functions as F

BUCKET, FECHA = sys.argv[1], sys.argv[2]
TIPOS = ["Obra", "Interventoría", "Consultoría", "Suministros", "Compraventa"]
LIMITE_CENSURA = (date.fromisoformat(FECHA) - timedelta(days=90)).isoformat()
DURACION_MAX = 7300   # 20 años en días
# Ley de Garantías (Ley 996 de 2005): restricción de contratación directa en los 4 meses previos a
# elecciones. Aproximación: congreso + presidenciales 2022 (13-nov-2021 a 19-jun-2022) y
# territoriales 2023 (29-jun-2023 a 29-oct-2023) y congreso + presidenciales 2026 (8-nov-2025 a 21-jun-2026:
# 4 meses antes de las legislativas del 8-mar-2026 hasta la segunda vuelta).
GARANTIAS = [("2021-11-13", "2022-06-19"), ("2023-06-29", "2023-10-29"), ("2025-11-08", "2026-06-21")]

spark = SparkSession.builder.appName("refined").getOrCreate()
T = f"s3://{BUCKET}/trusted/{{}}/fecha_corte={FECHA}/"
c = spark.read.parquet(T.format("contratos"))
p = spark.read.parquet(T.format("procesos"))
a = spark.read.parquet(T.format("adiciones"))

# ---------------------------------------------------------------- etiqueta
adic_valor = (a.where(F.col("tipo") == "Adicion en el valor")
              .groupBy("id_contrato").agg(F.min("fecharegistro").alias("primera_adicion_valor"),
                                          F.count("*").alias("n_adiciones_valor")))
c5 = (c.where(F.col("tipo_de_contrato").isin(TIPOS))             # 5 tipos, todos los años
       .join(adic_valor, "id_contrato", "left")
       .withColumn("y_adicion", F.col("n_adiciones_valor").isNotNull().cast("int"))
       .withColumn("y_prorroga", (F.coalesce("dias_adicionados", F.lit(0)) > 0).cast("int"))
       .withColumn("y", F.greatest("y_adicion", "y_prorroga")))

# ------------------------------------------------- historial point-in-time
# Un contrato previo "cuenta como desviado" desde el momento en que eso se pudo saber:
#   adición: cuando se registró;  prórroga: a más tardar cuando terminó el contrato.
c5 = c5.withColumn("t_desviacion_conocida", F.least(
    "primera_adicion_valor",
    F.when(F.col("y_prorroga") == 1, F.col("fecha_de_fin_del_contrato"))))


def historial(df, actor, prefijo):
    """Para cada contrato: cuántos contratos firmó antes el actor y cuántas desviaciones ya se conocían."""
    firmas = df.select(F.col(actor).alias("actor"), F.col("fecha_de_firma").alias("t"),
                       F.lit(1).alias("firma"), F.lit(0).alias("desv"), F.lit(None).cast("string").alias("objetivo"))
    desv = (df.where("t_desviacion_conocida IS NOT NULL")
              .select(F.col(actor).alias("actor"), F.col("t_desviacion_conocida").alias("t"),
                      F.lit(0).alias("firma"), F.lit(1).alias("desv"), F.lit(None).cast("string").alias("objetivo")))
    objetivos = df.select(F.col(actor).alias("actor"), F.col("fecha_de_firma").alias("t"),
                          F.lit(0).alias("firma"), F.lit(0).alias("desv"), F.col("id_contrato").alias("objetivo"))
    eventos = firmas.unionByName(desv).unionByName(objetivos).where("actor IS NOT NULL AND t IS NOT NULL")
    # Orden: a igual instante, el objetivo va primero -> solo cuenta lo ESTRICTAMENTE anterior.
    eventos = eventos.withColumn("orden", F.when(F.col("objetivo").isNotNull(), 0).otherwise(1))
    w = Window.partitionBy("actor").orderBy("t", "orden").rowsBetween(Window.unboundedPreceding, 0)
    acumulado = (eventos.withColumn(f"{prefijo}_contratos_previos", F.sum("firma").over(w))
                        .withColumn(f"{prefijo}_desviaciones_previas", F.sum("desv").over(w)))
    return (acumulado.where("objetivo IS NOT NULL")
                     .select(F.col("objetivo").alias("id_contrato"),
                             f"{prefijo}_contratos_previos", f"{prefijo}_desviaciones_previas"))


hist_prov = historial(c5, "documento_proveedor", "prov")
hist_ent = historial(c5, "nit_entidad", "ent")

# Foto del historial de cada actor A LA FECHA DE CORTE: lo que la consulta en vivo necesita para un contrato
# nuevo (mismas reglas: 5 tipos, todos los años, desviación contada desde que se pudo saber).
foto = []
for actor, tipo in (("documento_proveedor", "prov"), ("nit_entidad", "ent")):
    foto.append(c5.where(F.col(actor).isNotNull() & (F.col("fecha_de_firma") < F.lit(FECHA)))
                  .groupBy(F.col(actor).alias("actor"))
                  .agg(F.count("*").alias("contratos"),
                       F.sum((F.col("t_desviacion_conocida") < F.lit(FECHA)).cast("int")).alias("desviaciones"),
                       F.max("fecha_de_firma").alias("ultima_firma"))
                  .withColumn("tipo_actor", F.lit(tipo)))
(foto[0].unionByName(foto[1]).fillna(0, subset=["desviaciones"]).repartition(1)
 .write.mode("overwrite").parquet(f"s3://{BUCKET}/refined/historial_actores/fecha_corte={FECHA}/"))

# ------------------------------------------------- proceso (información precontractual)
proc_cols = ["notice_uid", "id_del_proceso", "precio_base", "valor_total_adjudicacion", "duracion",
             "unidad_de_duracion", "proveedores_invitados", "proveedores_que_manifestaron",
             "respuestas_al_procedimiento", "proveedores_unicos_con", "numero_de_lotes",
             "fecha_de_publicacion_del", "fecha_de_recepcion_de", "fecha_adjudicacion"]
w_notice = Window.partitionBy("notice_uid").orderBy(F.desc_nulls_last("fecha_de_ultima_publicaci"))
proc = (p.where("notice_uid IS NOT NULL")
         .withColumn("_rn", F.row_number().over(w_notice)).where("_rn = 1")   # 1 proceso por notice
         .select(*proc_cols).withColumnRenamed("id_del_proceso", "proc_id_del_proceso")
         .withColumnRenamed("duracion", "proc_duracion"))

# ------------------------------------------------- tabla del modelo
base = (c5.where((F.year("fecha_de_firma") >= 2021) & (F.col("fecha_de_firma") < F.lit(FECHA)))
          .join(proc, "notice_uid", "left")
          .join(hist_prov, "id_contrato", "left")
          .join(hist_ent, "id_contrato", "left"))

dias_unidad = (F.when(F.col("unidad_de_duracion").startswith("día"), 1)
                .when(F.col("unidad_de_duracion").startswith("Semana"), 7)
                .when(F.col("unidad_de_duracion").startswith("Mes"), 30)
                .when(F.col("unidad_de_duracion").startswith("Año"), 365))
en_garantias = F.lit(False)
for ini, fin in GARANTIAS:
    en_garantias = en_garantias | F.col("fecha_de_firma").between(ini, f"{fin} 23:59:59")

m = (base
     .withColumn("anio_firma", F.year("fecha_de_firma"))
     .withColumn("conjunto", F.when(F.col("anio_firma") <= 2022, "entrenamiento")
                             .when(F.col("anio_firma") == 2023, "validacion")
                             .when(F.col("anio_firma") == 2024, "prueba").otherwise("monitoreo"))
     # --- variables temporales
     .withColumn("mes_firma", F.month("fecha_de_firma"))
     .withColumn("cierre_vigencia", (F.month("fecha_de_firma") >= 11).cast("int"))
     .withColumn("ley_garantias", en_garantias.cast("int"))
     .withColumn("dias_publicacion_a_firma", F.datediff("fecha_de_firma", "fecha_de_publicacion_del"))
     .withColumn("dias_publicacion_a_adjudicacion", F.datediff("fecha_adjudicacion", "fecha_de_publicacion_del"))
     # --- económicas (ex ante)
     .withColumn("log_precio_base", F.log1p(F.when(F.col("precio_base") > 0, F.col("precio_base"))))
     .withColumn("descuento_adjudicacion",
                 F.when(F.col("precio_base") > 0, 1 - F.col("valor_total_adjudicacion") / F.col("precio_base")))
     # Duración plausible: (0, 20 años]. Fuera de eso es error de digitación (se encontró una que daba fin en
     # el año 24608) o 0 ("no reportada", ~14 mil procesos) -> nulo, igual que las fechas imposibles en trusted.
     .withColumn("duracion_cruda", F.col("proc_duracion") * dias_unidad)
     .withColumn("duracion_pactada_dias", F.when((F.col("duracion_cruda") > 0) & (F.col("duracion_cruda") <= DURACION_MAX),
                                                 F.col("duracion_cruda")))
     # Censura con la fecha de fin PACTADA (inicio + duración del proceso), que no cambia con las
     # prórrogas. La fecha_de_fin_del_contrato publicada sí se corre con cada prórroga, y censurar con
     # ella excluía justo a los contratos prorrogados (sesgo).
     .withColumn("fin_pactado", F.expr(
         "date_add(coalesce(fecha_de_inicio_del_contrato, fecha_de_firma), cast(duracion_pactada_dias AS INT))"))
     # Respaldo si no hay duración (en SECOP, duración 0 = "no reportada"): fin publicado MENOS los días de
     # prórroga, que reconstruye el fin original sin el corrimiento que causan las prórrogas.
     .withColumn("fin_pactado", F.coalesce("fin_pactado", F.expr(
         "greatest(to_date(fecha_de_firma), date_sub(fecha_de_fin_del_contrato, "
         "cast(least(greatest(coalesce(dias_adicionados, 0), 0), 36500) AS INT)))")))
     .withColumn("censurado", (F.col("fin_pactado").isNull()
                               | (F.col("fin_pactado") >= F.lit(LIMITE_CENSURA))).cast("int"))
     # --- competencia
     .withColumn("oferente_unico", (F.col("proveedores_unicos_con") == 1).cast("int"))
     # --- contractuales
     .withColumn("segmento_unspsc", F.regexp_extract("codigo_de_categoria_principal", r"(\d{2})", 1))
     .withColumn("es_grupo", (F.col("es_grupo") == "Si").cast("int"))
     .withColumn("es_pyme", (F.col("es_pyme") == "Si").cast("int"))
     .withColumn("pago_adelantado", (F.col("habilita_pago_adelantado") == "Si").cast("int"))
     .withColumn("recursos_pgn", (F.coalesce("presupuesto_general_de_la_nacion_pgn", F.lit(0)) > 0).cast("int"))
     .withColumn("recursos_sgp", (F.coalesce("sistema_general_de_participaciones", F.lit(0)) > 0).cast("int"))
     .withColumn("recursos_regalias", (F.coalesce("sistema_general_de_regal_as", F.lit(0)) > 0).cast("int"))
     .withColumn("tiene_proceso", F.col("proc_id_del_proceso").isNotNull().cast("int")))

for pre in ("prov", "ent"):
    m = m.fillna(0, subset=[f"{pre}_contratos_previos", f"{pre}_desviaciones_previas"])

COLUMNAS = [
    # identificación y partición
    "id_contrato", "proceso_de_compra", "notice_uid", "nombre_entidad", "nit_entidad", "documento_proveedor",
    "fecha_de_firma", "fecha_de_fin_del_contrato", "fin_pactado", "anio_firma", "conjunto", "censurado",
    # etiqueta (y sus componentes, solo para análisis; NO son variables)
    "y", "y_adicion", "y_prorroga",
    # variables categóricas
    "tipo_de_contrato", "modalidad_de_contratacion", "justificacion_modalidad_de", "orden", "sector", "rama",
    "departamento", "entidad_centralizada", "segmento_unspsc", "origen_de_los_recursos", "destino_gasto",
    # variables numéricas o binarias
    "mes_firma", "cierre_vigencia", "ley_garantias", "dias_publicacion_a_firma",
    "dias_publicacion_a_adjudicacion", "log_precio_base", "descuento_adjudicacion", "duracion_pactada_dias",
    "proveedores_invitados", "proveedores_que_manifestaron", "respuestas_al_procedimiento",
    "proveedores_unicos_con", "oferente_unico", "numero_de_lotes", "es_grupo", "es_pyme", "pago_adelantado",
    "recursos_pgn", "recursos_sgp", "recursos_regalias", "tiene_proceso",
    "prov_contratos_previos", "prov_desviaciones_previas", "ent_contratos_previos", "ent_desviaciones_previas",
]
duraciones_anuladas = m.where(F.col("duracion_cruda").isNotNull() & F.col("duracion_pactada_dias").isNull()).count()
m = m.select(*COLUMNAS)
destino = f"s3://{BUCKET}/refined/modelo/fecha_corte={FECHA}/"
m.repartition(4).write.mode("overwrite").partitionBy("conjunto").parquet(destino)

r = spark.read.parquet(destino)
resumen = {
    "fecha_corte": FECHA, "limite_censura": LIMITE_CENSURA,
    "filas_alcance": r.count(), "duraciones_implausibles_anuladas": duraciones_anuladas,
    "por_conjunto": [row.asDict() for row in r.groupBy("conjunto", "censurado").agg(
        F.count("*").alias("n"), F.round(F.avg("y"), 4).alias("tasa_y"),
        F.round(F.avg("y_adicion"), 4).alias("tasa_adicion"), F.round(F.avg("y_prorroga"), 4).alias("tasa_prorroga"))
        .orderBy("conjunto", "censurado").collect()],
    "por_tipo_no_censurado": [row.asDict() for row in r.where("censurado = 0").groupBy("tipo_de_contrato").agg(
        F.count("*").alias("n"), F.round(F.avg("y"), 4).alias("tasa_y")).orderBy(F.desc("n")).collect()],
    "pct_con_proceso": r.agg(F.round(100 * F.avg("tiene_proceso"), 2)).collect()[0][0],
    "nulos_variables_pct": {k: round(100 * v / max(r.count(), 1), 2) for k, v in r.select(
        [F.sum(F.col(x).isNull().cast("int")).alias(x) for x in COLUMNAS[15:]]).collect()[0].asDict().items()},
}
texto = json.dumps(resumen, ensure_ascii=False, indent=1, default=str)
(spark.createDataFrame([(texto,)], ["value"]).coalesce(1).write.mode("overwrite")
 .text(f"s3://{BUCKET}/artifacts/perfiles/fecha_corte={FECHA}/refined_resumen.json"))
print(texto)
spark.stop()
