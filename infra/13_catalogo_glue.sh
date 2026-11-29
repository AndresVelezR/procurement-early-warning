#!/usr/bin/env bash
# Paso 13 de infraestructura: el CATÁLOGO del data lake (AWS Glue Data Catalog) y las consultas SQL (Amazon Athena).
# Dónde corre: tu portátil (control remoto). Crea todo en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
#
# Por qué un catálogo: los Parquet de trusted/ y refined/ son solo archivos. El catálogo guarda, en un solo lugar, el
# esquema de cada tabla (columnas y tipos) y sus particiones (fecha_corte, anio, conjunto). Con eso cualquier motor
# (Athena, Spark, QuickSight) consulta el lago con SQL sin saber dónde están los archivos ni copiar datos.
#
# Por qué un rastreador (crawler) y no escribir el esquema a mano (DDL): cada fecha de corte nueva crea carpetas
# nuevas; el rastreador las registra solo (CRAWL_NEW_FOLDERS_ONLY: no vuelve a leer lo ya registrado) y es un paso
# que la orquestación (paso 14) puede encadenar después de Spark.
#
# Por qué no se cataloga raw/: es la copia fiel en CSV (textos con saltos de línea y comillas) y solo la lee Spark.
#
# Crea:
#   1. Base de datos "senal_temprana" en el catálogo.
#   2. Rol "senal-glue-crawler": solo puede LEER trusted/ y refined/.
#   3. Rastreadores "senal-trusted" (tablas trusted_*) y "senal-refined" (tablas refined_*).
#   4. Grupo de trabajo de Athena "senal": resultados en s3://<bucket>/athena/ cifrados y tope de 10 GB leídos por
#      consulta (Athena cobra US$ 5 por TB leído: el tope evita un gasto accidental).
# Costo: rastreador ≈ US$ 0,44 por DPU-hora (unos centavos por corrida); Athena ≈ centavos por consulta.
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
BASE="senal_temprana"
ROL="senal-glue-crawler"

# 1. Base de datos del catálogo
aws glue create-database --database-input "{\"Name\": \"${BASE}\",
  \"Description\": \"Data lake de Señal Temprana: zonas trusted (Parquet tipado) y refined (1 fila por contrato).\"}" \
  2>/dev/null || echo "La base ${BASE} ya existe."

# 2. Rol del rastreador: permisos de Glue + lectura (solo lectura) de las dos zonas procesadas
if ! aws iam get-role --role-name "$ROL" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROL" --tags Key=proyecto,Value=senal-temprana --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": {"Service": "glue.amazonaws.com"}, "Action": "sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$ROL" --policy-arn arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole
  sleep 10   # IAM tarda unos segundos en propagar un rol nuevo
fi
aws iam put-role-policy --role-name "$ROL" --policy-name leer-zonas --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": \"s3:ListBucket\", \"Resource\": \"arn:aws:s3:::${BUCKET}\",
     \"Condition\": {\"StringLike\": {\"s3:prefix\": [\"trusted/*\", \"refined/*\"]}}},
    {\"Effect\": \"Allow\", \"Action\": \"s3:GetObject\",
     \"Resource\": [\"arn:aws:s3:::${BUCKET}/trusted/*\", \"arn:aws:s3:::${BUCKET}/refined/*\"]}]}"

# 3. Rastreadores. Una ruta = una tabla; CombineCompatibleSchemas evita que cada partición se vuelva una tabla.
#    Con CRAWL_NEW_FOLDERS_ONLY, AWS exige política de cambio de esquema LOG: un cambio de columnas se registra y se
#    revisa a mano en vez de reescribir la tabla en silencio.
CONFIG='{"Version":1.0,"Grouping":{"TableGroupingPolicy":"CombineCompatibleSchemas"},"CrawlerOutput":{"Partitions":{"AddOrUpdateBehavior":"InheritFromTable"}}}'
crear_rastreador () {   # nombre prefijo carpeta1 carpeta2 ...
  local nombre="$1" prefijo="$2"; shift 2
  local destinos
  destinos="$(python3 -c 'import json,sys; b=sys.argv[1]; print(json.dumps({"S3Targets":[{"Path":f"s3://{b}/{p}/","Exclusions":["**/_SUCCESS","**_$folder$"]} for p in sys.argv[2:]]}))' "$BUCKET" "$@")"
  if aws glue get-crawler --name "$nombre" >/dev/null 2>&1; then
    aws glue update-crawler --name "$nombre" --role "$ROL" --database-name "$BASE" --table-prefix "$prefijo" \
      --targets "$destinos" --configuration "$CONFIG" \
      --schema-change-policy UpdateBehavior=LOG,DeleteBehavior=LOG \
      --recrawl-policy RecrawlBehavior=CRAWL_NEW_FOLDERS_ONLY
  else
    aws glue create-crawler --name "$nombre" --role "$ROL" --database-name "$BASE" --table-prefix "$prefijo" \
      --targets "$destinos" --configuration "$CONFIG" --tags proyecto=senal-temprana \
      --schema-change-policy UpdateBehavior=LOG,DeleteBehavior=LOG \
      --recrawl-policy RecrawlBehavior=CRAWL_NEW_FOLDERS_ONLY
  fi
}
crear_rastreador senal-trusted trusted_ trusted/contratos trusted/adiciones trusted/procesos
crear_rastreador senal-refined refined_ refined/modelo refined/historial_actores

# 4. Grupo de trabajo de Athena con resultados cifrados y tope de bytes por consulta
aws athena create-work-group --name senal --tags Key=proyecto,Value=senal-temprana --configuration "{
  \"ResultConfiguration\": {\"OutputLocation\": \"s3://${BUCKET}/athena/\", \"EncryptionConfiguration\": {\"EncryptionOption\": \"SSE_S3\"}},
  \"EnforceWorkGroupConfiguration\": true, \"PublishCloudWatchMetricsEnabled\": true,
  \"BytesScannedCutoffPerQuery\": 10737418240}" 2>/dev/null || echo "El grupo de trabajo senal ya existe."

# 5. Correr los rastreadores (la primera vez leen todo; después, solo carpetas nuevas) y esperar
for r in senal-trusted senal-refined; do aws glue start-crawler --name "$r" 2>/dev/null || true; done
for r in senal-trusted senal-refined; do
  while [ "$(aws glue get-crawler --name "$r" --query Crawler.State --output text)" != "READY" ]; do sleep 20; done
  aws glue get-crawler --name "$r" --query 'Crawler.LastCrawl.{rastreador:LogStream,estado:Status,error:ErrorMessage}' --output table
done
aws glue get-tables --database-name "$BASE" \
  --query 'TableList[].{tabla:Name,columnas:length(StorageDescriptor.Columns),particiones:join(`,`,PartitionKeys[].Name),formato:Parameters.classification}' \
  --output table
# 6. Corrección: trusted.py guarda fecha_corte también como columna dentro del Parquet (además de la carpeta
#    fecha_corte=...). Athena rechaza una tabla con la misma columna dos veces; se quita la copia de columna (mismo valor).
for t in $(aws glue get-tables --database-name "$BASE" --query 'TableList[].Name' --output text); do
  aws glue get-table --database-name "$BASE" --name "$t" --query Table --output json | python3 -c '
import json, sys
t = json.load(sys.stdin)
llaves = {k["Name"] for k in t.get("PartitionKeys", [])}
cols = t["StorageDescriptor"]["Columns"]
if any(c["Name"] in llaves for c in cols):
    t["StorageDescriptor"]["Columns"] = [c for c in cols if c["Name"] not in llaves]
    permitidos = {"Name", "Description", "Owner", "Retention", "StorageDescriptor", "PartitionKeys", "TableType", "Parameters"}
    print(json.dumps({k: v for k, v in t.items() if k in permitidos}))' > /tmp/tabla_glue.json
  if [ -s /tmp/tabla_glue.json ]; then
    aws glue update-table --database-name "$BASE" --table-input file:///tmp/tabla_glue.json && echo "Corregida: $t"
  fi
  rm -f /tmp/tabla_glue.json
done
echo "Catálogo listo. Consultas de ejemplo: ./infra/13b_consultas_athena.sh"
