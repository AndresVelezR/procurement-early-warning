#!/usr/bin/env bash
# Corre un script de PySpark en EMR Serverless y espera a que termine.
# Uso:  ./infra/05_correr_spark.sh spark/perfilamiento.py <argumentos del script...>
# Dónde corre: tu portátil (control remoto). El trabajo corre en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
SCRIPT="$1"; shift
NOMBRE="$(basename "$SCRIPT" .py)"
APP="$(aws emr-serverless list-applications --query "applications[?name=='senal-spark'].id | [0]" --output text)"
ROL_ARN="$(aws iam get-role --role-name senal-emr-job --query Role.Arn --output text)"

# 1. Subir el código a artifacts/ (Spark en AWS lo lee de ahí, no de tu portátil).
aws s3 cp "$SCRIPT" "s3://${BUCKET}/artifacts/spark/${NOMBRE}.py" --quiet

# 2. Los argumentos del script, en formato JSON.
ARGS_JSON="$(python3 -c 'import json,sys; print(json.dumps(sys.argv[1:]))' "$@")"

# 3. Enviar el trabajo. Recursos: 1 driver (coordinador) + ejecutores de 4 vCPU y 16 GB.
#    La asignación dinámica pide más ejecutores cuando hay trabajo y los suelta cuando no.
JOB="$(aws emr-serverless start-job-run --application-id "$APP" --execution-role-arn "$ROL_ARN" \
  --name "$NOMBRE" --tags proyecto=senal-temprana \
  --job-driver "{\"sparkSubmit\": {
      \"entryPoint\": \"s3://${BUCKET}/artifacts/spark/${NOMBRE}.py\",
      \"entryPointArguments\": ${ARGS_JSON},
      \"sparkSubmitParameters\": \"--conf spark.driver.cores=4 --conf spark.driver.memory=14g --conf spark.executor.cores=4 --conf spark.executor.memory=14g --conf spark.dynamicAllocation.maxExecutors=10\"}}" \
  --configuration-overrides "{\"monitoringConfiguration\": {\"s3MonitoringConfiguration\": {\"logUri\": \"s3://${BUCKET}/logs/emr/\"}}}" \
  --query jobRunId --output text)"
echo "Trabajo enviado: $JOB (aplicación $APP)"

# 4. Esperar consultando el estado cada 30 s.
while true; do
  ESTADO="$(aws emr-serverless get-job-run --application-id "$APP" --job-run-id "$JOB" --query jobRun.state --output text)"
  echo "$(date +%T) $ESTADO"
  case "$ESTADO" in SUCCESS|FAILED|CANCELLED) break;; esac
  sleep 30
done
aws emr-serverless get-job-run --application-id "$APP" --job-run-id "$JOB" \
  --query 'jobRun.{estado:state,detalle:stateDetails,vCPU_horas:totalResourceUtilization.vCPUHour,GB_horas:totalResourceUtilization.memoryGBHour}'
echo "Logs: s3://${BUCKET}/logs/emr/applications/${APP}/jobs/${JOB}/"
[ "$ESTADO" = "SUCCESS" ]
