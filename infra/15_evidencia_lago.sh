#!/usr/bin/env bash
# Junta la evidencia del data lake y del EDA, la guarda en docs/ y la deja donde el servidor la puede leer.
# Dónde corre: tu portátil (control remoto); solo LEE metadatos de AWS (Glue, Step Functions, S3) y agregados.
#   docs/lago_<fecha>.json  tablas del catálogo y sus particiones, tamaño por zona, consultas de Athena (13b) y las
#                           corridas exitosas de la orquestación con el tiempo de cada trabajo de Spark (escalabilidad).
#   docs/eda_<fecha>.json   el EDA que escribió spark/eda.py en artifacts/perfiles/.
# Ambos se suben a s3://<bucket>/artifacts/modelos/fecha_corte=<f>/evidencia/ (modelo/evidencias.py los copia al
# volumen del modelo en cada despliegue y la API los sirve en /lago y /eda).
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
FECHA="${FECHA_CORTE:-2026-11-16}"
SM="arn:aws:states:${AWS_REGION}:${CUENTA}:stateMachine:senal-pipeline-lotes"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

# 1. Catálogo: tablas, columnas, particiones registradas
aws glue get-tables --database-name senal_temprana --output json > "$TMP/tablas.json"
for t in $(python3 -c 'import json,sys; print(" ".join(x["Name"] for x in json.load(open(sys.argv[1]))["TableList"]))' "$TMP/tablas.json"); do
  printf '%s %s\n' "$t" "$(aws glue get-partitions --database-name senal_temprana --table-name "$t" --query 'length(Partitions)' --output text | awk '{s+=$1} END{print s+0}')"   # la CLI pagina: se suman las páginas
done > "$TMP/particiones.txt"

# 2. Tamaño de cada zona (objetos y bytes)
for z in raw/contratos raw/adiciones raw/procesos trusted/contratos trusted/adiciones trusted/procesos refined/modelo refined/historial_actores; do
  printf '%s %s\n' "$z" "$(aws s3 ls "s3://${BUCKET}/${z}/fecha_corte=${FECHA}/" --recursive --summarize | awk '/Total Objects/{o=$3} /Total Size/{s=$3} END{print o, s}')"
done > "$TMP/zonas.txt"

# 3. Corridas exitosas de la orquestación (salida con tiempos y recursos de cada trabajo de Spark)
aws stepfunctions list-executions --state-machine-arn "$SM" --status-filter SUCCEEDED --max-items 20 \
  --query 'executions[].executionArn' --output text | tr '\t' '\n' | grep -v '^None$' | while read -r e; do
  [ -n "$e" ] && aws stepfunctions describe-execution --execution-arn "$e" --query '{inicio:startDate,fin:stopDate,entrada:input,salida:output}' --output json
done | python3 -c 'import json,sys; print(json.dumps([json.loads(x) for x in sys.stdin.read().replace("}\n{", "}\x00{").split("\x00") if x.strip()]))' > "$TMP/corridas.json"

# 3b. Tiempo y consumo de cada trabajo de Spark, pedidos a EMR por su ID (la máquina de estados guarda solo el ID)
APP="$(aws emr-serverless list-applications --query "applications[?name=='senal-spark'].id | [0]" --output text)"
python3 -c 'import json,sys
for c in json.load(open(sys.argv[1])):
    o = json.loads(c["salida"] or "{}")
    for p in ("trusted", "refined"):
        i = (o.get(p) or {}).get("id")
        if i: print(i)' "$TMP/corridas.json" | while read -r id; do
  aws emr-serverless get-job-run --application-id "$APP" --job-run-id "$id" \
    --query "jobRun.{id:jobRunId,segundos:totalExecutionDurationSeconds,vcpu_h:totalResourceUtilization.vCPUHour,gb_h:totalResourceUtilization.memoryGBHour}" --output json
done | python3 -c 'import json,sys; t=sys.stdin.read().strip(); print(json.dumps({x["id"]: x for x in json.loads("[" + t.replace("}\n{", "},{") + "]")} if t else {}))' > "$TMP/trabajos.json"

# 4. EDA (Spark lo escribe como carpeta con un part-*.txt)
CLAVE_EDA="$(aws s3 ls "s3://${BUCKET}/artifacts/perfiles/fecha_corte=${FECHA}/eda.json/" | awk '/part-.*\.txt/{print $4}' | head -1)"
if [ -n "$CLAVE_EDA" ]; then
  aws s3 cp "s3://${BUCKET}/artifacts/perfiles/fecha_corte=${FECHA}/eda.json/${CLAVE_EDA}" "docs/eda_${FECHA}.json" --quiet
  python3 -m json.tool --no-ensure-ascii "docs/eda_${FECHA}.json" > "$TMP/eda.json" && cp "$TMP/eda.json" "docs/eda_${FECHA}.json"
  aws s3 cp "docs/eda_${FECHA}.json" "s3://${BUCKET}/artifacts/modelos/fecha_corte=${FECHA}/evidencia/eda.json" --quiet
  echo "EDA: docs/eda_${FECHA}.json"
else
  echo "AVISO: aún no hay EDA (correr ./infra/05_correr_spark.sh spark/eda.py ${BUCKET} ${FECHA})"
fi

# 5. Armar lago.json
python3 - "$TMP" "$FECHA" "docs/athena_${FECHA}.json" "docs/lago_${FECHA}.json" <<'PY'
import json, os, sys
from datetime import datetime
tmp, fecha, ruta_athena, salida = sys.argv[1:]
USD_VCPU_H, USD_GB_H = 0.052624, 0.0057785          # precio de lista de EMR Serverless (us-east-2), x86
tablas = json.load(open(f"{tmp}/tablas.json"))["TableList"]
parts = dict(l.split() for l in open(f"{tmp}/particiones.txt") if l.strip())
catalogo = [{"Tabla": t["Name"], "Columnas": len(t["StorageDescriptor"]["Columns"]),
             "Particionada por": ", ".join(k["Name"] for k in t.get("PartitionKeys", [])),
             "Particiones": int(parts.get(t["Name"], 0)), "Formato": t.get("Parameters", {}).get("classification"),
             "Ubicación": t["StorageDescriptor"]["Location"].split("/", 3)[-1]} for t in tablas]
zonas = []
for l in open(f"{tmp}/zonas.txt"):
    z, o, b = (l.split() + ["0", "0"])[:3]
    zonas.append({"zona": z.split("/")[0], "dataset": z.split("/")[1], "objetos": int(o or 0), "bytes": int(b or 0)})
corridas = []
trabajos = json.load(open(f"{tmp}/trabajos.json"))
for c in json.load(open(f"{tmp}/corridas.json")):
    ent, sal = json.loads(c["entrada"]), json.loads(c["salida"] or "{}")
    t = trabajos.get((sal.get("trusted") or {}).get("id"), {})
    r = trabajos.get((sal.get("refined") or {}).get("id"), {})
    vcpu = (t.get("vcpu_h") or 0) + (r.get("vcpu_h") or 0)
    gb = (t.get("gb_h") or 0) + (r.get("gb_h") or 0)
    dur = (datetime.fromisoformat(c["fin"]) - datetime.fromisoformat(c["inicio"])).total_seconds()
    corridas.append({"ejecutores": ent.get("max_ejecutores"), "trusted_s": t.get("segundos"), "refined_s": r.get("segundos"),
                     "total_s": round(dur), "vcpu_h": round(vcpu, 3), "usd": round(vcpu * USD_VCPU_H + gb * USD_GB_H, 3),
                     "reentreno": ent.get("reentrenar"), "inicio": c["inicio"][:16].replace("T", " "), "estado": "Exitosa"})
corridas.sort(key=lambda x: x["inicio"])
athena = json.load(open(ruta_athena)) if os.path.exists(ruta_athena) else {}
r = {"fecha_corte": fecha, "catalogo": catalogo, "zonas": zonas, "corridas": corridas, "athena": athena,
     "precios": {"usd_vcpu_hora": USD_VCPU_H, "usd_gb_hora": USD_GB_H}}
json.dump(r, open(salida, "w"), ensure_ascii=False, indent=1)
print(f"lago: {len(catalogo)} tablas, {len(corridas)} corridas exitosas -> {salida}")
for x in corridas:
    print(f"  {x['inicio']} ejecutores={x['ejecutores']} trusted={x['trusted_s']} s refined={x['refined_s']} s "
          f"total={x['total_s']} s vCPU-h={x['vcpu_h']} US$ {x['usd']}")
PY
aws s3 cp "docs/lago_${FECHA}.json" "s3://${BUCKET}/artifacts/modelos/fecha_corte=${FECHA}/evidencia/lago.json" --quiet
echo "Evidencia subida a s3://${BUCKET}/artifacts/modelos/fecha_corte=${FECHA}/evidencia/"
